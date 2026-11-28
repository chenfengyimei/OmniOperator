"""Isolated tests for the LaunchServices socket transport; no real helper or open."""

from __future__ import annotations

import asyncio
import json
import socket
import struct
import sys
from pathlib import Path

import psutil
import pytest

from omni.adapters.platform.desktop.macos_launch import LOCAL_PEERPID, SOL_LOCAL, LaunchError, launch_helper

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Darwin/POSIX socket transport")


@pytest.fixture(autouse=True)
def linux_peer_pid(monkeypatch):
    if sys.platform != "linux":
        return
    getsockopt = socket.socket.getsockopt
    pid_size = struct.calcsize("i")
    credential_size = struct.calcsize("iII")

    def getsockopt_with_peer_pid(connection, level, option, *args):
        # Keep the real peer PID and executable checks in the transport tests.
        if connection.family == socket.AF_UNIX and (level, option, args) == (SOL_LOCAL, LOCAL_PEERPID, (pid_size,)):
            credentials = getsockopt(connection, socket.SOL_SOCKET, socket.SO_PEERCRED, credential_size)
            return credentials[:pid_size]
        return getsockopt(connection, level, option, *args)

    monkeypatch.setattr(socket.socket, "getsockopt", getsockopt_with_peer_pid)


FAKE_HELPER = r"""
import json, socket, subprocess, sys, time

args = sys.argv[1:]
linger = "linger" in args
if "--serve" in args:
    path = args[args.index("--serve") + 1]
else:
    # Behave like /usr/bin/open: start the helper detached and return at once.
    path = args[args.index("--connect") + 1]
    child = [sys.executable, __file__, "--serve", path] + (["linger"] if linger else [])
    subprocess.Popen(child, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(0)
connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
connection.connect(path)
stream = connection.makefile("rwb", buffering=0)
request = json.loads(stream.readline().decode("utf-8"))
if "after-eof" in args:
    # Prove the host only half-closes stdin: wait for EOF, then answer.
    stream.readline()
reply = {"version": "omni-desktop-ipc-6", "request_id": request["request_id"], "ok": True,
         "result": {"echo": request["operation"]}}
stream.write((json.dumps(reply) + "\n").encode("utf-8"))
if linger:
    time.sleep(5)
"""


def fake_command(directory: Path, *, linger: bool = False, after_eof: bool = False) -> list[str]:
    script = directory / "fake_helper.py"
    script.write_text(FAKE_HELPER, encoding="utf-8")
    command = [sys.executable, str(script)]
    if linger:
        command.append("linger")
    if after_eof:
        command.append("after-eof")
    return command


def fixture_executable() -> Path:
    # The framework launcher can exec a different image from sys.executable.
    return Path(psutil.Process().exe())


def request_frame() -> bytes:
    return (
        json.dumps(
            {
                "version": "omni-desktop-ipc-6",
                "request_id": "transport-1",
                "operation": "probe",
                "target": None,
                "limit": 1,
            }
        ).encode("utf-8")
        + b"\n"
    )


def test_launch_accepts_validated_peer_and_serves_frames(tmp_path):
    async def scenario():
        helper = await launch_helper(
            fixture_executable(), Path("/nonexistent.bundle"), open_command=fake_command(tmp_path)
        )
        try:
            assert helper.process.pid > 0
            helper.process.stdin.write(request_frame())
            await helper.process.stdin.drain()
            reply = json.loads(await asyncio.wait_for(helper.process.stdout.readline(), 5))
            assert reply == {
                "version": "omni-desktop-ipc-6",
                "request_id": "transport-1",
                "ok": True,
                "result": {"echo": "probe"},
            }
            assert await asyncio.wait_for(helper.process.wait(), 5) == 0
        finally:
            assert await helper.terminate(5)

    asyncio.run(scenario())


def test_launch_requires_the_connected_peer_to_be_the_fixed_executable(tmp_path):
    async def scenario():
        with pytest.raises(LaunchError, match="fixed helper"):
            await launch_helper(Path("/bin/echo"), Path("/nonexistent.bundle"), open_command=fake_command(tmp_path))

    asyncio.run(scenario())


def test_launch_times_out_when_nothing_connects(tmp_path):
    async def scenario():
        with pytest.raises(LaunchError, match="did not connect"):
            await launch_helper(
                Path(sys.executable),
                Path("/nonexistent.bundle"),
                deadline=asyncio.get_running_loop().time() + 0.5,
                open_command=[sys.executable, "-c", "pass"],
            )

    asyncio.run(scenario())


def test_connect_wait_shares_the_callers_deadline(tmp_path):
    """The accept wait only gets the time the launcher wait left over.

    A launcher that occupies most of the deadline must not hand the accept wait
    a fresh full timeout: both waits answer to the same caller deadline.
    """

    async def scenario():
        loop = asyncio.get_running_loop()
        start = loop.time()
        with pytest.raises(LaunchError, match="did not connect"):
            await launch_helper(
                Path(sys.executable),
                Path("/nonexistent.bundle"),
                deadline=start + 1.0,
                open_command=[sys.executable, "-c", "import time; time.sleep(0.6)"],
            )
        elapsed = loop.time() - start
        # A separate full timeout would push this past 1.5s.
        assert elapsed < 1.3, elapsed

    asyncio.run(scenario())


def test_cancelled_launch_kills_the_launcher_process(tmp_path):
    async def scenario():
        before = {process.pid for process in psutil.Process().children(recursive=False)}
        task = asyncio.create_task(
            launch_helper(
                Path(sys.executable),
                Path("/nonexistent.bundle"),
                open_command=[sys.executable, "-c", "import time; time.sleep(30)"],
            )
        )
        launcher = None
        async with asyncio.timeout(5):
            while launcher is None:
                launcher = next(
                    (p for p in psutil.Process().children(recursive=False) if p.pid not in before),
                    None,
                )
                await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        async with asyncio.timeout(10):
            while psutil.pid_exists(launcher.pid) and launcher.status() != psutil.STATUS_ZOMBIE:
                await asyncio.sleep(0.05)

    asyncio.run(scenario())


def test_launch_rejects_a_launcher_that_fails(tmp_path):
    async def scenario():
        with pytest.raises(LaunchError, match="did not accept"):
            await launch_helper(
                Path(sys.executable),
                Path("/nonexistent.bundle"),
                open_command=[sys.executable, "-c", "raise SystemExit(3)"],
            )

    asyncio.run(scenario())


def test_terminate_reclaims_a_lingering_helper(tmp_path):
    async def scenario():
        helper = await launch_helper(
            fixture_executable(), Path("/nonexistent.bundle"), open_command=fake_command(tmp_path, linger=True)
        )
        pid = helper.process.pid
        assert psutil.Process(pid).is_running()
        assert await helper.terminate(5)
        assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        # Reclaim also releases the transport; repeating it stays safe.
        assert helper.process.stdin._writer.transport is None or helper.process.stdin._writer.transport.is_closing()
        assert await helper.terminate(5) is True

    asyncio.run(scenario())


def test_natural_exit_releases_the_transport_and_the_directory(tmp_path):
    """When the helper exits on its own, the transport fd and private directory go with it."""

    async def scenario():
        before_dirs = set(Path("/tmp").glob("omni-d-*"))
        before_fds = psutil.Process().num_fds()
        helper = await launch_helper(
            fixture_executable(), Path("/nonexistent.bundle"), open_command=fake_command(tmp_path)
        )
        try:
            helper.process.stdin.write(request_frame())
            await helper.process.stdin.drain()
            reply = json.loads(await asyncio.wait_for(helper.process.stdout.readline(), 5))
            assert reply["ok"] is True
            assert await asyncio.wait_for(helper.process.wait(), 5) == 0
            # The helper exits right after its reply: the final bytes must still
            # be readable and the transport must be released without dropping them.
            async with asyncio.timeout(10):
                while psutil.Process().num_fds() > before_fds:
                    await asyncio.sleep(0.05)
            transport = helper.process.stdin._writer.transport
            assert transport is None or transport.is_closing()
            assert set(Path("/tmp").glob("omni-d-*")) - before_dirs == set()
            # Repeated reclaim after a natural exit stays safe.
            assert await helper.terminate(1) is True
        finally:
            assert await helper.terminate(5)

    asyncio.run(scenario())


def test_backend_uses_the_launchservices_transport_when_selected(monkeypatch):
    from omni.adapters.platform.desktop import backend as desktop
    from omni.domain.contracts import BusinessError

    if sys.platform != "darwin":
        pytest.skip("macOS transport selection")

    calls = []

    class FakeWriter:
        def write(self, data):
            calls.append(("frame", data))

        async def drain(self):
            return None

        def close(self):
            return None

    class FakeProcess:
        def __init__(self):
            self.stdin = FakeWriter()
            self.stdout = asyncio.StreamReader()
            self.stderr = asyncio.StreamReader()
            self.stderr.feed_eof()
            self.pid = 123456
            self.returncode = None

        async def wait(self):
            self.returncode = 0
            return 0

    class FakeHelper:
        def __init__(self):
            self.process = FakeProcess()
            self.terminated = False

        async def terminate(self, timeout_s):
            self.terminated = True
            return True

    async def launcher(executable, bundle, *, deadline=None):
        helper = FakeHelper()
        helper.process.stdout.feed_eof()
        calls.append(("launch", executable, bundle))
        return helper

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        instance = desktop.DesktopBackend(macos_transport="launchservices", macos_launcher=launcher)
        try:
            with pytest.raises(BusinessError) as error:
                await instance.probe()
            assert error.value.code == "desktop_protocol_invalid"
            assert calls[0] == ("launch", Path("/fixed/helper"), Path("/fixed/helper.app"))
            assert any(kind == "frame" for kind, *_ in calls)
        finally:
            assert await instance.close(5)

    asyncio.run(scenario())


def test_half_close_keeps_the_response_readable(tmp_path):
    async def scenario():
        helper = await launch_helper(
            fixture_executable(), Path("/nonexistent.bundle"), open_command=fake_command(tmp_path, after_eof=True)
        )
        try:
            helper.process.stdin.write(request_frame())
            await helper.process.stdin.drain()
            helper.process.stdin.close()
            reply = json.loads(await asyncio.wait_for(helper.process.stdout.readline(), 5))
            assert reply["request_id"] == "transport-1" and reply["ok"] is True
        finally:
            assert await helper.terminate(5)

    asyncio.run(scenario())


def test_failed_launch_removes_its_private_directory(tmp_path):
    before = set(Path("/tmp").glob("omni-d-*"))

    async def scenario():
        loop = asyncio.get_running_loop()
        with pytest.raises(LaunchError):
            await launch_helper(
                Path(sys.executable),
                Path("/nonexistent.bundle"),
                deadline=loop.time() + 0.3,
                open_command=[sys.executable, "-c", "pass"],
            )

    asyncio.run(scenario())
    assert set(Path("/tmp").glob("omni-d-*")) - before == set()

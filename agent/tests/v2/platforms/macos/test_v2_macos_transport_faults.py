"""Rerunnable macOS transport faults over the real LaunchServices socket transport.

每个边界由对端进程自己的阶段标记文件证明命中阶段（connected / frame_received /
receipt_written），主机侧登记派发帧数与回执结论。对端是受控本机传输注入：真实的
``launch_helper`` 传输 + 真实的分离 Darwin 进程 + 真实 Unix socket，但窗口内容与
身份是夹具数据，原生副作用只写进本轮隔离的 fixture 状态文件。真正的原生 AX 事实
仍由授权 fixture 的验收脚本另行覆盖；租约与账本语义由离线替身专项覆盖。
"""

from __future__ import annotations

import asyncio
import json
import socket
import struct
import sys
import time
import uuid
from pathlib import Path

import psutil
import pytest
from omni_test_support.v2.desktop import begin, listed, verification
from omni_test_support.v2.desktop_action_transport import command
from omni_test_support.v2.execution import wait_state
from omni_test_support.v2.v2_desktop_helpers import target_identity
from sqlalchemy import select

from omni.adapters.persistence import schema as s
from omni.adapters.platform.desktop import backend as desktop
from omni.adapters.platform.desktop.macos_launch import LOCAL_PEERPID, SOL_LOCAL, launch_helper
from omni.composition.instance import open_instance
from omni.domain.contracts import BusinessError

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Darwin/POSIX socket transport")


async def wait_resident_zero(backend, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while backend.health()["resident"] != 0 and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    assert backend.health()["resident"] == 0


async def wait_leases_zero(body, agent: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        health = await body.health(agent)
        if health["actions"]["leases"] == 0:
            return health
        assert time.monotonic() < deadline, health
        await asyncio.sleep(0.05)


# LaunchServices detaches the peer, so its exit status is not observable to the
# host; a crash after the write frame therefore surfaces as a protocol failure.
# The receipt conclusion is what matters: any post-dispatch loss stays unknown.


@pytest.fixture(autouse=True)
def linux_peer_pid(monkeypatch):
    if sys.platform != "linux":
        return
    getsockopt = socket.socket.getsockopt
    pid_size = struct.calcsize("i")

    def getsockopt_with_peer_pid(connection, level, option, *args):
        if connection.family == socket.AF_UNIX and (level, option, args) == (SOL_LOCAL, LOCAL_PEERPID, (pid_size,)):
            credentials = getsockopt(connection, socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("iII"))
            return credentials[:pid_size]
        return getsockopt(connection, level, option, *args)

    monkeypatch.setattr(socket.socket, "getsockopt", getsockopt_with_peer_pid)


PEER_SCRIPT = r"""
import hashlib, json, os, socket, subprocess, sys, time

VERSION = "omni-desktop-ipc-6"
args = sys.argv[1:]
mode = args[args.index("--mode") + 1]
if "--serve" not in args:
    if mode == "gone":
        # The launcher accepted the launch but the peer dies before connecting.
        sys.exit(0)
    if mode == "refused":
        # LaunchServices refuses the launch outright.
        sys.exit(3)
    # Behave like /usr/bin/open: detach the peer and return at once.
    path = args[args.index("--connect") + 1]
    child = [sys.executable, __file__, "--serve", path] + args
    subprocess.Popen(child, start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sys.exit(0)

path = args[args.index("--serve") + 1]
stages = args[args.index("--stages") + 1]
release = args[args.index("--release") + 1]
state = args[args.index("--state") + 1]

TARGET = {
    "platform": "win32",
    "backend": "win32",
    "native_id": "window:0x1234",
    "pid": 4123,
    "process_created": 1793808000.0,
    "application_id": "C:\\isolated\\fixture.exe",
    "session_id": "fixture-session",
}
NAME = "<fixture-private-ui>"
NODE = {
    "id": 1,
    "parent": None,
    "role": "ControlType.Window",
    "name": NAME,
    "text": "fixture-ui-body",
    "password": False,
    "enabled": True,
    "offscreen": False,
    "bounds": [0, 0, 640, 480],
    "actions": ["set_text", "invoke", "select"],
    "reference": {
        "root": [1],
        "runtime": [1],
        "role": "ControlType.Window",
        "name_sha256": hashlib.sha256(NAME.encode("utf-8")).hexdigest(),
    },
}
REPORT = {
    "version": VERSION,
    "platform": "win32",
    "session": {"kind": "interactive", "identity": "fixture-session"},
    "capabilities": [
        {
            "id": identity,
            "supported": identity == "window_identity",
            "installed": identity == "window_identity",
            "permission": "not_applicable" if identity == "window_identity" else "unknown",
            "available": identity == "window_identity",
            "error_code": None if identity == "window_identity" else "desktop_not_implemented",
            "limitations": [] if identity == "window_identity" else ["Fixture slice only."],
            "recovery": [],
        }
        for identity in ("window_identity", "accessibility", "screen_capture", "foreground_control")
    ],
    "acceptance": "pending",
}


def mark(stage, **extra):
    with open(stages, "a") as handle:
        handle.write(json.dumps({"stage": stage, "pid": os.getpid(), **extra}) + "\n")


connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
connection.connect(path)
mark("connected")
stream = connection.makefile("rwb", buffering=0)
request = json.loads(stream.readline().decode("utf-8"))
mark("frame_received", operation=request["operation"], request_id=request["request_id"])


def reply(result, ok=True):
    response = {
        "version": VERSION,
        "request_id": request["request_id"],
        "operation": request["operation"],
        "ok": ok,
        "result": result,
        "error_code": None,
    }
    stream.write((json.dumps(response) + "\n").encode("utf-8"))
    mark("receipt_written", operation=request["operation"])


operation = request["operation"]
if mode == "exit":
    os._exit(3)
if mode == "hold" and operation in {"act", "foreground"}:
    limit = time.time() + 30
    while not os.path.exists(release):
        if time.time() > limit:
            os._exit(9)
        time.sleep(0.01)
if mode == "silent":
    time.sleep(60)
if operation in {"act", "foreground"}:
    with open(state, "w") as handle:
        json.dump({"text": request["action"]["text"], "request_id": request["request_id"]}, handle)
    reply({"status": "ok", "effect": "applied", "error_code": "", "verification": "value_matches"})
elif operation == "targets":
    reply({"items": [TARGET], "truncated": False})
elif operation == "observe":
    reply({"target": request["target"], "truncated": False, "nodes": [NODE]})
elif operation == "verify":
    reply({"matches": True, "target": request["target"], "reason": None})
else:
    reply(REPORT)
connection.close()
"""


def fixture_executable() -> Path:
    return Path(psutil.Process().exe())


def peer_command(tmp_path: Path, mode: str) -> list[str]:
    script = tmp_path / "peer.py"
    script.write_text(PEER_SCRIPT, encoding="utf-8")
    return [
        sys.executable,
        str(script),
        "--stages",
        str(tmp_path / "stages.jsonl"),
        "--release",
        str(tmp_path / "release"),
        "--state",
        str(tmp_path / "state.json"),
        "--mode",
        mode,
    ]


def make_launcher(tmp_path: Path, mode: str):
    async def launcher(executable, bundle, *, deadline=None):
        return await launch_helper(
            fixture_executable(),
            Path("/nonexistent.bundle"),
            deadline=deadline,
            open_command=peer_command(tmp_path, mode),
        )

    return launcher


def transport_backend(tmp_path: Path, mode: str) -> desktop.DesktopBackend:
    return desktop.DesktopBackend(macos_transport="launchservices", macos_launcher=make_launcher(tmp_path, mode))


def stages_of(tmp_path: Path) -> list[dict]:
    path = tmp_path / "stages.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


async def wait_stage(tmp_path: Path, predicate, timeout_s: float = 15) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while loop.time() < deadline:
        if any(predicate(stage) for stage in stages_of(tmp_path)):
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"stage not reached, saw: {stages_of(tmp_path)}")


async def assert_peers_gone(tmp_path: Path, timeout_s: float = 10) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    pids = {stage["pid"] for stage in stages_of(tmp_path)}
    while True:
        alive = {pid for pid in pids if psutil.pid_exists(pid) and psutil.Process(pid).status() != "zombie"}
        if not alive:
            return
        if loop.time() >= deadline:
            raise AssertionError(f"peer processes still alive: {alive}")
        await asyncio.sleep(0.05)


def assert_no_private_directories() -> None:
    assert set(Path("/tmp").glob("omni-d-*")) == set()


async def acting(backend) -> dict:
    async def gate():
        return None

    return await backend.act(target_identity(), command(), before_dispatch=gate)


def test_refused_launch_maps_to_native_unavailable_without_dispatching(monkeypatch, tmp_path):
    """LaunchServices refuses the launch: deterministic native unavailable, receipt denied."""

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        backend = transport_backend(tmp_path, "refused")
        try:
            with pytest.raises(BusinessError) as unavailable:
                await backend.probe()
            assert unavailable.value.code == "desktop_native_unavailable"
            result = await acting(backend)
            assert result == {
                "status": "denied",
                "effect": "none",
                "error_code": "desktop_native_unavailable",
                "verification": "not_dispatched",
            }
            assert stages_of(tmp_path) == [], "no peer may have connected"
            await wait_resident_zero(backend)
        finally:
            assert await backend.close(2)
        assert_no_private_directories()

    asyncio.run(scenario())


def test_peer_gone_before_connect_denies_dispatch_without_a_frame(monkeypatch, tmp_path):
    """The launcher accepted but no peer ever connects: no frame, receipt denied.

    The spawn deadline and the operation deadline share TIMEOUT_S, so whether the
    LaunchError or the outer timeout wins the race decides only the error_code
    (native unavailable or timeout); both are pre-dispatch losses, and the
    receipt must stay denied/not_dispatched with zero frames.
    """

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        monkeypatch.setattr(desktop, "TIMEOUT_S", 0.6)
        backend = transport_backend(tmp_path, "gone")
        try:
            result = await acting(backend)
            assert result["status"] == "denied" and result["effect"] == "none"
            assert result["error_code"] in {"desktop_native_unavailable", "desktop_timeout"}
            assert result["verification"] == "not_dispatched"
            assert stages_of(tmp_path) == [], "no peer may have connected"
            await wait_resident_zero(backend)
        finally:
            assert await backend.close(2)
        assert_no_private_directories()

    asyncio.run(scenario())


def test_silent_peer_after_the_write_frame_reports_unknown_timeout(monkeypatch, tmp_path):
    """Connected but never released: the frame went out, so the loss stays unknown."""

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        monkeypatch.setattr(desktop, "TIMEOUT_S", 0.8)
        backend = transport_backend(tmp_path, "silent")
        try:
            result = await acting(backend)
            assert result["status"] == "unknown" and result["effect"] == "unknown"
            assert result["error_code"] == "desktop_timeout" and result["verification"] == "not_verified"
        finally:
            assert await backend.close(5)
        connected = [stage for stage in stages_of(tmp_path) if stage["stage"] == "connected"]
        frames = [stage for stage in stages_of(tmp_path) if stage["stage"] == "frame_received"]
        assert len(connected) == 1 and len(frames) == 1
        assert frames[0]["operation"] == "act", "exactly the write frame was dispatched"
        await wait_resident_zero(backend)
        await assert_peers_gone(tmp_path)
        assert_no_private_directories()

    asyncio.run(scenario())


def test_peer_exit_after_the_write_frame_keeps_the_outcome_unknown(monkeypatch, tmp_path):
    """Frame received, receipt missing: unknown with the peer's own stage proof."""

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        monkeypatch.setattr(desktop, "TIMEOUT_S", 5.0)
        backend = transport_backend(tmp_path, "exit")
        try:
            result = await acting(backend)
            assert result["status"] == "unknown" and result["effect"] == "unknown"
            assert result["error_code"] == "desktop_protocol_invalid"
            assert result["verification"] == "not_verified"
        finally:
            assert await backend.close(5)
        frames = [stage for stage in stages_of(tmp_path) if stage["stage"] == "frame_received"]
        assert len(frames) == 1 and frames[0]["operation"] == "act"
        assert not [stage for stage in stages_of(tmp_path) if stage["stage"] == "receipt_written"]
        await wait_resident_zero(backend)
        await assert_peers_gone(tmp_path)
        assert_no_private_directories()

    asyncio.run(scenario())


def test_control_round_trip_writes_the_isolated_fixture_and_releases_the_peer(monkeypatch, tmp_path):
    """Control: the injected transport completes a full write round trip and reclaims."""

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        backend = transport_backend(tmp_path, "serve")
        try:
            result = await acting(backend)
            assert result["status"] == "ok" and result["verification"] == "value_matches"
        finally:
            assert await backend.close(5)
        state = json.loads((tmp_path / "state.json").read_text())
        assert state["text"] == command()["text"], "the isolated fixture took exactly the approved write"
        stages = stages_of(tmp_path)
        assert [stage["stage"] for stage in stages] == ["connected", "frame_received", "receipt_written"]
        assert stages[1]["operation"] == "act"
        await wait_resident_zero(backend)
        await assert_peers_gone(tmp_path)
        assert_no_private_directories()

    asyncio.run(scenario())


def test_interrupted_holder_reclaims_and_the_rival_is_denied_without_a_frame(monkeypatch, tmp_path):
    """A holds the native boundary and is cancelled; the rival is denied; recovery writes."""

    async def scenario():
        monkeypatch.setattr(desktop.macos_helper, "resolve", lambda: Path("/fixed/helper"))
        monkeypatch.setattr(desktop.macos_helper, "bundle_path", lambda: Path("/fixed/helper.app"))
        monkeypatch.setattr(desktop, "TIMEOUT_S", 20.0)
        backend = transport_backend(tmp_path, "hold")
        instance = await open_instance(tmp_path / "home", capabilities=(), desktop_backend=backend)
        try:
            agent = (await instance.application.query("agents", ""))[0]["id"]

            def session(title, with_model):
                def setup(u):
                    row = u._record(s.sessions, {"title": title, "revision": 1, "next_seq": 0}, agent)
                    if with_model:
                        model = u.configuration_get(agent, u.settings(agent)["value"]["model_profile_id"])
                        u.configuration_put(agent, model["id"], model["name"], False, model["value"], model["revision"])
                    return row["id"]

                return instance._database.write(setup)

            session_a = await session("Held first writer", True)
            session_b = await session("Contending writer", False)

            async def approval_of(run_id):
                for _ in range(400):
                    match = next(
                        (a for a in await instance.application.approvals(agent) if a["run_id"] == run_id), None
                    )
                    if match:
                        return match
                    await asyncio.sleep(0.05)
                raise AssertionError("approval never appeared")

            async def action_of(run_id):
                rows = await instance._database.read(
                    lambda u: (
                        u.connection.execute(
                            select(s.actions.c.state, s.actions.c.result).where(s.actions.c.run_id == run_id)
                        )
                        .mappings()
                        .all()
                    )
                )
                assert len(rows) == 1
                return dict(rows[0])

            view = await begin(instance.desktop, agent)
            snapshot = await listed(instance.desktop, agent, view)
            observed = await instance.desktop.observe(agent, verification(view, snapshot))
            node_id = observed["nodes"][0]["node_id"]

            def request_of(session, text):
                return {
                    **verification(view, snapshot),
                    "observation_id": observed["observation_id"],
                    "node_id": node_id,
                    "session_id": session,
                    "request_id": str(uuid.uuid4()),
                    "kind": "set_text",
                    "text": text,
                }

            body = instance.body
            # Both writers propose against the same live observation before any
            # dispatch. The engine serializes owner desktop actions on the
            # instance resource lock; cancelling the holder concludes the engine
            # task but the shielded inner action keeps the lease and the held
            # peer until its transport settles. The rival's approved dispatch
            # therefore lands while the resource cleanup is genuinely incomplete.
            first = await body.execute(agent, request_of(session_a, "held-first"))
            second = await body.execute(agent, request_of(session_b, "contending"))
            approval = await approval_of(first["run_id"])
            rival = await approval_of(second["run_id"])
            await instance.application.approve(agent, approval["id"], True, approval["policy_revision"])
            await wait_stage(tmp_path, lambda s: s["stage"] == "frame_received" and s["operation"] == "act")

            # Interrupt the holding writer while it owns the native boundary:
            # the engine settles the run and the action outcome stays unknown
            # (the write frame went out, no receipt came back).
            await instance.application.cancel(agent, first["run_id"])
            interrupted = await wait_state(
                instance.application, agent, first["run_id"], {"cancelled", "failed", "succeeded"}
            )
            assert interrupted["state"] in {"cancelled", "failed"}, interrupted
            first_action = await action_of(first["run_id"])
            assert first_action["state"] == "unknown", first_action
            assert first_action["result"]["error_code"] == "action_interrupted", first_action
            assert not (tmp_path / "state.json").exists(), "the held peer must not have written yet"

            # The rival's approved dispatch lands while the holder's cleanup is
            # incomplete: denied with the lease reason and no write frame.
            await instance.application.approve(agent, rival["id"], True, rival["policy_revision"])
            await wait_state(instance.application, agent, second["run_id"], {"succeeded", "failed"})
            rival_action = await action_of(second["run_id"])
            assert rival_action["state"] == "denied", rival_action
            assert rival_action["result"]["error_code"] == "desktop_cleanup_pending", rival_action
            act_frames = [s for s in stages_of(tmp_path) if s["stage"] == "frame_received" and s["operation"] == "act"]
            assert len(act_frames) == 1, "only the interrupted writer dispatched a write frame"
            assert not [
                s for s in stages_of(tmp_path) if s["stage"] == "receipt_written" and s["operation"] == "act"
            ], "no native write landed"

            # Releasing the barrier lets the holder's transport settle: the peer
            # ends (identity confirmed), the lease frees, resident drops to zero.
            # The interrupted write lands during this unknown window; the ledger
            # keeps the review obligation for it (offline unknown contract).
            (tmp_path / "release").write_text("release the held native boundary")
            await assert_peers_gone(tmp_path, timeout_s=15)
            assert json.loads((tmp_path / "state.json").read_text())["text"] == "held-first"
            await wait_leases_zero(body, agent)
            await wait_resident_zero(backend)

            # Recovery: fresh observation and one new approved write on the same resource.
            view2 = await begin(instance.desktop, agent)
            snapshot2 = await listed(instance.desktop, agent, view2)
            observed2 = await instance.desktop.observe(agent, verification(view2, snapshot2))
            request = {
                **verification(view2, snapshot2),
                "observation_id": observed2["observation_id"],
                "node_id": observed2["nodes"][0]["node_id"],
                "session_id": session_a,
                "request_id": str(uuid.uuid4()),
                "kind": "set_text",
                "text": "recovered-after-interrupt",
            }
            third = await body.execute(agent, request)
            recovery = await approval_of(third["run_id"])
            await instance.application.approve(agent, recovery["id"], True, recovery["policy_revision"])
            recovered = await wait_state(instance.application, agent, third["run_id"], {"succeeded", "failed"})
            assert recovered["state"] == "succeeded", recovered
            assert json.loads((tmp_path / "state.json").read_text())["text"] == "recovered-after-interrupt"
            writes = [s for s in stages_of(tmp_path) if s["stage"] == "receipt_written" and s["operation"] == "act"]
            assert len(writes) == 2, "one interrupted-window write plus the recovery write, no duplicates"
            await wait_leases_zero(body, agent)
        finally:
            close_report = await instance.close()
        assert close_report["complete"] and close_report["residual"] == []
        await wait_resident_zero(backend)
        await assert_peers_gone(tmp_path)
        assert_no_private_directories()

    asyncio.run(scenario())

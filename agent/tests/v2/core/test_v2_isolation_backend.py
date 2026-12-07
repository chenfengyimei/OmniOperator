"""Container-engine isolation protocol with an injected local engine; never runs a real container."""

import asyncio
import uuid

import pytest
from omni_test_support.v2.isolation import IMAGE, IMAGE_ID, FakeEngine

from omni.adapters.platform.runtime.isolation import ContainerIsolationBackend
from omni.domain.contracts import BusinessError


def engine_file(tmp_path):
    path = tmp_path / "docker.exe"
    path.write_text("", encoding="utf-8")
    return str(path)


def request(tmp_path, **changes):
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    (workspace / "input.txt").write_text("task input", encoding="utf-8")
    value = {
        "job_id": str(uuid.uuid4()),
        "instance_id": "instance",
        "engine": "",
        "target": {
            "backend": "docker",
            "platform": "win32",
            "image": IMAGE,
            "image_id": IMAGE_ID,
            "engine_version": "27.1.0",
            "protocol": "container-cli-1",
        },
        "argv": ["python", "-V"],
        "workspace_root": str(workspace),
        "input_paths": ["input.txt"],
        "timeout_s": 30,
        "limits": {
            "cpu": 1.0,
            "memory_bytes": 512 * 1024 * 1024,
            "pids": 64,
            "disk_bytes": 64 * 1024 * 1024,
        },
        "user": "10001:10001",
    }
    value.update(changes)
    return value


def backend(tmp_path, engine, **options):
    return ContainerIsolationBackend(
        platform="win32",
        output_root=str(tmp_path / "out"),
        image=IMAGE,
        engine=engine_file(tmp_path),
        command_runner=engine,
        **options,
    )


async def no_gate():
    return None


async def record_started(record):
    return None


def test_missing_engine_or_image_is_reported_unavailable_without_running_anything(tmp_path):
    async def scenario():
        missing = ContainerIsolationBackend(
            platform="win32", output_root=str(tmp_path / "out"), image=IMAGE, engine="definitely-not-installed"
        )
        probe = await missing.probe()
        assert probe["state"] == "unavailable" and probe["reason"] == "container_engine_unavailable"
        with pytest.raises(BusinessError) as failure:
            await missing.target()
        assert failure.value.code == "isolation_unavailable"

        down = FakeEngine(daemon=False)
        assert (await backend(tmp_path, down).probe())["reason"] == "container_engine_unavailable"
        no_image = FakeEngine(image_present=False)
        assert (await backend(tmp_path, no_image).probe())["reason"] == "isolation_image_missing"

    asyncio.run(scenario())


def test_probe_is_bounded_and_records_the_pinned_image_identity(tmp_path):
    async def scenario():
        now = {"value": 0.0}
        engine = FakeEngine()
        checked = backend(tmp_path, engine, clock=lambda: now["value"])
        first = await checked.probe()
        second = await checked.probe()
        assert first == second and first["state"] == "available"
        assert first["image_id"] == IMAGE_ID and first["engine_version"] == "27.1.0"
        assert [call[1] for call in engine.calls].count("version") == 1
        now["value"] = 10.0
        await checked.probe()
        assert [call[1] for call in engine.calls].count("version") == 2
        target = await checked.target()
        assert target["image_id"] == IMAGE_ID and target["protocol"] == "container-cli-1"
        assert checked.declaration()["verified"] is False

    asyncio.run(scenario())


def test_create_argv_enforces_identity_network_process_time_and_readonly_inputs(tmp_path):
    async def scenario():
        engine = FakeEngine()
        instance = backend(tmp_path, engine)
        gates: list[int] = []

        async def gate():
            gates.append(1)

        executed = await instance.execute(request(tmp_path), on_started=record_started, before_dispatch=gate)
        assert executed["dispatched"] and executed["cleanup_complete"]
        assert executed["receipt"]["exit_code"] == 0 and executed["receipt"]["cleanup"] == "complete"
        assert gates == [1]
        create = engine.create_call()
        assert create[0].endswith("docker.exe")
        assert create[1] == "create" and create[2:4] == ["--pull", "never"]
        assert create[create.index("--network") + 1] == "none"
        assert "--read-only" in create and "--init" in create
        assert create[create.index("--cap-drop") + 1] == "ALL"
        assert create[create.index("--security-opt") + 1] == "no-new-privileges"
        assert create[create.index("--pids-limit") + 1] == "64"
        assert create[create.index("--memory") + 1] == str(512 * 1024 * 1024)
        assert create[create.index("--cpus") + 1] == "1.00"
        assert create[create.index("--user") + 1] == "10001:10001"
        assert create[create.index("--workdir") + 1] == "/output"
        output_tmpfs = next(value for value in create if value.startswith("/output:rw"))
        assert "size=67108864" in output_tmpfs and "noexec" in output_tmpfs
        input_mount = next(value for value in create if value.startswith("type=bind,source="))
        assert "input.txt" in input_mount and input_mount.endswith(",readonly")
        assert create[-2:] == ["python", "-V"] and create[-3] == IMAGE
        assert not any(value.startswith(("--privileged", "--publish")) for value in create)
        assert not any(value.startswith("type=bind") and "output" in value for value in create)

    asyncio.run(scenario())


def test_dispatch_gate_denial_prevents_container_creation(tmp_path):
    async def scenario():
        engine = FakeEngine()
        instance = backend(tmp_path, engine)

        async def denied():
            raise BusinessError("isolation_authorization_changed", "authorization changed", status=409)

        with pytest.raises(BusinessError) as failure:
            await instance.execute(request(tmp_path), on_started=record_started, before_dispatch=denied)
        assert failure.value.code == "isolation_authorization_changed"
        assert not any(call[1:2] == ["create"] for call in engine.calls)

    asyncio.run(scenario())


def test_timeout_kills_the_container_and_timeout_is_an_error_not_a_silent_success(tmp_path):
    async def scenario():
        engine = FakeEngine(wait_error="isolation_engine_timeout")
        executed = await backend(tmp_path, engine).execute(
            request(tmp_path),
            on_started=record_started,
            before_dispatch=no_gate,
        )
        assert executed["receipt"]["timed_out"] is True
        assert executed["receipt"]["exit_code"] == 137
        assert executed["receipt"]["error_code"] == "isolation_timeout"
        assert executed["cleanup_complete"] is True

    asyncio.run(scenario())


def test_create_failure_is_ambiguous_so_absence_is_proven_before_releasing_ownership(tmp_path):
    async def scenario():
        engine = FakeEngine(create_fails=True)
        executed = await backend(tmp_path, engine).execute(
            request(tmp_path), on_started=record_started, before_dispatch=no_gate
        )
        assert executed["dispatched"] is True
        assert executed["error_code"] == "isolation_create_failed"
        assert executed["cleanup_complete"] is True
        assert executed["cleanup_reason"] == "isolation_container_absent"

    asyncio.run(scenario())


def test_cleanup_failure_keeps_ownership_until_absent_is_proven(tmp_path):
    async def scenario():
        engine = FakeEngine(rm_fails=True)
        instance = backend(tmp_path, engine)
        executed = await instance.execute(request(tmp_path), on_started=record_started, before_dispatch=no_gate)
        assert executed["cleanup_complete"] is False
        assert executed["receipt"]["cleanup"] == "failed"
        assert executed["cleanup_reason"] == "isolation_cleanup_failed"
        engine.rm_fails = False
        cleaned = await instance.cleanup(request(tmp_path)["job_id"])
        assert cleaned["complete"] is True and cleaned["reason_code"] == "isolation_container_absent"

    asyncio.run(scenario())


def test_unsafe_or_missing_inputs_never_reach_create(tmp_path):
    async def scenario():
        engine = FakeEngine()
        instance = backend(tmp_path, engine)
        missing = await instance.execute(
            request(tmp_path, input_paths=["missing.txt"]),
            on_started=record_started,
            before_dispatch=no_gate,
        )
        assert missing["dispatched"] is False and missing["error_code"] == "isolation_input_unsafe"
        assert not any(call[1:2] == ["create"] for call in engine.calls)

    asyncio.run(scenario())


def test_cancel_of_absent_container_is_proven_clean_without_touching_host_resources(tmp_path):
    async def scenario():
        engine = FakeEngine()
        instance = backend(tmp_path, engine)
        cancelled = await instance.cancel(str(uuid.uuid4()))
        assert cancelled["complete"] is True and cancelled["reason_code"] == "isolation_container_absent"
        assert await instance.close(1)

    asyncio.run(scenario())

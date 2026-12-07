"""Explicit execution environments, scoped permits and isolation receipts never claim an unverified boundary."""

import uuid

import pytest

from omni.domain.contracts import BusinessError, ToolSpec
from omni.domain.execution_isolation import (
    ISOLATED_EXECUTE,
    ISOLATION_STATUS,
    OS_ISOLATED,
    TOOL_ISOLATED_EXECUTE,
    TRUSTED_HOST,
    assert_permit_binding,
    authorization_record,
    cleanup_state,
    environment,
    execution_scope,
    permit_binding,
    permit_fingerprint,
    probe_declarations,
    probe_record,
    receipt_record,
    request_record,
    scope_record,
    target_record,
    transition,
)

UID = str(uuid.uuid4())


def authorization(**changes):
    value = {
        "policy_revision": 3,
        "settings_revision": 4,
        "approval_id": UID,
        "approval_state": "approved",
        "approval_expires_at": "2026-12-07T00:00:00+00:00",
        "boot_id": UID,
        "owner_id": UID,
    }
    value.update(changes)
    return authorization_record(value)


def target(**changes):
    value = {
        "backend": "docker",
        "platform": "win32",
        "image": "omnioperator:v2-local",
        "image_id": "sha256:" + "a" * 64,
        "engine_version": "27.1.0",
        "protocol": "container-cli-1",
    }
    value.update(changes)
    return target_record(value)


def scope(**changes):
    value = execution_scope(OS_ISOLATED, workspace="D:/work", identity="owner", timeout_s=30)
    value.update(changes)
    return scope_record(value)


def binding(**changes):
    value = {
        "agent_id": UID,
        "run_id": UID,
        "action_id": UID,
        "tool": TOOL_ISOLATED_EXECUTE,
        "environment_value": OS_ISOLATED,
        "arguments_sha256": "a" * 64,
        "target": target(),
        "scope": scope(),
        "authorization": authorization(),
    }
    value.update(changes)
    return permit_binding(**value)


def test_environment_and_scope_distinguish_trusted_host_from_os_isolation():
    assert environment(TRUSTED_HOST) == TRUSTED_HOST
    with pytest.raises(BusinessError) as failure:
        environment("container")
    assert failure.value.code == "isolation_environment_invalid"

    trusted = execution_scope(TRUSTED_HOST, workspace="D:/work", identity="owner", timeout_s=10)
    assert trusted["network"] == "host" and trusted["workspace"]["access"] == "read_write"
    assert trusted["identity"]["container_user"] is None
    isolated = execution_scope(OS_ISOLATED, workspace="D:/work", identity="owner", timeout_s=10)
    assert isolated["network"] == "none" and isolated["workspace"]["access"] == "read_only"
    assert isolated["identity"]["container_user"] == "10001:10001"
    assert isolated["resources"]["pids"] == 64 and isolated["resources"]["memory_bytes"] == 512 * 1024 * 1024

    with pytest.raises(BusinessError) as failure:
        scope_record({**isolated, "network": "host"})
    assert failure.value.code == "isolation_scope_invalid"
    with pytest.raises(BusinessError):
        scope_record({**isolated, "workspace": {"root": "D:/work", "access": "read_write"}})


def test_permit_binds_operation_arguments_target_and_authorization_generation():
    first = binding()
    second = binding()
    assert first["fingerprint"] == second["fingerprint"] == permit_fingerprint(first)
    assert first["target"]["image_id"].startswith("sha256:")
    changed = binding(arguments_sha256="b" * 64)
    assert changed["fingerprint"] != first["fingerprint"]
    with pytest.raises(BusinessError) as failure:
        assert_permit_binding(first, changed)
    assert failure.value.code == "isolation_arguments_changed"
    with pytest.raises(BusinessError) as failure:
        assert_permit_binding(first, binding(target=target(engine_version="28.0.0")))
    assert failure.value.code == "isolation_target_changed"
    with pytest.raises(BusinessError) as failure:
        assert_permit_binding(first, binding(authorization=authorization(policy_revision=4)))
    assert failure.value.code == "isolation_authorization_changed"
    other_scope = scope()
    other_scope["workspace"] = {"root": "D:/other", "access": "read_only"}
    with pytest.raises(BusinessError) as failure:
        assert_permit_binding(first, binding(scope=other_scope))
    assert failure.value.code == "isolation_scope_changed"


def test_capability_declares_its_execution_boundary_and_unverified_platform_matrix():
    assert ToolSpec("plain", "host", {}).environment == TRUSTED_HOST
    assert ISOLATED_EXECUTE.environment == OS_ISOLATED and ISOLATED_EXECUTE.writes
    assert TOOL_ISOLATED_EXECUTE == "isolated_execute" and ISOLATION_STATUS.writes is False
    assert ISOLATED_EXECUTE.timeout_s > 300
    with pytest.raises(ValueError):
        ToolSpec("bad", "x", {}, environment="container")

    declared = probe_declarations()
    assert [row["platform"] for row in declared] == ["win32", "darwin", "linux"]
    assert all(row["verified"] is False and row["limitations"] for row in declared)
    assert declared[2]["backends"] == ["docker", "podman"]


def test_probe_and_receipts_reject_fabricated_or_unbounded_results():
    probe = probe_record(
        {
            "format": "omni-isolation-probe-1",
            "platform": "win32",
            "backend": "docker",
            "state": "unavailable",
            "engine_version": "",
            "image": "omnioperator:v2-local",
            "image_id": "",
            "reason": "container_engine_unavailable",
            "limitations": ["no engine"],
            "checked_at": "2026-12-07T00:00:00+00:00",
        }
    )
    assert probe["state"] == "unavailable"
    with pytest.raises(BusinessError):
        probe_record({**probe, "platform": "aix"})
    with pytest.raises(BusinessError):
        probe_record({**probe, "state": "available"})

    receipt = receipt_record(
        argv=["python", "check.py"],
        exit_code=0,
        timed_out=False,
        cancelled=False,
        stdout="x" * 5000,
        stderr="",
        outputs=[{"name": "result.txt", "bytes": 1, "sha256": "b" * 64}],
        duration_ms=5,
        cleanup="complete",
    )
    assert len(receipt["stdout_excerpt"]) == 2000 and len(receipt["argv_sha256"]) == 64
    with pytest.raises(BusinessError):
        receipt_record(
            argv=[],
            exit_code=0,
            timed_out=False,
            cancelled=False,
            stdout="",
            stderr="",
            outputs=[{"name": "../escape", "bytes": 1, "sha256": "b" * 64}],
            duration_ms=0,
            cleanup="complete",
        )
    with pytest.raises(BusinessError):
        receipt_record(
            argv=[],
            exit_code=0,
            timed_out=False,
            cancelled=False,
            stdout="",
            stderr="",
            outputs=[],
            duration_ms=0,
            cleanup="maybe",
        )


def test_request_bounds_relative_inputs_and_job_transitions():
    checked = request_record({"argv": ["python", "-V"], "input_paths": ["agent/src"], "timeout_s": 30})
    assert checked == {"argv": ["python", "-V"], "input_paths": ["agent/src"], "timeout_s": 30}
    for bad in (
        {},
        {"argv": []},
        {"argv": ["-x"]},
        {"argv": ["x"] * 65},
        {"argv": ["x"], "input_paths": ["../secret"]},
        {"argv": ["x"], "input_paths": ["/etc/passwd"]},
        {"argv": ["x"], "input_paths": ["a/./b"]},
        {"argv": ["x"], "timeout_s": 0},
        {"argv": ["x"], "timeout_s": 301},
        {"argv": ["x"], "network": "host"},
    ):
        with pytest.raises(BusinessError):
            request_record(bad)
    assert cleanup_state("complete") == "complete"
    with pytest.raises(BusinessError):
        cleanup_state("cleaned")
    transition("dispatched", "running")
    transition("running", "succeeded")
    with pytest.raises(BusinessError):
        transition("succeeded", "running")

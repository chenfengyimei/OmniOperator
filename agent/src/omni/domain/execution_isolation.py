"""Explicit execution environments, scoped permits and isolation receipts; performs no I/O.

A capability declares whether it accepts the trusted host as its execution boundary or
requires an operating-system isolation backend. Permits bind one concrete operation,
its arguments digest, the target backend/image version and the authorization generation;
the caller revalidates them immediately before dispatch. This module never probes a
backend, starts a process or reads a file.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import uuid
from typing import cast

from .contracts import BusinessError, ToolSpec
from .history import MAX_INTEGER

TRUSTED_HOST = "trusted_host"
OS_ISOLATED = "os_isolated"
ENVIRONMENTS = (TRUSTED_HOST, OS_ISOLATED)

PLATFORMS = ("win32", "darwin", "linux")
BACKENDS = ("docker", "podman")
PROTOCOL = "container-cli-1"
FORMAT_PERMIT = "omni-isolation-permit-1"
FORMAT_JOB = "omni-isolation-job-1"
FORMAT_PROBE = "omni-isolation-probe-1"
FORMAT_RECEIPT = "omni-isolation-receipt-1"
FORMAT_REPORT = "omni-isolation-report-1"
POLICY = "isolation-v1"

PERMIT_STATES = frozenset({"authorized", "dispatched", "cancelled", "superseded"})
JOB_STATES = frozenset({"unavailable", "dispatched", "running", "succeeded", "failed", "cancelled", "unknown"})
ACTIVE_JOB_STATES = frozenset({"dispatched", "running"})
TERMINAL_JOB_STATES = frozenset({"succeeded", "failed", "cancelled", "unknown", "unavailable"})
CLEANUP_STATES = frozenset({"not_required", "pending", "complete", "failed"})
PROBE_STATES = frozenset({"not_probed", "available", "unavailable"})
JOB_TRANSITIONS = {
    "dispatched": frozenset({"running", "failed", "cancelled", "unknown"}),
    "running": frozenset({"succeeded", "failed", "cancelled", "unknown"}),
}

MAX_ARGV = 64
MAX_ARG = 1000
MAX_INPUTS = 8
MAX_PATH = 1000
MIN_TIMEOUT_S = 1
MAX_TIMEOUT_S = 300
DEFAULT_TIMEOUT_S = 60
MIN_CPU = 0.25
MAX_CPU = 2.0
DEFAULT_CPU = 1.0
MIN_MEMORY = 64 * 1024 * 1024
MAX_MEMORY = 4 * 1024 * 1024 * 1024
DEFAULT_MEMORY = 512 * 1024 * 1024
MIN_PIDS = 16
MAX_PIDS = 256
DEFAULT_PIDS = 64
DEFAULT_DISK = 64 * 1024 * 1024
MAX_DISK = 4 * 1024 * 1024 * 1024
MAX_TEXT = 2000
MAX_OUTPUTS = 64
MAX_NAME = 200
MAX_ENGINE_VERSION = 80
MAX_EXCERPT = MAX_TEXT

TOOL_ISOLATION_STATUS = "isolation_status"
TOOL_ISOLATED_EXECUTE = "isolated_execute"

ISOLATION_STATUS = ToolSpec(
    TOOL_ISOLATION_STATUS,
    "Report the declared per-platform isolation capabilities, the observed local container "
    "engine probe, the pinned runner image and this Agent's isolation jobs, resource holds and "
    "cleanup state. Read-only: never starts an isolated process.",
    {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    writes=False,
    timeout_s=30,
    resource="isolation",
)
ISOLATED_EXECUTE = ToolSpec(
    TOOL_ISOLATED_EXECUTE,
    "Run one argv inside the pinned isolation container: read-only task inputs are mounted at "
    "/inputs/<index>, the writable working directory is /output, there is no network, the user is "
    "non-root, capabilities are dropped, and process/memory/CPU/time limits plus bounded "
    "stdout/stderr excerpts apply. Requires owner approval. When no container engine or image is "
    "available it fails closed as isolation unavailable and the task keeps its OS-isolation "
    "requirement instead of falling back to the trusted host.",
    {
        "type": "object",
        "properties": {
            "argv": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": MAX_ARG},
                "minItems": 1,
                "maxItems": MAX_ARGV,
            },
            "input_paths": {
                "type": "array",
                "items": {"type": "string", "minLength": 1, "maxLength": MAX_PATH},
                "maxItems": MAX_INPUTS,
            },
            "timeout_s": {"type": "integer", "minimum": MIN_TIMEOUT_S, "maximum": MAX_TIMEOUT_S},
        },
        "required": ["argv"],
        "additionalProperties": False,
    },
    writes=True,
    timeout_s=MAX_TIMEOUT_S + 60,
    resource="isolation",
    environment=OS_ISOLATED,
)
ISOLATION_TOOLS = (ISOLATION_STATUS, ISOLATED_EXECUTE)


def _error(code: str, message: str) -> BusinessError:
    return BusinessError(code, message, status=422)


def _uuid(value: object) -> str:
    if not isinstance(value, str) or len(value) != 36 or str(uuid.UUID(value)) != value:
        raise ValueError
    return value


def _sha(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError
    return value


def _integer(value: object, minimum: int = 0, maximum: int = MAX_INTEGER) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError
    return value


def _text(value: object, minimum: int = 1, maximum: int = MAX_PATH) -> str:
    if not isinstance(value, str) or not minimum <= len(value) <= maximum or "\x00" in value:
        raise ValueError
    return value


def _time(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 40:
        raise ValueError
    dt.datetime.fromisoformat(value)
    return value


def _boolean(value: object) -> bool:
    if type(value) is not bool:
        raise ValueError
    return value


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def environment(value: object) -> str:
    if value not in ENVIRONMENTS or not isinstance(value, str):
        raise _error("isolation_environment_invalid", "Use the trusted host or the OS-isolated environment")
    return value


def execution_scope(environment_value: str, *, workspace: str, identity: str, timeout_s: float) -> dict[str, object]:
    """A bounded snapshot of what one operation may touch on the effective host."""
    checked = environment(environment_value)
    timeout = int(timeout_s) if float(timeout_s).is_integer() else MAX_INTEGER
    try:
        identity_text = _text(identity or "unknown", maximum=100)
        workspace_text = workspace if workspace else ""
        _text(workspace_text, minimum=0, maximum=MAX_PATH)
    except (ValueError, TypeError) as exc:
        raise _error("isolation_scope_invalid", "Execution identity and workspace bounds are invalid") from exc
    isolated = checked == OS_ISOLATED
    return scope_record(
        {
            "environment": checked,
            "identity": {"agent_execution_user": identity_text, "container_user": "10001:10001" if isolated else None},
            "workspace": {
                "root": workspace_text,
                "access": "read_only" if isolated else "read_write",
            },
            "network": "none" if isolated else "host",
            "resources": {
                "cpu": DEFAULT_CPU if isolated else None,
                "memory_bytes": DEFAULT_MEMORY if isolated else None,
                "pids": DEFAULT_PIDS if isolated else None,
                "timeout_s": min(max(1, timeout), MAX_TIMEOUT_S),
                "disk_bytes": DEFAULT_DISK if isolated else None,
            },
        }
    )


def scope_record(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _error("isolation_scope_invalid", "Execution scope must be an object")
    record = cast(dict[str, object], value)
    if set(record) != {"environment", "identity", "workspace", "network", "resources"}:
        raise _error("isolation_scope_invalid", "Execution scope carries unexpected fields")
    checked_environment = environment(record["environment"])
    identity = record["identity"]
    workspace = record["workspace"]
    resources = record["resources"]
    if (
        not isinstance(identity, dict)
        or set(cast(dict[str, object], identity)) != {"agent_execution_user", "container_user"}
        or not isinstance(workspace, dict)
        or set(cast(dict[str, object], workspace)) != {"root", "access"}
        or not isinstance(resources, dict)
        or set(cast(dict[str, object], resources)) != {"cpu", "memory_bytes", "pids", "timeout_s", "disk_bytes"}
    ):
        raise _error("isolation_scope_invalid", "Execution scope is incomplete")
    identity_record, workspace_record, resource_record = (
        cast(dict[str, object], identity),
        cast(dict[str, object], workspace),
        cast(dict[str, object], resources),
    )
    isolated = checked_environment == OS_ISOLATED
    network = record["network"]
    if network not in {"none", "host"} or (isolated and network != "none") or (not isolated and network != "host"):
        raise _error("isolation_scope_invalid", "The scope network must match its execution environment")
    try:
        user = _text(identity_record["agent_execution_user"], maximum=100)
        container_user = identity_record["container_user"]
        if container_user is not None and _text(container_user, maximum=40) != "10001:10001":
            raise ValueError
        root = _text(workspace_record["root"], minimum=0, maximum=MAX_PATH)
        access = workspace_record["access"]
        if access not in {"none", "read_only", "read_write"} or (isolated and access == "read_write"):
            raise ValueError
        cpu = resource_record["cpu"]
        memory = resource_record["memory_bytes"]
        pids = resource_record["pids"]
        disk = resource_record["disk_bytes"]
        if isolated:
            if not isinstance(cpu, (int, float)) or isinstance(cpu, bool) or not MIN_CPU <= float(cpu) <= MAX_CPU:
                raise ValueError
            if _integer(memory, MIN_MEMORY, MAX_MEMORY) is None:
                raise ValueError
            if _integer(pids, MIN_PIDS, MAX_PIDS) is None or _integer(disk, MIN_MEMORY, MAX_DISK) is None:
                raise ValueError
        elif any(item is not None for item in (cpu, memory, pids, disk)):
            raise ValueError
        timeout = _integer(resource_record["timeout_s"], 1, MAX_TIMEOUT_S)
    except (ValueError, TypeError) as exc:
        raise _error("isolation_scope_invalid", "Execution scope bounds are invalid") from exc
    return {
        "environment": checked_environment,
        "identity": {"agent_execution_user": user, "container_user": container_user},
        "workspace": {"root": root, "access": access},
        "network": network,
        "resources": {
            "cpu": float(cpu) if isolated else None,
            "memory_bytes": memory,
            "pids": pids,
            "timeout_s": timeout,
            "disk_bytes": disk,
        },
    }


def target_record(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _error("isolation_target_invalid", "Isolation target must be an object")
    record = cast(dict[str, object], value)
    if set(record) != {"backend", "platform", "image", "image_id", "engine_version", "protocol"}:
        raise _error("isolation_target_invalid", "Isolation target carries unexpected fields")
    backend, platform = record["backend"], record["platform"]
    if backend not in BACKENDS or platform not in PLATFORMS or record["protocol"] != PROTOCOL:
        raise _error("isolation_target_invalid", "Isolation target backend, platform or protocol is unsupported")
    try:
        image = _text(record["image"], maximum=MAX_NAME)
        image_id = record["image_id"]
        if not isinstance(image_id, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", image_id) is None:
            raise ValueError
        version = _text(record["engine_version"], maximum=MAX_ENGINE_VERSION)
    except (ValueError, TypeError) as exc:
        raise _error("isolation_target_invalid", "Isolation target image identity is invalid") from exc
    return {
        "backend": backend,
        "platform": platform,
        "image": image,
        "image_id": image_id,
        "engine_version": version,
        "protocol": PROTOCOL,
    }


def authorization_record(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _error("isolation_authorization_invalid", "Authorization generation must be an object")
    record = cast(dict[str, object], value)
    if set(record) != {
        "policy_revision",
        "settings_revision",
        "approval_id",
        "approval_state",
        "approval_expires_at",
        "boot_id",
        "owner_id",
    }:
        raise _error("isolation_authorization_invalid", "Authorization generation carries unexpected fields")
    if record["approval_state"] != "approved":
        raise _error("isolation_authorization_invalid", "The bound approval is not approved")
    try:
        policy = _integer(record["policy_revision"], 1)
        settings = _integer(record["settings_revision"], 1)
        approval = _uuid(record["approval_id"])
        expires = _time(record["approval_expires_at"])
        boot = _uuid(record["boot_id"])
        owner = _uuid(record["owner_id"])
    except (ValueError, TypeError) as exc:
        raise _error("isolation_authorization_invalid", "Authorization generation identity is invalid") from exc
    return {
        "policy_revision": policy,
        "settings_revision": settings,
        "approval_id": approval,
        "approval_state": "approved",
        "approval_expires_at": expires,
        "boot_id": boot,
        "owner_id": owner,
    }


def permit_binding(
    *,
    agent_id: str,
    run_id: str,
    action_id: str,
    tool: str,
    environment_value: str,
    arguments_sha256: str,
    target: object,
    scope: object,
    authorization: object,
) -> dict[str, object]:
    try:
        binding: dict[str, object] = {
            "format": FORMAT_PERMIT,
            "agent_id": _uuid(agent_id),
            "run_id": _uuid(run_id),
            "action_id": _uuid(action_id),
            "tool": _text(tool, maximum=100),
            "environment": environment(environment_value),
            "arguments_sha256": _sha(arguments_sha256),
            "target": target_record(target),
            "scope": scope_record(scope),
            "authorization": authorization_record(authorization),
        }
    except (ValueError, TypeError, BusinessError) as exc:
        if isinstance(exc, BusinessError):
            raise
        raise _error("isolation_permit_invalid", "Permit binding fields are invalid") from exc
    binding["fingerprint"] = digest(binding)
    return binding


def permit_fingerprint(value: object) -> str:
    if not isinstance(value, dict):
        raise _error("isolation_permit_invalid", "Permit binding must be an object")
    record = dict(cast(dict[str, object], value))
    record.pop("fingerprint", None)
    binding = permit_binding(
        agent_id=cast(str, record["agent_id"]),
        run_id=cast(str, record["run_id"]),
        action_id=cast(str, record["action_id"]),
        tool=cast(str, record["tool"]),
        environment_value=cast(str, record["environment"]),
        arguments_sha256=cast(str, record["arguments_sha256"]),
        target=record["target"],
        scope=record["scope"],
        authorization=record["authorization"],
    )
    return cast(str, binding["fingerprint"])


def assert_permit_binding(expected: dict[str, object], actual: dict[str, object]) -> None:
    """Raise the precise changed fact; never dispatch on a stale permit."""
    if expected.get("format") != FORMAT_PERMIT or actual.get("format") != FORMAT_PERMIT:
        raise _error("isolation_permit_invalid", "Permit format is invalid")
    if expected.get("fingerprint") != actual.get("fingerprint"):
        for key, code in (
            ("environment", "isolation_environment_changed"),
            ("arguments_sha256", "isolation_arguments_changed"),
            ("target", "isolation_target_changed"),
            ("authorization", "isolation_authorization_changed"),
            ("scope", "isolation_scope_changed"),
        ):
            if expected.get(key) != actual.get(key):
                raise BusinessError(code, "The isolation permit no longer matches the dispatch", status=409)
        raise BusinessError("isolation_permit_stale", "The isolation permit belongs to another operation", status=409)


def probe_declarations() -> tuple[dict[str, object], ...]:
    """What each supported platform would need; real availability is reported separately."""
    return (
        {
            "platform": "win32",
            "backends": ["docker"],
            "requirement": "Docker Desktop with the WSL2 Linux-container backend; native Windows containers are not used.",
            "limitations": [
                "No engine is started or installed by the product.",
                "Windows drive mounts are read-only inputs; outputs stay in the isolated output directory.",
            ],
            "verified": False,
        },
        {
            "platform": "darwin",
            "backends": ["docker"],
            "requirement": "Docker Desktop for Mac or an explicitly configured local engine; the daemon must be running.",
            "limitations": [
                "The macOS engine itself runs a Linux VM; the isolation boundary is the container namespace.",
                "No engine is started or installed by the product.",
            ],
            "verified": False,
        },
        {
            "platform": "linux",
            "backends": ["docker", "podman"],
            "requirement": "A local Docker or Podman daemon exposing the documented command-line contract.",
            "limitations": [
                "Rootless engines may restrict mounts and resource limits; the probe reports unavailability instead of downgrading.",
                "No engine is started or installed by the product.",
            ],
            "verified": False,
        },
    )


def probe_limitations() -> tuple[str, ...]:
    return (
        "Only the local container command-line contract is probed; remote engines are never addressed.",
        "A successful probe does not by itself prove an operating-system boundary.",
    )


def probe_record(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _error("isolation_probe_invalid", "Probe result must be an object")
    record = cast(dict[str, object], value)
    if set(record) != {
        "format",
        "platform",
        "backend",
        "state",
        "engine_version",
        "image",
        "image_id",
        "reason",
        "limitations",
        "checked_at",
    }:
        raise _error("isolation_probe_invalid", "Probe result carries unexpected fields")
    if record["format"] != FORMAT_PROBE or record["platform"] not in PLATFORMS:
        raise _error("isolation_probe_invalid", "Probe platform or format is unsupported")
    state = record["state"]
    if state not in PROBE_STATES:
        raise _error("isolation_probe_invalid", "Probe state is unsupported")
    try:
        backend = record["backend"]
        if backend is not None and backend not in BACKENDS:
            raise ValueError
        version = record["engine_version"]
        if not isinstance(version, str) or len(version) > MAX_ENGINE_VERSION or "\x00" in version:
            raise ValueError
        image = _text(record["image"], minimum=0, maximum=MAX_NAME)
        image_id = record["image_id"]
        if image_id != "" and not isinstance(image_id, str):
            raise ValueError
        if isinstance(image_id, str) and image_id and re.fullmatch(r"sha256:[0-9a-f]{64}", image_id) is None:
            raise ValueError
        if state == "available" and (not version or not image or not image_id):
            raise ValueError
        reason = _text(record["reason"], minimum=0, maximum=80)
        limitations = record["limitations"]
        if not isinstance(limitations, list) or len(limitations) > 8:
            raise ValueError
        for item in cast(list[object], limitations):
            _text(item, maximum=240)
        checked_at = _time(record["checked_at"])
    except (ValueError, TypeError) as exc:
        raise _error("isolation_probe_invalid", "Probe result fields are invalid") from exc
    return {
        "format": FORMAT_PROBE,
        "platform": record["platform"],
        "backend": backend,
        "state": state,
        "engine_version": version,
        "image": image,
        "image_id": image_id,
        "reason": reason,
        "limitations": list(cast(list[object], limitations)),
        "checked_at": checked_at,
    }


def job_state(value: object) -> str:
    if not isinstance(value, str) or value not in JOB_STATES:
        raise _error("isolation_job_state_invalid", "Isolation job state is unsupported")
    return value


def cleanup_state(value: object) -> str:
    if not isinstance(value, str) or value not in CLEANUP_STATES:
        raise _error("isolation_cleanup_state_invalid", "Isolation cleanup state is unsupported")
    return value


def transition(before: str, after: str) -> None:
    if before == after:
        return
    if after not in JOB_TRANSITIONS.get(before, frozenset()):
        raise _error("isolation_transition_invalid", "Isolation job cannot move to that state")


def receipt_record(
    *,
    argv: list[str],
    exit_code: int | None,
    timed_out: bool,
    cancelled: bool,
    stdout: str,
    stderr: str,
    outputs: list[dict[str, object]],
    duration_ms: int,
    cleanup: str,
    error_code: str = "",
) -> dict[str, object]:
    """Bounded, redacted observation; raw host paths and unbounded bodies never enter it."""
    try:
        if not isinstance(argv, list) or not 0 <= len(argv) <= MAX_ARGV:
            raise ValueError
        for item in argv:
            _text(item, maximum=MAX_ARG)
        if exit_code is not None:
            _integer(exit_code, -MAX_INTEGER, MAX_INTEGER)
        if _boolean(timed_out) is None or _boolean(cancelled) is None:
            raise ValueError
        if not isinstance(outputs, list) or len(outputs) > MAX_OUTPUTS:
            raise ValueError
        for row in outputs:
            if not isinstance(row, dict) or set(cast(dict[str, object], row)) != {"name", "bytes", "sha256"}:
                raise ValueError
            entry = cast(dict[str, object], row)
            _safe_output_name(entry["name"])
            _integer(entry["bytes"], 0)
            _sha(entry["sha256"])
        checked_duration = _integer(duration_ms, 0)
        checked_cleanup = cleanup_state(cleanup)
        checked_error = _text(error_code, minimum=0, maximum=80)
    except (ValueError, TypeError) as exc:
        raise _error("isolation_receipt_invalid", "Isolation receipt is invalid") from exc
    return {
        "format": FORMAT_RECEIPT,
        "argv_sha256": digest(argv),
        "argv": list(argv),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "cancelled": cancelled,
        "stdout_excerpt": stdout[:MAX_EXCERPT],
        "stderr_excerpt": stderr[:MAX_EXCERPT],
        "outputs": list(outputs),
        "duration_ms": checked_duration,
        "cleanup": checked_cleanup,
        "error_code": checked_error,
    }


def checked_receipt(value: object) -> dict[str, object]:
    """Validate an already built receipt (for persistence); never widens its bounds."""
    if not isinstance(value, dict):
        raise _error("isolation_receipt_invalid", "Isolation receipt must be an object")
    record = cast(dict[str, object], value)
    if set(record) != {
        "format",
        "argv_sha256",
        "argv",
        "exit_code",
        "timed_out",
        "cancelled",
        "stdout_excerpt",
        "stderr_excerpt",
        "outputs",
        "duration_ms",
        "cleanup",
        "error_code",
    }:
        raise _error("isolation_receipt_invalid", "Isolation receipt carries unexpected fields")
    if record["format"] != FORMAT_RECEIPT or _sha(record["argv_sha256"]) != record["argv_sha256"]:
        raise _error("isolation_receipt_invalid", "Isolation receipt format is invalid")
    rebuilt = receipt_record(
        argv=cast(list[str], record["argv"]),
        exit_code=cast(int | None, record["exit_code"]),
        timed_out=_boolean(record["timed_out"]),
        cancelled=_boolean(record["cancelled"]),
        stdout=str(record["stdout_excerpt"]),
        stderr=str(record["stderr_excerpt"]),
        outputs=cast(list[dict[str, object]], record["outputs"]),
        duration_ms=cast(int, record["duration_ms"]),
        cleanup=cast(str, record["cleanup"]),
        error_code=cast(str, record["error_code"]),
    )
    if rebuilt != record:
        raise _error("isolation_receipt_invalid", "Isolation receipt is not canonically bounded")
    return rebuilt


def request_record(value: object) -> dict[str, object]:
    """Validated tool arguments for one isolated execution attempt."""
    if not isinstance(value, dict):
        raise _error("isolation_arguments_invalid", "Provide an argv array")
    record = cast(dict[str, object], value)
    if set(record) - {"argv", "input_paths", "timeout_s"} or "argv" not in record:
        raise _error("isolation_arguments_invalid", "Provide only argv, input paths and a timeout")
    raw_argv = record["argv"]
    try:
        if not isinstance(raw_argv, list) or not 1 <= len(raw_argv) <= MAX_ARGV:
            raise ValueError
        argv = [_text(item, maximum=MAX_ARG) for item in cast(list[object], raw_argv)]
        if argv[0].startswith("-"):
            # The first element is the program inside the container, never an engine option.
            raise ValueError
        raw_paths = record.get("input_paths", [])
        if not isinstance(raw_paths, list) or len(raw_paths) > MAX_INPUTS:
            raise ValueError
        paths = [_relative_path(item) for item in cast(list[object], raw_paths)]
        timeout = _integer(record.get("timeout_s", DEFAULT_TIMEOUT_S), MIN_TIMEOUT_S, MAX_TIMEOUT_S)
    except (ValueError, TypeError) as exc:
        raise _error("isolation_arguments_invalid", "Isolated execution arguments are out of bounds") from exc
    return {"argv": argv, "input_paths": paths, "timeout_s": timeout}


def _relative_path(value: object) -> str:
    text = _text(value, maximum=MAX_PATH)
    parts = text.replace("\\", "/").split("/")
    if not text or text.startswith(("/", "\\")) or any(part in {"", ".", ".."} or ":" in part for part in parts):
        raise ValueError
    return text


def _safe_output_name(value: object) -> str:
    text = _text(value, maximum=MAX_NAME)
    parts = text.replace("\\", "/").split("/")
    if text.startswith(("/", "\\")) or any(part in {"", ".", ".."} or ":" in part for part in parts):
        raise ValueError
    return text


def report_record(value: object) -> dict[str, object]:
    """Run-facing diagnostic projection; identifiers stay stable across reads."""
    if not isinstance(value, dict):
        raise _error("isolation_report_invalid", "Isolation report must be an object")
    record = cast(dict[str, object], value)
    if record.get("format") != FORMAT_REPORT:
        raise _error("isolation_report_invalid", "Isolation report format is invalid")
    return record


__all__ = [
    "ACTIVE_JOB_STATES",
    "BACKENDS",
    "CLEANUP_STATES",
    "DEFAULT_CPU",
    "DEFAULT_DISK",
    "DEFAULT_MEMORY",
    "DEFAULT_PIDS",
    "DEFAULT_TIMEOUT_S",
    "ENVIRONMENTS",
    "FORMAT_JOB",
    "FORMAT_PERMIT",
    "FORMAT_PROBE",
    "FORMAT_RECEIPT",
    "FORMAT_REPORT",
    "ISOLATED_EXECUTE",
    "ISOLATION_STATUS",
    "ISOLATION_TOOLS",
    "JOB_STATES",
    "MAX_ARGV",
    "MAX_EXCERPT",
    "MAX_INPUTS",
    "MAX_TIMEOUT_S",
    "MIN_TIMEOUT_S",
    "OS_ISOLATED",
    "PERMIT_STATES",
    "PLATFORMS",
    "POLICY",
    "PROBE_STATES",
    "TERMINAL_JOB_STATES",
    "TOOL_ISOLATED_EXECUTE",
    "TOOL_ISOLATION_STATUS",
    "TRUSTED_HOST",
    "assert_permit_binding",
    "authorization_record",
    "cleanup_state",
    "digest",
    "environment",
    "execution_scope",
    "job_state",
    "permit_binding",
    "permit_fingerprint",
    "probe_declarations",
    "probe_limitations",
    "probe_record",
    "receipt_record",
    "report_record",
    "request_record",
    "scope_record",
    "target_record",
    "transition",
]

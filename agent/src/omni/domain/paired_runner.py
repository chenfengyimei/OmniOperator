"""Paired remote runner protocol: explicit pairing, signed dispatch and bounded receipts.

Pure rules only. This module owns what may be signed, replayed or accepted on both ends
of the paired-runner transport (spec §13): canonical JSON, HMAC mutual authentication,
capability declarations, dispatch envelopes and artifact/receipt bounds. It performs no
I/O, holds no credential and never decides authorization; the application service owns the
host-managed credential reference and the V2 action ledger, the adapter owns sockets and
the executor adapter owns the remote-side minimal record store.

Protocol v1 uses a shared pairing secret known only to the two hosts. Pairing proves
knowledge in both directions in one round trip: the control request is signed and the
executor answers the control challenge with its own signed response. Dispatch, status,
rotation, disconnect and revocation envelopes are signed the same way. This deliberately
does not assume network trust (no TLS/CA identity, loopback first); a real cross-machine
rollout must add transport protection on top, as recorded in the delivery evidence.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import cast

from .contracts import BusinessError

PROTOCOL = "omni-paired-runner/1"
RUNNER_VERSION = "1"
FORMAT_RECEIPT = "omni-paired-receipt/1"
FORMAT_CAPABILITIES = "omni-paired-capabilities/1"

# Lifecycle of one paired machine on the control side. Revoked is terminal until the owner
# removes the record; a disconnected machine can be paired again with the same secret.
MACHINE_PAIRED = "paired"
MACHINE_DISCONNECTED = "disconnected"
MACHINE_REVOKED = "revoked"
MACHINE_STATES = (MACHINE_PAIRED, MACHINE_DISCONNECTED, MACHINE_REVOKED)

# Dispatch states on the authoritative control side. ``sent`` means the envelope left this
# process but no receipt was recorded yet: only reconciliation may resolve it.
DISPATCH_PENDING = "pending"
DISPATCH_SENT = "sent"
DISPATCH_SUCCEEDED = "succeeded"
DISPATCH_FAILED = "failed"
DISPATCH_UNKNOWN = "unknown"
DISPATCH_CANCELLED = "cancelled"
DISPATCH_STATES = (
    DISPATCH_PENDING,
    DISPATCH_SENT,
    DISPATCH_SUCCEEDED,
    DISPATCH_FAILED,
    DISPATCH_UNKNOWN,
    DISPATCH_CANCELLED,
)
ACTIVE_DISPATCH_STATES = frozenset({DISPATCH_PENDING, DISPATCH_SENT})
# ``unknown`` stays reconcilable: only a signed original receipt, a later confirmed failure
# or an explicit cancellation settles the action for good.
SETTLED_DISPATCH_STATES = frozenset({DISPATCH_SUCCEEDED, DISPATCH_FAILED, DISPATCH_CANCELLED})
TERMINAL_DISPATCH_STATES = frozenset({DISPATCH_SUCCEEDED, DISPATCH_FAILED, DISPATCH_UNKNOWN, DISPATCH_CANCELLED})

# Remote record states reported by the executor store. ``not_seen`` is the only state that
# proves no external write happened; everything else must be read before re-dispatching.
REMOTE_NOT_SEEN = "not_seen"
REMOTE_RUNNING = "running"
REMOTE_COMPLETED = "completed"
REMOTE_UNKNOWN = "unknown"
REMOTE_STATES = (REMOTE_NOT_SEEN, REMOTE_RUNNING, REMOTE_COMPLETED, REMOTE_UNKNOWN)

# Engineering operations a paired executor may advertise. The executor only ever maps a
# repository key to a host-configured workspace root; no path from the model is trusted.
OP_REPO_STATUS = "repo_status"
OP_REPO_CHECK = "repo_check"
OP_REPO_DIFF = "repo_diff"
OP_REPO_APPLY_PATCH = "repo_apply_patch"
OPERATIONS = (OP_REPO_STATUS, OP_REPO_CHECK, OP_REPO_DIFF, OP_REPO_APPLY_PATCH)
READ_OPERATIONS = (OP_REPO_STATUS, OP_REPO_DIFF)
WRITE_OPERATIONS = (OP_REPO_CHECK, OP_REPO_APPLY_PATCH)

TRUSTED_HOST = "trusted_host"
OS_ISOLATED = "os_isolated"
ISOLATION_TIERS = (TRUSTED_HOST, OS_ISOLATED)

# Every bound is enforced on both ends; the transport never decides admissibility.
MAX_ARGV = 64
MAX_ARG = 300
MAX_CHECK_TARGETS = 16
MAX_DIFF_PATHS = 8
MAX_PATCH_PATHS = 32
MAX_PATCH_BYTES = 131_072
MAX_ARTIFACTS = 8
MAX_ARTIFACT_TEXT = 65_536
MAX_LOG_EXCERPT = 16_384
MAX_TIMEOUT_S = 300
MAX_DEADLINE_S = 600
MAX_FENCE = 1_000_000
MAX_EPOCH = 1_000_000
MAX_REPOS = 32
MAX_REPO_KEY = 64
MAX_MACHINE_ID = 80
MAX_NAME = 80
SECRET_MIN = 16
SECRET_MAX = 4096
NONCE_MAX = 128
CHALLENGE_BYTES = 32

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")
_REPO_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_REVISION = re.compile(r"^(?:HEAD(?:~\d{1,3})?|[0-9a-f]{40})$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_REL_PATH = re.compile(r"^[^\x00:*?<>|\"\\]{1,200}$")


def canonical(value: object) -> bytes:
    """Deterministic UTF-8 JSON used for signatures and request fingerprints."""
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, RecursionError) as exc:  # pragma: no cover - inputs are bounded records
        raise BusinessError("paired_runner_protocol", "Envelope is not canonical JSON", status=422) from exc


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def sign(secret: str, body: Mapping[str, object]) -> str:
    """HMAC-SHA256 over the canonical envelope without its signature field."""
    return hmac.new(secret.encode("utf-8"), canonical(signed_payload(body)), hashlib.sha256).hexdigest()


def signed_payload(body: Mapping[str, object]) -> dict[str, object]:
    payload = {key: value for key, value in body.items() if key != "signature"}
    return cast(dict[str, object], payload)


def signed(secret: str, body: Mapping[str, object]) -> dict[str, object]:
    payload = signed_payload(body)
    return {**payload, "signature": sign(secret, payload)}


def verify_signed(secret: str, body: Mapping[str, object]) -> None:
    signature = body.get("signature")
    if not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{64}", signature):
        raise BusinessError("paired_runner_unauthenticated", "Runner envelope has no valid signature", status=401)
    expected = sign(secret, body)
    if not hmac.compare_digest(expected, signature):
        raise BusinessError("paired_runner_unauthenticated", "Runner envelope signature did not verify", status=401)
    check_protocol(body)


def check_protocol(body: Mapping[str, object]) -> None:
    if body.get("protocol") != PROTOCOL:
        raise BusinessError("paired_runner_protocol", "Unsupported paired-runner protocol", status=409)


def validate_secret(value: object) -> str:
    if not isinstance(value, str) or not SECRET_MIN <= len(value) <= SECRET_MAX:
        raise BusinessError(
            "paired_runner_secret_invalid",
            "Pairing secret must be 16 to 4096 characters",
            status=422,
        )
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise BusinessError(
            "paired_runner_secret_invalid", "Pairing secret must be valid Unicode", status=422
        ) from None
    return value


def validate_identity(value: object, *, field: str = "machine_id") -> str:
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise BusinessError(
            "paired_runner_identity_invalid", f"{field} must be 1 to 80 identifier characters", status=422
        )
    return value


def validate_uuid(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _UUID.fullmatch(value) is None:
        raise BusinessError("paired_runner_request_invalid", f"{field} must be a UUID", status=422)
    return value


def validate_name(value: object) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= MAX_NAME:
        raise BusinessError("paired_runner_request_invalid", "Machine name must be 1 to 80 characters", status=422)
    return value.strip()


def validate_endpoint(value: object) -> str:
    """Loopback-first endpoint policy: http(s) origin with no credentials, path or query."""
    if not isinstance(value, str) or not 8 <= len(value) <= 200:
        raise BusinessError("paired_runner_endpoint_invalid", "Endpoint URL is out of bounds", status=422)
    if any(ch.isspace() for ch in value) or "@" in value or "?" in value or "#" in value:
        raise BusinessError("paired_runner_endpoint_invalid", "Endpoint URL is out of bounds", status=422)
    scheme, separator, rest = value.partition("://")
    if scheme not in {"http", "https"} or not separator or not rest or "/" in rest.rstrip("/"):
        raise BusinessError("paired_runner_endpoint_invalid", "Endpoint must be an http(s) origin", status=422)
    return value.rstrip("/")


def validate_repo_key(value: object) -> str:
    if not isinstance(value, str) or _REPO_KEY.fullmatch(value) is None:
        raise BusinessError("paired_runner_repo_invalid", "Repository key is out of bounds", status=422)
    return value


def validate_revision(value: object) -> str:
    if not isinstance(value, str) or _REVISION.fullmatch(value) is None:
        raise BusinessError("paired_runner_baseline_invalid", "Baseline revision is out of bounds", status=422)
    return value


def validate_sha256(value: object, *, field: str) -> str:
    if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
        raise BusinessError("paired_runner_request_invalid", f"{field} must be a sha256 fingerprint", status=422)
    return value


def validate_relative_path(value: object) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 200
        or _REL_PATH.fullmatch(value) is None
        or value.startswith("/")
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or "//" in value
    ):
        raise BusinessError(
            "paired_runner_path_invalid", "Repository path escapes the registered workspace", status=422
        )
    return value


def validate_operation(value: object) -> str:
    if not isinstance(value, str) or value not in OPERATIONS:
        raise BusinessError("paired_runner_operation_invalid", "Engineering operation is not registered", status=422)
    return value


def validate_isolation(value: object) -> str:
    if not isinstance(value, str) or value not in ISOLATION_TIERS:
        raise BusinessError("paired_runner_isolation_invalid", "Isolation tier is not registered", status=422)
    return value


def _bounded_int(value: object, *, low: int, high: int, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise BusinessError(
            "paired_runner_request_invalid", f"{field} must be an integer between {low} and {high}", status=422
        )
    return value


def _bounded_text(value: object, *, limit: int, field: str) -> str:
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise BusinessError("paired_runner_request_invalid", f"{field} is out of bounds", status=422)
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise BusinessError("paired_runner_request_invalid", f"{field} is not valid Unicode", status=422) from None
    return value


def _string_list(value: object, *, limit: int, item_limit: int, field: str) -> list[str]:
    if not isinstance(value, list) or not 0 <= len(value) <= limit:
        raise BusinessError("paired_runner_request_invalid", f"{field} is out of bounds", status=422)
    result: list[str] = []
    for item in value:
        result.append(_bounded_text(item, limit=item_limit, field=field))
    return result


def operation_arguments(operation: str, arguments: object) -> dict[str, object]:
    """Normalize and bound the operation payload; called identically on both ends."""
    validate_operation(operation)
    if not isinstance(arguments, Mapping):
        raise BusinessError("paired_runner_request_invalid", "Operation arguments must be an object", status=422)
    values = cast(Mapping[str, object], arguments)
    if operation == OP_REPO_STATUS:
        unknown = set(values) - {"paths"}
        if unknown:
            raise BusinessError("paired_runner_request_invalid", "Unexpected repository status fields", status=422)
        paths = [
            validate_relative_path(path)
            for path in _string_list(values.get("paths", []), limit=MAX_DIFF_PATHS, item_limit=200, field="paths")
        ]
        return {"paths": paths}
    if operation == OP_REPO_CHECK:
        unknown = set(values) - {"argv", "timeout_s", "check_targets"}
        if unknown:
            raise BusinessError("paired_runner_request_invalid", "Unexpected repository check fields", status=422)
        argv = _string_list(values.get("argv"), limit=MAX_ARGV, item_limit=MAX_ARG, field="argv")
        if not argv:
            raise BusinessError(
                "paired_runner_request_invalid", "A check command needs at least one argument", status=422
            )
        if any("\x00" in item or item == "" for item in argv):
            raise BusinessError("paired_runner_request_invalid", "Command arguments must be nonempty", status=422)
        timeout_s = _bounded_int(values.get("timeout_s", 60), low=1, high=MAX_TIMEOUT_S, field="timeout_s")
        targets = [
            validate_relative_path(path)
            for path in _string_list(
                values.get("check_targets", []), limit=MAX_CHECK_TARGETS, item_limit=200, field="check_targets"
            )
        ]
        return {"argv": argv, "timeout_s": timeout_s, "check_targets": targets}
    if operation == OP_REPO_DIFF:
        unknown = set(values) - {"base", "paths"}
        if unknown:
            raise BusinessError("paired_runner_request_invalid", "Unexpected repository diff fields", status=422)
        base = validate_revision(values.get("base", "HEAD"))
        paths = [
            validate_relative_path(path)
            for path in _string_list(values.get("paths", []), limit=MAX_DIFF_PATHS, item_limit=200, field="paths")
        ]
        return {"base": base, "paths": paths}
    unknown = set(values) - {"patch", "expected_baseline", "paths"}
    if unknown:
        raise BusinessError("paired_runner_request_invalid", "Unexpected patch fields", status=422)
    patch = _bounded_text(values.get("patch"), limit=MAX_PATCH_BYTES, field="patch")
    if not patch:
        raise BusinessError("paired_runner_request_invalid", "A patch needs content", status=422)
    expected = validate_revision(values.get("expected_baseline", "HEAD"))
    paths = [
        validate_relative_path(path)
        for path in _string_list(values.get("paths"), limit=MAX_PATCH_PATHS, item_limit=200, field="paths")
    ]
    if not paths:
        raise BusinessError("paired_runner_request_invalid", "A patch needs target paths", status=422)
    return {"patch": patch, "expected_baseline": expected, "paths": paths}


def artifact_record(name: str, text: str) -> dict[str, object]:
    """One bounded artifact returned by fingerprint; receipts never carry unbounded output."""
    data = text.encode("utf-8")
    return {
        "name": name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "text": text,
    }


def validate_artifact(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise BusinessError("paired_runner_receipt_invalid", "Artifact record must be an object", status=422)
    row = cast(Mapping[str, object], value)
    name = row.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{0,31}", name):
        raise BusinessError("paired_runner_receipt_invalid", "Artifact name is out of bounds", status=422)
    text = _bounded_text(row.get("text"), limit=MAX_ARTIFACT_TEXT, field="artifact text")
    data = text.encode("utf-8")
    sha = validate_sha256(row.get("sha256"), field="artifact sha256")
    if hashlib.sha256(data).hexdigest() != sha:
        raise BusinessError(
            "paired_runner_receipt_invalid", "Artifact fingerprint does not match its content", status=422
        )
    size = _bounded_int(row.get("bytes"), low=0, high=MAX_ARTIFACT_TEXT * 4, field="artifact bytes")
    if size != len(data):
        raise BusinessError("paired_runner_receipt_invalid", "Artifact length does not match its content", status=422)
    return {"name": name, "sha256": sha, "bytes": size, "text": text}


def validate_capabilities(value: object) -> dict[str, object]:
    """Normalize the executor capability declaration; a control record only stores this."""
    if not isinstance(value, Mapping):
        raise BusinessError("paired_runner_capabilities_invalid", "Capabilities must be an object", status=422)
    row = cast(Mapping[str, object], value)
    if row.get("format") != FORMAT_CAPABILITIES:
        raise BusinessError("paired_runner_capabilities_invalid", "Unsupported capability format", status=422)
    operations = sorted(
        {
            validate_operation(item)
            for item in _string_list(row.get("operations"), limit=len(OPERATIONS), item_limit=40, field="operations")
        }
    )
    if not operations:
        raise BusinessError("paired_runner_capabilities_invalid", "At least one operation must be declared", status=422)
    tiers = sorted(
        {
            validate_isolation(item)
            for item in _string_list(
                row.get("isolation_tiers"), limit=len(ISOLATION_TIERS), item_limit=20, field="isolation_tiers"
            )
        }
    )
    if not tiers:
        raise BusinessError(
            "paired_runner_capabilities_invalid", "At least one isolation tier must be declared", status=422
        )
    raw_repos = row.get("repos")
    if not isinstance(raw_repos, list) or not 1 <= len(raw_repos) <= MAX_REPOS:
        raise BusinessError("paired_runner_capabilities_invalid", "Repository list is out of bounds", status=422)
    repos: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in raw_repos:
        if not isinstance(item, Mapping):
            raise BusinessError("paired_runner_capabilities_invalid", "Repository entry must be an object", status=422)
        repo = cast(Mapping[str, object], item)
        key = validate_repo_key(repo.get("key"))
        if key in seen:
            raise BusinessError("paired_runner_capabilities_invalid", "Duplicate repository key", status=422)
        seen.add(key)
        repo_operations = sorted(
            {
                validate_operation(value)
                for value in _string_list(
                    repo.get("operations", operations),
                    limit=len(OPERATIONS),
                    item_limit=40,
                    field="repository operations",
                )
            }
        )
        if not repo_operations:
            raise BusinessError("paired_runner_capabilities_invalid", "Repository operations are empty", status=422)
        repo_tiers = sorted(
            {
                validate_isolation(value)
                for value in _string_list(
                    repo.get("isolation_tiers", tiers),
                    limit=len(ISOLATION_TIERS),
                    item_limit=20,
                    field="repository isolation",
                )
            }
        )
        if not repo_tiers:
            raise BusinessError(
                "paired_runner_capabilities_invalid", "Repository isolation tiers are empty", status=422
            )
        repos.append({"key": key, "operations": repo_operations, "isolation_tiers": repo_tiers})
    platform = _bounded_text(row.get("platform"), limit=40, field="platform")
    max_timeout = _bounded_int(
        row.get("max_timeout_s", MAX_TIMEOUT_S), low=1, high=MAX_TIMEOUT_S, field="max_timeout_s"
    )
    return {
        "format": FORMAT_CAPABILITIES,
        "operations": operations,
        "isolation_tiers": tiers,
        "repos": repos,
        "platform": platform,
        "runner_version": _bounded_text(row.get("runner_version", RUNNER_VERSION), limit=40, field="runner_version"),
        "max_timeout_s": max_timeout,
    }


def capabilities_sha256(capabilities: Mapping[str, object]) -> str:
    return digest(capabilities)


def pair_request_body(
    machine_id: str,
    control_identity: str,
    challenge: str,
    pairing_epoch: int,
    issued_at: str,
    nonce: str,
) -> dict[str, object]:
    return {
        "protocol": PROTOCOL,
        "machine_id": validate_identity(machine_id),
        "control_identity": validate_identity(control_identity, field="control_identity"),
        "challenge": _challenge(challenge),
        "pairing_epoch": _bounded_int(pairing_epoch, low=1, high=MAX_EPOCH, field="pairing_epoch"),
        "issued_at": validate_timestamp(issued_at, field="issued_at"),
        "nonce": _nonce(nonce),
    }


def pair_response_body(
    *,
    machine_id: str,
    control_identity: str,
    control_challenge: str,
    executor_challenge: str,
    capabilities: Mapping[str, object],
    platform: str,
) -> dict[str, object]:
    """Payload the executor signs: it binds the control challenge, so a replayed older
    response cannot authenticate a fresh pairing."""
    return {
        "protocol": PROTOCOL,
        "machine_id": validate_identity(machine_id),
        "control_identity": validate_identity(control_identity, field="control_identity"),
        "challenge": _challenge(control_challenge),
        "executor_challenge": _challenge(executor_challenge),
        "capabilities": dict(capabilities),
        "capabilities_sha256": capabilities_sha256(capabilities),
        "platform": platform,
    }


def validate_pair_response(
    body: Mapping[str, object], *, machine_id: str, control_challenge: str, capabilities: Mapping[str, object]
) -> dict[str, object]:
    check_protocol(body)
    if validate_identity(body.get("machine_id")) != machine_id:
        raise BusinessError(
            "paired_runner_identity_mismatch", "Executor identity does not match the pairing", status=409
        )
    if body.get("challenge") != control_challenge:
        raise BusinessError(
            "paired_runner_unauthenticated", "Pairing response did not answer this challenge", status=401
        )
    declared = validate_capabilities(body.get("capabilities"))
    if capabilities_sha256(declared) != validate_sha256(body.get("capabilities_sha256"), field="capabilities_sha256"):
        raise BusinessError("paired_runner_capabilities_invalid", "Capability fingerprint does not match", status=422)
    if digest(declared) != digest(dict(capabilities)):
        raise BusinessError(
            "paired_runner_capabilities_invalid", "Capability declaration changed in transit", status=422
        )
    return {
        "machine_id": machine_id,
        "platform": _bounded_text(body.get("platform"), limit=40, field="platform"),
        "executor_challenge": _challenge(body.get("executor_challenge")),
        "capabilities": declared,
        "capabilities_sha256": capabilities_sha256(declared),
    }


def dispatch_body(
    *,
    request_id: str,
    action_id: str,
    run_id: str,
    machine_id: str,
    pairing_epoch: int,
    fence: int,
    lease_token: str,
    deadline_at: str,
    operation: str,
    repo_key: str,
    isolation: str,
    arguments: Mapping[str, object],
    issued_at: str,
    nonce: str,
) -> dict[str, object]:
    """The exact signed dispatch envelope; built once and replayed verbatim for retries."""
    normalized = operation_arguments(operation, arguments)
    return {
        "protocol": PROTOCOL,
        "request_id": validate_uuid(request_id, field="request_id"),
        "action_id": validate_uuid(action_id, field="action_id"),
        "run_id": validate_uuid(run_id, field="run_id"),
        "machine_id": validate_identity(machine_id),
        "pairing_epoch": _bounded_int(pairing_epoch, low=1, high=MAX_EPOCH, field="pairing_epoch"),
        "fence": _bounded_int(fence, low=1, high=MAX_FENCE, field="fence"),
        "lease_token": validate_uuid(lease_token, field="lease_token"),
        "deadline_at": validate_timestamp(deadline_at, field="deadline_at"),
        "request_sha256": digest({"operation": operation, "repo_key": repo_key, "arguments": normalized}),
        "operation": operation,
        "repo_key": validate_repo_key(repo_key),
        "isolation": validate_isolation(isolation),
        "arguments": normalized,
        "issued_at": validate_timestamp(issued_at, field="issued_at"),
        "nonce": _nonce(nonce),
    }


def validate_dispatch_envelope(
    body: Mapping[str, object],
    *,
    capabilities: Mapping[str, object],
    machine_id: str,
    pairing_epoch: int,
    now: str,
) -> dict[str, object]:
    """Executor-side admission: protocol, identity, epoch, deadline and registered capability."""
    check_protocol(body)
    if validate_identity(body.get("machine_id")) != machine_id:
        raise BusinessError("paired_runner_identity_mismatch", "Dispatch addressed another machine", status=409)
    if _bounded_int(body.get("pairing_epoch"), low=1, high=MAX_EPOCH, field="pairing_epoch") != pairing_epoch:
        raise BusinessError("paired_runner_epoch_stale", "Dispatch pairing generation is not current", status=409)
    operation = validate_operation(body.get("operation"))
    repo_key = validate_repo_key(body.get("repo_key"))
    isolation = validate_isolation(body.get("isolation"))
    allowed_operations = cast(list[str], capabilities["operations"])
    if operation not in allowed_operations:
        raise BusinessError("paired_runner_operation_denied", "This operation is not registered", status=403)
    repos = {str(row["key"]): row for row in cast(list[dict[str, object]], capabilities["repos"])}
    repo = repos.get(repo_key)
    if repo is None:
        raise BusinessError("paired_runner_repo_unknown", "This repository is not registered", status=404)
    if operation not in cast(list[str], repo["operations"]):
        raise BusinessError(
            "paired_runner_operation_denied", "This operation is not registered for the repository", status=403
        )
    if isolation not in cast(list[str], repo["isolation_tiers"]):
        raise BusinessError(
            "paired_runner_isolation_unavailable",
            "This isolation tier is not registered for the repository",
            status=409,
        )
    arguments = operation_arguments(operation, body.get("arguments"))
    request_sha256 = digest({"operation": operation, "repo_key": repo_key, "arguments": arguments})
    if request_sha256 != validate_sha256(body.get("request_sha256"), field="request_sha256"):
        raise BusinessError(
            "paired_runner_request_invalid", "Dispatch fingerprint does not match its payload", status=422
        )
    if validate_timestamp(cast(str, body.get("deadline_at")), field="deadline_at") <= now:
        raise BusinessError("paired_runner_deadline_expired", "Dispatch deadline has passed", status=409)
    return {
        "request_id": validate_uuid(body.get("request_id"), field="request_id"),
        "action_id": validate_uuid(body.get("action_id"), field="action_id"),
        "run_id": validate_uuid(body.get("run_id"), field="run_id"),
        "machine_id": machine_id,
        "pairing_epoch": pairing_epoch,
        "fence": _bounded_int(body.get("fence"), low=1, high=MAX_FENCE, field="fence"),
        "lease_token": validate_uuid(body.get("lease_token"), field="lease_token"),
        "deadline_at": validate_timestamp(cast(str, body.get("deadline_at")), field="deadline_at"),
        "request_sha256": request_sha256,
        "operation": operation,
        "repo_key": repo_key,
        "isolation": isolation,
        "arguments": arguments,
        "issued_at": validate_timestamp(cast(str, body.get("issued_at")), field="issued_at"),
        "nonce": _nonce(body.get("nonce")),
    }


def receipt_body(
    *,
    request_id: str,
    action_id: str,
    machine_id: str,
    request_sha256: str,
    state: str,
    operation: str,
    repo_key: str,
    baseline: Mapping[str, object],
    result: Mapping[str, object],
    artifacts: list[dict[str, object]],
    error_code: str,
    duration_ms: int,
    finished_at: str,
) -> dict[str, object]:
    """Build the executor receipt and its self fingerprint; the control re-verifies both."""
    if state not in (DISPATCH_SUCCEEDED, DISPATCH_FAILED, DISPATCH_UNKNOWN):
        raise BusinessError("paired_runner_receipt_invalid", "Receipt state is not terminal", status=422)
    body: dict[str, object] = {
        "format": FORMAT_RECEIPT,
        "protocol": PROTOCOL,
        "request_id": validate_uuid(request_id, field="request_id"),
        "action_id": validate_uuid(action_id, field="action_id"),
        "machine_id": validate_identity(machine_id),
        "request_sha256": validate_sha256(request_sha256, field="request_sha256"),
        "state": state,
        "operation": validate_operation(operation),
        "repo_key": validate_repo_key(repo_key),
        "baseline": normalize_baseline(baseline),
        "result": normalize_result(result),
        "artifacts": [validate_artifact(artifact) for artifact in artifacts[:MAX_ARTIFACTS]],
        "error_code": _bounded_text(error_code, limit=80, field="error_code"),
        "duration_ms": _bounded_int(duration_ms, low=0, high=3_600_000, field="duration_ms"),
        "finished_at": validate_timestamp(finished_at, field="finished_at"),
    }
    return {**body, "receipt_sha256": digest(body)}


def normalize_baseline(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise BusinessError("paired_runner_receipt_invalid", "Baseline must be an object", status=422)
    row = cast(Mapping[str, object], value)
    head = _bounded_text(row.get("head", ""), limit=40, field="head")
    if head and not re.fullmatch(r"[0-9a-f]{40}", head):
        raise BusinessError("paired_runner_receipt_invalid", "Baseline head is not a commit", status=422)
    branch = _bounded_text(row.get("branch", ""), limit=200, field="branch")
    diff_sha256 = _bounded_text(row.get("diff_sha256", ""), limit=64, field="diff_sha256")
    if diff_sha256 and not _SHA256.fullmatch(diff_sha256):
        raise BusinessError("paired_runner_receipt_invalid", "Baseline diff fingerprint is not a sha256", status=422)
    return {
        "head": head,
        "branch": branch,
        "dirty": bool(row.get("dirty")),
        "diff_sha256": diff_sha256,
    }


def normalize_result(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise BusinessError("paired_runner_receipt_invalid", "Result must be an object", status=422)
    row = cast(Mapping[str, object], value)
    exit_code = row.get("exit_code")
    if exit_code is not None:
        exit_code = _bounded_int(exit_code, low=-255, high=255, field="exit_code")
    changed = [
        validate_relative_path(path)
        for path in _string_list(
            row.get("changed_files", []), limit=MAX_PATCH_PATHS, item_limit=200, field="changed_files"
        )
    ]
    patch_sha256 = _bounded_text(row.get("patch_sha256", ""), limit=64, field="patch_sha256")
    if patch_sha256 and not _SHA256.fullmatch(patch_sha256):
        raise BusinessError("paired_runner_receipt_invalid", "Patch fingerprint is not a sha256", status=422)
    return {
        "exit_code": exit_code,
        "timed_out": bool(row.get("timed_out")),
        "cancelled": bool(row.get("cancelled")),
        "changed_files": changed,
        "patch_sha256": patch_sha256,
        "stdout_excerpt": _bounded_text(row.get("stdout_excerpt", ""), limit=MAX_LOG_EXCERPT, field="stdout_excerpt"),
        "stderr_excerpt": _bounded_text(row.get("stderr_excerpt", ""), limit=MAX_LOG_EXCERPT, field="stderr_excerpt"),
        "json": row.get("json") if isinstance(row.get("json"), dict) else None,
    }


def validate_receipt(
    value: object,
    *,
    request: Mapping[str, object],
    machine_id: str,
    capabilities: Mapping[str, object],
) -> dict[str, object]:
    """Control-side receipt admission: signatures are checked by the caller, this checks the
    payload binds the dispatched request, the registered capability and every artifact hash."""
    if not isinstance(value, Mapping):
        raise BusinessError("paired_runner_receipt_invalid", "Receipt must be an object", status=422)
    row = cast(Mapping[str, object], value)
    if row.get("format") != FORMAT_RECEIPT:
        raise BusinessError("paired_runner_receipt_invalid", "Unsupported receipt format", status=422)
    check_protocol(row)
    for field in ("request_id", "action_id"):
        if row.get(field) != request.get(field):
            raise BusinessError("paired_runner_receipt_invalid", "Receipt answers another request", status=409)
    if row.get("machine_id") != machine_id:
        raise BusinessError("paired_runner_receipt_invalid", "Receipt came from another machine", status=409)
    if row.get("request_sha256") != request.get("request_sha256"):
        raise BusinessError("paired_runner_receipt_invalid", "Receipt answers another payload", status=409)
    if row.get("operation") != request.get("operation") or row.get("repo_key") != request.get("repo_key"):
        raise BusinessError("paired_runner_receipt_invalid", "Receipt answers another operation", status=409)
    if row.get("state") not in (DISPATCH_SUCCEEDED, DISPATCH_FAILED, DISPATCH_UNKNOWN):
        raise BusinessError("paired_runner_receipt_invalid", "Receipt state is not terminal", status=422)
    artifacts = [validate_artifact(item) for item in cast(list[object], row.get("artifacts") or [])]
    if len(artifacts) > MAX_ARTIFACTS:
        raise BusinessError("paired_runner_receipt_invalid", "Too many artifacts", status=422)
    body: dict[str, object] = {
        "format": FORMAT_RECEIPT,
        "protocol": PROTOCOL,
        "request_id": cast(str, row["request_id"]),
        "action_id": cast(str, row["action_id"]),
        "machine_id": validate_identity(row.get("machine_id")),
        "request_sha256": validate_sha256(row.get("request_sha256"), field="request_sha256"),
        "state": cast(str, row["state"]),
        "operation": validate_operation(row.get("operation")),
        "repo_key": validate_repo_key(row.get("repo_key")),
        "baseline": normalize_baseline(row.get("baseline", {})),
        "result": normalize_result(row.get("result", {})),
        "artifacts": artifacts,
        "error_code": _bounded_text(row.get("error_code", ""), limit=80, field="error_code"),
        "duration_ms": _bounded_int(row.get("duration_ms", 0), low=0, high=3_600_000, field="duration_ms"),
        "finished_at": validate_timestamp(row.get("finished_at"), field="finished_at"),
    }
    if digest(body) != validate_sha256(row.get("receipt_sha256"), field="receipt_sha256"):
        raise BusinessError(
            "paired_runner_receipt_invalid", "Receipt fingerprint does not match its content", status=422
        )
    _check_receipt_effects(body, request=request, capabilities=capabilities)
    body["receipt_sha256"] = cast(str, row["receipt_sha256"])
    return body


def _check_receipt_effects(
    receipt: Mapping[str, object], *, request: Mapping[str, object], capabilities: Mapping[str, object]
) -> None:
    """A receipt may not claim an effect the dispatched operation could not produce."""
    operation = cast(str, request["operation"])
    result = cast(Mapping[str, object], receipt["result"])
    baseline = cast(Mapping[str, object], receipt["baseline"])
    expected_baseline = ""
    if operation == OP_REPO_APPLY_PATCH:
        expected_baseline = cast(str, cast(Mapping[str, object], request["arguments"])["expected_baseline"])
    if (
        operation in READ_OPERATIONS
        and receipt["state"] != DISPATCH_FAILED
        and (result.get("changed_files") or result.get("patch_sha256"))
    ):
        raise BusinessError(
            "paired_runner_receipt_invalid", "Read-only operation claimed repository writes", status=422
        )
    if operation == OP_REPO_APPLY_PATCH and receipt["state"] == DISPATCH_SUCCEEDED:
        if not result.get("changed_files"):
            raise BusinessError("paired_runner_receipt_invalid", "Applied patch listed no files", status=422)
        # The applied patch must start from the dispatched baseline and the receipt must
        # report that baseline as the pre-apply state.
        if expected_baseline and expected_baseline != "HEAD" and baseline.get("head") not in {"", expected_baseline}:
            raise BusinessError(
                "paired_runner_baseline_changed", "Repository baseline moved before the patch", status=409
            )
    allowed_tiers = cast(list[str], capabilities["isolation_tiers"])
    if not allowed_tiers:
        raise BusinessError("paired_runner_receipt_invalid", "Capability lost its isolation tiers", status=422)


def validate_remote_status(value: object, *, request_id: str, action_id: str) -> dict[str, object]:
    """Executor status answer for one original dispatch; only not_seen proves no effect."""
    if not isinstance(value, Mapping):
        raise BusinessError("paired_runner_receipt_invalid", "Status must be an object", status=422)
    row = cast(Mapping[str, object], value)
    check_protocol(row)
    if row.get("request_id") != request_id or row.get("action_id") != action_id:
        raise BusinessError("paired_runner_receipt_invalid", "Status answers another request", status=409)
    state = row.get("state")
    if state not in REMOTE_STATES:
        raise BusinessError("paired_runner_receipt_invalid", "Remote record state is unknown", status=422)
    receipt = row.get("receipt")
    if state == REMOTE_COMPLETED and not isinstance(receipt, Mapping):
        raise BusinessError("paired_runner_receipt_invalid", "Completed remote record has no receipt", status=422)
    return {
        "state": state,
        "receipt": dict(cast(Mapping[str, object], receipt)) if isinstance(receipt, Mapping) else None,
        "error_code": _bounded_text(row.get("error_code", ""), limit=80, field="error_code"),
    }


def rotate_body(
    *, machine_id: str, pairing_epoch: int, new_secret: str, new_pairing_epoch: int, issued_at: str, nonce: str
) -> dict[str, object]:
    return {
        "protocol": PROTOCOL,
        "machine_id": validate_identity(machine_id),
        "pairing_epoch": _bounded_int(pairing_epoch, low=1, high=MAX_EPOCH, field="pairing_epoch"),
        "new_secret": validate_secret(new_secret),
        "new_pairing_epoch": _bounded_int(new_pairing_epoch, low=1, high=MAX_EPOCH, field="new_pairing_epoch"),
        "issued_at": validate_timestamp(issued_at, field="issued_at"),
        "nonce": _nonce(nonce),
    }


def control_notice_body(*, machine_id: str, pairing_epoch: int, issued_at: str, nonce: str) -> dict[str, object]:
    """Disconnect and revoke share one signed notice shape; only local state differs."""
    return {
        "protocol": PROTOCOL,
        "machine_id": validate_identity(machine_id),
        "pairing_epoch": _bounded_int(pairing_epoch, low=1, high=MAX_EPOCH, field="pairing_epoch"),
        "issued_at": validate_timestamp(issued_at, field="issued_at"),
        "nonce": _nonce(nonce),
    }


def status_request_body(
    *, machine_id: str, request_id: str, action_id: str, issued_at: str, nonce: str
) -> dict[str, object]:
    return {
        "protocol": PROTOCOL,
        "machine_id": validate_identity(machine_id),
        "request_id": validate_uuid(request_id, field="request_id"),
        "action_id": validate_uuid(action_id, field="action_id"),
        "issued_at": validate_timestamp(issued_at, field="issued_at"),
        "nonce": _nonce(nonce),
    }


def validate_timestamp(value: object, *, field: str) -> str:
    text = _bounded_text(value, limit=40, field=field)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise BusinessError("paired_runner_request_invalid", f"{field} must be an ISO timestamp", status=422) from None
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise BusinessError("paired_runner_request_invalid", f"{field} must carry a UTC offset", status=422)
    return moment.astimezone(UTC).isoformat()


def now_text() -> str:
    return datetime.now(UTC).isoformat()


def fresh_enough(value: object, *, now: str, window_s: int = 300) -> None:
    """Bound clock skew and replay of signed control notices."""
    moment = datetime.fromisoformat(validate_timestamp(value, field="issued_at"))
    current = datetime.fromisoformat(validate_timestamp(now, field="now"))
    if abs((current - moment).total_seconds()) > window_s:
        raise BusinessError("paired_runner_stale", "Signed runner request is outside the freshness window", status=409)


def _challenge(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32,128}", value):
        raise BusinessError("paired_runner_request_invalid", "Challenge is out of bounds", status=422)
    return value


def _nonce(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{16,128}", value):
        raise BusinessError("paired_runner_request_invalid", "Nonce is out of bounds", status=422)
    return value


__all__ = [
    "ACTIVE_DISPATCH_STATES",
    "capabilities_sha256",
    "canonical",
    "control_notice_body",
    "DISPATCH_CANCELLED",
    "DISPATCH_FAILED",
    "DISPATCH_PENDING",
    "DISPATCH_SENT",
    "DISPATCH_STATES",
    "DISPATCH_SUCCEEDED",
    "DISPATCH_UNKNOWN",
    "digest",
    "dispatch_body",
    "FORMAT_CAPABILITIES",
    "FORMAT_RECEIPT",
    "fresh_enough",
    "ISOLATION_TIERS",
    "MACHINE_DISCONNECTED",
    "MACHINE_PAIRED",
    "MACHINE_REVOKED",
    "MACHINE_STATES",
    "MAX_DEADLINE_S",
    "MAX_PATCH_BYTES",
    "MAX_TIMEOUT_S",
    "now_text",
    "OPERATIONS",
    "operation_arguments",
    "OP_REPO_APPLY_PATCH",
    "OP_REPO_CHECK",
    "OP_REPO_DIFF",
    "OP_REPO_STATUS",
    "OS_ISOLATED",
    "PROTOCOL",
    "pair_request_body",
    "pair_response_body",
    "READ_OPERATIONS",
    "receipt_body",
    "REMOTE_COMPLETED",
    "REMOTE_NOT_SEEN",
    "REMOTE_RUNNING",
    "REMOTE_STATES",
    "REMOTE_UNKNOWN",
    "rotate_body",
    "SETTLED_DISPATCH_STATES",
    "sign",
    "signed",
    "signed_payload",
    "status_request_body",
    "SETTLED_DISPATCH_STATES",
    "TERMINAL_DISPATCH_STATES",
    "TRUSTED_HOST",
    "validate_capabilities",
    "validate_dispatch_envelope",
    "validate_endpoint",
    "validate_identity",
    "validate_name",
    "validate_receipt",
    "validate_remote_status",
    "validate_secret",
    "validate_timestamp",
    "verify_signed",
    "WRITE_OPERATIONS",
]

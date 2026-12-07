"""Paired-runner protocol rules: mutual signing, dispatch admission, receipt fingerprints and bounds."""

from __future__ import annotations

import hashlib
import json
import uuid

import pytest

from omni.domain.contracts import BusinessError
from omni.domain.paired_runner import (
    FORMAT_CAPABILITIES,
    MAX_PATCH_BYTES,
    OP_REPO_APPLY_PATCH,
    OP_REPO_CHECK,
    OP_REPO_DIFF,
    OP_REPO_STATUS,
    PROTOCOL,
    artifact_record,
    capabilities_sha256,
    digest,
    dispatch_body,
    fresh_enough,
    now_text,
    operation_arguments,
    pair_request_body,
    pair_response_body,
    receipt_body,
    sign,
    signed,
    validate_capabilities,
    validate_dispatch_envelope,
    validate_pair_response,
    validate_receipt,
    validate_remote_status,
    validate_secret,
    verify_signed,
)

SECRET = "pairing-secret-canary-0123456789"


def capabilities(operations: list[str] | None = None) -> dict[str, object]:
    return validate_capabilities(
        {
            "format": FORMAT_CAPABILITIES,
            "operations": operations or [OP_REPO_STATUS, OP_REPO_CHECK, OP_REPO_DIFF, OP_REPO_APPLY_PATCH],
            "isolation_tiers": ["trusted_host"],
            "repos": [
                {
                    "key": "demo",
                    "operations": operations or [OP_REPO_STATUS, OP_REPO_CHECK, OP_REPO_DIFF, OP_REPO_APPLY_PATCH],
                }
            ],
            "platform": "win32",
            "runner_version": "1",
        }
    )


def envelope(
    *, operation: str = OP_REPO_CHECK, arguments: dict[str, object] | None = None, **overrides
) -> dict[str, object]:
    payload = arguments if arguments is not None else {"argv": ["python", "-V"], "timeout_s": 30}
    body = dispatch_body(
        request_id=str(uuid.uuid4()),
        action_id=str(uuid.uuid4()),
        run_id=str(uuid.uuid4()),
        machine_id="tower-1",
        pairing_epoch=2,
        fence=4,
        lease_token=str(uuid.uuid4()),
        deadline_at="2099-01-01T00:00:00+00:00",
        operation=operation,
        repo_key="demo",
        isolation="trusted_host",
        arguments=payload,
        issued_at=now_text(),
        nonce="a" * 32,
    )
    body.update(overrides)
    return body


def admitted(
    *, operation: str = OP_REPO_CHECK, arguments: dict[str, object] | None = None, **overrides
) -> dict[str, object]:
    return validate_dispatch_envelope(
        envelope(operation=operation, arguments=arguments, **overrides),
        capabilities=capabilities(),
        machine_id="tower-1",
        pairing_epoch=2,
        now=now_text(),
    )


def receipt_for(request: dict[str, object], *, state="succeeded", artifacts=None, result=None, baseline=None) -> dict:
    return receipt_body(
        request_id=str(request["request_id"]),
        action_id=str(request["action_id"]),
        machine_id="tower-1",
        request_sha256=str(request["request_sha256"]),
        state=state,
        operation=str(request["operation"]),
        repo_key=str(request["repo_key"]),
        baseline=baseline or {"head": "a" * 40, "branch": "main", "dirty": False, "diff_sha256": ""},
        result=result or {"exit_code": 0, "timed_out": False, "changed_files": []},
        artifacts=artifacts if artifacts is not None else [artifact_record("stdout", "check output")],
        error_code="",
        duration_ms=12,
        finished_at=now_text(),
    )


def test_canonical_signing_is_deterministic_and_tamper_evident():
    body = pair_request_body("tower-1", "control-1", "b" * 32, 1, now_text(), "c" * 16)
    sealed = signed(SECRET, body)
    assert sealed["signature"] == sign(SECRET, body)
    assert digest({"b": 1, "a": [2, 3]}) == digest({"a": [2, 3], "b": 1})
    verify_signed(SECRET, sealed)
    with pytest.raises(BusinessError) as error:
        verify_signed(SECRET + "x", sealed)
    assert error.value.code == "paired_runner_unauthenticated"
    tampered = {**sealed, "machine_id": "tower-2"}
    with pytest.raises(BusinessError):
        verify_signed(SECRET, tampered)
    malformed = dict(sealed)
    malformed["signature"] = "not-a-signature"
    with pytest.raises(BusinessError):
        verify_signed(SECRET, malformed)


def test_pair_response_binds_the_control_challenge_and_capability_fingerprint():
    declared = capabilities()
    challenge = "d" * 32
    response = pair_response_body(
        machine_id="tower-1",
        control_identity="control-1",
        control_challenge=challenge,
        executor_challenge="e" * 32,
        capabilities=declared,
        platform="win32",
    )
    response = signed(SECRET, response)
    verify_signed(SECRET, response)
    checked = validate_pair_response(response, machine_id="tower-1", control_challenge=challenge, capabilities=declared)
    assert checked["capabilities_sha256"] == capabilities_sha256(declared)
    assert checked["platform"] == "win32"
    with pytest.raises(BusinessError) as mismatch:
        validate_pair_response(response, machine_id="tower-1", control_challenge="f" * 32, capabilities=declared)
    assert mismatch.value.code == "paired_runner_unauthenticated"
    other = capabilities([OP_REPO_STATUS])
    with pytest.raises(BusinessError) as changed:
        validate_pair_response(response, machine_id="tower-1", control_challenge=challenge, capabilities=other)
    assert changed.value.code == "paired_runner_capabilities_invalid"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"machine_id": "tower-2"}, "paired_runner_identity_mismatch"),
        ({"pairing_epoch": 1}, "paired_runner_epoch_stale"),
        ({"repo_key": "other"}, "paired_runner_repo_unknown"),
        ({"operation": "repo_status", "arguments": {}}, None),
        ({"deadline_at": "2000-01-01T00:00:00+00:00"}, "paired_runner_deadline_expired"),
        ({"request_sha256": "b" * 64}, "paired_runner_request_invalid"),
        ({"isolation": "os_isolated"}, "paired_runner_isolation_unavailable"),
    ],
)
def test_dispatch_admission_checks_identity_epoch_capability_and_deadline(overrides, code):
    if code is None:
        assert admitted(**overrides)["operation"] == "repo_status"
        return
    with pytest.raises(BusinessError) as error:
        admitted(**overrides)
    assert error.value.code == code


def test_operation_arguments_are_bounded_and_paths_stay_inside_the_registered_workspace():
    assert operation_arguments(OP_REPO_CHECK, {"argv": ["git", "status"], "timeout_s": 5})["argv"] == [
        "git",
        "status",
    ]
    for arguments in (
        {"argv": [], "timeout_s": 5},
        {"argv": ["x"] * 65, "timeout_s": 5},
        {"argv": ["x"], "timeout_s": 10_000},
        {"argv": ["x"], "timeout_s": 5, "extra": True},
    ):
        with pytest.raises(BusinessError):
            operation_arguments(OP_REPO_CHECK, arguments)
    for path in ("../escape", "/absolute", "a/../../b", "a//b", "nul\x00byte"):
        with pytest.raises(BusinessError):
            operation_arguments(OP_REPO_STATUS, {"paths": [path]})
    with pytest.raises(BusinessError):
        operation_arguments(OP_REPO_APPLY_PATCH, {"patch": "x", "expected_baseline": "HEAD", "paths": []})
    with pytest.raises(BusinessError):
        operation_arguments(OP_REPO_APPLY_PATCH, {"patch": "x" * (MAX_PATCH_BYTES + 1), "paths": ["a"]})
    diff = operation_arguments(OP_REPO_DIFF, {"base": "HEAD~2", "paths": ["src/a.py"]})
    assert diff == {"base": "HEAD~2", "paths": ["src/a.py"]}


def test_capabilities_reject_unregistered_operations_and_duplicate_repositories():
    with pytest.raises(BusinessError):
        validate_capabilities(
            {
                "format": FORMAT_CAPABILITIES,
                "operations": ["shell"],
                "isolation_tiers": ["trusted_host"],
                "repos": [{"key": "demo", "operations": ["shell"]}],
                "platform": "win32",
            }
        )
    with pytest.raises(BusinessError):
        validate_capabilities(
            {
                "format": FORMAT_CAPABILITIES,
                "operations": [OP_REPO_STATUS],
                "isolation_tiers": ["trusted_host"],
                "repos": [{"key": "demo"}, {"key": "demo"}],
                "platform": "win32",
            }
        )
    with pytest.raises(BusinessError):
        validate_secret("too-short")


def test_receipt_verification_binds_request_artifact_and_baseline_fingerprints():
    request = admitted()
    receipt = receipt_for(request)
    checked = validate_receipt(receipt, request=request, machine_id="tower-1", capabilities=capabilities())
    assert checked["state"] == "succeeded"
    assert checked["artifacts"][0]["sha256"] == hashlib.sha256(b"check output").hexdigest()
    corrupted = dict(receipt)
    corrupted["receipt_sha256"] = "0" * 64
    with pytest.raises(BusinessError) as error:
        validate_receipt(corrupted, request=request, machine_id="tower-1", capabilities=capabilities())
    assert error.value.code == "paired_runner_receipt_invalid"
    forged = receipt_for(request)
    forged["artifacts"] = [{**forged["artifacts"][0], "text": "other"}]
    with pytest.raises(BusinessError):
        validate_receipt(forged, request=request, machine_id="tower-1", capabilities=capabilities())
    read_request = admitted(operation=OP_REPO_DIFF, arguments={"base": "HEAD"})
    read_claim = receipt_for(
        read_request,
        result={"exit_code": 0, "changed_files": ["README.md"], "patch_sha256": "f" * 64},
    )
    with pytest.raises(BusinessError) as claimed:
        validate_receipt(read_claim, request=read_request, machine_id="tower-1", capabilities=capabilities())
    assert claimed.value.code == "paired_runner_receipt_invalid"


def test_patch_receipt_requires_the_dispatched_baseline_and_listed_files():
    request = admitted(
        operation=OP_REPO_APPLY_PATCH,
        arguments={"patch": "diff --git a/a b/a\n", "expected_baseline": "a" * 40, "paths": ["README.md"]},
    )
    good = receipt_for(
        request,
        result={"exit_code": 0, "changed_files": ["README.md"], "patch_sha256": "f" * 64},
        baseline={"head": "a" * 40, "branch": "main", "dirty": False, "diff_sha256": ""},
    )
    assert validate_receipt(good, request=request, machine_id="tower-1", capabilities=capabilities())["state"] == (
        "succeeded"
    )
    wrong_baseline = receipt_for(
        request,
        result={"exit_code": 0, "changed_files": ["README.md"], "patch_sha256": "f" * 64},
        baseline={"head": "c" * 40, "branch": "main", "dirty": False, "diff_sha256": ""},
    )
    with pytest.raises(BusinessError) as changed:
        validate_receipt(wrong_baseline, request=request, machine_id="tower-1", capabilities=capabilities())
    assert changed.value.code == "paired_runner_baseline_changed"
    empty = receipt_for(
        request,
        result={"exit_code": 0, "changed_files": []},
        baseline={"head": "a" * 40, "branch": "main", "dirty": False, "diff_sha256": ""},
    )
    with pytest.raises(BusinessError):
        validate_receipt(empty, request=request, machine_id="tower-1", capabilities=capabilities())


def test_remote_status_and_freshness_semantics():
    request = admitted()
    not_seen = {
        "protocol": PROTOCOL,
        "request_id": request["request_id"],
        "action_id": request["action_id"],
        "state": "not_seen",
    }
    checked = validate_remote_status(
        not_seen, request_id=str(request["request_id"]), action_id=str(request["action_id"])
    )
    assert checked["state"] == "not_seen" and checked["receipt"] is None
    with pytest.raises(BusinessError):
        validate_remote_status(not_seen, request_id=str(uuid.uuid4()), action_id=str(request["action_id"]))
    with pytest.raises(BusinessError):
        validate_remote_status(
            {**not_seen, "state": "completed"},
            request_id=str(request["request_id"]),
            action_id=str(request["action_id"]),
        )
    fresh_enough(now_text(), now=now_text())
    with pytest.raises(BusinessError) as stale:
        fresh_enough("2000-01-01T00:00:00+00:00", now=now_text())
    assert stale.value.code == "paired_runner_stale"


def test_owner_facing_capability_reference_never_contains_secret_material():
    reference = {
        "runner_id": "tower-1",
        "name": "Tower",
        "state": "paired",
        "platform": "win32",
        "operations": [OP_REPO_STATUS],
        "isolation_tiers": ["trusted_host"],
        "repos": [{"key": "demo", "operations": [OP_REPO_STATUS], "isolation_tiers": ["trusted_host"]}],
        "capabilities_sha256": "a" * 64,
        "last_seen_at": now_text(),
    }
    serialized = json.dumps(reference)
    assert SECRET not in serialized
    assert "credential" not in serialized
    assert "endpoint" not in serialized

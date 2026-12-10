"""The official Windows native/remaining split is bound, partitioned and platform-skip proven."""

import hashlib
import json
import runpy

import pytest
from omni_test_support.paths import REPOSITORY_ROOT as REPOSITORY_ROOT

ROOT = REPOSITORY_ROOT
GATE = runpy.run_path(str(ROOT / "agent/scripts/v2_candidate_gate.py"))

COMMIT = "1" * 40
TREE = "2" * 40
NATIVE_FILE = "agent/tests/v2/platforms/common/test_native.py"
EXAMPLE_FILE = "agent/tests/test_example.py"
MAC_FILE = "agent/tests/v2/platforms/macos/test_v2_macos_launcher.py"
LINUX_FILE = "agent/tests/v2/platforms/linux/test_v2_linux_bus.py"
NATIVE_NODE = "agent/tests/v2/platforms/common/test_native.py::test_native_one"
PASS_NODE = "agent/tests/test_example.py::test_one"
FLAKY_NODE = "agent/tests/test_example.py::test_flaky"
MAC_NODE = f"{MAC_FILE}::test_launch_accepts_validated_peer_and_serves_frames"
LINUX_NODE = f"{LINUX_FILE}::test_message_flag_uses_real_dbus_next_spelling"
MAC_REASON = "Darwin/POSIX socket transport"
LINUX_REASON = "could not import 'dbus_next': No module named 'dbus_next'"

# The 28 verified nodeid/reason/platform/dependency rows from the frozen Windows report.
EXPECTED_PLATFORM_SKIPS = (
    (
        "agent/tests/test_filesystem_guard.py::test_directory_relative_cleanup_respects_the_descriptor_base",
        "POSIX directory descriptors",
        ("linux", "macos"),
        None,
    ),
    (
        "agent/tests/v2/core/test_v2_persona_growth.py::test_linked_cache_file_is_rejected",
        "file symlinks require extra Windows privileges",
        ("linux", "macos"),
        None,
    ),
    (
        "agent/tests/v2/platforms/linux/test_v2_linux_bus.py::test_message_flag_uses_real_dbus_next_spelling",
        LINUX_REASON,
        ("linux",),
        "dbus_next",
    ),
    (f"{MAC_FILE}::test_backend_uses_the_launchservices_transport_when_selected", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_cancelled_launch_kills_the_launcher_process", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_connect_wait_shares_the_callers_deadline", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_failed_launch_removes_its_private_directory", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_half_close_keeps_the_response_readable", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_launch_accepts_validated_peer_and_serves_frames", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_launch_rejects_a_launcher_that_fails", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_launch_requires_the_connected_peer_to_be_the_fixed_executable", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_launch_times_out_when_nothing_connects", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_natural_exit_releases_the_transport_and_the_directory", MAC_REASON, ("macos",), None),
    (f"{MAC_FILE}::test_terminate_reclaims_a_lingering_helper", MAC_REASON, ("macos",), None),
    (
        "agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::test_control_round_trip_writes_the_isolated_fixture_and_releases_the_peer",
        MAC_REASON,
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::test_interrupted_holder_reclaims_and_the_rival_is_denied_without_a_frame",
        MAC_REASON,
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::test_peer_exit_after_the_write_frame_keeps_the_outcome_unknown",
        MAC_REASON,
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::test_peer_gone_before_connect_denies_dispatch_without_a_frame",
        MAC_REASON,
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::test_refused_launch_maps_to_native_unavailable_without_dispatching",
        MAC_REASON,
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_macos_transport_faults.py::test_silent_peer_after_the_write_frame_reports_unknown_timeout",
        MAC_REASON,
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_aligns_the_deployed_runtime_with_the_candidate_wheel",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_cli_writes_a_private_report",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_distinguishes_mismatch_unreadable_and_missing",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_flags_dependency_and_installation_mismatches",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_reports_invalid_fixed_installation_as_mismatch",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_reports_missing_fixed_helper_with_precondition",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_reports_ok_facts_for_a_coherent_candidate",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
    (
        "agent/tests/v2/platforms/macos/test_v2_preflight_macos.py::test_preflight_reports_permission_denial_distinctly",
        "macOS candidate preflight",
        ("macos",),
        None,
    ),
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return {"path": path.name, "sha256": sha256(path)}


def junit_case(node, tag=None, message=""):
    classname, name = node.split("::")
    body = f'<{tag} message="{message}"/>' if tag else ""
    return f'<testcase classname="{classname[:-3].replace("/", ".")}" name="{name}">{body}</testcase>'


def write_junit(path, rows, *, failures=0, errors=0, skipped=0):
    path.write_text(
        "<testsuites><testsuite tests="
        f'"{len(rows)}" failures="{failures}" errors="{errors}" skipped="{skipped}">'
        + "".join(junit_case(node, tag, message) for node, tag, message in rows)
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    return {"path": path.name, "sha256": sha256(path)}


def build_candidate(
    tmp_path,
    *,
    skip_node=MAC_NODE,
    skip_reason=MAC_REASON,
    platform="macos",
    environment=None,
    packages=None,
    receipt_junit_name="platform-receipt-junit.xml",
):
    source, evidence = tmp_path / "source", tmp_path / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    for name in GATE["SOURCE_DIRS"]:
        (source / name).mkdir(parents=True)
    (source / "agent/tests/v2/platforms/common").mkdir(parents=True)
    (source / "agent/tests/v2/platforms/macos").mkdir(parents=True)
    (source / "agent/tests/v2/platforms/linux").mkdir(parents=True)
    (source / "agent/tests/test_example.py").write_text("def test_one(): pass\n", encoding="utf-8")
    (source / NATIVE_FILE).write_text("def test_native_one(): pass\n", encoding="utf-8")
    (source / MAC_FILE).write_text("def test_socket(): pass\n", encoding="utf-8")
    (source / LINUX_FILE).write_text("def test_bus(): pass\n", encoding="utf-8")
    (source / "scripts/ci_v2.py").write_text(f'WINDOWS_UIA_TESTS = (\n    "{NATIVE_FILE}",\n)\n', encoding="utf-8")
    (source / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    write_json(source / "pyrightconfig.strict.json", {"include": ["agent/tests/test_example.py"]})
    snapshot = GATE["capture_source"](source)

    collected = [PASS_NODE, NATIVE_NODE, FLAKY_NODE, skip_node]
    if len(set(collected)) != len(collected):
        raise ValueError("duplicate collected fixture node")
    manifest = {
        "format": "omni-v2-candidate-gate-1",
        "candidate": {"commit": COMMIT, "tree": TREE},
        "source": write_json(evidence / "source.json", snapshot),
        "checks": {},
    }
    for kind in GATE["CHECKS"]:
        if kind == "full_pytest":
            continue
        log = evidence / f"{kind}.log"
        log.write_text("completed\n", encoding="utf-8")
        report = {
            "format": "omni-v2-candidate-check-1",
            "kind": kind,
            "source_sha256": snapshot["source_sha256"],
            "command": ["python", "-m", "pytest", "-q", "-n", "4"],
            "returncode": 0,
            "artifacts": {"log": {"path": log.name, "sha256": sha256(log)}},
        }
        if kind == "strict_types":
            report["artifacts"]["pyright"] = write_json(
                evidence / "pyright.json", {"summary": {"filesAnalyzed": 1, "errorCount": 0, "warningCount": 0}}
            )
        manifest["checks"][kind] = write_json(evidence / f"{kind}.json", report)
    (evidence / "collected.json").write_text(json.dumps(collected), encoding="utf-8")

    native_junit = write_junit(evidence / "native.xml", [(NATIVE_NODE, None, "")])
    remaining_junit = write_junit(
        evidence / "remaining.xml",
        [(PASS_NODE, None, ""), (FLAKY_NODE, None, ""), (skip_node, "skipped", skip_reason)],
        skipped=1,
    )
    historical_junit = write_junit(
        evidence / "historical.xml",
        [
            (PASS_NODE, None, ""),
            (NATIVE_NODE, None, ""),
            (FLAKY_NODE, "failure", "4-worker desktop interference"),
            (skip_node, "skipped", skip_reason),
        ],
        failures=1,
        skipped=1,
    )
    platform_junit = write_junit(evidence / receipt_junit_name, [(skip_node, None, "")])
    (evidence / "remaining-console.log").write_text("9455 passed, 28 skipped\n", encoding="utf-8")
    (evidence / "remaining-exit.txt").write_text("REMAINING_RC=0 DURATION_S=4548.9\n", encoding="utf-8")
    default_environment = {
        "macos": {"system": "Darwin", "machine": "arm64", "python": "3.12.16", "pytest": "9.1.1"},
        "linux": {"system": "Linux", "machine": "x86_64", "python": "3.12.3", "pytest": "9.1.1"},
    }[platform]
    receipt_environment = dict(default_environment)
    receipt_environment.update(environment or {})
    if packages is not None:
        receipt_environment["packages"] = packages
    receipt = {
        "format": "omni-v2-platform-run-1",
        "platform": platform,
        "source_sha256": snapshot["source_sha256"],
        "commit": COMMIT,
        "tree": TREE,
        "environment": receipt_environment,
        "command": [
            "/usr/bin/python3",
            "-m",
            "pytest",
            "-q",
            "-n",
            "0",
            skip_node.split("::", 1)[0],
            f"--junitxml={receipt_junit_name}",
        ],
        "returncode": 0,
        "nodeids": [skip_node],
        "junit": platform_junit,
    }
    receipt_path = evidence / "platform-receipt.json"
    write_json(receipt_path, receipt)
    report = {
        "format": "omni-v2-candidate-check-1",
        "kind": "full_pytest",
        "source_sha256": snapshot["source_sha256"],
        "mode": "windows_segmented",
        "returncode": 0,
        "command": ["python", "scripts/ci_v2.py", "--windows-repository", "all"],
        "environment": {
            "system": "Windows",
            "machine": "AMD64",
            "python": "3.12.14",
            "pytest": "9.1.1",
            "commit": COMMIT,
            "tree": TREE,
        },
        "collection_command": ["python", "-m", "pytest", "-q", "--collect-only"],
        "collection_returncode": 0,
        "segments": {
            "native": {
                "command": [
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "-c",
                    str(source / "pyproject.toml"),
                    "-n",
                    "0",
                    NATIVE_FILE,
                    f"--junitxml={evidence / 'native.xml'}",
                ],
                "returncode": 0,
                "command_provenance": "derived_recorded",
                "junit": native_junit,
            },
            "remaining": {
                "command": [
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "-c",
                    str(source / "pyproject.toml"),
                    f"--ignore={NATIVE_FILE}",
                    f"--junitxml={evidence / 'remaining.xml'}",
                ],
                "returncode": 0,
                "command_provenance": "official_reconstruction",
                "junit": remaining_junit,
                "console": {"path": "remaining-console.log", "sha256": sha256(evidence / "remaining-console.log")},
                "exit_receipt": {"path": "remaining-exit.txt", "sha256": sha256(evidence / "remaining-exit.txt")},
                "duration_seconds": 4548.9,
            },
        },
        "platform_skip_evidence": [{"path": receipt_path.name, "sha256": sha256(receipt_path)}],
        "historical_full_suite": {"junit": historical_junit, "returncode": 1},
        "artifacts": {
            "collected": {"path": "collected.json", "sha256": sha256(evidence / "collected.json")},
            "native_junit": native_junit,
            "remaining_junit": remaining_junit,
            "historical_junit": historical_junit,
        },
    }
    manifest_path = evidence / "manifest.json"

    def pin():
        manifest["checks"]["full_pytest"] = write_json(evidence / "full_pytest.json", report)
        write_json(manifest_path, manifest)

    def repin_receipt(value):
        snapshot_receipt = json.loads(json.dumps(value))
        receipt.clear()
        receipt.update(snapshot_receipt)
        write_json(receipt_path, receipt)
        report["platform_skip_evidence"] = [{"path": receipt_path.name, "sha256": sha256(receipt_path)}]

    pin()
    return {
        "source": source,
        "evidence": evidence,
        "manifest": manifest,
        "manifest_path": manifest_path,
        "report": report,
        "receipt": receipt,
        "collected": collected,
        "pin": pin,
        "repin_receipt": repin_receipt,
        "write_junit": lambda name, rows, **kw: write_junit(evidence / name, rows, **kw),
        "write_json": lambda name, value: write_json(evidence / name, value),
    }


@pytest.fixture
def segmented(tmp_path):
    return build_candidate(tmp_path)


@pytest.fixture
def linux_segmented(tmp_path):
    return build_candidate(
        tmp_path,
        skip_node=LINUX_NODE,
        skip_reason=LINUX_REASON,
        platform="linux",
        packages={"dbus-next": "0.2.3", "dbus_next": "0.2.3"},
    )


@pytest.fixture
def make_candidate(tmp_path):
    counter = {"value": 0}

    def build(**kwargs):
        counter["value"] += 1
        return build_candidate(tmp_path / f"candidate-{counter['value']}", **kwargs)

    return build


def blockers(candidate):
    return GATE["assess"](candidate["source"], candidate["manifest_path"])["blockers"]


def test_explicit_contracts_cover_the_28_verified_platform_skips():
    contracts = GATE["PLATFORM_SKIP_CONTRACTS"]
    assert len(contracts) == 28
    assert set(contracts) == {row[0] for row in EXPECTED_PLATFORM_SKIPS}
    for nodeid, reason, platforms, dependency in EXPECTED_PLATFORM_SKIPS:
        contract = contracts[nodeid]
        assert contract["reason"] == reason
        assert contract["platforms"] == frozenset(platforms)
        assert contract["dependency"] == dependency


def test_correct_official_split_passes_and_keeps_release_statuses(segmented):
    result = GATE["assess"](segmented["source"], segmented["manifest_path"])
    assert result["ready_for_windows_offline_review"] and result["blockers"] == []
    assert result["full_suite_mode"] == "windows_segmented"
    evidence = result["windows_segmented_evidence"]
    assert evidence["collected"] == 4 and evidence["native"]["cases"] == 1
    assert evidence["remaining"]["cases"] == 3 and evidence["remaining"]["skipped"] == 1
    assert evidence["passed"] == 3 and evidence["skipped"] == 1
    assert evidence["platform_skips"]["registered"] == 28
    assert evidence["platform_skips"]["proven"] == 1 and evidence["platform_skips"]["unresolved"] == []
    assert evidence["historical_full_suite"]["failures"] == [FLAKY_NODE]
    assert result["whole_v2_complete"] is False and result["production_release_ready"] is False
    assert result["candidate"] == {"commit": COMMIT, "tree": TREE}
    assert result["verifier"]["format"] == "omni-v2-candidate-gate-code-1"
    assert result["verifier"]["version"] == "omni-v2-candidate-gate-code-3"


def test_registered_linux_dependency_contract_needs_package_evidence(linux_segmented):
    result = GATE["assess"](linux_segmented["source"], linux_segmented["manifest_path"])
    assert result["ready_for_windows_offline_review"] and result["blockers"] == []
    linux_segmented["repin_receipt"](
        {
            **linux_segmented["receipt"],
            "environment": {**linux_segmented["receipt"]["environment"], "packages": {}},
        }
    )
    linux_segmented["pin"]()
    assert any(
        f"platform_skip_dependency_unproven:{LINUX_NODE}:dbus_next" in item for item in blockers(linux_segmented)
    )


def test_unregistered_environment_skip_is_rejected(make_candidate):
    candidate = make_candidate(
        skip_node=f"{EXAMPLE_FILE}::test_unknown",
        skip_reason="unrelated environment problem",
        platform="macos",
    )
    result = blockers(candidate)
    assert any(f"platform_skip_unregistered:{EXAMPLE_FILE}::test_unknown" in item for item in result)


def test_registered_test_with_a_different_skip_reason_is_rejected(segmented):
    rows = [(PASS_NODE, None, ""), (FLAKY_NODE, None, ""), (MAC_NODE, "skipped", "environment flake")]
    segmented["report"]["segments"]["remaining"]["junit"] = segmented["write_junit"](
        "remaining-reason.xml", rows, skipped=1
    )
    historical = [
        (PASS_NODE, None, ""),
        (NATIVE_NODE, None, ""),
        (FLAKY_NODE, "failure", "4-worker desktop interference"),
        (MAC_NODE, "skipped", "environment flake"),
    ]
    segmented["report"]["historical_full_suite"]["junit"] = segmented["write_junit"](
        "historical-reason.xml", historical, failures=1, skipped=1
    )
    segmented["pin"]()
    assert any(f"platform_skip_reason_mismatch:{MAC_NODE}" in item for item in blockers(segmented))


@pytest.mark.parametrize("change", ["extra_remaining_in_native", "missing_remaining"])
def test_overlap_or_missing_nodeid_is_rejected(segmented, change):
    if change == "extra_remaining_in_native":
        segmented["report"]["segments"]["native"]["junit"] = segmented["write_junit"](
            "native-overlap.xml", [(NATIVE_NODE, None, ""), (PASS_NODE, None, "")]
        )
        segmented["pin"]()
    else:
        segmented["report"]["segments"]["remaining"]["junit"] = segmented["write_junit"](
            "remaining-missing.xml",
            [(PASS_NODE, None, ""), (MAC_NODE, "skipped", MAC_REASON)],
            skipped=1,
        )
        segmented["pin"]()
    result = blockers(segmented)
    assert any(
        "native_segment_partition_mismatch" in item or "remaining_segment_partition_mismatch" in item for item in result
    )


def test_remaining_must_be_the_declared_complement(segmented):
    segmented["report"]["segments"]["remaining"]["command"] = [
        "python",
        "-m",
        "pytest",
        "-q",
        "-c",
        str(segmented["source"] / "pyproject.toml"),
        f"--ignore={NATIVE_FILE}",
        f"--ignore={EXAMPLE_FILE}",
        f"--junitxml={segmented['evidence'] / 'remaining.xml'}",
    ]
    segmented["pin"]()
    assert any("remaining_segment_partition_mismatch" in item for item in blockers(segmented))


@pytest.mark.parametrize("flag", ["-k case", "--deselect=agent/tests/test_example.py::test_flaky", "--lf"])
def test_undeclared_pytest_filter_is_rejected(segmented, flag):
    command = list(segmented["report"]["segments"]["remaining"]["command"])
    command[-1:-1] = flag.split()
    segmented["report"]["segments"]["remaining"]["command"] = command
    segmented["pin"]()
    assert any("undeclared_pytest_flag" in item for item in blockers(segmented))


def test_actual_exit_code_failure_is_rejected(segmented):
    segmented["report"]["segments"]["native"]["returncode"] = 1
    segmented["pin"]()
    assert any("native_segment_failed" in item for item in blockers(segmented))


@pytest.mark.parametrize("tag", ["failure", "error"])
def test_reported_failure_or_error_in_a_segment_is_rejected(segmented, tag):
    segmented["report"]["segments"]["remaining"]["junit"] = segmented["write_junit"](
        "remaining-tagged.xml",
        [(PASS_NODE, None, ""), (FLAKY_NODE, tag, "boom"), (MAC_NODE, "skipped", MAC_REASON)],
        failures=1 if tag == "failure" else 0,
        errors=1 if tag == "error" else 0,
        skipped=1,
    )
    segmented["pin"]()
    assert any("remaining_segment_has_failures" in item for item in blockers(segmented))


def test_unfilled_platform_skip_keeps_the_candidate_blocked(segmented):
    del segmented["report"]["platform_skip_evidence"]
    segmented["pin"]()
    assert any(f"platform_skip_unproven:{MAC_NODE}" in item for item in blockers(segmented))


def test_wrong_platform_receipt_is_rejected(segmented):
    segmented["repin_receipt"](
        {
            **segmented["receipt"],
            "platform": "linux",
            "environment": {"system": "Linux", "machine": "x86_64", "python": "3.12.3", "pytest": "9.1.1"},
            "command": [
                "/tmp/venv/bin/python",
                "-m",
                "pytest",
                "-q",
                "-n",
                "0",
                MAC_FILE,
                "--junitxml=platform-receipt-junit.xml",
            ],
        }
    )
    segmented["pin"]()
    assert any(f"platform_skip_wrong_platform:{MAC_NODE}:linux" in item for item in blockers(segmented))


def test_receipt_for_another_candidate_source_is_rejected(segmented):
    segmented["repin_receipt"]({**segmented["receipt"], "source_sha256": "f" * 64})
    segmented["pin"]()
    result = blockers(segmented)
    assert any("platform_receipt_source_mismatch" in item for item in result)
    assert any(f"platform_skip_unproven:{MAC_NODE}" in item for item in result)


def test_receipt_that_still_skips_on_the_target_platform_is_rejected(segmented):
    segmented["receipt"]["junit"] = segmented["write_junit"](
        "platform-skipping.xml", [(MAC_NODE, "skipped", "unexpected")], skipped=1
    )
    segmented["repin_receipt"](segmented["receipt"])
    segmented["pin"]()
    assert any("platform_receipt_not_passing" in item for item in blockers(segmented))


def test_duplicate_platform_proof_is_rejected(segmented):
    second = segmented["write_junit"]("platform-macos-2.xml", [(MAC_NODE, None, "")])
    duplicated = {**segmented["receipt"], "junit": second}
    duplicated_path = segmented["write_json"]("platform-receipt-2.json", duplicated)
    segmented["report"]["platform_skip_evidence"].append(duplicated_path)
    segmented["pin"]()
    assert any(f"platform_skip_duplicate_proof:{MAC_NODE}" in item for item in blockers(segmented))


def test_proof_for_a_running_test_is_rejected(segmented):
    segmented["receipt"]["nodeids"] = [PASS_NODE]
    segmented["receipt"]["junit"] = segmented["write_junit"]("platform-pass.xml", [(PASS_NODE, None, "")])
    segmented["receipt"]["command"] = [
        "/usr/bin/python3",
        "-m",
        "pytest",
        "-q",
        "-n",
        "0",
        EXAMPLE_FILE,
        "--junitxml=platform-pass.xml",
    ]
    segmented["repin_receipt"](segmented["receipt"])
    segmented["pin"]()
    result = blockers(segmented)
    assert any(f"platform_proof_for_running_test:{PASS_NODE}" in item for item in result)
    assert any(f"platform_skip_unproven:{MAC_NODE}" in item for item in result)


def test_modified_junit_without_repinning_fails(segmented):
    (segmented["evidence"] / "native.xml").write_text("<testsuites/>", encoding="utf-8")
    assert any("artifact_hash_mismatch" in item for item in blockers(segmented))


def test_segmented_report_requires_environment(segmented):
    segmented["report"].pop("environment")
    segmented["pin"]()
    assert any("missing_environment" in item for item in blockers(segmented))


def test_segmented_environment_must_match_the_manifest_candidate(segmented):
    segmented["report"]["environment"]["commit"] = "9" * 40
    segmented["pin"]()
    assert any("environment_candidate_mismatch" in item for item in blockers(segmented))


def test_segmented_report_without_manifest_candidate_is_rejected(segmented):
    segmented["manifest"].pop("candidate")
    segmented["pin"]()
    assert any("missing_candidate_identity" in item for item in blockers(segmented))


def test_historical_report_must_share_the_same_skips(segmented):
    segmented["report"]["historical_full_suite"]["junit"] = segmented["write_junit"](
        "historical-changed.xml",
        [
            (PASS_NODE, None, ""),
            (NATIVE_NODE, None, ""),
            (FLAKY_NODE, "failure", "4-worker desktop interference"),
            (MAC_NODE, None, ""),
        ],
        failures=1,
    )
    segmented["pin"]()
    assert any("historical_skip_mismatch" in item for item in blockers(segmented))


def test_legacy_single_full_report_still_passes(segmented):
    evidence = segmented["evidence"]
    junit = segmented["write_junit"]("single.xml", [(node, None, "") for node in segmented["collected"]])
    report = {
        "format": "omni-v2-candidate-check-1",
        "kind": "full_pytest",
        "source_sha256": segmented["report"]["source_sha256"],
        "command": ["python", "-m", "pytest", "-q", "-n", "4"],
        "returncode": 0,
        "collection_command": ["python", "-m", "pytest", "--collect-only", "-q", "-n", "0"],
        "collection_returncode": 0,
        "artifacts": {
            "junit": junit,
            "collected": {"path": "collected.json", "sha256": sha256(evidence / "collected.json")},
        },
    }
    segmented["manifest"]["checks"]["full_pytest"] = segmented["write_json"]("full_pytest-single.json", report)
    segmented["write_json"]("manifest.json", segmented["manifest"])
    result = GATE["assess"](segmented["source"], segmented["manifest_path"])
    assert result["ready_for_windows_offline_review"] and result["full_suite_mode"] == "single"
    assert result["windows_segmented_evidence"] is None

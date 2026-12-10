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
MAC_FILE = "agent/tests/v2/platforms/macos/test_launcher.py"
NATIVE_NODE = "agent/tests/v2/platforms/common/test_native.py::test_native_one"
PASS_NODE = "agent/tests/test_example.py::test_one"
FLAKY_NODE = "agent/tests/test_example.py::test_flaky"
SKIP_NODE = "agent/tests/v2/platforms/macos/test_launcher.py::test_socket"
COLLECTED = [PASS_NODE, NATIVE_NODE, FLAKY_NODE, SKIP_NODE]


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


def base_report(kind, snapshot, command):
    return {
        "format": "omni-v2-candidate-check-1",
        "kind": kind,
        "source_sha256": snapshot["source_sha256"],
        "command": command,
        "returncode": 0,
    }


@pytest.fixture
def segmented(tmp_path):
    source, evidence = tmp_path / "source", tmp_path / "evidence"
    evidence.mkdir()
    for name in GATE["SOURCE_DIRS"]:
        (source / name).mkdir(parents=True)
    (source / "agent/tests/v2/platforms/common").mkdir(parents=True)
    (source / "agent/tests/v2/platforms/macos").mkdir(parents=True)
    (source / "agent/tests/test_example.py").write_text("def test_one(): pass\n", encoding="utf-8")
    (source / "agent/tests/v2/platforms/common/test_native.py").write_text(
        "def test_native_one(): pass\n", encoding="utf-8"
    )
    (source / "agent/tests/v2/platforms/macos/test_launcher.py").write_text(
        "def test_socket(): pass\n", encoding="utf-8"
    )
    (source / "scripts/ci_v2.py").write_text(f'WINDOWS_UIA_TESTS = (\n    "{NATIVE_FILE}",\n)\n', encoding="utf-8")
    (source / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
    write_json(source / "pyrightconfig.strict.json", {"include": ["agent/tests/test_example.py"]})
    snapshot = GATE["capture_source"](source)

    manifest = {
        "format": "omni-v2-candidate-gate-1",
        "candidate": {"commit": COMMIT, "tree": TREE},
        "source": write_json(evidence / "source.json", snapshot),
    }
    reports = {}
    for kind in GATE["CHECKS"]:
        if kind == "full_pytest":
            continue
        log = evidence / f"{kind}.log"
        log.write_text("completed\n", encoding="utf-8")
        reports[kind] = {
            "format": "omni-v2-candidate-check-1",
            "kind": kind,
            "source_sha256": snapshot["source_sha256"],
            "command": ["python", "-m", "pytest", "-q", "-n", "4"],
            "returncode": 0,
            "artifacts": {"log": {"path": log.name, "sha256": sha256(log)}},
        }
        if kind == "strict_types":
            reports[kind]["artifacts"]["pyright"] = write_json(
                evidence / "pyright.json", {"summary": {"filesAnalyzed": 1, "errorCount": 0, "warningCount": 0}}
            )
    (evidence / "collected.json").write_text(json.dumps(COLLECTED), encoding="utf-8")

    native_junit = write_junit(evidence / "native.xml", [(NATIVE_NODE, None, "")])
    remaining_rows = [
        (PASS_NODE, None, ""),
        (FLAKY_NODE, None, ""),
        (SKIP_NODE, "skipped", "Darwin/POSIX socket transport"),
    ]
    remaining_junit = write_junit(evidence / "remaining.xml", remaining_rows, skipped=1)
    historical_rows = [
        (PASS_NODE, None, ""),
        (NATIVE_NODE, None, ""),
        (FLAKY_NODE, "failure", "4-worker desktop interference"),
        (SKIP_NODE, "skipped", "Darwin/POSIX socket transport"),
    ]
    historical_junit = write_junit(evidence / "historical.xml", historical_rows, failures=1, skipped=1)
    platform_junit = write_junit(evidence / "platform-macos.xml", [(SKIP_NODE, None, "")])
    (evidence / "remaining-console.log").write_text("9455 passed, 28 skipped\n", encoding="utf-8")
    (evidence / "remaining-exit.txt").write_text("REMAINING_RC=0 DURATION_S=4548.9\n", encoding="utf-8")
    receipt = {
        "format": "omni-v2-platform-run-1",
        "platform": "macos",
        "source_sha256": snapshot["source_sha256"],
        "commit": COMMIT,
        "tree": TREE,
        "environment": {"system": "Darwin", "machine": "arm64", "python": "3.12.16", "pytest": "9.1.1"},
        "command": ["/usr/bin/python3", "-m", "pytest", "-q", "-n", "0", MAC_FILE, "--junitxml=platform-macos.xml"],
        "returncode": 0,
        "nodeids": [SKIP_NODE],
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
    manifest["checks"] = {}
    for kind in GATE["CHECKS"]:
        if kind != "full_pytest":
            manifest["checks"][kind] = write_json(evidence / f"{kind}.json", reports[kind])
    manifest_path = evidence / "manifest.json"

    def pin():
        manifest["checks"]["full_pytest"] = write_json(evidence / "full_pytest.json", report)
        write_json(manifest_path, manifest)

    def repin_receipt(value):
        snapshot = json.loads(json.dumps(value))
        receipt.clear()
        receipt.update(snapshot)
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
        "pin": pin,
        "repin_receipt": repin_receipt,
        "write_junit": lambda name, rows, **kw: write_junit(evidence / name, rows, **kw),
        "write_json": lambda name, value: write_json(evidence / name, value),
    }


def blockers(candidate):
    return GATE["assess"](candidate["source"], candidate["manifest_path"])["blockers"]


def test_correct_official_split_passes_and_keeps_release_statuses(segmented):
    result = GATE["assess"](segmented["source"], segmented["manifest_path"])
    assert result["ready_for_windows_offline_review"] and result["blockers"] == []
    assert result["full_suite_mode"] == "windows_segmented"
    evidence = result["windows_segmented_evidence"]
    assert evidence["collected"] == 4 and evidence["native"]["cases"] == 1
    assert evidence["remaining"]["cases"] == 3 and evidence["remaining"]["skipped"] == 1
    assert evidence["passed"] == 3 and evidence["skipped"] == 1
    assert evidence["native"]["returncode"] == 0 and evidence["remaining"]["returncode"] == 0
    assert evidence["remaining"]["command_provenance"] == "official_reconstruction"
    assert evidence["platform_skips"]["proven"] == 1 and evidence["platform_skips"]["unresolved"] == []
    assert evidence["historical_full_suite"]["failures"] == [FLAKY_NODE]
    assert result["whole_v2_complete"] is False and result["production_release_ready"] is False
    assert result["candidate"] == {"commit": COMMIT, "tree": TREE}
    assert result["verifier"]["format"] == "omni-v2-candidate-gate-code-1"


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
            [(PASS_NODE, None, ""), (SKIP_NODE, "skipped", "Darwin/POSIX socket transport")],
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
        [(PASS_NODE, None, ""), (FLAKY_NODE, tag, "boom"), (SKIP_NODE, "skipped", "Darwin/POSIX socket transport")],
        failures=1 if tag == "failure" else 0,
        errors=1 if tag == "error" else 0,
        skipped=1,
    )
    segmented["pin"]()
    assert any("remaining_segment_has_failures" in item for item in blockers(segmented))


def test_unfilled_platform_skip_keeps_the_candidate_blocked(segmented):
    del segmented["report"]["platform_skip_evidence"]
    segmented["pin"]()
    assert any(f"platform_skip_unproven:{SKIP_NODE}" in item for item in blockers(segmented))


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
                "--junitxml=platform-macos.xml",
            ],
        }
    )
    segmented["pin"]()
    assert any(f"platform_skip_wrong_platform:{SKIP_NODE}:linux" in item for item in blockers(segmented))


def test_receipt_for_another_candidate_source_is_rejected(segmented):
    segmented["repin_receipt"]({**segmented["receipt"], "source_sha256": "f" * 64})
    segmented["pin"]()
    result = blockers(segmented)
    assert any("platform_receipt_source_mismatch" in item for item in result)
    assert any(f"platform_skip_unproven:{SKIP_NODE}" in item for item in result)


def test_receipt_that_still_skips_on_the_target_platform_is_rejected(segmented):
    segmented["receipt"]["junit"] = segmented["write_junit"](
        "platform-skipping.xml", [(SKIP_NODE, "skipped", "unexpected")], skipped=1
    )
    segmented["repin_receipt"](segmented["receipt"])
    segmented["pin"]()
    assert any("platform_receipt_not_passing" in item for item in blockers(segmented))


def test_dependency_skip_needs_the_real_dependency_in_the_receipt(segmented):
    segmented["report"]["segments"]["remaining"]["junit"] = segmented["write_junit"](
        "remaining-dependency.xml",
        [
            (PASS_NODE, None, ""),
            (FLAKY_NODE, None, ""),
            (SKIP_NODE, "skipped", "could not import 'dbus_next': No module named 'dbus_next'"),
        ],
        skipped=1,
    )
    segmented["pin"]()
    assert any(f"platform_skip_dependency_unproven:{SKIP_NODE}:dbus_next" in item for item in blockers(segmented))
    segmented["repin_receipt"](
        {
            **segmented["receipt"],
            "environment": {**segmented["receipt"]["environment"], "packages": {"dbus-next": "0.2.3"}},
        }
    )
    segmented["pin"]()
    assert blockers(segmented) == []


def test_duplicate_platform_proof_is_rejected(segmented):
    second = segmented["write_junit"]("platform-macos-2.xml", [(SKIP_NODE, None, "")])
    duplicated = {**segmented["receipt"], "junit": second}
    duplicated_path = segmented["write_json"]("platform-receipt-2.json", duplicated)
    segmented["report"]["platform_skip_evidence"].append(duplicated_path)
    segmented["pin"]()
    assert any(f"platform_skip_duplicate_proof:{SKIP_NODE}" in item for item in blockers(segmented))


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
    assert any(f"platform_skip_unproven:{SKIP_NODE}" in item for item in result)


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
            (SKIP_NODE, None, ""),
        ],
        failures=1,
    )
    segmented["pin"]()
    assert any("historical_skip_mismatch" in item for item in blockers(segmented))


def test_legacy_single_full_report_still_passes(segmented):
    evidence = segmented["evidence"]
    junit = segmented["write_junit"]("single.xml", [(node, None, "") for node in COLLECTED])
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

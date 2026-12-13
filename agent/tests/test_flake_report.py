"""Flaky JUnit report tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "flake_report.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("flake_report", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["flake_report"] = module
    spec.loader.exec_module(module)
    return module


flake_report = _load_module()


def _write_junit(path: Path, cases: list[tuple[str, str, str, float]]) -> None:
    body = "".join(
        f'<testcase classname="{classname}" name="{name}" time="{seconds}">{outcome}</testcase>'
        for classname, name, outcome, seconds in cases
    )
    path.write_text(f'<testsuites><testsuite name="s">{body}</testsuite></testsuites>', encoding="utf-8")


def test_parse_junit_maps_outcomes(tmp_path: Path) -> None:
    path = tmp_path / "run1.xml"
    _write_junit(
        path,
        [
            ("tests.test_x", "test_ok", "", 1.0),
            ("tests.test_x", "test_bad", '<failure message="boom"/>', 2.0),
            ("tests.test_x", "test_skip", '<skipped message="skip"/>', 0.0),
        ],
    )
    cases = {case["nodeid"]: case for case in flake_report.parse_junit(path)["cases"]}
    assert cases["tests.test_x::test_ok"]["outcome"] == "passed"
    assert cases["tests.test_x::test_bad"]["outcome"] == "failed"
    assert cases["tests.test_x::test_skip"]["outcome"] == "skipped"


def test_summarize_detects_flaky_and_ignores_skips(tmp_path: Path) -> None:
    first = tmp_path / "run1.xml"
    second = tmp_path / "run2.xml"
    _write_junit(first, [("tests.test_x", "test_a", "", 1.0), ("tests.test_x", "test_b", "", 2.0)])
    _write_junit(
        second,
        [
            ("tests.test_x", "test_a", '<failure message="boom"/>', 1.0),
            ("tests.test_x", "test_b", "", 2.0),
            ("tests.test_x", "test_skip", "<skipped/>", 0.0),
        ],
    )
    report = flake_report.summarize([flake_report.parse_junit(first), flake_report.parse_junit(second)])
    assert report["runs"] == 2
    assert [item["nodeid"] for item in report["flaky"]] == ["tests.test_x::test_a"]
    assert report["run_totals"][1]["failed"] == 1


def test_main_enforces_max_flaky(tmp_path: Path) -> None:
    first = tmp_path / "run1.xml"
    second = tmp_path / "run2.xml"
    _write_junit(first, [("tests.test_x", "test_a", "", 1.0)])
    _write_junit(second, [("tests.test_x", "test_a", "<failure/>", 1.0)])
    assert flake_report.main(["--dir", str(tmp_path), "--max-flaky", "1"]) == 0
    assert flake_report.main(["--dir", str(tmp_path), "--max-flaky", "0"]) == 1

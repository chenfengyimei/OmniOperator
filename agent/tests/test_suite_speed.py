"""Suite-speed baseline tests (offline)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "suite_speed.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("suite_speed", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["suite_speed"] = module
    spec.loader.exec_module(module)
    return module


suite_speed = _load_module()


def _write_junit(path: Path, cases: list[tuple[str, str, float, str]]) -> None:
    body = "".join(
        f'<testcase classname="{classname}" name="{name}" time="{seconds}">{outcome}</testcase>'
        for classname, name, seconds, outcome in cases
    )
    path.write_text(f'<testsuites><testsuite name="s">{body}</testsuite></testsuites>', encoding="utf-8")


def test_summarize_groups_and_slowest(tmp_path: Path) -> None:
    junit = tmp_path / "junit.xml"
    _write_junit(
        junit,
        [
            ("agent.tests.v2.ui.test_workweb_ui", "test_slow", 30.0, ""),
            ("agent.tests.v2.core.test_v2_task_plan", "test_ok", 1.0, ""),
            ("agent.tests.v2.core.test_v2_task_plan", "test_bad", 2.0, "<failure/>"),
            ("agent.tests.v2.ui.test_workweb_ui", "test_skip", 0.5, "<skipped/>"),
        ],
    )
    cases = suite_speed.parse_junit(junit)
    summary = suite_speed.summarize(cases)
    assert summary["tests"] == 4
    assert summary["groups"]["v2/ui"]["tests"] == 2
    assert summary["groups"]["v2/ui"]["failed"] == 0
    assert summary["groups"]["v2/ui"]["seconds"] == 30.5
    assert summary["groups"]["v2/core"]["failed"] == 1
    assert summary["slowest"][0]["nodeid"].endswith("test_slow")


def test_compare_rejects_slow_single_test() -> None:
    slow = {"tests": 1, "seconds": 300.0, "slowest": [{"nodeid": "a::b", "seconds": 300.0}]}
    errors = suite_speed.compare(slow)
    assert any("took" in error for error in errors)


def test_committed_baseline_has_expected_shape() -> None:
    baseline = REPO / "docs/v/index/suite-speed.json"
    assert baseline.is_file(), "suite-speed baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["tests"] > 1000
    assert payload["seconds"] > 0
    assert payload["junit"]["sha256"]
    assert len(payload["slowest"]) == 20

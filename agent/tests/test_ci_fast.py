"""Fast-lane command assembly tests (offline, no subprocess execution)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ci_fast.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("ci_fast", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ci_fast"] = module
    spec.loader.exec_module(module)
    return module


ci_fast = _load_module()


class _Completed:
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def test_steps_include_static_gates_and_fast_tests() -> None:
    steps = ci_fast.build_steps("python")
    names = [step["name"] for step in steps]
    assert names == [
        "release-consistency",
        "task-status",
        "doc-metrics",
        "link-check",
        "skill-lint",
        "extension-lint",
        "code-health",
        "secret-scan",
        "coverage-baseline",
        "suite-speed",
        "resource-baseline",
        "type-coverage",
        "migration-lint",
        "schema-report",
        "data-map",
        "dr-baseline",
        "spans-baseline",
        "metrics-trend",
        "project-index",
        "baseline-audit",
        "architecture-audit",
        "ruff-check",
        "ruff-format",
        "pyright-strict",
        "fast-tests",
    ]
    fast_tests = steps[-1]["argv"]
    assert "agent/tests/v2/core/test_v2_architecture.py" in fast_tests


def test_skip_pyright_removes_strict_gate() -> None:
    names = [step["name"] for step in ci_fast.build_steps("python", skip_pyright=True)]
    assert "pyright-strict" not in names


def test_run_steps_reports_failure_and_stops() -> None:
    calls: list[list[str]] = []

    def runner(argv, cwd, check=False):
        calls.append(argv)
        return _Completed(0 if "ok" in argv else 1)

    report = ci_fast.run_steps(Path("."), [{"name": "ok", "argv": ["ok"]}, {"name": "bad", "argv": ["bad"]}], runner)
    assert report["ok"] is False
    assert report["failed"] == "bad"
    assert len(calls) == 2


def test_run_steps_reports_success() -> None:
    def runner(argv, cwd, check=False):
        return _Completed(0)

    report = ci_fast.run_steps(Path("."), [{"name": "ok", "argv": ["ok"]}], runner)
    assert report["ok"] is True
    assert report["steps"][0]["returncode"] == 0

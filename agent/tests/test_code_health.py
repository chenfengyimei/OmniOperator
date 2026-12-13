"""Code-health ratchet tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "code_health.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("code_health", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["code_health"] = module
    spec.loader.exec_module(module)
    return module


code_health = _load_module()


def test_committed_baseline_passes() -> None:
    assert code_health.main(["--check"]) == 0


def test_function_spans_reports_long_function() -> None:
    text = "def long_function():\n" + "    pass\n" * 301
    spans = code_health.function_spans(text)
    assert len(spans) == 1
    name, _line, span = spans[0]
    assert name == "long_function"
    assert span > code_health.FUNCTION_LIMIT


def test_markers_ignore_todo_list_constants() -> None:
    text = "TODO_LIST = ('a',)\n# TODO: real marker\nFIXME later\n"
    assert code_health.count_markers(text) == 2


def test_compare_rejects_new_long_function() -> None:
    report = {
        "limits": {"file_lines": 2000, "function_lines": 300},
        "source": {"files": 1, "lines": 400},
        "file_lines": {},
        "function_violations": [{"file": "a.py", "function": "f", "line": 1, "lines": 400}],
        "markers": 0,
    }
    baseline = {
        "limits": report["limits"],
        "markers": 0,
        "file_exceptions": {},
        "function_exceptions": [],
    }
    errors = code_health.compare(report, baseline)
    assert any("function exceeds" in error for error in errors)


def test_compare_rejects_frozen_exception_growth() -> None:
    report = {
        "limits": {"file_lines": 2000, "function_lines": 300},
        "source": {"files": 1, "lines": 2200},
        "file_lines": {"a.py": 2200},
        "function_violations": [],
        "markers": 0,
    }
    baseline = {
        "limits": report["limits"],
        "markers": 0,
        "file_exceptions": {"a.py": 2100},
        "function_exceptions": [],
    }
    errors = code_health.compare(report, baseline)
    assert any("frozen exception grew" in error for error in errors)


def test_compare_rejects_new_marker() -> None:
    report = {
        "limits": {"file_lines": 2000, "function_lines": 300},
        "source": {"files": 1, "lines": 10},
        "file_lines": {},
        "function_violations": [],
        "markers": 1,
    }
    baseline = {
        "limits": report["limits"],
        "markers": 0,
        "file_exceptions": {},
        "function_exceptions": [],
    }
    errors = code_health.compare(report, baseline)
    assert any("markers increased" in error for error in errors)

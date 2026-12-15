"""WorkWeb UI audit tests (offline; no browser is launched)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ui_audit.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("ui_audit", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ui_audit"] = module
    spec.loader.exec_module(module)
    return module


ui_audit = _load_module()


def _result(**overrides) -> dict:
    result = {
        "width": 1440,
        "height": 900,
        "theme": "dark",
        "overflow": False,
        "scrollWidth": 1440,
        "clientWidth": 1440,
        "unnamedButtons": [],
        "unnamedLinks": [],
        "imagesWithoutAlt": 0,
        "controlsWithoutLabel": [],
        "unfocusableRoleControls": [],
        "duplicateIds": [],
        "emptyStates": [
            {"id": "messages-empty", "text": "在下方写一条消息，开始会话。"},
            {"id": "work-empty", "text": "还没有工作。"},
            {"id": "memory-empty", "text": "还没有长期记忆。"},
            {"id": "document-empty", "text": "还没有来源资料。"},
            {"id": "session-empty", "text": "没有找到相符的会话。"},
        ],
        "emptyStatesWithoutText": [],
        "page_errors": 0,
    }
    result.update(overrides)
    return result


def test_audit_accepts_clean_page() -> None:
    assert ui_audit.audit_problems(_result()) == []


def test_audit_reports_overflow_and_a11y_gaps() -> None:
    problems = ui_audit.audit_problems(
        _result(
            overflow=True,
            scrollWidth=1500,
            clientWidth=1440,
            unnamedButtons=["<button></button>"],
            unnamedLinks=["<a href='#'></a>"],
            imagesWithoutAlt=2,
            controlsWithoutLabel=["<input id='x'>"],
            unfocusableRoleControls=["<div role='button'>x</div>"],
            duplicateIds=["message", "draft"],
            page_errors=1,
        )
    )
    assert any("overflow" in problem for problem in problems)
    assert any("button" in problem for problem in problems)
    assert any("link" in problem for problem in problems)
    assert any("image" in problem for problem in problems)
    assert any("without label" in problem for problem in problems)
    assert any("not keyboard focusable" in problem for problem in problems)
    assert any("duplicate id" in problem for problem in problems)
    assert any("page error" in problem for problem in problems)


def test_audit_reports_empty_state_gaps() -> None:
    problems = ui_audit.audit_problems(
        _result(emptyStates=[], emptyStatesWithoutText=["messages-empty"]),
    )
    assert any("empty states without explanatory text" in problem for problem in problems)
    assert any("fewer than 5" in problem for problem in problems)


def test_committed_baseline_covers_all_viewport_theme_combinations() -> None:
    baseline = REPO / "docs/v/index/ui-audit-baseline.json"
    assert baseline.is_file(), "ui-audit baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["problems"] == []
    assert len(payload["results"]) == len(ui_audit.VIEWPORTS) * len(ui_audit.THEMES)
    for result in payload["results"]:
        assert result["overflow"] is False
        assert result["unnamedButtons"] == []
        assert result["page_errors"] == 0

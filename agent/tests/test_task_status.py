"""Current task summaries must not promote historical evidence into a new acceptance."""

import runpy
from pathlib import Path

import pytest

_STATUS = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/task_status.py"))
render = _STATUS["render_current"]


def test_local_only_evidence_paths_render_as_code_not_links():
    names = (
        "../../output/acceptance-2026-12-09/ROUND-3-STATUS.md",
        "output/acceptance-2026-12-09/issues.md",
        "temp/build/x.json",
    )
    for name in names:
        assert _STATUS["render_reference"](name) == f"`{name}`"
    assert _STATUS["render_reference"]("evidence/x.json") == "[x](evidence/x.json)"


def test_current_summary_uses_current_tasks_and_keeps_windows_acceptance_separate():
    output = render(
        {
            "summary": "当前源码未统一全量，72 小时仍待验。",
            "requirements": [{"id": "G6", "title": "Current work", "status": "development_in_progress"}],
        },
        {
            "status": "completed_windows_offline_candidate",
            "summary": "旧离线候选 7e64d348",
            "tasks": [{"id": "R1", "status": "完成"}],
        },
    )
    assert "G6" in output and "Current work" in output and "开发中" in output
    assert "| R1 |" not in output
    assert "当前源码未统一全量" in output and "72 小时仍待验" in output
    assert "7e64d348" in output


@pytest.mark.parametrize(
    "rows",
    [
        [{"id": "G1", "title": "x", "status": "completed"}],
        [{"id": "G1", "title": "x", "status": "implemented_scoped_passed"}],
        [{"id": "G1", "title": "x", "status": "accepted"}],
        [{"id": "G1", "title": "x", "status": "development_in_progress"}] * 2,
    ],
)
def test_current_summary_rejects_unproven_or_ambiguous_completion(rows):
    with pytest.raises(ValueError):
        render({"requirements": rows, "summary": "待验"}, {"status": "completed_windows_offline_candidate"})


def test_segmented_gate_stage_is_an_explicit_windows_reclassification():
    output = render(
        {"requirements": [], "summary": "当前源码待验。"},
        {"status": "completed_windows_segmented_gate", "summary": "分段闸门对冻结候选通过，正式发布未就绪。"},
    )
    assert "分段闸门对冻结候选通过" in output


@pytest.mark.parametrize("status", ["completed", "completed_windows_something_else", ""])
def test_unknown_windows_stage_still_needs_explicit_reclassification(status):
    with pytest.raises(ValueError, match="explicit reclassification"):
        render({"requirements": [], "summary": "待验"}, {"status": status, "summary": "x"})

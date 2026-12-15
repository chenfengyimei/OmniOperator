"""CI workflow policy tests (offline static checks)."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "v2.yml"


def _load() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _triggers(data: dict) -> dict:
    return data.get("on") or data.get(True) or {}


def test_fast_lane_triggers_and_manual_full_jobs() -> None:
    data = _load()
    triggers = _triggers(data)
    assert set(triggers) == {"workflow_dispatch", "push", "pull_request"}
    assert "schedule" not in triggers
    assert triggers["push"]["branches"] == ["v2", "master"]
    assert triggers["pull_request"]["branches"] == ["v2", "master"]
    jobs = data["jobs"]
    assert jobs["fast-lane"]["if"] == "github.event_name != 'workflow_dispatch'"
    for name, job in jobs.items():
        if name == "fast-lane":
            continue
        assert job.get("if") == "github.event_name == 'workflow_dispatch'", name


def test_workflow_has_read_only_permissions_and_fast_concurrency() -> None:
    data = _load()
    assert data["permissions"] == {"contents": "read"}
    concurrency = data["jobs"]["fast-lane"]["concurrency"]
    assert concurrency["cancel-in-progress"] is True
    assert "github.ref" in concurrency["group"]

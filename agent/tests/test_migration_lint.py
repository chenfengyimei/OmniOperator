"""Migration linter tests (offline)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "migration_lint.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("migration_lint", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["migration_lint"] = module
    spec.loader.exec_module(module)
    return module


migration_lint = _load_module()
VERSIONS = Path("agent/src/omni/adapters/persistence/migrations/versions")


def _write(root: Path, name: str, revision: str, down: str | None, body: str = "") -> None:
    directory = root / VERSIONS
    directory.mkdir(parents=True, exist_ok=True)
    down_repr = "None" if down is None else f'"{down}"'
    (directory / name).write_text(f'revision = "{revision}"\ndown_revision = {down_repr}\n{body}\n', encoding="utf-8")


def _baseline(root: Path) -> dict:
    entries = migration_lint.scan(root)
    return {"head": entries[-1]["revision"], "migrations": {e["file"]: e["sha256"] for e in entries}}


def test_valid_chain_passes(tmp_path: Path) -> None:
    _write(tmp_path, "v0001.py", "v2_0001", None, body="# base")
    _write(tmp_path, "v0002.py", "v2_0002", "v2_0001", body="# add column")
    result = migration_lint.lint(tmp_path, _baseline(tmp_path))
    assert result["errors"] == []
    assert result["head"] == "v2_0002"
    assert result["count"] == 2


def test_detects_multiple_heads_and_unknown_parent(tmp_path: Path) -> None:
    _write(tmp_path, "v0001.py", "v2_0001", None)
    _write(tmp_path, "v0002.py", "v2_0002", None)
    errors, head = migration_lint.structural(migration_lint.scan(tmp_path))
    assert any("exactly one head" in error for error in errors)
    assert head == ""
    assert any(
        "unknown" in error
        for error in migration_lint.structural(
            [{"file": "v0003.py", "revision": "v2_0003", "down_revision": "v2_9999"}]
        )[0]
    )


def test_frozen_history_and_new_migration(tmp_path: Path) -> None:
    _write(tmp_path, "v0001.py", "v2_0001", None)
    baseline = _baseline(tmp_path)
    _write(tmp_path, "v0002.py", "v2_0002", "v2_0001")
    result = migration_lint.lint(tmp_path, baseline)
    assert any("new migration not in baseline" in error for error in result["errors"])
    (tmp_path / VERSIONS / "v0001.py").write_text(
        'revision = "v2_0001"\ndown_revision = None\n# changed\n', encoding="utf-8"
    )
    result = migration_lint.lint(tmp_path, baseline)
    assert any("published migration was modified" in error for error in result["errors"])


def test_destructive_new_migration_requires_marker(tmp_path: Path) -> None:
    _write(tmp_path, "v0001.py", "v2_0001", None)
    baseline = _baseline(tmp_path)
    _write(tmp_path, "v0002.py", "v2_0002", "v2_0001", body="def upgrade():\n    op.drop_table('x')\n")
    result = migration_lint.lint(tmp_path, baseline)
    assert any("destructive operations" in error for error in result["errors"])
    (tmp_path / VERSIONS / "v0002.py").write_text(
        'revision = "v2_0002"\ndown_revision = "v2_0001"\n# migration-lint: destructive-approved=test\n'
        "def upgrade():\n    op.drop_table('x')\n",
        encoding="utf-8",
    )
    result = migration_lint.lint(tmp_path, baseline)
    assert not any("destructive operations" in error for error in result["errors"])


def test_committed_baseline_matches_repository() -> None:
    baseline = REPO / "docs/v/index/migration-baseline.json"
    assert baseline.is_file(), "migration baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["count"] >= 75
    assert payload["head"] == "v2_0075"
    result = migration_lint.lint(REPO, payload)
    assert result["errors"] == []

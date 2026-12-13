"""Documentation metrics gate tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "doc_metrics.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("doc_metrics", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["doc_metrics"] = module
    spec.loader.exec_module(module)
    return module


doc_metrics = _load_module()


def test_committed_metrics_are_fresh() -> None:
    assert doc_metrics.main(["--check"]) == 0


def test_test_summary_counts_test_files_and_functions(tmp_path: Path) -> None:
    test_dir = tmp_path / "agent" / "tests"
    test_dir.mkdir(parents=True)
    (test_dir / "test_sample.py").write_text(
        "def test_one():\n    pass\n\n\nasync def test_two():\n    pass\n\n\ndef helper():\n    pass\n",
        encoding="utf-8",
    )
    summary = doc_metrics.summarize_tests(tmp_path, ["agent/tests/test_sample.py"])
    assert summary == {"files": 1, "functions": 2}


def test_migration_summary_uses_tracked_files_only(tmp_path: Path) -> None:
    versions = tmp_path / "agent" / "src" / "omni" / "adapters" / "persistence" / "migrations" / "versions"
    versions.mkdir(parents=True)
    for name in ("v0001.py", "v0002.py"):
        (versions / name).write_text("revision = 1\n", encoding="utf-8")
    names = [
        "agent/src/omni/adapters/persistence/migrations/versions/v0001.py",
        "agent/src/omni/adapters/persistence/migrations/versions/v0002.py",
    ]
    summary = doc_metrics.summarize_migrations(tmp_path, names)
    assert summary == {"count": 2, "head": "v0002"}


def test_render_is_deterministic() -> None:
    payload = {"schema": 1, "source": {"files": 2, "lines": 3}}
    assert doc_metrics.render(payload) == doc_metrics.render(payload)

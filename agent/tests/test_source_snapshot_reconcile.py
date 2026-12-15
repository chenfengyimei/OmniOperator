"""Source snapshot reconciliation tests (offline, synthetic files)."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "source_snapshot_reconcile.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("source_snapshot_reconcile", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["source_snapshot_reconcile"] = module
    spec.loader.exec_module(module)
    return module


reconcile_module = _load_module()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_eol_only_difference_passes(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_bytes(b"print(1)\n")
    expected = {"source_sha256": "old", "files": {"a.py": _sha(b"print(1)\r\n")}}
    actual = {"source_sha256": "new", "files": {"a.py": _sha(b"print(1)\n")}}
    result = reconcile_module.reconcile(expected, actual, tmp_path)
    assert result["ok"] is True
    assert result["eol_only_count"] == 1
    assert result["semantic_count"] == 0


def test_semantic_and_missing_differences_fail(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_bytes(b"print(2)\n")
    expected = {"files": {"a.py": _sha(b"print(1)\n"), "b.py": _sha(b"x")}}
    actual = {"files": {"a.py": _sha(b"print(2)\n"), "c.py": _sha(b"y")}}
    result = reconcile_module.reconcile(expected, actual, tmp_path)
    assert result["ok"] is False
    assert result["semantic_count"] >= 1
    assert "b.py" in result["missing_files"]
    assert "c.py" in result["extra_files"]

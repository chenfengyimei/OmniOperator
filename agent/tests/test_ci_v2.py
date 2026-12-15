"""Portable CI command policy tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ci_v2.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("ci_v2", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ci_v2"] = module
    spec.loader.exec_module(module)
    return module


ci_v2 = _load_module()


def test_portable_pyright_uses_repository_strict_scope() -> None:
    command = ci_v2.pyright_command()
    assert command[:3] == [sys.executable, "-m", "pyright"]
    assert command[-2:] == ["--project", "pyrightconfig.strict.json"]
    assert "agent/src/omni" not in command

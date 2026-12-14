"""Environment probe tests (offline; no heavy external probes)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "env_probe.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("env_probe", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["env_probe"] = module
    spec.loader.exec_module(module)
    return module


env_probe = _load_module()


def test_check_registry_has_expected_probes() -> None:
    names = [name for name, _probe in env_probe.CHECKS]
    assert names == [
        "git",
        "container-engine",
        "wsl",
        "wsl-desktop",
        "browser",
        "model-endpoint",
        "signing",
        "native-service",
    ]


def test_summarize_counts_statuses() -> None:
    checks = [
        {"name": "a", "status": "pass"},
        {"name": "b", "status": "pass"},
        {"name": "c", "status": "env-blocked"},
    ]
    assert env_probe.summarize(checks) == {"pass": 2, "env-blocked": 1}


def test_git_probe_reports_a_receipt() -> None:
    result = env_probe.check_git()
    assert result["status"] in {"pass", "unavailable"}
    assert result["repro"]


def test_model_probe_never_prints_secret_values() -> None:
    result = env_probe.check_model_config()
    assert result["status"] in {"pass", "env-blocked"}
    assert "detail" in result and "repro" in result
    # Only variable names may appear; a typical secret token must never be echoed.
    assert "sk-" not in result["detail"]

"""Test tier classification tests (offline)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "test_tiers.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("test_tiers", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["test_tiers"] = module
    spec.loader.exec_module(module)
    return module


test_tiers = _load_module()


def test_classify_known_paths() -> None:
    assert test_tiers.classify("agent/tests/test_task_status.py") == "fast"
    assert test_tiers.classify("agent/tests/v2/core/test_v2_task_plan.py") == "unit"
    assert test_tiers.classify("agent/tests/v2/http/test_v2_omniweave_http.py") == "contract"
    assert test_tiers.classify("agent/tests/v2/integrations/test_v2_hooks.py") == "integration"
    assert test_tiers.classify("agent/tests/v2/ui/test_workweb_ui.py") == "browser"
    assert test_tiers.classify("agent/tests/v2/platforms/common/test_v2_foreground_worker.py") == "native"


def test_classify_rejects_unknown_path() -> None:
    try:
        test_tiers.classify("agent/tests/v2/unknown/test_something.py")
    except ValueError as exc:
        assert "unclassified" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("unknown path must fail classification")


def test_current_repository_is_fully_classified() -> None:
    assert test_tiers.main(["--check"]) == 0


def test_collect_assigns_each_tracked_test_once() -> None:
    tiers = test_tiers.collect(REPO)
    files = [path for paths in tiers.values() for path in paths]
    assert len(files) == len(set(files))
    assert len(files) == len(test_tiers.tracked_tests(REPO))
    assert tiers["fast"]
    assert tiers["browser"] and tiers["contract"] and tiers["unit"]

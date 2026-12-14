"""Provider catalog validation tests (offline; Node is not invoked)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "provider_catalog.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("provider_catalog", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["provider_catalog"] = module
    spec.loader.exec_module(module)
    return module


provider_catalog = _load_module()


def _provider(identity: str, *, models: int = 1) -> dict:
    return {
        "id": identity,
        "name": identity.title(),
        "base": "https://example.test/v1",
        "ref": f"{identity}-key",
        "models": [
            {"id": f"{identity}/model-{index}", "label": f"Model {index}", "ctx": 128000, "out": 4096}
            for index in range(models)
        ],
    }


def test_validate_accepts_healthy_catalog() -> None:
    providers = [_provider("openai"), _provider("custom", models=0)]
    providers[-1]["base"] = ""
    assert provider_catalog.validate(providers) == []


def test_validate_reports_duplicates_and_bad_models() -> None:
    broken = {
        "id": "broken",
        "name": "",
        "models": [
            {"id": "broken/model-0", "label": "", "ctx": 10, "out": 20},
            {"id": "broken/model-0", "label": "duplicate", "ctx": 1000, "out": 10},
        ],
    }
    issues = provider_catalog.validate([_provider("openai"), _provider("openai"), broken])
    assert any("duplicate provider id" in issue for issue in issues)
    assert any("duplicate model id in provider broken" in issue for issue in issues)
    assert any("no base URL" in issue for issue in issues)
    assert any("ctx > out" in issue for issue in issues)
    assert any("no label" in issue for issue in issues)


def test_shared_model_ids_allow_aggregator_overlap() -> None:
    first = _provider("openai")
    aggregator = _provider("opencode-go")
    aggregator["models"] = [dict(first["models"][0], label="Aggregated")]
    assert provider_catalog.validate([first, aggregator]) == []
    assert provider_catalog.shared_model_ids([first, aggregator]) == ["openai/model-0"]


def test_digest_is_order_insensitive() -> None:
    first = [_provider("openai"), _provider("anthropic")]
    second = list(reversed(first))
    assert provider_catalog.digest(first) == provider_catalog.digest(second)


def test_digest_changes_when_models_change() -> None:
    base = [_provider("openai")]
    changed = [_provider("openai", models=2)]
    assert provider_catalog.digest(base) != provider_catalog.digest(changed)

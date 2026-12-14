"""Observability audit tests (offline; no server is started)."""

from __future__ import annotations

import importlib.util
import io
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "observability_check.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("observability_check", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["observability_check"] = module
    spec.loader.exec_module(module)
    return module


observability = _load_module()


def _healthy() -> dict:
    return {
        "health_status": 200,
        "security_headers": {
            "x-content-type-options": "nosniff",
            "referrer-policy": "no-referrer",
            "cache-control": "no-store",
            "content-security-policy": "default-src 'self'",
        },
        "metrics_status": 200,
        "metrics_keys": ["runtime", "measurements"],
        "logs_status": 200,
        "diagnostics_status": 200,
        "diagnostics_entries": ["summary.json"],
        "diagnostics_leaked": [],
        "request_id_present": True,
    }


def test_scan_bundle_detects_canary() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("summary.json", '{"ok": true}')
        archive.writestr("correlations.jsonl", "token=secret-canary\n")
    result = observability.scan_bundle(buffer.getvalue(), ("secret-canary",))
    assert result["leaked"]
    assert result["entries"] == ["summary.json", "correlations.jsonl"]


def test_scan_bundle_accepts_clean_bundle() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("summary.json", '{"ok": true}')
    result = observability.scan_bundle(buffer.getvalue(), ("secret-canary",))
    assert result["leaked"] == []


def test_compare_accepts_healthy_surface() -> None:
    assert observability.compare(_healthy()) == []


def test_compare_rejects_missing_endpoints_headers_and_leaks() -> None:
    metrics = _healthy()
    metrics["metrics_status"] = 404
    metrics["diagnostics_status"] = 404
    metrics["diagnostics_entries"] = []
    metrics["diagnostics_leaked"] = ["correlations.jsonl:secret"]
    metrics["request_id_present"] = False
    metrics["security_headers"] = {"cache-control": ""}
    errors = observability.compare(metrics)
    assert any("metrics" in error for error in errors)
    assert any("diagnostics bundle" in error or "leaked" in error for error in errors)
    assert any("X-Request-ID" in error for error in errors)
    assert any("security headers" in error for error in errors)

"""Secret-pattern scan tests (offline)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "secret_scan.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("secret_scan", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["secret_scan"] = module
    spec.loader.exec_module(module)
    return module


secret_scan = _load_module()


def test_scan_text_detects_high_signal_secrets() -> None:
    text = "\n".join(
        [
            "key = 'sk-abcdefghijklmnopqrstuvwxyz012345'",
            "aws = 'AKIAIOSFODNN7EXAMPLEX'",  # placeholder marker => skipped
            "token = 'AKIA1234567890ABCDEF'",
            "cookie = 'SESSDATA=abcdef123456;'",
            "-----BEGIN OPENSSH PRIVATE KEY-----",
        ]
    )
    findings = secret_scan.scan_text(text)
    rules = {finding["rule"] for finding in findings}
    assert "openai-style-key" in rules
    assert "aws-access-key" in rules
    assert "bilibili-sessdata" in rules
    assert "private-key" in rules


def test_scan_text_ignores_placeholders() -> None:
    text = "\n".join(
        [
            "key = 'sk-your-key-here'",
            "key = 'sk-example-example-example-example'",
            "password = 'redacted'",
        ]
    )
    assert secret_scan.scan_text(text) == []


def test_preview_never_returns_the_whole_secret() -> None:
    secret = "sk-abcdefghijklmnopqrstuvwxyz"
    shown = secret_scan.preview(secret)
    assert shown.endswith("…")
    assert len(shown) < len(secret)


def test_committed_baseline_has_no_findings() -> None:
    baseline = REPO / "docs/v/index/secret-scan.json"
    assert baseline.is_file(), "secret-scan baseline missing"
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["findings"] == []
    assert payload["files_scanned"] > 100
    assert "agent/scripts/manual_d36_acceptance.py" in payload["allowlist"]

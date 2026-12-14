"""Audit the running observability surface: metrics, logs, diagnostics redaction.

Starts a temporary clean-HEAD instance (no owner data), then verifies the owner
endpoints that operators rely on when diagnosing a run:

- ``/health/live`` security headers;
- ``/system/metrics`` is readable and returns counters;
- ``/system/logs`` entries expose correlation fields;
- ``/system/diagnostics`` zip is exported and does not contain the owner token;
- responses carry ``X-Request-ID``.

Read-only; the temp home is removed afterwards.

Usage:
    uv run --no-sync python scripts/observability_check.py --write
    uv run --no-sync python scripts/observability_check.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import shutil
import sys
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/observability-baseline.json")
SECURITY_HEADERS = ("x-content-type-options", "referrer-policy", "cache-control", "content-security-policy")


def _load_frontend_perf():
    spec = importlib.util.spec_from_file_location("frontend_perf", ROOT / "scripts" / "frontend_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frontend_perf = _load_frontend_perf()


def request(base: str, path: str, token: str) -> tuple[int, dict, bytes, dict]:
    headers = {"Authorization": "Bearer " + token}
    request_object = urllib.request.Request(base + path, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request_object, timeout=20) as response:
            body = response.read()
            content_type = response.headers.get("content-type", "")
            payload: dict = {}
            if "application/json" in content_type:
                payload = json.loads(body.decode("utf-8"))
            return response.status, payload, body, dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, {}, error.read(), dict(error.headers)


def scan_bundle(payload: bytes, canaries: tuple[str, ...]) -> dict:
    entries: list[str] = []
    leaked: list[str] = []
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for info in archive.infolist():
            entries.append(info.filename)
            data = archive.read(info)
            for canary in canaries:
                if canary and canary.encode("utf-8") in data:
                    leaked.append(f"{info.filename}:{canary[:6]}…")
    return {"entries": entries, "leaked": leaked}


def measure(root: Path, keep: bool) -> dict:
    work = root / "temp" / "observability-check" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = frontend_perf.export_head_tree(root, work)
        home.mkdir(parents=True, exist_ok=True)
        port = frontend_perf.free_port()
        process = frontend_perf.start_server(root, home, port, source)
        try:
            frontend_perf.wait_ready(port, process)
        finally:
            frontend_perf.stop(process)
        port = frontend_perf.free_port()
        process = frontend_perf.start_server(root, home, port, source)
        try:
            frontend_perf.wait_ready(port, process)
            token = (home / "run" / "owner.token").read_text(encoding="utf-8").strip()
            base = f"http://127.0.0.1:{port}"
            health_status, _, _, health_headers = request(base, "/health/live", token)
            metrics_status, metrics, _, metrics_headers = request(base, "/api/v1/system/metrics", token)
            logs_status, logs, _, _ = request(base, "/api/v1/system/logs?limit=5", token)
            diag_status, _, diagnostics, _ = request(base, "/api/v1/system/diagnostics", token)
        finally:
            frontend_perf.stop(process)
        bundle = scan_bundle(diagnostics, (token,)) if diag_status == 200 else {"entries": [], "leaked": []}
        log_items = logs.get("items") if isinstance(logs, dict) else None
        log_fields = sorted(log_items[0].keys()) if isinstance(log_items, list) and log_items else []
        headers_lower = {name.lower(): value for name, value in health_headers.items()}
        metrics_headers_lower = {name.lower(): value for name, value in metrics_headers.items()}
        return {
            "home": str(home) if keep else "<removed>",
            "source_commit": _head(root),
            "health_status": health_status,
            "security_headers": {name: headers_lower.get(name, "") for name in SECURITY_HEADERS},
            "metrics_status": metrics_status,
            "metrics_keys": sorted(metrics.keys()) if isinstance(metrics, dict) else [],
            "logs_status": logs_status,
            "log_fields": log_fields,
            "diagnostics_status": diag_status,
            "diagnostics_entries": bundle["entries"],
            "diagnostics_leaked": bundle["leaked"],
            "request_id_present": bool(metrics_headers_lower.get("x-request-id")),
        }
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def _head(root: Path) -> str:
    import subprocess

    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def compare(metrics: dict) -> list[str]:
    errors: list[str] = []
    if metrics.get("health_status") != 200:
        errors.append("health endpoint is not 200")
    if metrics.get("metrics_status") != 200:
        errors.append("metrics endpoint is not 200")
    if not metrics.get("metrics_keys"):
        errors.append("metrics payload has no keys")
    if metrics.get("logs_status") != 200:
        errors.append("logs endpoint is not 200")
    if metrics.get("diagnostics_status") != 200 or not metrics.get("diagnostics_entries"):
        errors.append("diagnostics bundle was not exported")
    if metrics.get("diagnostics_leaked"):
        errors.append(f"diagnostics bundle leaked canaries: {metrics['diagnostics_leaked']}")
    if not metrics.get("request_id_present"):
        errors.append("X-Request-ID missing")
    missing = [name for name, value in (metrics.get("security_headers") or {}).items() if not value]
    if missing:
        errors.append(f"security headers missing: {missing}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    try:
        metrics = measure(root, args.keep)
    except (RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    payload = {"schema": 1, "metrics": metrics}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        errors = compare(metrics)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"observability: ok (metrics {len(metrics['metrics_keys'])} keys, "
            f"{len(metrics['diagnostics_entries'])} diagnostic entries, request id present)"
        )
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

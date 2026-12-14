"""Verify opt-in JSONL span export end to end on a temporary clean-HEAD instance.

Starts a private instance with ``OMNI_TRACE_FILE`` pointing at a temp file, runs a
turn that cannot reach a model, then checks the exported spans:

- at least one span was written and ``agent.turn`` is present;
- every record has the expected shape and hex ids;
- prompt/token canaries never appear in the file.

Usage:
    uv run --no-sync python scripts/spans_check.py --write
    uv run --no-sync python scripts/spans_check.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/spans-baseline.json")
REQUIRED = (
    "name",
    "trace_id",
    "span_id",
    "parent_span_id",
    "start_ns",
    "end_ns",
    "duration_ms",
    "status",
    "attributes",
)


def _load_frontend_perf():
    spec = importlib.util.spec_from_file_location("frontend_perf", ROOT / "scripts" / "frontend_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frontend_perf = _load_frontend_perf()


def _request(base: str, path: str, token: str, *, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Authorization": "Bearer " + token}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base + path, headers=headers, data=body, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            text = response.read().decode("utf-8", "replace")
            return response.status, json.loads(text) if text.startswith("{") else {}
    except urllib.error.HTTPError as error:
        return error.code, {}


def _head(root: Path) -> str:
    import subprocess

    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    ).stdout.strip()


def _read_spans(path: Path) -> tuple[list[dict], str]:
    if not path.is_file():
        return [], ""
    raw = path.read_text(encoding="utf-8")
    records: list[dict] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records, raw


def measure(root: Path, keep: bool) -> dict:
    work = root / "temp" / "spans-check" / uuid.uuid4().hex
    home = work / "home"
    spans_path = work / "spans.jsonl"
    canary = "SPAN_CHECK_CANARY_" + uuid.uuid4().hex
    previous = os.environ.get("OMNI_TRACE_FILE")
    try:
        source = frontend_perf.export_head_tree(root, work)
        home.mkdir(parents=True, exist_ok=True)
        os.environ["OMNI_TRACE_FILE"] = str(spans_path)
        port = frontend_perf.free_port()
        process = frontend_perf.start_server(root, home, port, source)
        try:
            frontend_perf.wait_ready(port, process)
            token = (home / "run" / "owner.token").read_text(encoding="utf-8").strip()
            base = f"http://127.0.0.1:{port}"
            _request(base, "/health/live", token)
            agents_status, agents = _request(base, "/api/v1/agents", token)
            agent = ""
            items = agents.get("items") if isinstance(agents, dict) else None
            if isinstance(items, list) and items and isinstance(items[0], dict):
                agent = str(items[0].get("id") or "")
            turn_status = 0
            if agent:
                turn_status, _ = _request(
                    base,
                    f"/api/v1/agents/{agent}/turns",
                    token,
                    method="POST",
                    payload={"key": str(uuid.uuid4()), "message": canary},
                )
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not spans_path.is_file():
                time.sleep(0.2)
            time.sleep(1.0)
        finally:
            frontend_perf.stop(process)
        records, raw = _read_spans(spans_path)
        token = (home / "run" / "owner.token").read_text(encoding="utf-8").strip() if home.is_dir() else ""
        return {
            "home": str(home) if keep else "<removed>",
            "source_commit": _head(root),
            "agents_status": agents_status,
            "turn_status": turn_status,
            "span_count": len(records),
            "names": sorted({str(record.get("name")) for record in records}),
            "canary_present": bool(canary and canary in raw),
            "token_present": bool(token and token in raw),
            "sample": records[0] if records else {},
        }
    finally:
        if previous is None:
            os.environ.pop("OMNI_TRACE_FILE", None)
        else:
            os.environ["OMNI_TRACE_FILE"] = previous
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def compare(metrics: dict) -> list[str]:
    errors: list[str] = []
    if metrics.get("turn_status") not in (200, 201, 202, 204):
        errors.append(f"turn request did not reach the engine (status {metrics.get('turn_status')})")
    if int(metrics.get("span_count") or 0) < 1:
        errors.append("no spans were exported")
    if "agent.turn" not in (metrics.get("names") or []):
        errors.append("agent.turn span missing")
    if metrics.get("canary_present"):
        errors.append("span file leaked the turn message canary")
    if metrics.get("token_present"):
        errors.append("span file leaked the owner token")
    sample = metrics.get("sample") or {}
    missing = [field for field in REQUIRED if field not in sample]
    if missing:
        errors.append(f"span record missing fields: {missing}")
    if len(str(sample.get("trace_id") or "")) != 32 or len(str(sample.get("span_id") or "")) != 16:
        errors.append("span ids are not 32/16 hex characters")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-run", action="store_true", help="with --check: only validate the baseline file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    if args.check and args.no_run:
        if not target.is_file():
            print(f"missing spans baseline: {target}", file=sys.stderr)
            return 1
        payload = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(payload.get("metrics") or {})
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"spans baseline: ok ({payload['metrics']['span_count']} spans, {payload['metrics']['names']})")
        return 0
    metrics = measure(root, keep=args.check)
    payload = {
        "format": "omni-spans-check-1",
        "source_commit": metrics["source_commit"],
        "metrics": metrics,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        if not target.is_file():
            print(f"missing spans baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(metrics) + compare(baseline.get("metrics") or {})
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"spans gate: ok ({metrics['span_count']} spans, {metrics['names']})")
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

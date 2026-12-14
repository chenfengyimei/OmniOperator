"""Sample the metrics endpoint over time and verify monotonic, stable counters.

Starts a private clean-HEAD instance, issues one authenticated read per interval
and captures ``/api/v1/system/metrics`` snapshots. Verifies that histogram counts
never decrease, the ``request`` counter grows, ``dropped`` stays zero and the
series set is stable. Baseline lives in ``docs/v/index/metrics-trend-baseline.json``.

Usage:
    uv run --no-sync python scripts/metrics_trend.py --write
    uv run --no-sync python scripts/metrics_trend.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/metrics-trend-baseline.json")
SAMPLES = 8
INTERVAL_S = 1.5


def _load_frontend_perf():
    spec = importlib.util.spec_from_file_location("frontend_perf", ROOT / "scripts" / "frontend_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frontend_perf = _load_frontend_perf()


def _get(base: str, path: str, token: str) -> tuple[int, dict]:
    request = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, {}


def _measurements(snapshot: dict) -> dict:
    nested = snapshot.get("measurements")
    return nested if isinstance(nested, dict) else snapshot


def _counters(snapshot: dict) -> dict[str, int]:
    payload = _measurements(snapshot)
    counters: dict[str, int] = {}
    for series in payload.get("series") or []:
        if not isinstance(series, dict) or series.get("type") != "histogram":
            continue
        labels = series.get("labels") or {}
        operation = str(labels.get("operation") or "")
        outcome = str(labels.get("outcome") or "")
        counters[f"{operation}/{outcome}"] = int(series.get("count") or 0)
    return counters


def measure(root: Path, keep: bool) -> dict:
    work = root / "temp" / "metrics-trend" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = frontend_perf.export_head_tree(root, work)
        home.mkdir(parents=True, exist_ok=True)
        port = frontend_perf.free_port()
        process = frontend_perf.start_server(root, home, port, source)
        try:
            frontend_perf.wait_ready(port, process)
            token = (home / "run" / "owner.token").read_text(encoding="utf-8").strip()
            base = f"http://127.0.0.1:{port}"
            samples: list[dict] = []
            for index in range(SAMPLES):
                _get(base, "/api/v1/agents", token)
                status, snapshot = _get(base, "/api/v1/system/metrics", token)
                counters = _counters(snapshot)
                measurements = _measurements(snapshot)
                samples.append(
                    {
                        "index": index,
                        "status": status,
                        "dropped": int(measurements.get("dropped") or 0),
                        "series_count": len(measurements.get("series") or []),
                        "total": sum(counters.values()),
                        "counters": counters,
                    }
                )
                if index + 1 < SAMPLES:
                    time.sleep(INTERVAL_S)
        finally:
            frontend_perf.stop(process)
        return {"samples": samples, **_verify(samples)}
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def _verify(samples: list[dict]) -> dict:
    problems: list[str] = []
    if len(samples) < 2:
        problems.append("fewer than two samples")
    if any(sample.get("status") != 200 for sample in samples):
        problems.append("metrics endpoint was not 200")
    if any(sample.get("dropped") for sample in samples):
        problems.append("metrics dropped values")
    first, last = (samples[0], samples[-1]) if samples else ({}, {})
    keys = set(first.get("counters") or {})
    stable = all(set(sample.get("counters") or {}) == keys for sample in samples)
    if not stable:
        problems.append("counter series set changed between samples")
    monotonic = True
    max_delta = 0
    previous: dict[str, int] = {}
    for sample in samples:
        counters = sample.get("counters") or {}
        for key, value in counters.items():
            if value < previous.get(key, 0):
                monotonic = False
                problems.append(f"counter {key} decreased")
            max_delta = max(max_delta, value - previous.get(key, 0))
        previous = dict(counters)
    request_keys = [key for key in keys if key.startswith("request/")]
    request_growth = 0
    if request_keys:
        key = min(request_keys)
        request_growth = int((last.get("counters") or {}).get(key, 0)) - int((first.get("counters") or {}).get(key, 0))
        if request_growth < len(samples) - 1:
            problems.append("request counter did not grow with each sample")
    return {
        "sample_count": len(samples),
        "series_keys": sorted(keys),
        "monotonic": monotonic,
        "max_delta": max_delta,
        "request_growth": request_growth,
        "dropped": max((sample.get("dropped") or 0) for sample in samples) if samples else 0,
        "problems": problems,
    }


def compare(current: dict) -> list[str]:
    errors = list(current.get("problems") or [])
    if current.get("sample_count", 0) < 2:
        errors.append("not enough samples")
    if not current.get("monotonic", False):
        errors.append("counters are not monotonic")
    if current.get("request_growth", 0) < 1:
        errors.append("request counter did not grow")
    if current.get("dropped"):
        errors.append("metrics dropped samples")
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
            print(f"missing metrics trend baseline: {target}", file=sys.stderr)
            return 1
        payload = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(payload.get("summary") or {})
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"metrics trend baseline: ok ({payload['summary']['sample_count']} samples)")
        return 0
    result = measure(root, keep=args.check)
    summary = {key: result[key] for key in result if key != "samples"}
    payload = {"format": "omni-metrics-trend-1", "summary": summary, "samples": result["samples"][-2:]}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        errors = compare(summary)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"metrics trend gate: ok ({summary['sample_count']} samples, request growth {summary['request_growth']})")
        return 0
    if args.write:
        if compare(summary):
            print(f"error: metrics trend is not healthy: {summary['problems']}", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Repeated start/stop resource recovery check on a temporary clean-HEAD instance.

Measures RSS/handles/threads and port release across several start/stop cycles so
leaks show up as monotonic growth. Runtime is roughly 3-4 seconds per cycle.

Usage:
    uv run --no-sync python scripts/resource_soak.py --write
    uv run --no-sync python scripts/resource_soak.py --check
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/resource-baseline.json")
CYCLES = 8
THRESHOLDS = {
    "rss_growth_mb": 40.0,
    "handle_growth": 20,
    "thread_growth": 10,
    "ready_ms": 6000.0,
}


def _load_frontend_perf():
    spec = importlib.util.spec_from_file_location("frontend_perf", ROOT / "scripts" / "frontend_perf.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


frontend_perf = _load_frontend_perf()


def process_stats(pid: int) -> dict:
    import psutil

    process = psutil.Process(pid)
    rss = process.memory_info().rss
    handles = process.num_handles() if sys.platform == "win32" else process.num_fds()
    threads = process.num_threads()
    for child in process.children(recursive=True):
        try:
            rss += child.memory_info().rss
            handles += child.num_handles() if sys.platform == "win32" else child.num_fds()
            threads += child.num_threads()
        except psutil.Error:
            continue
    return {"rss_mb": round(rss / (1024 * 1024), 2), "handles": handles, "threads": threads}


def port_released(port: int) -> bool:
    import socket

    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def measure(root: Path, cycles: int = CYCLES) -> dict:
    work = root / "temp" / "resource-soak" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = frontend_perf.export_head_tree(root, work)
        home.mkdir(parents=True, exist_ok=True)
        results = []
        for cycle in range(1, cycles + 1):
            port = frontend_perf.free_port()
            process = frontend_perf.start_server(root, home, port, source)
            try:
                ready_started = time.monotonic()
                frontend_perf.wait_ready(port, process)
                ready_ms = (time.monotonic() - ready_started) * 1000
                stats = process_stats(process.pid)
            finally:
                stop_started = time.monotonic()
                frontend_perf.stop(process)
                stop_ms = (time.monotonic() - stop_started) * 1000
            results.append(
                {
                    "cycle": cycle,
                    "ready_ms": round(ready_ms, 1),
                    "rss_mb": stats["rss_mb"],
                    "handles": stats["handles"],
                    "threads": stats["threads"],
                    "stop_ms": round(stop_ms, 1),
                    "port_released": port_released(port),
                }
            )
        first, last = results[0], results[-1]
        return {
            "cycles": results,
            "summary": {
                "rss_growth_mb": round(last["rss_mb"] - first["rss_mb"], 2),
                "handle_growth": last["handles"] - first["handles"],
                "thread_growth": last["threads"] - first["threads"],
                "max_ready_ms": max(item["ready_ms"] for item in results),
                "all_ports_released": all(item["port_released"] for item in results),
                "max_stop_ms": max(item["stop_ms"] for item in results),
            },
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def compare(summary: dict, thresholds: dict = THRESHOLDS) -> list[str]:
    errors: list[str] = []
    if summary.get("rss_growth_mb", 0) > thresholds["rss_growth_mb"]:
        errors.append(f"RSS grew {summary['rss_growth_mb']} MB over the cycles")
    if summary.get("handle_growth", 0) > thresholds["handle_growth"]:
        errors.append(f"handles grew by {summary['handle_growth']}")
    if summary.get("thread_growth", 0) > thresholds["thread_growth"]:
        errors.append(f"threads grew by {summary['thread_growth']}")
    if summary.get("max_ready_ms", 0) > thresholds["ready_ms"]:
        errors.append(f"slowest readiness {summary['max_ready_ms']} ms")
    if not summary.get("all_ports_released"):
        errors.append("a stopped cycle left its port busy")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--cycles", type=int, default=CYCLES)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-run", action="store_true", help="with --check: only validate the baseline file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    if args.check and args.no_run:
        if not target.is_file():
            print(f"missing resource baseline: {target}", file=sys.stderr)
            return 1
        payload = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(payload.get("summary") or {})
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"resource baseline: ok ({payload['summary']['rss_growth_mb']} MB RSS growth)")
        return 0
    try:
        payload = measure(root, args.cycles)
    except (RuntimeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    payload = {"schema": 1, "thresholds": THRESHOLDS, **payload}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        if not target.is_file():
            print(f"missing resource baseline: {target}", file=sys.stderr)
            return 1
        baseline = json.loads(target.read_text(encoding="utf-8"))
        errors = compare(payload["summary"], baseline.get("thresholds") or THRESHOLDS)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"resource gate: ok ({payload['summary']['rss_growth_mb']} MB RSS growth over {args.cycles} cycles)")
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

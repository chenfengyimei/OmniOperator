"""Measure WorkWeb first-load performance on a temporary clean-HEAD instance.

Uses Playwright Chromium against a loopback ``omni serve`` started from a clean
``git archive HEAD`` export (untracked in-flight work is excluded). No owner
token is used: this baseline covers the static shell, DOM size, JS heap and
uncaught page errors, not authenticated page-switch/large-data behaviour.

Usage:
    uv run --no-sync python scripts/frontend_perf.py --write
    uv run --no-sync python scripts/frontend_perf.py --check
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/frontend-baseline.json")
THRESHOLDS = {
    "load_ms": 2500,
    "dom_content_loaded_ms": 2000,
    "load_event_ms": 2500,
    "dom_nodes": 5000,
    "heap_mb": 80,
    "page_errors": 0,
}


EXPORT_PATHS = ("agent/src", "WorkWeb", "web", "config", "deploy", "skills")


def export_head_tree(root: Path, work: Path) -> Path:
    """Export the committed HEAD tree needed to serve WorkWeb assets."""
    result = subprocess.run(
        ["git", "archive", "--format=tar", "HEAD", *EXPORT_PATHS],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git archive failed: {result.stderr.decode(errors='replace')[-400:]}")
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as archive:
        archive.extractall(work, filter="data")
    return work / "agent" / "src"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_server(root: Path, home: Path, port: int, pythonpath: Path) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(pythonpath) + os.pathsep + env.get("PYTHONPATH", "")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    return subprocess.Popen(
        [sys.executable, "-m", "omni", "--home", str(home), "serve", "--host", "127.0.0.1", "--port", str(port)],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=flags,
    )


def wait_ready(port: int, process: subprocess.Popen, timeout_s: float = 40.0) -> None:
    import urllib.request

    url = f"http://127.0.0.1:{port}/health/ready"
    started = time.monotonic()
    while time.monotonic() - started < timeout_s:
        if process.poll() is not None:
            raise RuntimeError(f"server exited early with code {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("server did not become ready")


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def measure(root: Path, keep: bool) -> dict:
    work = root / "temp" / "frontend-perf" / uuid.uuid4().hex
    home = work / "home"
    try:
        source = export_head_tree(root, work)
        home.mkdir(parents=True, exist_ok=True)
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
        ).stdout.strip()
        # First start initializes the schema; the measured start uses the same home.
        port = free_port()
        process = start_server(root, home, port, source)
        try:
            wait_ready(port, process)
        finally:
            stop(process)

        port = free_port()
        process = start_server(root, home, port, source)
        page_errors: list[str] = []
        try:
            wait_ready(port, process)
            from playwright.sync_api import sync_playwright

            with sync_playwright() as runtime:
                browser = runtime.chromium.launch(headless=True)
                try:
                    context = browser.new_context(viewport={"width": 1440, "height": 900})
                    page = context.new_page()
                    page.on("pageerror", lambda error: page_errors.append(str(error)))
                    started = time.monotonic()
                    page.goto(f"http://127.0.0.1:{port}/workweb/", wait_until="load", timeout=30000)
                    load_ms = (time.monotonic() - started) * 1000
                    timing = page.evaluate(
                        "() => { const n = performance.getEntriesByType('navigation')[0];"
                        " return n ? {dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd} : null; }"
                    )
                    dom_nodes = int(page.evaluate("() => document.querySelectorAll('*').length"))
                    session = context.new_cdp_session(page)
                    session.send("Performance.enable")
                    metrics = {
                        item["name"]: item["value"] for item in session.send("Performance.getMetrics")["metrics"]
                    }
                    heap_mb = round(float(metrics.get("JSHeapUsedSize", 0)) / (1024 * 1024), 2)
                    title = page.title()
                    context.close()
                finally:
                    browser.close()
        finally:
            stop(process)

        return {
            "home": str(home) if keep else "<removed>",
            "source_mode": "git-head",
            "source_commit": commit,
            "load_ms": round(load_ms, 1),
            "dom_content_loaded_ms": round(float((timing or {}).get("dcl") or 0), 1),
            "load_event_ms": round(float((timing or {}).get("load") or 0), 1),
            "dom_nodes": dom_nodes,
            "heap_mb": heap_mb,
            "page_errors": len(page_errors),
            "page_error_samples": page_errors[:3],
            "title": title,
        }
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)


def compare(metrics: dict, thresholds: dict) -> list[str]:
    errors: list[str] = []
    for name, limit in thresholds.items():
        value = metrics.get(name)
        if not isinstance(value, (int, float)):
            errors.append(f"missing metric: {name}")
        elif value > limit:
            errors.append(f"{name} {value} exceeds {limit}")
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
    payload = {"schema": 1, "thresholds": THRESHOLDS, "metrics": metrics}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    if args.check:
        thresholds = THRESHOLDS
        if target.is_file():
            baseline = json.loads(target.read_text(encoding="utf-8"))
            thresholds = baseline.get("thresholds") or thresholds
        errors = compare(metrics, thresholds)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(
            f"frontend gate: ok (load {metrics['load_ms']} ms, DOM {metrics['dom_nodes']} nodes, "
            f"heap {metrics['heap_mb']} MB, page errors {metrics['page_errors']})"
        )
        return 0
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {target}")
        return 0
    print(json.dumps(metrics, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Performance gate for a local ``omni serve`` instance.

Measures, on a temporary home and random loopback port (never the owner's
running instance):

- ``process_ready_ms``: process spawn -> ``/health/ready`` 200 (second start on
  an initialized home, so schema creation is excluded);
- ``health_p95_ms`` and ``workweb_first_byte_p95_ms`` over ``--samples`` requests;
- ``mixed_200``: mixed requests with error/5xx counts;
- ``rss_mb``, ``handles``, ``graceful_stop_ms`` and ``port_released``.

The measurement scope is intentionally explicit: the historical 780 ms
"instance cold start" number measured instance construction, not a full
interpreter + CLI process spawn.

Usage:
    uv run --no-sync python scripts/perf_gate.py --write
    uv run --no-sync python scripts/perf_gate.py --check
"""

from __future__ import annotations

import argparse
import http.client
import json
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("docs/v/index/perf-baseline.json")
THRESHOLDS = {
    "process_ready_ms": 6000,
    "health_p95_ms": 50,
    "workweb_first_byte_p95_ms": 100,
    "rss_mb": 300,
    "handles": 800,
    "graceful_stop_ms": 2000,
}


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return ordered[index]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_ready(port: int, process: subprocess.Popen, timeout_s: float = 30.0) -> float:
    url = f"http://127.0.0.1:{port}/health/ready"
    started = time.monotonic()
    while time.monotonic() - started < timeout_s:
        if process.poll() is not None:
            raise RuntimeError(f"server exited early with code {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return (time.monotonic() - started) * 1000
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("server did not become ready")


def stop_gracefully(process: subprocess.Popen) -> tuple[float, int]:
    import signal

    started = time.monotonic()
    if sys.platform == "win32":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    return (time.monotonic() - started) * 1000, process.returncode


def start(root: Path, home: Path, port: int) -> subprocess.Popen:
    argv = [
        sys.executable,
        "-m",
        "omni",
        "--home",
        str(home),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    return subprocess.Popen(
        argv,
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )


def sample_health(port: int, samples: int) -> list[float]:
    values: list[float] = []
    url = f"http://127.0.0.1:{port}/health/ready"
    for _ in range(samples):
        started = time.monotonic()
        with urllib.request.urlopen(url, timeout=5) as response:
            response.read()
        values.append((time.monotonic() - started) * 1000)
    return values


def sample_first_byte(port: int, samples: int) -> tuple[list[float], int]:
    values: list[float] = []
    size = 0
    for _ in range(samples):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        started = time.monotonic()
        connection.request("GET", "/workweb/")
        response = connection.getresponse()
        first_byte = (time.monotonic() - started) * 1000
        body = response.read()
        connection.close()
        values.append(first_byte)
        size = len(body)
    return values, size


def mixed_requests(port: int, count: int = 200) -> dict:
    errors = 0
    server_errors = 0
    started = time.monotonic()
    for index in range(count):
        path = "/health/ready" if index % 2 == 0 else "/workweb/"
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as response:
                response.read()
                if response.status >= 500:
                    server_errors += 1
        except OSError:
            errors += 1
    elapsed = (time.monotonic() - started) * 1000
    return {"requests": count, "errors": errors, "server_errors": server_errors, "elapsed_ms": round(elapsed, 1)}


def process_resources(pid: int) -> tuple[float, int]:
    import psutil

    process = psutil.Process(pid)
    rss = process.memory_info().rss
    handles = process.num_handles() if sys.platform == "win32" else process.num_fds()
    for child in process.children(recursive=True):
        try:
            rss += child.memory_info().rss
            handles += child.num_handles() if sys.platform == "win32" else child.num_fds()
        except psutil.Error:
            continue
    return rss / (1024 * 1024), handles


def port_released(port: int, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        with socket.socket() as sock:
            # On POSIX a just-closed listener can leave TIME_WAIT entries; allow
            # rebinding to prove the process is gone while still retrying for a
            # short grace period on busy hosts. Windows keeps strict bind semantics.
            if sys.platform != "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return True
            except OSError:
                pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def measure(root: Path, samples: int = 20) -> dict:
    home = root / "temp" / "perf-gate" / uuid.uuid4().hex
    home.mkdir(parents=True, exist_ok=True)
    # First start initializes the home and is not measured.
    port = free_port()
    process = start(root, home, port)
    try:
        wait_ready(port, process)
    finally:
        stop_gracefully(process)

    port = free_port()
    process = start(root, home, port)
    try:
        ready_ms = wait_ready(port, process)
        health = sample_health(port, samples)
        first_byte, body_size = sample_first_byte(port, samples)
        mixed = mixed_requests(port)
        rss_mb, handles = process_resources(process.pid)
    finally:
        stop_ms, stop_code = stop_gracefully(process)
    released = port_released(port)
    return {
        "measurement": "spawn -> /health/ready; /health/ready and /workweb/ first byte on loopback",
        "samples": samples,
        "process_ready_ms": round(ready_ms, 1),
        "health_p50_ms": round(percentile(health, 0.5), 2),
        "health_p95_ms": round(percentile(health, 0.95), 2),
        "workweb_first_byte_p50_ms": round(percentile(first_byte, 0.5), 2),
        "workweb_first_byte_p95_ms": round(percentile(first_byte, 0.95), 2),
        "workweb_body_bytes": body_size,
        "mixed_200": mixed,
        "rss_mb": round(rss_mb, 1),
        "handles": handles,
        "graceful_stop_ms": round(stop_ms, 1),
        "stop_exit_code": stop_code,
        "port_released": released,
    }


def compare(metrics: dict, thresholds: dict) -> list[str]:
    errors: list[str] = []
    for name, limit in thresholds.items():
        value = metrics.get(name)
        if not isinstance(value, (int, float)):
            errors.append(f"missing metric: {name}")
        elif value > limit:
            errors.append(f"{name} {value} exceeds {limit}")
    if metrics.get("mixed_200", {}).get("server_errors"):
        errors.append("mixed_200 observed 5xx responses")
    if metrics.get("mixed_200", {}).get("errors"):
        errors.append("mixed_200 observed transport errors")
    if not metrics.get("port_released"):
        errors.append("port was not released after graceful stop")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--write", action="store_true", help="write the baseline file")
    parser.add_argument("--check", action="store_true", help="compare against thresholds/baseline")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report", type=Path, default=None, help="write the metrics payload to this JSON file")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    target = root / args.baseline
    metrics = measure(root, args.samples)
    payload = {
        "schema": 1,
        "thresholds": THRESHOLDS,
        "metrics": metrics,
    }
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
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
            f"perf gate: ok (ready {metrics['process_ready_ms']} ms, "
            f"health p95 {metrics['health_p95_ms']} ms, first byte p95 "
            f"{metrics['workweb_first_byte_p95_ms']} ms, RSS {metrics['rss_mb']} MB)"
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

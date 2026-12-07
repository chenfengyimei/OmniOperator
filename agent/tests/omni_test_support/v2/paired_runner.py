"""Loopback paired-runner fixtures: a real executor subprocess and a lossy transport wrapper."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

import httpx

from omni.adapters.paired_runner.transport import HttpPairedRunnerTransport
from omni.application.ports import Record

SECRET_CANARY = "paired-runner-secret-canary-0123456789"
MACHINE_ID = "tower-1"


def git(repo: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments], cwd=repo, check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return completed.stdout.strip()


def make_repo(root: Path, name: str = "repo") -> tuple[Path, str]:
    """A real Git repository with one committed file; returns its root and HEAD."""
    repo = root / name
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "paired-runner@example.invalid")
    git(repo, "config", "user.name", "Paired Runner")
    # The executor compares with a fixed offline Git configuration; pin the fixture the
    # same way so no global autocrlf setting can make a clean file look modified.
    git(repo, "config", "core.autocrlf", "false")
    (repo / "README.md").write_bytes(b"initial\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "initial")
    return repo, git(repo, "rev-parse", "HEAD")


class LoopbackExecutor:
    """Start the real executor process on 127.0.0.1 and expose its loopback origin."""

    def __init__(
        self,
        root: Path,
        repo: Path,
        *,
        secret: str = SECRET_CANARY,
        machine_id: str = MACHINE_ID,
        name: str = "Tower",
        operations: list[str] | None = None,
    ) -> None:
        self.root = root
        self.repo = repo
        self.machine_id = machine_id
        self.secret = secret
        self.run_dir = root / f"runner-{machine_id}"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.secret_file = self.run_dir / "pairing.secret"
        self.secret_file.write_text(secret, encoding="utf-8")
        self.port_file = self.run_dir / "port.json"
        self.store = self.run_dir / "runner.db"
        self.config_file = self.run_dir / "config.json"
        self._process: subprocess.Popen[bytes] | None = None
        self.port = 0
        self.config_file.write_text(
            json.dumps(
                {
                    "machine_id": machine_id,
                    "name": name,
                    "host": "127.0.0.1",
                    "port": 0,
                    "port_file": str(self.port_file),
                    "store": str(self.store),
                    "secret_file": str(self.secret_file),
                    "repos": {
                        "demo": {
                            "path": str(repo),
                            "operations": operations or ["repo_status", "repo_check", "repo_diff", "repo_apply_patch"],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, timeout_s: float = 30.0) -> str:
        self.port_file.unlink(missing_ok=True)
        environment = dict(os.environ)
        self._process = subprocess.Popen(
            [sys.executable, "-m", "omni.adapters.paired_runner.executor", "--config", str(self.config_file)],
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise AssertionError(f"executor exited with {self._process.returncode}")
            if self.port_file.exists():
                try:
                    self.port = int(json.loads(self.port_file.read_text(encoding="utf-8"))["port"])
                except (ValueError, KeyError):
                    time.sleep(0.02)
                    continue
                self.wait_ready()
                return self.endpoint
            time.sleep(0.02)
        raise AssertionError("executor did not publish its loopback port")

    def wait_ready(self, timeout_s: float = 20.0) -> Record:
        deadline = time.monotonic() + timeout_s
        last: Record = {}
        while time.monotonic() < deadline:
            try:
                with httpx.Client(timeout=2.0, trust_env=False) as client:
                    response = client.get(self.endpoint + "/v1/health")
                if response.status_code == 200:
                    return dict(response.json())
                last = {"status": response.status_code}
            except (httpx.HTTPError, OSError) as exc:
                last = {"error": type(exc).__name__}
            time.sleep(0.03)
        raise AssertionError(f"executor never became ready: {last}")

    def health(self) -> Record:
        with httpx.Client(timeout=5.0, trust_env=False) as client:
            return dict(client.get(self.endpoint + "/v1/health").json())

    def post(self, path: str, body: Mapping[str, object], *, timeout_s: float = 60.0) -> tuple[int, Record]:
        with httpx.Client(timeout=timeout_s, trust_env=False) as client:
            response = client.post(self.endpoint + path, json=dict(body))
        try:
            payload = dict(response.json())
        except ValueError:
            payload = {}
        return response.status_code, payload

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=10)
        self._process = None

    def restart(self) -> str:
        self.stop()
        return self.start()

    def write_secret(self, secret: str) -> None:
        self.secret = secret
        self.secret_file.write_text(secret, encoding="utf-8")

    def kill(self) -> None:
        self.stop()


class LossyTransport:
    """Wrap a real transport and drop dispatch responses to simulate a lost connection.

    ``mode="after"`` lets the executor receive and process the envelope before the
    response is lost (the effect is unknown to the control); ``mode="before"`` fails
    before the executor sees it (the effect is provably absent). Only the matching
    number of dispatch requests is dropped; status, pairing and notices pass through.
    """

    def __init__(
        self,
        inner: HttpPairedRunnerTransport,
        *,
        mode: str = "after",
        drops: int = 1,
        status_drops: int = 0,
    ) -> None:
        if mode not in {"before", "after"}:
            raise ValueError("mode must be before or after")
        self.inner = inner
        self.mode = mode
        self.drops = drops
        self.status_drops = status_drops
        self.dispatches: list[Record] = []
        self.status_queries: list[Record] = []

    async def request(
        self, url: str, body: Record, headers: Mapping[str, str], *, timeout_s: float
    ) -> tuple[int, Record]:
        if url.endswith("/v1/dispatch"):
            self.dispatches.append(dict(body))
            if self.drops > 0:
                self.drops -= 1
                if self.mode == "after":
                    await self.inner.request(url, body, headers, timeout_s=timeout_s)
                raise TimeoutError("simulated paired connection loss")
        if url.endswith("/v1/status"):
            self.status_queries.append(dict(body))
            if self.status_drops > 0:
                self.status_drops -= 1
                raise TimeoutError("simulated paired connection loss")
        return await self.inner.request(url, body, headers, timeout_s=timeout_s)

    async def close(self, timeout_s: float = 5) -> bool:
        return await self.inner.close(timeout_s)


class InMemorySecrets:
    """SecretStore injected for host-managed pairing credentials."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, reference: str) -> str | None:
        return self.values.get(reference)

    def set(self, reference: str, value: str) -> None:
        self.values[reference] = value

    def delete(self, reference: str) -> None:
        self.values.pop(reference, None)


async def wait_for(predicate, *, timeout_s: float = 20.0, interval_s: float = 0.02):
    deadline = asyncio.get_running_loop().time() + timeout_s
    while asyncio.get_running_loop().time() < deadline:
        value = predicate()
        if asyncio.iscoroutine(value):
            value = await value
        if value:
            return value
        await asyncio.sleep(interval_s)
    raise AssertionError("condition was not met before the timeout")


__all__ = [
    "git",
    "InMemorySecrets",
    "LoopbackExecutor",
    "LossyTransport",
    "make_repo",
    "MACHINE_ID",
    "SECRET_CANARY",
    "wait_for",
]

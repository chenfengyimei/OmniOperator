"""Execute registered engineering operations inside one paired executor workspace.

The executor maps a repository key to a host-configured root; no path from the model is
trusted. Commands run as argv arrays without a shell, with fixed offline Git settings and
bounded output. Each operation returns the bounded receipt pieces and artifacts the
protocol transmits by fingerprint; receipts never claim an effect the operation could not
produce (a read-only operation cannot report changed files).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

from ...domain.paired_runner import (
    MAX_ARTIFACT_TEXT,
    MAX_LOG_EXCERPT,
    OP_REPO_CHECK,
    OP_REPO_DIFF,
    OP_REPO_STATUS,
    artifact_record,
)

MAX_CAPTURE_BYTES = 1_048_576
GIT_TIMEOUT_S = 60


class OperationResult:
    def __init__(self) -> None:
        self.exit_code: int | None = None
        self.timed_out = False
        self.cancelled = False
        self.stdout = ""
        self.stderr = ""
        self.changed_files: list[str] = []
        self.patch = ""
        self.json: dict[str, object] | None = None
        self.error_code = ""

    def receipt_result(self) -> dict[str, object]:
        patch_sha256 = hashlib.sha256(self.patch.encode("utf-8")).hexdigest() if self.patch else ""
        return {
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "changed_files": list(self.changed_files),
            "patch_sha256": patch_sha256,
            "stdout_excerpt": self.stdout[:MAX_LOG_EXCERPT],
            "stderr_excerpt": self.stderr[:MAX_LOG_EXCERPT],
            "json": self.json,
        }

    def artifacts(self) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        if self.stdout:
            rows.append(artifact_record("stdout", self.stdout[:MAX_ARTIFACT_TEXT]))
        if self.stderr:
            rows.append(artifact_record("stderr", self.stderr[:MAX_ARTIFACT_TEXT]))
        if self.patch:
            rows.append(artifact_record("patch", self.patch[:MAX_ARTIFACT_TEXT]))
        return rows


def _environment() -> dict[str, str]:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_PAGER": "cat",
            "PAGER": "cat",
            "LC_ALL": "C.UTF-8",
            "LANG": "C.UTF-8",
        }
    )
    return environment


def _bounded_file(stream) -> bytes:
    stream.seek(0)
    return cast(bytes, stream.read(MAX_CAPTURE_BYTES))


def _git(root: Path, arguments: Sequence[str], *, timeout_s: float = GIT_TIMEOUT_S) -> tuple[int, bytes, bytes]:
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            ["git", "--no-pager", *arguments],
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            env=_environment(),
        )
        try:
            code = process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise
        return code, _bounded_file(stdout), _bounded_file(stderr)


def _git_text(root: Path, arguments: Sequence[str], *, timeout_s: float = GIT_TIMEOUT_S) -> tuple[int, str, str]:
    code, stdout, stderr = _git(root, arguments, timeout_s=timeout_s)
    return code, stdout.decode("utf-8", "replace"), stderr.decode("utf-8", "replace")


def _status_paths(root: Path, paths: Sequence[str] = ()) -> list[str]:
    arguments = ["status", "--porcelain=v2", "-z"]
    if paths:
        arguments.extend(["--", *paths])
    code, text, _ = _git_text(root, arguments)
    if code != 0:
        return []
    names: list[str] = []
    for item in text.split("\0"):
        if not item or item.startswith("#"):
            continue
        kind = item[0]
        if kind in ("1", "2", "u"):
            # "1 XY sub mH mI mW hH hI path" / "2 XY ... path\0orig" / "u XY ... path"
            fields = item.split(" ", 8)
            name = fields[8] if len(fields) == 9 else ""
        elif kind in ("?", "!"):
            name = item[2:]
        else:
            continue
        if name and name not in names:
            names.append(name)
    return names[:32]


def baseline(root: Path) -> dict[str, object]:
    code, head, _ = _git_text(root, ["rev-parse", "--verify", "HEAD"])
    code_branch, branch, _ = _git_text(root, ["rev-parse", "--abbrev-ref", "HEAD"])
    code_diff, diff, _ = _git(root, ["diff", "--no-color", "--no-ext-diff", "HEAD", "--"])
    fingerprint = hashlib.sha256(diff).hexdigest() if code_diff == 0 and diff else ""
    return {
        "head": head.strip() if code == 0 else "",
        "branch": branch.strip() if code_branch == 0 else "",
        "dirty": bool(_status_paths(root)),
        "diff_sha256": fingerprint,
    }


def validate_workspace(root: Path) -> None:
    """A registered repository must be a real Git work tree; the executor never guesses."""
    code, _, error = _git_text(root, ["rev-parse", "--show-toplevel"])
    if code != 0:
        raise ValueError(f"registered repository is not a Git work tree: {error.strip()[:80]}")


def _bounded_text(data: str, limit: int) -> str:
    return data if len(data) <= limit else data[:limit]


def _run_argv(root: Path, argv: Sequence[str], timeout_s: float) -> OperationResult:
    result = OperationResult()
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(
            list(argv),
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            env=_environment(),
        )
        started = time.monotonic()
        try:
            result.exit_code = process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            result.timed_out = True
            result.exit_code = None
            result.error_code = "repo_check_timeout"
        duration = time.monotonic() - started
        result.stdout = _bounded_text(_bounded_file(stdout).decode("utf-8", "replace"), MAX_ARTIFACT_TEXT)
        result.stderr = _bounded_text(_bounded_file(stderr).decode("utf-8", "replace"), MAX_ARTIFACT_TEXT)
    if result.exit_code not in (None, 0) and not result.error_code:
        result.error_code = "repo_check_failed"
    result.changed_files = _status_paths(root)
    if result.changed_files:
        code, diff, _ = _git_text(root, ["diff", "--no-color", "--no-ext-diff", "HEAD", "--"])
        if code == 0:
            result.patch = _bounded_text(diff, MAX_ARTIFACT_TEXT)
    result.json = {
        "duration_ms": int(duration * 1000),
        "argv_count": len(argv),
        "stdout_truncated": len(result.stdout) >= MAX_ARTIFACT_TEXT,
    }
    return result


def _diff_paths(root: Path, base: str, paths: Sequence[str]) -> list[str]:
    arguments = ["diff", "--name-only", "-z", base]
    if paths:
        arguments.extend(["--", *paths])
    code, text, _ = _git_text(root, arguments)
    if code != 0:
        return []
    return [name for name in text.split("\0") if name][:32]


def execute(
    root: Path, operation: str, arguments: Mapping[str, object], *, deadline_left_s: float
) -> tuple[OperationResult, dict[str, object]]:
    """Run one admitted operation; the caller builds and signs the receipt."""
    before = baseline(root)
    if operation == OP_REPO_STATUS:
        result = OperationResult()
        result.exit_code = 0
        result.json = {
            "baseline": before,
            "paths": list(cast(Sequence[str], arguments.get("paths", []))),
            "changed_files": _status_paths(root, cast(Sequence[str], arguments.get("paths", []))),
        }
        code, summary, _ = _git_text(root, ["status", "--porcelain=v2", "--branch"])
        if code == 0:
            result.stdout = _bounded_text(summary, MAX_ARTIFACT_TEXT)
        return result, before
    if operation == OP_REPO_CHECK:
        result = _run_argv(
            root,
            [str(item) for item in cast(Sequence[object], arguments["argv"])],
            min(float(cast(int, arguments["timeout_s"])), max(1.0, deadline_left_s)),
        )
        targets = [str(item) for item in cast(Sequence[object], arguments.get("check_targets", []))]
        if targets:
            result.changed_files = _status_paths(root, targets) or result.changed_files
        return result, before
    if operation == OP_REPO_DIFF:
        base = str(arguments.get("base", "HEAD"))
        paths = [str(item) for item in cast(Sequence[object], arguments.get("paths", []))]
        arguments_git = ["diff", "--no-color", "--no-ext-diff", base]
        if paths:
            arguments_git.extend(["--", *paths])
        code, patch, error = _git_text(root, arguments_git)
        result = OperationResult()
        result.exit_code = code
        result.patch = _bounded_text(patch, MAX_ARTIFACT_TEXT)
        result.stderr = _bounded_text(error, MAX_LOG_EXCERPT)
        result.changed_files = _diff_paths(root, base, paths)
        if code != 0:
            result.error_code = "repo_diff_failed"
        return result, before
    patch = str(arguments["patch"])
    expected = str(arguments.get("expected_baseline", "HEAD"))
    paths = [str(item) for item in cast(Sequence[object], arguments["paths"])]
    result = OperationResult()
    if expected != "HEAD" and before.get("head") != expected:
        result.error_code = "repo_baseline_changed"
        result.stderr = "The repository baseline moved before the patch was applied."
        return result, before
    dirty = _status_paths(root, paths)
    if dirty:
        result.error_code = "repo_working_tree_dirty"
        result.stderr = "Target paths carry uncommitted changes: " + ", ".join(dirty)
        return result, before
    check = subprocess.run(
        ["git", "--no-pager", "apply", "--check", "-"],
        cwd=root,
        check=False,
        input=patch.encode("utf-8"),
        capture_output=True,
        env=_environment(),
        timeout=GIT_TIMEOUT_S,
    )
    if check.returncode != 0:
        result.exit_code = check.returncode
        result.error_code = "repo_patch_context_mismatch"
        result.stderr = _bounded_text((check.stderr or check.stdout).decode("utf-8", "replace"), MAX_LOG_EXCERPT)
        return result, before
    apply = subprocess.run(
        ["git", "--no-pager", "apply", "-"],
        cwd=root,
        check=False,
        input=patch.encode("utf-8"),
        capture_output=True,
        env=_environment(),
        timeout=GIT_TIMEOUT_S,
    )
    result.exit_code = apply.returncode
    if apply.returncode != 0:
        result.error_code = "repo_patch_apply_failed"
        result.stderr = _bounded_text((apply.stderr or apply.stdout).decode("utf-8", "replace"), MAX_LOG_EXCERPT)
        return result, before
    result.changed_files = _status_paths(root, paths) or _diff_paths(root, "HEAD", paths)
    result.patch = _bounded_text(patch, MAX_ARTIFACT_TEXT)
    result.stdout = "Patch applied against the recorded baseline."
    return result, before


async def execute_async(
    root: Path, operation: str, arguments: Mapping[str, object], *, deadline_left_s: float
) -> tuple[OperationResult, dict[str, object]]:
    return await asyncio.to_thread(execute, root, operation, arguments, deadline_left_s=deadline_left_s)


__all__ = ["baseline", "execute", "execute_async", "OperationResult", "validate_workspace"]

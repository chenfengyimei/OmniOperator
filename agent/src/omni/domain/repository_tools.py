"""Bounded local-repository evidence for engineering tasks (DEV-02).

Pure planning/parsing helpers only: the worker adapter executes the fixed git argv in a
bounded subprocess and never lets the model choose flags. The same receipt vocabulary is
shared by the Run delivery summary (DEV-01/DEV-02.3):

* a normal working tree and a linked worktree are both registered with the same baseline
  (commit, branch/detached, uncommitted files, workspace-relative paths),
* diffs are read with deterministic configuration and bounded output,
* patch application re-checks the recorded baseline and refuses to overwrite an
  intersecting uncommitted change, listing the conflicting paths instead,
* shell receipts classify test failures, launch failures, timeouts and unknown effects.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from typing import cast

from .contracts import JSON

MAX_PATHS = 8
MAX_PATH = 400
MAX_BRANCH = 200
MAX_PATCH_CHARS = 200_000
MAX_CHANGES = 200
MAX_OUTPUT_CHARS = 256 * 1024

REPO_TOOLS = frozenset({"repo_status", "repo_diff", "repo_worktree", "repo_apply_patch"})
WRITE_REPO_TOOLS = frozenset({"repo_worktree", "repo_apply_patch"})

# Fixed git invocation: no pager, no optional locks or fsmonitor, deterministic quoting and
# no external diff/textconv helpers. Callers never supply flags.
FIXED_GIT_ARGS = (
    "--no-pager",
    "--no-optional-locks",
    "-c",
    "core.quotepath=false",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.pager=cat",
    "-c",
    "color.ui=false",
    "-c",
    "diff.external=",
    "-c",
    "diff.noprefix=false",
    "-c",
    "diff.mnemonicPrefix=false",
)
GIT_ENV = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_ASKPASS": "",
    "SSH_ASKPASS": "",
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_PAGER": "cat",
    "LC_ALL": "C",
    "LANG": "C",
}

_BASELINE = re.compile(r"[0-9a-f]{7,64}")
_BRANCH_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")
# ``HEAD``, ``HEAD~N`` or an object id; never an option and never a remote ref.
_REVISION = re.compile(r"(?:HEAD(?:~[1-9][0-9]?)?|[0-9a-f]{7,64})(?:\^\{commit\})?")
_HEX = re.compile(r"[0-9a-f]{7,64}")

# Receipt classification shared with shell check evidence (DEV-02.2).
RECEIPT_PASSED = "passed"
RECEIPT_TEST_FAILED = "test_failed"
RECEIPT_COMMAND_UNAVAILABLE = "command_unavailable"
RECEIPT_COMMAND_TIMEOUT = "command_timeout"
RECEIPT_OUTCOME_UNKNOWN = "outcome_unknown"
RECEIPT_COMMAND_FAILED = "command_failed"


def git_argv(*args: str) -> list[str]:
    """Return one fixed-configuration git invocation; callers pass only subcommand words."""
    return ["git", *FIXED_GIT_ARGS, *args]


def git_env(base: Mapping[str, str]) -> dict[str, str]:
    """Drop inherited GIT_* control variables and pin the bounded offline configuration."""
    env = {key: value for key, value in base.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_ENV)
    return env


def normalize_baseline(value: object) -> str:
    """A full/short commit id as recorded in receipts; empty string when absent."""
    text = value.strip() if isinstance(value, str) else ""
    return text if _BASELINE.fullmatch(text) else ""


def valid_revision(value: object) -> str:
    """HEAD/HEAD~N/short-or-full object id; rejects flags, refs and option injection."""
    text = value.strip() if isinstance(value, str) else ""
    return text if _REVISION.fullmatch(text) else ""


def valid_pathspec(value: object) -> str:
    """Workspace-relative git pathspec without absolute, parent, magic or control parts."""
    text = value.strip() if isinstance(value, str) else ""
    if not text or len(text) > MAX_PATH or "\x00" in text:
        return ""
    normalized = text.replace("\\", "/").rstrip("/")
    if not normalized or ":" in normalized:
        return ""
    if normalized.startswith(("/", "-", "~")) or any(part in {"", ".", ".."} for part in normalized.split("/")):
        return ""
    return normalized


def valid_branch(value: object) -> str:
    text = value.strip() if isinstance(value, str) else ""
    return text if _BRANCH_NAME.fullmatch(text) else ""


def valid_relative_target(value: object) -> str:
    """Destination for an isolated worktree: a workspace-relative path, never absolute."""
    return valid_pathspec(value)


def patch_digest(patch: str) -> str:
    return hashlib.sha256(patch.encode("utf-8")).hexdigest()


def bounded_patch(value: object) -> str | None:
    text = value if isinstance(value, str) else ""
    if not text or len(text) > MAX_PATCH_CHARS or "\x00" in text:
        return None
    return text


def command_receipt(
    *, state: str, effect: str, error_code: str = "", exit_code: object = None, timed_out: bool = False
) -> str:
    """Classify one settled action receipt for delivery evidence.

    ``test_failed`` is a dispatched check with a real non-zero exit code (a test result, not a
    broken tool); ``command_unavailable`` never started; ``command_timeout`` and
    ``outcome_unknown`` cannot be treated as success; ``passed`` means a dispatched command
    that exited 0.
    """
    if timed_out or error_code in {"command_timeout", "capability_timeout"}:
        return RECEIPT_COMMAND_TIMEOUT
    if error_code in {"command_unavailable", "invalid_capability_request", "unsupported_capability"}:
        return RECEIPT_COMMAND_UNAVAILABLE
    if state == "unknown" or effect == "unknown":
        return RECEIPT_OUTCOME_UNKNOWN
    if state in {"denied", "cancelled"}:
        return RECEIPT_COMMAND_UNAVAILABLE
    if type(exit_code) is int:
        return RECEIPT_PASSED if exit_code == 0 and state == "ok" else RECEIPT_TEST_FAILED
    if state == "ok":
        return RECEIPT_PASSED
    return RECEIPT_COMMAND_FAILED


def parse_status_porcelain(text: str) -> dict[str, JSON]:
    """Parse ``git status --porcelain=v2 --branch -z`` output into a bounded record."""
    baseline = ""
    branch = ""
    detached = False
    ahead = behind = None
    changes: list[dict[str, JSON]] = []
    for record in text.split("\x00"):
        line = record.strip("\r\n")
        if not line:
            continue
        if line.startswith("# branch.oid "):
            baseline = normalize_baseline(line[len("# branch.oid ") :])
            continue
        if line.startswith("# branch.head "):
            head = line[len("# branch.head ") :].strip()
            if head == "(detached)":
                detached = True
            else:
                branch = valid_branch(head)
            continue
        if line.startswith("# branch.ab "):
            match = re.fullmatch(r"\+(\d+) -(\d+)", line[len("# branch.ab ") :].strip())
            if match:
                ahead, behind = int(match.group(1)), int(match.group(2))
            continue
        status = ""
        path = ""
        if line.startswith("1 "):
            fields = line.split(" ", 8)
            if len(fields) == 9:
                status, path = fields[1], fields[8]
        elif line.startswith("2 "):
            fields = line.split(" ", 9)
            if len(fields) == 10:
                status, path = fields[1], fields[9]
        elif line.startswith("u "):
            fields = line.split(" ", 10)
            if len(fields) == 11:
                status, path = fields[1], fields[10]
        elif line.startswith("? "):
            status, path = "??", line[2:]
        candidate = valid_pathspec(path)
        if candidate:
            changes.append({"status": status or "?", "path": candidate})
        if len(changes) >= MAX_CHANGES:
            break
    return {
        "baseline": baseline,
        "branch": branch,
        "detached": detached,
        "ahead": ahead,
        "behind": behind,
        "changes": cast(JSON, changes),
        "change_count": len(changes),
        "truncated": len(changes) >= MAX_CHANGES,
    }


def parse_patch_files(patch: str) -> list[str]:
    """Extract destination paths from a unified diff, in first-seen order."""
    paths: list[str] = []
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            match = re.match(r"diff --git a/(.+) b/(.+)$", line)
            if match:
                candidate = valid_pathspec(match.group(2))
                if candidate and candidate not in paths:
                    paths.append(candidate)
        elif line.startswith("+++ "):
            target = line[4:].strip()
            if target != "/dev/null":
                candidate = valid_pathspec(target[2:] if target.startswith("b/") else target)
                if candidate and candidate not in paths:
                    paths.append(candidate)
        if len(paths) >= MAX_CHANGES:
            break
    return paths


def patch_conflicts(
    *,
    expected_baseline: str,
    current_baseline: str,
    dirty_paths: Sequence[str],
    patch_paths: Sequence[str],
) -> list[dict[str, JSON]]:
    """Reasons the patch must not be applied to the current working tree."""
    conflicts: list[dict[str, JSON]] = []
    expected = normalize_baseline(expected_baseline)
    current = normalize_baseline(current_baseline)
    if not expected or expected != current:
        conflicts.append(
            {
                "reason": "baseline_changed",
                "expected": expected,
                "current": current,
            }
        )
    dirty = {valid_pathspec(path) for path in dirty_paths}
    for path in patch_paths:
        candidate = valid_pathspec(path)
        if candidate and candidate in dirty:
            conflicts.append({"reason": "working_tree_dirty", "path": candidate})
    return conflicts


def apply_receipt(
    *, baseline: str, changed_files: Sequence[str], versions: Mapping[str, str], patch_sha256: str
) -> dict[str, JSON]:
    return {
        "baseline": normalize_baseline(baseline),
        "changed_files": cast(JSON, list(changed_files)[:MAX_CHANGES]),
        "versions": cast(JSON, dict(sorted(versions.items())[:MAX_CHANGES])),
        "patch_sha256": patch_sha256 if _HEX.fullmatch(patch_sha256) else "",
    }

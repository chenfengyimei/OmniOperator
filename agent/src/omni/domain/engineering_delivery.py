"""Engineering delivery evidence derived from durable action receipts.

DEV-01 adds one optional summary to the ordinary Run detail:

* the task target (the run's input message),
* the files this run changed with their delivered content versions,
* the checks it ran (command, working directory, exit code, checked file versions),
* a red-to-green pairing when a failing check was later re-run successfully, and
* the evidence that is still missing (wrong file checked, file rewritten after the
  check, unknown action effect, erased receipt body, bounded history).

Only persisted structured receipts are consulted: action state/effect/result,
``verified_files`` from the bounded shell executor and the run input message. The
assistant text and task-list checkboxes are never success evidence. A generic
command exit code proves that command succeeded only; a passing check is accepted
as proof of the delivered file version only when the same command (argv + working
directory) was re-run after the failure and its observed file versions equal the
run's final delivered versions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import cast

from .contracts import JSON

FILE_WRITES = frozenset({"files_write", "files_patch"})
FILE_READS = frozenset({"files_read"})
SHELL = "shell_execute"
REPO_STATUS = "repo_status"
REPO_DIFF = "repo_diff"
REPO_APPLY = "repo_apply_patch"
BROWSER_TOOLS = frozenset({"browser_navigate", "browser_read", "browser_click", "browser_fill", "browser_dialog"})
MAX_BROWSER = 16

MAX_ACTIONS = 200
MAX_ITEMS = 24
MAX_PENDING = 12
MAX_ATTEMPTS_PER_CHECK = 8
MAX_COMMAND = 300
MAX_TARGET = 200
MAX_GOAL = 600

_DIGEST = re.compile(r"[a-f0-9]{64}")
_REVISION = re.compile(r"[a-f0-9]{7,64}")
_ENGINEERING_TOOLS = FILE_WRITES | FILE_READS | {SHELL, REPO_STATUS, REPO_DIFF, REPO_APPLY}

# Evidence that can still be missing after a repair attempt, in display order.
MISSING_LABELS = {
    "unknown_effect": "有动作效果未知，无法确认交付版本",
    "evidence_erased": "回执正文已被保留策略擦除，无法复核内容",
    "history_limited": "动作超过读取上限，只覆盖最近一段执行",
    "check_failed": "检查仍未通过，修复后没有可采信的复跑",
    "check_unbound": "检查命令没有绑定文件版本，只证明命令成功",
    "check_scope_miss": "复跑没有覆盖本次改动的文件",
    "check_not_accepted": "复跑与交付版本没有对应，不能采信为通过",
    "file_changed_after_check": "检查后又改写了文件，最终版本未经核验",
    "file_unverified": "改动后没有读回或检查确认最终版本",
    "patch_conflict": "补丁因基线或工作区冲突未应用，现有改动已保留",
    "browser_failed": "浏览器动作失败，页面核验证据未建立",
}


def _document(value: JSON) -> dict[str, JSON]:
    return cast(dict[str, JSON], value) if isinstance(value, dict) else {}


def _digest(value: JSON) -> str:
    return value if isinstance(value, str) and _DIGEST.fullmatch(value) else ""


def _revision(value: JSON) -> str:
    """Git commit ids are recorded as full or short hex revisions, not file digests."""
    return value if isinstance(value, str) and _REVISION.fullmatch(value) else ""


def _bounded(value: object, limit: int) -> str:
    return "" if value is None else str(value)[:limit]


def _stamp(action: Mapping[str, JSON]) -> str:
    for key in ("ended_at", "started_at", "created_at"):
        value = action.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _command(arguments: Mapping[str, JSON]) -> tuple[list[str], str, str]:
    """Return (argv, display command, working directory) for a shell receipt."""
    raw = arguments.get("argv")
    argv = [str(item)[:MAX_COMMAND] for item in raw] if isinstance(raw, list) else []
    cwd = arguments.get("cwd")
    return argv, _join_bounded(argv, MAX_COMMAND), _bounded(cwd if isinstance(cwd, str) else ".", 200)


def _join_bounded(argv: list[str], limit: int) -> str:
    text = ""
    for item in argv:
        candidate = item if not text else text + " " + item
        if len(candidate) > limit:
            return (candidate[: max(0, limit - 3)] + "...")[:limit]
        text = candidate
    return text


def _verified_files(value: JSON) -> dict[str, str]:
    versions: dict[str, str] = {}
    for path, digest in _document(value).items():
        digest_value = _digest(digest)
        if digest_value:
            versions[_bounded(path, MAX_TARGET)] = digest_value
    return versions


def _patch_files(data: Mapping[str, JSON]) -> list[str]:
    """Bounded workspace-relative files recorded by a repository patch receipt."""
    raw = data.get("changed_files")
    paths: list[str] = []
    if isinstance(raw, list):
        for item in raw[:MAX_ITEMS]:
            path = _bounded(item, MAX_TARGET)
            if path:
                paths.append(path)
    return paths


def _browser_evidence(actions: Sequence[Mapping[str, JSON]]) -> list[dict[str, JSON]]:
    """Successful browser observations recorded by this run, bounded and de-duplicated by URL.

    Consecutive observations of the same URL keep the latest receipt that carries a content
    fingerprint: a page read after a modification carries the current fingerprint and its own
    action id, so the earlier observation must not shadow the verified post-change state. A
    later observation without a fingerprint never erases an earlier fingerprinted receipt.
    """
    rows: dict[str, dict[str, JSON]] = {}
    for action in actions:
        tool = _bounded(action.get("tool"), 100)
        if tool not in BROWSER_TOOLS or action.get("state") != "ok" or action.get("body_pruned_at"):
            continue
        data = _document(_document(action.get("result")).get("data"))
        url = _bounded(data.get("url"), MAX_TARGET)
        if not url:
            continue
        row = {
            "action_id": _bounded(action.get("id"), 64),
            "tool": tool,
            "url": url,
            "title": _bounded(data.get("title"), 200),
            "content_sha256": _digest(data.get("content_sha256")),
            "content_chars": data.get("content_chars") if type(data.get("content_chars")) is int else None,
            "at": _stamp(action),
        }
        prior = rows.get(url)
        if prior is None or row["content_sha256"]:
            rows[url] = row
    return list(rows.values())[-MAX_BROWSER:]


def browser_evidence(actions: Sequence[Mapping[str, JSON]]) -> list[dict[str, JSON]]:
    """Run-detail projection: browser page observations are receipts, not model prose."""
    return _browser_evidence(actions)


def delivery_verdict(delivery: Mapping[str, JSON] | None) -> tuple[bool, str]:
    """Whether a succeeded Run's engineering evidence proves delivery, and the waiting reason.

    The development queue and the kernel evaluation share this one rule. An ordinary run
    without engineering evidence keeps its legitimate delivery path (``None`` → delivered);
    an engineering run is delivered only when its evidence is fully ``verified``. A
    ``partial`` or ``needs_review`` summary stays pending and returns the recorded reason so
    the owner sees what is still missing instead of a false 100% delivery.
    """
    if not delivery:
        return True, ""
    state = _bounded(delivery.get("state"), 40)
    if state == "verified":
        return True, ""
    pending = [row for row in cast(list[object], delivery.get("pending") or []) if isinstance(row, dict)]
    if pending:
        first = cast(dict[str, JSON], pending[0])
        reason = _bounded(first.get("detail") or first.get("code"), 400)
        if reason:
            return False, reason
    return False, state or "delivery evidence needs review"


def engineering_delivery(
    actions: Sequence[Mapping[str, JSON]],
    *,
    goal: str = "",
    goal_source: str = "run_input",
    run_erased: bool = False,
    limited: bool = False,
) -> dict[str, JSON] | None:
    """Derive the optional engineering delivery summary for one Run.

    ``actions`` are this run's action rows in dispatch order (bounded by the caller).
    Returns ``None`` when the run has no engineering evidence at all, so ordinary
    chat runs keep their previous detail shape. All values come from the receipts;
    nothing is inferred from the model's prose.
    """
    files: dict[str, dict[str, JSON]] = {}
    browser: list[dict[str, JSON]] = []
    browser_failed = 0
    checks: list[dict[str, JSON]] = []
    patches: list[dict[str, JSON]] = []
    pending: list[dict[str, JSON]] = []
    erased = bool(run_erased)
    engineering = False
    baseline = ""

    for action in actions:
        identity = _bounded(action.get("id"), 64)
        tool = _bounded(action.get("tool"), 100)
        state = _bounded(action.get("state"), 30)
        effect = _bounded(action.get("effect"), 20) or "none"
        if action.get("body_pruned_at"):
            erased = True
            continue
        if state == "unknown" or effect == "unknown":
            pending.append({"code": "unknown_effect", "action_id": identity, "tool": tool})
            continue
        if tool in BROWSER_TOOLS:
            if state == "ok" and not action.get("body_pruned_at"):
                evidence = _browser_evidence([action])
                if evidence:
                    row = evidence[0]
                    existing = next((index for index, item in enumerate(browser) if item["url"] == row["url"]), None)
                    if existing is None:
                        browser.append(row)
                    elif row["content_sha256"] or not browser[existing]["content_sha256"]:
                        browser[existing] = row
            elif state == "error":
                browser_failed += 1
                pending.append(
                    {
                        "code": "browser_failed",
                        "action_id": identity,
                        "tool": tool,
                        "detail": MISSING_LABELS["browser_failed"],
                    }
                )
            continue
        if tool not in _ENGINEERING_TOOLS or state not in {"ok", "error"}:
            continue
        engineering = True
        result = _document(action.get("result"))
        data = _document(result.get("data"))
        arguments = _document(action.get("arguments"))
        if tool in FILE_WRITES:
            path, version = data.get("workspace_path"), _digest(data.get("sha256"))
            if state == "ok" and effect == "applied" and isinstance(path, str) and version:
                files[_bounded(path, MAX_TARGET)] = {
                    "path": _bounded(path, MAX_TARGET),
                    "version": version,
                    "tool": tool,
                    "action_id": identity,
                    "at": _stamp(action),
                    "verified_by": None,
                }
        elif tool in FILE_READS:
            path = data.get("workspace_path")
            version = _digest(data.get("sha256"))
            row = files.get(_bounded(path, MAX_TARGET)) if isinstance(path, str) else None
            if (
                row is not None
                and state == "ok"
                and version
                and version == row["version"]
                and row["verified_by"] is None
            ):
                row["verified_by"] = {"kind": "file_readback", "action_id": identity}
        elif tool == REPO_STATUS:
            recorded = _revision(data.get("baseline"))
            if state == "ok" and recorded:
                baseline = recorded
        elif tool == REPO_DIFF:
            recorded = _revision(data.get("baseline"))
            if recorded:
                baseline = recorded
            if state == "ok":
                patches.append(
                    {
                        "kind": "diff",
                        "action_id": identity,
                        "baseline": recorded,
                        "files": cast(JSON, _patch_files(data)),
                        "truncated": bool(data.get("truncated")),
                    }
                )
        elif tool == REPO_APPLY:
            recorded = _revision(data.get("baseline"))
            if recorded:
                baseline = recorded
            if state == "ok" and effect == "applied":
                for path, version in _document(data.get("versions")).items():
                    target, digest_value = _bounded(path, MAX_TARGET), _digest(version)
                    if target and digest_value:
                        files[target] = {
                            "path": target,
                            "version": digest_value,
                            "tool": tool,
                            "action_id": identity,
                            "at": _stamp(action),
                            "verified_by": None,
                        }
                patches.append(
                    {
                        "kind": "apply",
                        "action_id": identity,
                        "baseline": recorded,
                        "files": cast(JSON, _patch_files(data)),
                        "patch_sha256": _digest(data.get("patch_sha256")),
                    }
                )
            elif result.get("error_code") == "patch_conflict":
                pending.append(
                    {
                        "code": "patch_conflict",
                        "action_id": identity,
                        "detail": MISSING_LABELS["patch_conflict"],
                    }
                )
        elif tool == SHELL:
            exit_code = data.get("exit_code")
            argv, command, cwd = _command(arguments)
            checks.append(
                {
                    "action_id": identity,
                    "command": command,
                    "cwd": cwd,
                    "passed": state == "ok" and type(exit_code) is int and exit_code == 0,
                    "exit_code": exit_code if type(exit_code) is int else None,
                    "error_code": _bounded(result.get("error_code"), 100),
                    "at": _stamp(action),
                    "verified_files": cast(JSON, _verified_files(data.get("verified_files"))),
                    "signature": cast(JSON, [cwd, *argv]),
                }
            )

    if not engineering and not pending:
        return None

    groups: list[list[dict[str, JSON]]] = []
    positions: dict[tuple[str, ...], int] = {}
    for check in checks:
        signature = tuple(cast(list[str], check.pop("signature")))
        position = positions.get(signature)
        if position is None:
            positions[signature] = len(groups)
            groups.append([check])
        else:
            groups[position].append(check)

    changed_paths = tuple(files)
    pairs: list[dict[str, JSON]] = []
    failed_unresolved = 0
    for attempts in groups:
        failure_index = next((index for index, item in enumerate(attempts) if not item["passed"]), None)
        final_failure_index = next(
            (index for index in range(len(attempts) - 1, -1, -1) if not attempts[index]["passed"]), None
        )
        last_pass_index = next((index for index in range(len(attempts) - 1, -1, -1) if attempts[index]["passed"]), None)
        # Only a passing LAST attempt proves the delivered state; a pass followed by a
        # later failure must not be reported as a green check. The last passing attempt
        # is still reported for context (it explains the red-to-green part of the story).
        attempt = attempts[-1] if attempts[-1]["passed"] else None
        last_pass = attempts[last_pass_index] if last_pass_index is not None else None
        accepted = False
        reason = ""
        scope = ""
        if attempt is not None:
            versions = cast(dict[str, JSON], attempt["verified_files"])
            if not changed_paths:
                # Nothing was delivered by this run, so the command scope is all that exists.
                accepted, scope = True, "command_exit"
            else:
                uncovered = [path for path in changed_paths if path not in versions]
                stale = [
                    path
                    for path, digest in versions.items()
                    if isinstance(digest, str) and path in files and files[path]["version"] != digest
                ]
                bound = [
                    path
                    for path, digest in versions.items()
                    if isinstance(digest, str) and path in files and files[path]["version"] == digest
                ]
                if not versions:
                    reason = "check_unbound"
                elif uncovered:
                    reason = "check_scope_miss"
                elif stale:
                    reason = "file_changed_after_check"
                elif bound:
                    accepted, scope = True, "command_exit_and_file_version"
                    for path in bound:
                        if files[path]["verified_by"] is None:
                            files[path]["verified_by"] = {
                                "kind": scope,
                                "action_id": attempt["action_id"],
                            }
                else:
                    reason = "check_scope_miss"
        if final_failure_index is not None and not accepted:
            failed_unresolved += 1
            pending.append(
                {
                    "code": reason or "check_failed",
                    "command": attempts[0]["command"],
                    "action_id": attempts[final_failure_index]["action_id"],
                    "exit_code": attempts[final_failure_index]["exit_code"],
                    "passing_action_id": last_pass["action_id"] if last_pass is not None else None,
                    "detail": MISSING_LABELS.get(reason or "check_failed", ""),
                }
            )
        elif failure_index is None and attempt is not None and not accepted and reason:
            # A passing-only check cannot prove delivered versions when it binds nothing.
            # A stale version is already reported per changed file below.
            if reason != "file_changed_after_check":
                pending.append(
                    {
                        "code": reason,
                        "command": attempts[0]["command"],
                        "action_id": attempt["action_id"],
                        "exit_code": attempt["exit_code"],
                        "detail": MISSING_LABELS.get(reason, ""),
                    }
                )
        pairs.append(
            {
                "command": attempts[0]["command"],
                "cwd": attempts[0]["cwd"],
                "attempts": cast(JSON, [_attempt(item) for item in attempts[-MAX_ATTEMPTS_PER_CHECK:]]),
                "first_failure": attempts[failure_index]["action_id"] if failure_index is not None else None,
                "passing": last_pass["action_id"] if last_pass is not None else None,
                "accepted": accepted,
                "scope": scope,
                "reason": reason,
            }
        )

    for path, row in files.items():
        if row["verified_by"] is not None:
            continue
        older_pass = any(
            isinstance(cast(dict[str, JSON], item["verified_files"]).get(path), str)
            and cast(dict[str, JSON], item["verified_files"])[path] != row["version"]
            for item in checks
            if item["passed"]
        )
        code = "file_changed_after_check" if older_pass else "file_unverified"
        pending.append(
            {
                "code": code,
                "path": path,
                "version": row["version"],
                "action_id": row["action_id"],
                "detail": MISSING_LABELS[code],
            }
        )

    if erased:
        pending.append({"code": "evidence_erased", "detail": MISSING_LABELS["evidence_erased"]})
    if limited:
        pending.append({"code": "history_limited", "detail": MISSING_LABELS["history_limited"]})

    verified_files = sum(1 for row in files.values() if row["verified_by"] is not None)
    has_hard = any(item["code"] in {"unknown_effect", "evidence_erased"} for item in pending)
    if pending:
        status = "needs_review" if has_hard or not verified_files else "partial"
    else:
        status = "verified"
    target = _bounded(goal, MAX_GOAL)
    return {
        "state": status,
        "target": {"text": target, "source": goal_source} if target else None,
        "baseline": baseline or None,
        "files": cast(JSON, [_file(row) for row in list(files.values())[-MAX_ITEMS:]]),
        "patches": cast(JSON, patches[-MAX_ITEMS:]),
        "checks": cast(JSON, pairs[-MAX_ITEMS:]),
        "pending": cast(JSON, pending[-MAX_PENDING:]),
        "browser": cast(JSON, browser[-MAX_BROWSER:]),
        "counts": {
            "files": len(files),
            "browser": len(browser),
            "browser_failed": browser_failed,
            "verified_files": verified_files,
            "checks": len(groups),
            "failed_checks": failed_unresolved,
            "accepted_checks": sum(1 for pair in pairs if pair["accepted"]),
        },
        "history_limited": limited,
        "evidence_erased": erased,
    }


def unresolved_followup(delivery: Mapping[str, JSON] | None, limit: int = 4) -> list[str]:
    """Model-facing reasons the receipts in ``delivery`` are not yet satisfied.

    Only actionable gaps are returned: a failed check that has no accepted re-run and
    a delivered file whose final content was never verified. Erased or truncated
    history cannot be repaired by another tool call and is therefore not a follow-up.
    """
    if not isinstance(delivery, Mapping) or not delivery:
        return []
    lines: list[str] = []
    for pair in cast(list[object], delivery.get("checks") or []):
        if len(lines) >= limit:
            return lines
        if not isinstance(pair, dict) or not pair.get("first_failure") or pair.get("accepted"):
            continue
        command = _bounded(pair.get("command") or "check", MAX_COMMAND)
        attempts = [item for item in cast(list[object], pair.get("attempts") or []) if isinstance(item, dict)]
        failure = next((item for item in attempts if not item.get("passed")), None)
        exit_code = failure.get("exit_code") if failure else None
        reason = _bounded(pair.get("reason"), 60)
        suffix = f" ({reason})" if reason else ""
        lines.append(f"check `{command}` last exited {exit_code}{suffix} and has no accepted re-run yet")
    for item in cast(list[object], delivery.get("pending") or []):
        if len(lines) >= limit:
            return lines
        if not isinstance(item, dict):
            continue
        code = _bounded(item.get("code"), 60)
        if code in {"file_changed_after_check", "file_unverified"} and item.get("path"):
            action = (
                "changed after the last check"
                if code == "file_changed_after_check"
                else "was not verified after the last edit"
            )
            lines.append(f"file `{_bounded(item.get('path'), MAX_TARGET)}` {action}")
        elif code in {"check_scope_miss", "check_unbound", "check_not_accepted"} and item.get("command"):
            lines.append(f"check `{_bounded(item.get('command'), MAX_COMMAND)}` did not bind the delivered files")
        elif code == "patch_conflict":
            lines.append(
                "a patch was refused because the baseline or working tree changed; re-run repo_status "
                "and re-derive the patch instead of forcing it"
            )
    return lines[:limit]


def _attempt(check: Mapping[str, JSON]) -> dict[str, JSON]:
    return {
        "action_id": check.get("action_id"),
        "passed": check.get("passed"),
        "exit_code": check.get("exit_code"),
        "error_code": check.get("error_code"),
        "at": check.get("at"),
        "verified_files": check.get("verified_files"),
    }


def _file(row: Mapping[str, JSON]) -> dict[str, JSON]:
    return {
        "path": row.get("path"),
        "version": row.get("version"),
        "tool": row.get("tool"),
        "action_id": row.get("action_id"),
        "at": row.get("at"),
        "verified_by": row.get("verified_by"),
    }

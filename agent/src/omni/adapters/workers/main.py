"""Capability subprocess. Requests carry scope; no database or Runtime is imported."""

from __future__ import annotations

import asyncio
import hashlib
import heapq
import ipaddress
import json
import os
import platform
import socket
import sys
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Dialog, Page, Playwright

from ...domain import repository_tools
from ...domain.browsers import PAGE_TEXT_CHARS
from ...domain.contracts import JSON, ActionResult, Effect, Outcome
from ...domain.files_patch import PatchError, patch_replace
from ...domain.files_search import (
    compile_search_regex,
    count_matches,
    match_lines,
    match_name,
    match_path_glob,
    normalize_context,
    normalize_file_glob,
    normalize_file_glob_exclude,
    normalize_offset,
    normalize_order,
    normalize_output_mode,
    normalize_query,
    normalize_use_regex,
    regex_count_matches,
    regex_match_lines,
)
from ..object_store import publish_file
from .protocol import MAX_FRAME, encode_response
from .protocol import request as decode_request


@dataclass
class Effects:
    dispatched: bool = False


DIALOG_QUEUE_LIMIT = 8
DIALOG_PROMPT_CHARS = 2000
DIALOG_MESSAGE_CHARS = 200

# Ordered SSRF floor for browser requests: cloud metadata, link-local and their aliases are
# refused unconditionally (a local Chromium on a cloud VM still reaches the host IMDS). Loopback
# and RFC1918 stay allowed because the V2 UI and local development fixtures live there.
METADATA_HOSTS = frozenset({"metadata.google.internal", "metadata.goog", "instance-data", "instance-data.ec2.internal"})
METADATA_IPS = frozenset({ipaddress.ip_address("100.100.100.200"), ipaddress.ip_address("fd00:ec2::254")})


def _blocked_host(host: str) -> bool:
    """True for link-local/cloud-metadata hosts; a missing host is refused as invalid."""
    name = host.strip().lower().rstrip(".")
    if not name:
        return True
    if name in METADATA_HOSTS:
        return True
    literal = name[1:-1] if name.startswith("[") and name.endswith("]") else name
    literal = literal.split("%", 1)[0]
    try:
        address = ipaddress.ip_address(literal)
    except ValueError:
        return False
    return address.is_link_local or address in METADATA_IPS


def _blocked_url(url: str) -> bool:
    """Request-level floor; non-HTTP(S) schemes (data/blob/about) never reach the network."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return True
    if parts.scheme.lower() not in {"http", "https"}:
        return False
    return _blocked_host(parts.hostname or "")


async def _blocked_navigation(url: str) -> bool:
    """Navigation floor with a bounded DNS check so a hostname rebinding to link-local is refused."""
    parts = urlsplit(url)
    host = (parts.hostname or "").strip().lower().rstrip(".")
    if _blocked_host(host):
        return True
    literal = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    try:
        ipaddress.ip_address(literal.split("%", 1)[0])
        return False
    except ValueError:
        pass
    try:
        async with asyncio.timeout(1.5):
            infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except (OSError, TimeoutError, socket.gaierror):
        return False
    return any(_blocked_host(cast(str, entry[4][0])) for entry in infos)


@dataclass
class PendingDialog:
    id: str
    type: str
    message: str
    default_value: str
    dialog: Dialog


def _dialog_rows(queue: list[PendingDialog]) -> list[dict[str, Any]]:
    return [
        {
            "dialog_id": entry.id,
            "type": entry.type,
            "message": entry.message[:DIALOG_MESSAGE_CHARS],
            "default_value": entry.default_value[:DIALOG_MESSAGE_CHARS],
        }
        for entry in queue
    ]


def workspace_path(root_text: str, relative: str) -> Path:
    if not root_text or not Path(root_text).is_absolute():
        raise ValueError("Configure an absolute workspace first")
    root = Path(root_text).resolve(strict=True)
    fragment = Path(relative)
    private_names = {".git", ".venv", ".ssh", ".aws", ".azure", "owner.token", "bili_cookies.json"}
    if any(
        part.lower() in private_names or part.lower() == ".env" or part.lower().startswith(".env.")
        for part in fragment.parts
    ):
        raise ValueError("Private runtime or credential paths cannot be exposed by file tools")
    if fragment.is_absolute() or any(part in {"..", ""} or ":" in part for part in fragment.parts):
        raise ValueError("Path must be relative to the configured workspace")
    path = root / fragment
    for part in (path, *path.parents):
        if not part.is_relative_to(root):
            break
        if part.is_symlink() or part.is_junction():
            raise ValueError("Workspace links are not permitted")
    if not path.resolve().is_relative_to(root):
        raise ValueError("Path escapes workspace")
    if path.exists() and (not path.is_dir() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("Workspace files must be single-link regular files")
    return path


def _file_target(root: str, path: Path) -> str:
    return Path(os.path.normcase(path.relative_to(Path(root).resolve()))).as_posix()


def _verification_files(workspace: str, paths: list[str]) -> dict[str, str]:
    versions: dict[str, str] = {}
    for name in paths:
        try:
            target = workspace_path(workspace, name)
            with target.open("rb") as stream:
                content = stream.read(256 * 1024 + 1)
            if len(content) <= 256 * 1024:
                versions[_file_target(workspace, target)] = hashlib.sha256(content).hexdigest()
        except (OSError, ValueError):
            continue
    return versions


async def _page_evidence(page: "Page", text: str | None = None) -> dict[str, JSON]:
    """Bounded page fingerprint for Run/action evidence; the model sees the text separately."""
    body = text if text is not None else (await page.locator("body").inner_text())[:80_000]
    return {
        "url": page.url,
        "title": await page.title(),
        "content_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "content_chars": len(body),
    }


class Worker:
    def __init__(self) -> None:
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._contexts: dict[str, BrowserContext] = {}
        self._pages: dict[str, Page] = {}
        self._dialogs: dict[str, list[PendingDialog]] = {}
        self._dialog_seq: dict[str, int] = {}
        self._blocked: dict[str, int] = {}

    async def invoke(self, name: str, args: dict[str, Any], context: dict[str, Any]) -> ActionResult:
        effects = Effects()
        try:
            if name == "system_info":
                return ActionResult(
                    Outcome.OK,
                    json.dumps(
                        {
                            "system": platform.system(),
                            "machine": platform.machine(),
                            "python": platform.python_version(),
                        },
                        ensure_ascii=False,
                    ),
                )
            if name.startswith("files_"):
                return self._files(name, args, context, effects)
            if name == "shell_execute":
                return await self._shell(args, context, effects)
            if name.startswith("repo_"):
                return await self._repo(name, args, context, effects)
            if name.startswith("browser_"):
                return await self._web(name, args, context, effects)
            return ActionResult(
                Outcome.ERROR, "Capability is not implemented by this worker", error_code="unsupported_capability"
            )
        except Exception:  # noqa: BLE001 -- worker failures preserve dispatch certainty without leaking native payloads
            return ActionResult(
                Outcome.UNKNOWN if effects.dispatched else Outcome.ERROR,
                "Capability outcome requires verification"
                if effects.dispatched
                else "Capability request was rejected before dispatch",
                Effect.UNKNOWN if effects.dispatched else Effect.NONE,
                error_code="capability_outcome_unknown" if effects.dispatched else "invalid_capability_request",
            )

    def _files(self, name: str, args: dict[str, Any], context: dict[str, Any], effects: Effects) -> ActionResult:
        path = workspace_path(context["workspace"], str(args.get("path", ".")))
        if name == "files_list":
            rows: list[dict[str, Any]] = []
            for item in heapq.nsmallest(200, path.iterdir(), key=lambda p: p.name):
                if item.is_symlink() or item.is_junction():
                    continue
                if item.is_file() and item.stat().st_nlink != 1:
                    continue
                rows.append(
                    {
                        "name": item.name,
                        "directory": item.is_dir(),
                        "bytes": item.stat().st_size if item.is_file() else None,
                    }
                )
            return ActionResult(
                Outcome.OK, json.dumps(rows, ensure_ascii=False), data={"entries": cast(list[JSON], rows)}
            )
        if name == "files_read":
            if path.stat().st_size > 256 * 1024:
                raise ValueError("File exceeds text read limit")
            content = path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            return ActionResult(
                Outcome.OK,
                f"sha256={digest}\n" + content.decode("utf-8-sig"),
                verification=digest,
                data={"sha256": digest, "workspace_path": _file_target(context["workspace"], path)},
            )
        if name == "files_write":
            payload = str(args["content"]).encode("utf-8")
            if len(payload) > 256 * 1024:
                raise ValueError("File exceeds write limit")
            expected = args.get("expected_sha256")
            if path.exists():
                if not expected or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                    raise ValueError("File changed or overwrite was not authorized with its current fingerprint")
            elif expected:
                raise ValueError("Expected file does not exist")
            if not path.parent.is_dir():
                raise ValueError("Parent directory must already exist")
            fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".omni-write-")
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                # Revalidate after staging and before publishing.
                workspace_path(context["workspace"], str(args["path"]))
                current = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
                if current != expected:
                    raise ValueError("File fingerprint changed while preparing the write")
                effects.dispatched = True
                publish_file(Path(temporary), path, replace=True)
            finally:
                Path(temporary).unlink(missing_ok=True)
            digest = hashlib.sha256(payload).hexdigest()
            return ActionResult(
                Outcome.OK,
                "File saved",
                Effect.APPLIED,
                verification=digest,
                data={"sha256": digest, "workspace_path": _file_target(context["workspace"], path)},
            )
        if name == "files_search":
            target = args.get("target", "content")
            if target not in {"content", "files"}:
                raise ValueError("Search target must be content or files")
            query = normalize_query(args.get("query"))
            output_mode = normalize_output_mode(args.get("output_mode"))
            context_lines = normalize_context(args.get("context"))
            offset = normalize_offset(args.get("offset"))
            order = normalize_order(args.get("order"))
            file_glob = normalize_file_glob(args.get("file_glob"))
            file_glob_exclude = normalize_file_glob_exclude(args.get("file_glob_exclude"))
            use_regex = normalize_use_regex(args.get("use_regex"))
            regex = compile_search_regex(query) if use_regex and target == "content" else None
            collect_all = order == "modified"
            cap = offset + 50
            base = Path(context["workspace"]).resolve()
            results: list[dict[str, Any]] = []
            mtimes: list[float] = []
            scanned = 0
            truncated = False
            deadline = time.monotonic() + 5.0
            prune = {".git", ".venv", ".ssh", ".aws", ".azure", "node_modules", "__pycache__"}
            for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
                dirnames[:] = sorted(
                    d
                    for d in dirnames
                    if d.lower() not in prune
                    and not d.lower().startswith(".env")
                    and not (Path(dirpath) / d).is_symlink()
                    and not (Path(dirpath) / d).is_junction()
                )
                for filename in sorted(filenames):
                    if (not collect_all and len(results) >= cap) or scanned >= 2000 or time.monotonic() > deadline:
                        truncated = True
                        break
                    candidate = Path(dirpath) / filename
                    try:
                        relative = str(candidate.relative_to(base))
                        checked = workspace_path(context["workspace"], relative)
                        info = checked.stat()
                    except (ValueError, OSError):
                        continue
                    if not checked.is_file() or info.st_nlink != 1:
                        continue
                    scanned += 1
                    if target == "files":
                        if match_name(filename, query):
                            results.append({"path": relative})
                            mtimes.append(info.st_mtime)
                            if not collect_all and len(results) >= cap:
                                truncated = True
                                break
                        continue
                    if file_glob and not any(match_path_glob(Path(relative).as_posix(), inc) for inc in file_glob):
                        continue
                    if file_glob_exclude and any(
                        match_path_glob(Path(relative).as_posix(), exc) for exc in file_glob_exclude
                    ):
                        continue
                    if info.st_size > 256 * 1024:
                        continue
                    try:
                        text = checked.read_bytes().decode("utf-8-sig")
                    except (UnicodeError, OSError):
                        continue
                    if output_mode == "content":
                        hits = (
                            regex_match_lines(text, regex, context_lines)
                            if regex is not None
                            else match_lines(text, query, context_lines)
                        )
                        for hit in hits:
                            row: dict[str, Any] = {"path": relative, "line": hit["line"], "text": hit["text"]}
                            if context_lines > 0:
                                row["before"] = hit["before"]
                                row["after"] = hit["after"]
                            results.append(row)
                            mtimes.append(info.st_mtime)
                            if not collect_all and len(results) >= cap:
                                truncated = True
                                break
                    elif output_mode == "files_with_matches":
                        found = regex_match_lines(text, regex) if regex is not None else match_lines(text, query)
                        if found:
                            results.append({"path": relative})
                            mtimes.append(info.st_mtime)
                    else:
                        total = regex_count_matches(text, regex) if regex is not None else count_matches(text, query)
                        if total:
                            results.append({"path": relative, "count": total})
                            mtimes.append(info.st_mtime)
                if (not collect_all and len(results) >= cap) or scanned >= 2000 or time.monotonic() > deadline:
                    truncated = True
                    break
            if collect_all:
                # Newest-first across the whole bounded scan; stable ties keep discovery order.
                ranked = sorted(range(len(results)), key=lambda i: mtimes[i], reverse=True)
                page = [results[i] for i in ranked][offset:cap]
                truncated = truncated or len(results) > cap
            else:
                page = results[offset:cap]
            return ActionResult(
                Outcome.OK,
                json.dumps(page, ensure_ascii=False),
                data={
                    "matches": cast(list[JSON], page),
                    "scanned": scanned,
                    "truncated": truncated,
                    "target": target,
                    "output_mode": output_mode,
                    "context": context_lines,
                    "offset": offset,
                    "order": order,
                    "use_regex": use_regex,
                },
            )
        if name == "files_patch":
            if not path.is_file():
                raise ValueError("Patch target must be an existing regular file")
            if path.stat().st_size > 256 * 1024:
                raise ValueError("File exceeds patch limit")
            raw = path.read_bytes()
            expected = args.get("expected_sha256")
            if not expected or hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("File changed or patch was not authorized with its current fingerprint")
            replace_all = args.get("replace_all", False)
            if type(replace_all) is not bool:
                raise ValueError("replace_all must be a boolean")
            try:
                patched, count, strategy, note = patch_replace(
                    raw.decode("utf-8-sig"),
                    args.get("old_string"),
                    args.get("new_string"),
                    replace_all=replace_all,
                )
            except PatchError as exc:
                return ActionResult(Outcome.ERROR, str(exc), Effect.NONE, error_code=exc.code)
            payload = patched.encode("utf-8")
            if len(payload) > 256 * 1024:
                raise ValueError("Patched file exceeds write limit")
            fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".omni-write-")
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                workspace_path(context["workspace"], str(args["path"]))
                current = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
                if current != expected:
                    raise ValueError("File fingerprint changed while preparing the patch")
                effects.dispatched = True
                publish_file(Path(temporary), path, replace=True)
            finally:
                Path(temporary).unlink(missing_ok=True)
            digest = hashlib.sha256(payload).hexdigest()
            return ActionResult(
                Outcome.OK,
                "File patched" + (f"\n{note}" if note else ""),
                Effect.APPLIED,
                verification=digest,
                data={
                    "sha256": digest,
                    "workspace_path": _file_target(context["workspace"], path),
                    "replacements": count,
                    "strategy": strategy,
                    "note": note,
                },
            )
        raise ValueError("Unknown file capability")

    async def _shell(self, args: dict[str, Any], context: dict[str, Any], effects: Effects) -> ActionResult:
        raw_argv = args.get("argv")
        if not isinstance(raw_argv, list):
            raise ValueError("Provide a bounded argv array; shell interpolation is not supported")
        argv = cast(list[Any], raw_argv)
        if not argv or len(argv) > 100 or not all(isinstance(item, str) and "\0" not in item for item in argv):
            raise ValueError("Provide a bounded argv array; shell interpolation is not supported")
        workspace = context["workspace"]
        cwd = workspace_path(workspace, str(args.get("cwd", ".")))
        raw_paths: object = args.get("verify_paths", [])
        verify_paths = cast(list[object], raw_paths) if isinstance(raw_paths, list) else []
        if (
            not isinstance(raw_paths, list)
            or len(verify_paths) > 8
            or not all(isinstance(path, str) and 1 <= len(path) <= 1000 for path in verify_paths)
        ):
            raise ValueError("Provide up to eight bounded workspace verification paths")
        paths = cast(list[str], verify_paths)
        targets = [_file_target(workspace, workspace_path(workspace, path)) for path in paths]
        receipt: dict[str, JSON] = {
            "cwd": _file_target(workspace, cwd),
            "check_targets": cast(list[JSON], targets),
            "argv_sha256": hashlib.sha256(json.dumps(argv, ensure_ascii=False).encode("utf-8")).hexdigest(),
        }
        before = _verification_files(workspace, paths)
        effects.dispatched = True
        try:
            process = await asyncio.create_subprocess_exec(
                *cast(list[str], argv),
                cwd=cwd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError:
            # The command never started: a broken executable path is a tool failure with no
            # external effect, not an unknown outcome.
            return ActionResult(
                Outcome.ERROR,
                "Command could not be started; check the executable path and arguments.",
                Effect.NONE,
                error_code="command_unavailable",
                data=receipt,
            )

        async def drain(stream: asyncio.StreamReader) -> tuple[str, bool]:
            output = bytearray()
            truncated = False
            while data := await stream.read(8192):
                remaining = max(0, 256 * 1024 - len(output))
                truncated = truncated or len(data) > remaining
                output.extend(data[:remaining])
            return output.decode("utf-8", errors="replace"), truncated

        assert process.stdout is not None and process.stderr is not None
        (stdout, stdout_truncated), (stderr, stderr_truncated) = await asyncio.gather(
            drain(process.stdout), drain(process.stderr)
        )
        code = await process.wait()
        after = _verification_files(workspace, paths)
        if stdout_truncated:
            stdout = "[stdout truncated at 262144 bytes]\n" + stdout
        if stderr_truncated:
            stderr = "[stderr truncated at 262144 bytes]\n" + stderr
        return ActionResult(
            Outcome.OK if code == 0 else Outcome.ERROR,
            stdout + ("\n" + stderr if stderr else ""),
            Effect.APPLIED,
            error_code="" if code == 0 else "command_failed",
            data={
                **receipt,
                "exit_code": code,
                "truncated": stdout_truncated or stderr_truncated,
                "stdout_truncated": stdout_truncated,
                "stderr_truncated": stderr_truncated,
                "verified_files": {path: digest for path, digest in before.items() if after.get(path) == digest},
            },
        )

    # ------------------------------------------------------------------ local repository (DEV-02)
    @staticmethod
    def _repo_root(context: dict[str, Any]) -> Path:
        workspace = context.get("workspace")
        if not isinstance(workspace, str) or not workspace:
            raise ValueError("Configure an absolute workspace first")
        return Path(workspace).resolve(strict=True)

    async def _git(
        self,
        root: Path,
        args: list[str],
        *,
        timeout_s: float = 20.0,
        stdin_data: bytes | None = None,
    ) -> dict[str, Any]:
        """Run one fixed-configuration git argv; never lets the model pick flags."""
        argv = repository_tools.git_argv(*args)
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                cwd=root,
                stdin=asyncio.subprocess.PIPE if stdin_data is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=repository_tools.git_env(os.environ),
            )
        except OSError:
            return {
                "code": None,
                "stdout": "",
                "stderr": "",
                "timed_out": False,
                "unavailable": True,
                "truncated": False,
            }

        async def read(stream: asyncio.StreamReader) -> tuple[str, bool]:
            data = bytearray()
            truncated = False
            while chunk := await stream.read(8192):
                remaining = max(0, repository_tools.MAX_OUTPUT_CHARS - len(data))
                truncated = truncated or len(chunk) > remaining
                data.extend(chunk[:remaining])
            return data.decode("utf-8", errors="replace"), truncated

        async def exchange() -> tuple[int, str, bool, str, bool]:
            if stdin_data is not None and process.stdin is not None:
                process.stdin.write(stdin_data)
                await process.stdin.drain()
                process.stdin.close()
            assert process.stdout is not None and process.stderr is not None
            (out, out_truncated), (err, err_truncated) = await asyncio.gather(
                read(process.stdout), read(process.stderr)
            )
            code = await process.wait()
            return code, out, out_truncated, err, err_truncated

        try:
            code, out, out_truncated, err, err_truncated = await asyncio.wait_for(exchange(), timeout_s)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            with suppress(Exception):
                await process.wait()
            return {
                "code": None,
                "stdout": "",
                "stderr": "",
                "timed_out": True,
                "unavailable": False,
                "truncated": False,
            }
        return {
            "code": code,
            "stdout": out,
            "stderr": err,
            "timed_out": False,
            "unavailable": False,
            "truncated": out_truncated or err_truncated,
        }

    def _repo_failure(self, result: dict[str, Any], subject: str) -> ActionResult:
        if result["unavailable"]:
            return ActionResult(
                Outcome.ERROR, "git executable is unavailable", Effect.NONE, error_code="command_unavailable"
            )
        if result["timed_out"]:
            return ActionResult(Outcome.ERROR, subject + " timed out", Effect.NONE, error_code="command_timeout")
        detail = str(result["stderr"] or result["stdout"]).strip()[:400]
        return ActionResult(
            Outcome.ERROR,
            subject + ("：" + detail if detail else "失败"),
            Effect.NONE,
            error_code="not_a_git_repository",
        )

    async def _repo_common_root(self, root: Path) -> ActionResult | None:
        """Return a failure when the workspace is not exactly this repository's root."""
        top = await self._git(root, ["rev-parse", "--show-toplevel"])
        if top["code"] != 0:
            return self._repo_failure(top, "当前工作区不是 Git 仓库")
        try:
            toplevel = Path(top["stdout"].strip()).resolve(strict=True)
        except (OSError, ValueError):
            return ActionResult(Outcome.ERROR, "Git 仓库根目录无法解析", Effect.NONE, error_code="not_a_git_repository")
        if os.path.normcase(str(toplevel)) != os.path.normcase(str(root)):
            return ActionResult(
                Outcome.ERROR,
                "工作区不是 Git 仓库根目录；请把工作区设置为仓库根后再登记基线",
                Effect.NONE,
                error_code="workspace_not_repository_root",
            )
        return None

    async def _repo_status(self, root: Path) -> ActionResult:
        failure = await self._repo_common_root(root)
        if failure is not None:
            return failure
        status = await self._git(
            root,
            [
                "status",
                "--porcelain=v2",
                "--branch",
                "-z",
                "--untracked-files=normal",
                "--ignore-submodules=all",
            ],
        )
        if status["code"] != 0:
            return self._repo_failure(status, "读取仓库状态失败")
        facts = repository_tools.parse_status_porcelain(str(status["stdout"]))
        head = await self._git(root, ["rev-parse", "HEAD"])
        git_dir = await self._git(root, ["rev-parse", "--git-dir"])
        common_dir = await self._git(root, ["rev-parse", "--git-common-dir"])
        linked = (
            git_dir["code"] == 0
            and common_dir["code"] == 0
            and os.path.normcase(os.path.abspath(root / git_dir["stdout"].strip()))
            != os.path.normcase(os.path.abspath(root / common_dir["stdout"].strip()))
        )
        data = {
            **facts,
            "worktree_kind": "linked" if linked else "main",
            "detached": bool(facts["detached"]) or head["code"] != 0,
            "truncated": bool(facts["truncated"]) or bool(status["truncated"]),
        }
        branch = str(facts["branch"] or ("detached" if data["detached"] else "未知"))
        change_count = cast(int, facts["change_count"])
        lines = [
            f"仓库基线 {facts['baseline'] or '（空仓库）'} · 分支 {branch} · 工作树 {data['worktree_kind']} · "
            + ("工作区干净" if change_count == 0 else f"{change_count} 项未提交改动")
        ]
        for change in cast(list[dict[str, Any]], facts["changes"])[:24]:
            lines.append(f"- {change['status']} {change['path']}")
        if change_count > 24:
            lines.append(f"- …另有 {change_count - 24} 项未列出")
        return ActionResult(
            Outcome.OK,
            "\n".join(lines),
            Effect.NONE,
            data=cast(dict[str, JSON], data),
        )

    async def _repo_diff(self, root: Path, args: dict[str, Any]) -> ActionResult:
        failure = await self._repo_common_root(root)
        if failure is not None:
            return failure
        base = repository_tools.valid_revision(args.get("base", "HEAD"))
        if not base:
            return ActionResult(
                Outcome.ERROR,
                "base 只接受 HEAD、HEAD~N 或提交号",
                Effect.NONE,
                error_code="invalid_revision",
            )
        raw_paths: object = args.get("paths", [])
        if not isinstance(raw_paths, list) or len(cast(list[object], raw_paths)) > repository_tools.MAX_PATHS:
            return ActionResult(
                Outcome.ERROR,
                "paths 最多 8 个仓库相对路径",
                Effect.NONE,
                error_code="invalid_pathspec",
            )
        paths = [repository_tools.valid_pathspec(item) for item in cast(list[object], raw_paths)]
        if any(not path for path in paths):
            return ActionResult(
                Outcome.ERROR,
                "paths 必须是仓库内相对路径",
                Effect.NONE,
                error_code="invalid_pathspec",
            )
        head = await self._git(root, ["rev-parse", "HEAD"])
        if head["code"] != 0:
            return self._repo_failure(head, "读取仓库基线失败")
        baseline = repository_tools.normalize_baseline(head["stdout"])
        command = [
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "--unified=3",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            base,
        ]
        if paths:
            command.extend(["--", *paths])
        diff = await self._git(root, command, timeout_s=30.0)
        if diff["code"] != 0:
            return self._repo_failure(diff, "读取仓库差异失败")
        patch = str(diff["stdout"])
        truncated = bool(diff["truncated"]) or len(patch) > repository_tools.MAX_PATCH_CHARS
        patch = patch[: repository_tools.MAX_PATCH_CHARS]
        changed = repository_tools.parse_patch_files(patch)
        data = {
            "baseline": baseline,
            "base": base,
            "changed_files": cast(JSON, changed),
            "changed_count": len(changed),
            "truncated": truncated,
            "patch_chars": len(patch),
        }
        summary = f"基线 {baseline} · 相对 {base} 的补丁 · 变更 {len(changed)} 个文件" + (
            "（已截断）" if truncated else ""
        )
        text = summary + "\n" + patch if patch else summary + "\n（没有差异）"
        return ActionResult(Outcome.OK, text, Effect.NONE, data=data)

    async def _repo_worktree(
        self, root: Path, args: dict[str, Any], context: dict[str, Any], effects: Effects
    ) -> ActionResult:
        failure = await self._repo_common_root(root)
        if failure is not None:
            return failure
        base = repository_tools.valid_revision(args.get("base", "HEAD"))
        target_rel = repository_tools.valid_relative_target(args.get("path"))
        if not base:
            return ActionResult(
                Outcome.ERROR, "base 只接受 HEAD、HEAD~N 或提交号", Effect.NONE, error_code="invalid_revision"
            )
        if not target_rel:
            return ActionResult(
                Outcome.ERROR,
                "path 必须是工作区内相对路径",
                Effect.NONE,
                error_code="invalid_worktree_path",
            )
        try:
            target = workspace_path(context["workspace"], target_rel)
        except ValueError:
            return ActionResult(
                Outcome.ERROR,
                "path 必须在工作区内且不包含受保护目录",
                Effect.NONE,
                error_code="invalid_worktree_path",
            )
        if target.exists():
            return ActionResult(
                Outcome.ERROR, "目标路径已存在，拒绝覆盖", Effect.NONE, error_code="worktree_target_exists"
            )
        head = await self._git(root, ["rev-parse", "HEAD"])
        baseline = repository_tools.normalize_baseline(head["stdout"]) if head["code"] == 0 else ""
        effects.dispatched = True
        created = await self._git(root, ["worktree", "add", "--detach", str(target), base], timeout_s=30.0)
        if created["code"] != 0:
            exists = target.exists()
            return ActionResult(
                Outcome.UNKNOWN if exists else Outcome.ERROR,
                "创建隔离工作树失败" + ("，目标目录已出现，需核查后清理" if exists else ""),
                Effect.UNKNOWN if exists else Effect.NONE,
                error_code="worktree_create_failed",
                data={"worktree": target_rel, "requested_revision": base},
            )
        landed = await self._git(target, ["rev-parse", "HEAD"])
        landed_baseline = repository_tools.normalize_baseline(landed["stdout"]) if landed["code"] == 0 else ""
        data = {
            "worktree": target_rel,
            "baseline": landed_baseline,
            "requested_revision": base,
            "source_baseline": baseline,
        }
        text = (
            f"已创建隔离工作树 {target_rel} · 基线 {landed_baseline or baseline} · 请求 {base}；"
            "在该目录修改后用 repo_diff 取补丁"
        )
        return ActionResult(Outcome.OK, text, Effect.APPLIED, data=cast(dict[str, JSON], data))

    async def _repo_apply_patch(self, root: Path, args: dict[str, Any], effects: Effects) -> ActionResult:
        failure = await self._repo_common_root(root)
        if failure is not None:
            return failure
        patch = repository_tools.bounded_patch(args.get("patch"))
        expected = repository_tools.normalize_baseline(args.get("expected_baseline"))
        if patch is None:
            return ActionResult(
                Outcome.ERROR,
                "patch 必须是不超过 200000 字符的文本补丁",
                Effect.NONE,
                error_code="invalid_patch",
            )
        if not expected:
            return ActionResult(
                Outcome.ERROR,
                "expected_baseline 必须是登记过的提交号",
                Effect.NONE,
                error_code="invalid_baseline",
            )
        patch_paths = repository_tools.parse_patch_files(patch)
        if not patch_paths:
            return ActionResult(
                Outcome.ERROR,
                "补丁没有可识别的目标文件",
                Effect.NONE,
                error_code="invalid_patch",
            )
        head = await self._git(root, ["rev-parse", "HEAD"])
        if head["code"] != 0:
            return self._repo_failure(head, "读取仓库基线失败")
        current = repository_tools.normalize_baseline(head["stdout"])
        status = await self._git(
            root,
            [
                "status",
                "--porcelain=v1",
                "-z",
                "--untracked-files=no",
                "--ignore-submodules=all",
                "--",
                *patch_paths,
            ],
        )
        dirty: list[str] = []
        if status["code"] == 0:
            for entry in str(status["stdout"]).split("\x00"):
                if len(entry) <= 3:
                    continue
                path = entry[3:]
                if " -> " in path:
                    path = path.split(" -> ", 1)[1]
                candidate = repository_tools.valid_pathspec(path)
                if candidate:
                    dirty.append(candidate)
        conflicts = repository_tools.patch_conflicts(
            expected_baseline=expected,
            current_baseline=current,
            dirty_paths=dirty,
            patch_paths=patch_paths,
        )
        if conflicts:
            return ActionResult(
                Outcome.ERROR,
                "补丁未应用：基线或工作区与预期不符，保留现有改动并列出冲突",
                Effect.NONE,
                error_code="patch_conflict",
                data={"conflicts": cast(JSON, conflicts), "changed_files": cast(JSON, patch_paths)},
            )
        checked = await self._git(root, ["apply", "--check", "--whitespace=nowarn", "-"], stdin_data=patch.encode())
        if checked["code"] != 0:
            detail = str(checked["stderr"] or checked["stdout"]).strip()[:400]
            return ActionResult(
                Outcome.ERROR,
                "补丁无法应用，未改动任何文件" + ("：" + detail if detail else ""),
                Effect.NONE,
                error_code="patch_conflict",
                data={
                    "conflicts": cast(JSON, [{"reason": "patch_context_mismatch", "detail": detail}]),
                    "changed_files": cast(JSON, patch_paths),
                },
            )
        effects.dispatched = True
        applied = await self._git(root, ["apply", "--whitespace=nowarn", "-"], stdin_data=patch.encode())
        if applied["code"] != 0:
            return ActionResult(
                Outcome.UNKNOWN,
                "补丁应用过程未确认，结果未知；重试前先核对工作区",
                Effect.UNKNOWN,
                error_code="patch_apply_unknown",
                data={"changed_files": cast(JSON, patch_paths)},
            )
        versions: dict[str, str] = {}
        for path in patch_paths[: repository_tools.MAX_CHANGES]:
            try:
                target = workspace_path(str(root), path)
                versions[path] = hashlib.sha256(target.read_bytes()).hexdigest()
            except (OSError, ValueError):
                continue
        data = repository_tools.apply_receipt(
            baseline=expected,
            changed_files=patch_paths,
            versions=versions,
            patch_sha256=repository_tools.patch_digest(patch),
        )
        text = (
            f"已应用补丁 {str(data['patch_sha256'])[:16]} · 基线 {expected} · 变更 {len(patch_paths)} 个文件："
            + "、".join(patch_paths[:12])
        )
        return ActionResult(
            Outcome.OK,
            text,
            Effect.APPLIED,
            verification=repository_tools.patch_digest(patch),
            data=data,
        )

    async def _repo(self, name: str, args: dict[str, Any], context: dict[str, Any], effects: Effects) -> ActionResult:
        root = self._repo_root(context)
        if name == "repo_status":
            return await self._repo_status(root)
        if name == "repo_diff":
            return await self._repo_diff(root, args)
        if name == "repo_worktree":
            return await self._repo_worktree(root, args, context, effects)
        if name == "repo_apply_patch":
            return await self._repo_apply_patch(root, args, effects)
        raise ValueError("Unknown repository capability")

    async def _web(self, name: str, args: dict[str, Any], context: dict[str, Any], effects: Effects) -> ActionResult:
        if self._playwright is None:
            from playwright.async_api import async_playwright

            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch()
        assert self._browser is not None
        agent = context["agent_id"]
        if agent not in self._contexts:
            self._contexts[agent] = await self._browser.new_context(accept_downloads=False)
            self._pages[agent] = await self._contexts[agent].new_page()
            self._dialogs[agent] = []
            self._dialog_seq[agent] = 0

            def on_dialog(dialog: Dialog, agent: str = agent) -> None:
                queue = self._dialogs[agent]
                if len(queue) >= DIALOG_QUEUE_LIMIT:
                    asyncio.get_running_loop().create_task(dialog.dismiss())
                    return
                self._dialog_seq[agent] += 1
                queue.append(
                    PendingDialog(
                        str(self._dialog_seq[agent]), dialog.type, dialog.message, dialog.default_value, dialog
                    )
                )

            self._pages[agent].on("dialog", on_dialog)
            self._blocked[agent] = 0

            def make_guard(agent_id: str) -> Any:
                async def guard(route: Any, request: Any = None) -> None:
                    if _blocked_url(str(route.request.url)):
                        self._blocked[agent_id] = self._blocked.get(agent_id, 0) + 1
                        await route.abort()
                        return
                    await route.continue_()

                return guard

            await self._pages[agent].route("**/*", make_guard(agent))
        page = self._pages[agent]
        pending = self._dialogs[agent]
        if name == "browser_navigate":
            if pending:
                raise ValueError("A native dialog is pending; respond with browser_dialog first")
            url = str(args["url"])
            target = urlsplit(url)
            if target.scheme not in {"http", "https"} or target.username or target.password:
                raise ValueError("Browser navigation requires a plain HTTP(S) URL")
            if await _blocked_navigation(url):
                raise ValueError("Browser navigation to a link-local or cloud metadata address is blocked")
            effects.dispatched = True
            await page.goto(url, timeout=30_000, wait_until="domcontentloaded")
            if _blocked_url(page.url):
                raise ValueError("Browser navigation landed on a blocked link-local or cloud metadata address")
            blocked = self._blocked.get(agent, 0)
            if pending:
                return ActionResult(
                    Outcome.OK,
                    "Navigation completed; a native dialog is pending — call browser_read then browser_dialog",
                    Effect.APPLIED,
                    verification=page.url,
                    data={"url": page.url, "pending_dialogs": len(pending), "blocked_requests": blocked},
                )
            body = (await page.locator("body").inner_text())[:80_000]
            return ActionResult(
                Outcome.OK,
                body,
                Effect.APPLIED,
                verification=page.url,
                data={**await _page_evidence(page, body), "blocked_requests": blocked},
            )
        if name == "browser_read":
            if pending:
                rows = _dialog_rows(pending)
                return ActionResult(
                    Outcome.OK,
                    json.dumps({"pending_dialogs": rows}, ensure_ascii=False),
                    data={"url": page.url, "pending_dialogs": cast(list[JSON], rows)},
                )
            expected_url = args.get("expected_url")
            offset, limit = args.get("offset", 0), args.get("limit", PAGE_TEXT_CHARS)
            if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= PAGE_TEXT_CHARS:
                raise ValueError("Use a non-negative character offset and a bounded limit")
            page_url = page.url
            text = await page.locator("body").inner_text() if expected_url in {None, page_url} else ""
            if (expected_url is not None and expected_url != page_url) or page.url != page_url:
                return ActionResult(
                    Outcome.ERROR, "The page URL changed; observe it again", error_code="browser_page_changed"
                )
            end = offset + limit
            body = text[offset:end]
            data = await _page_evidence(page, body)
            if args or end < len(text):
                data.update(offset=offset, next_offset=end if end < len(text) else None)
            return ActionResult(Outcome.OK, body, data=data)
        if name == "browser_dialog":
            if not pending:
                raise ValueError("No native dialog is pending")
            if page.url != args.get("expected_url"):
                raise ValueError("Page changed since approval")
            action = args.get("action")
            if action not in {"accept", "dismiss"}:
                raise ValueError("Dialog action must be accept or dismiss")
            prompt_text = args.get("prompt_text")
            if prompt_text is not None and (not isinstance(prompt_text, str) or len(prompt_text) > DIALOG_PROMPT_CHARS):
                raise ValueError("prompt_text must be a string of at most 2000 characters")
            dialog_id = args.get("dialog_id")
            if len(pending) > 1 and dialog_id is None:
                ids = ", ".join(entry.id for entry in pending)
                return ActionResult(
                    Outcome.ERROR,
                    f"Multiple dialogs pending; pass dialog_id (candidates: {ids})",
                    Effect.NONE,
                    error_code="browser_dialog_ambiguous",
                )
            entry = pending[0] if dialog_id is None else next((d for d in pending if d.id == dialog_id), None)
            if entry is None:
                raise ValueError("Unknown dialog_id")
            effects.dispatched = True
            if action == "accept":
                text = prompt_text if entry.type == "prompt" and isinstance(prompt_text, str) else None
                await entry.dialog.accept(text)
            else:
                await entry.dialog.dismiss()
            pending.remove(entry)
            return ActionResult(
                Outcome.OK,
                "Dialog responded",
                Effect.APPLIED,
                verification=page.url,
                data={
                    "dialog_id": entry.id,
                    "type": entry.type,
                    "action": action,
                    "url": page.url,
                },
            )
        if name in {"browser_click", "browser_fill"}:
            if pending:
                raise ValueError("A native dialog is pending; respond with browser_dialog first")
            if page.url != args.get("expected_url"):
                raise ValueError("Page changed since approval")
            locator = page.locator(str(args["selector"]))
            if await locator.count() != 1:
                raise ValueError("Selector must identify exactly one element")
            from playwright.async_api import TimeoutError as PlaywrightTimeoutError

            effects.dispatched = True
            try:
                if name == "browser_fill":
                    await locator.fill(str(args["text"]), timeout=10_000)
                else:
                    await locator.click(timeout=10_000)
            except PlaywrightTimeoutError:
                # A dialog opened by the action blocks the renderer ack; the held dialog
                # itself proves the input landed, so settle as applied instead of unknown.
                if not pending:
                    raise
            if pending:
                return ActionResult(
                    Outcome.OK,
                    "Browser action completed; a native dialog is pending — call browser_read then browser_dialog",
                    Effect.APPLIED,
                    verification=page.url,
                    data={"url": page.url, "pending_dialogs": len(pending)},
                )
            return ActionResult(
                Outcome.OK,
                "Browser action completed",
                Effect.APPLIED,
                verification=page.url,
                data=await _page_evidence(page),
            )
        raise ValueError("Unknown browser capability")

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()


async def serve() -> None:
    worker = Worker()
    try:
        while True:
            line = await asyncio.to_thread(sys.stdin.buffer.readline, MAX_FRAME + 1)
            if not line:
                return
            if len(line) > MAX_FRAME or not line.endswith(b"\n"):
                return
            try:
                request = decode_request(line)
            except ValueError:
                return
            result = await worker.invoke(request["method"], request["arguments"], request["context"])
            frame = encode_response(request["id"], result)
            sys.stdout.buffer.write(frame)
            sys.stdout.buffer.flush()
    finally:
        await worker.close()


if __name__ == "__main__":
    asyncio.run(serve())

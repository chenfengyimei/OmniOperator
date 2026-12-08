"""Private Worker workspaces and DEV-05.1 engineering-split copies.

The Router plans a coding Worker against a git revision of the conversation's selected
workspace. This adapter prepares the actual independent copy (a detached linked worktree,
the DEV-02 primitive), captures its unified patch with the fixed git configuration, and
materializes a verification Worker's copy with the pending patches applied. Only platform
code chooses the argv; the model never supplies repository or git options.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast
from uuid import UUID

from omni.domain.contracts import JSON, BusinessError
from omni.domain.repository_tools import (
    MAX_OUTPUT_CHARS,
    MAX_PATCH_CHARS,
    git_argv,
    git_env,
    normalize_baseline,
    parse_patch_files,
    patch_digest,
)

from .permissions import private_path

PENDING_FILE = ".owa-pending.json"


def _canonical_run_id(run_id: str) -> bool:
    try:
        return str(UUID(run_id)) == run_id
    except ValueError:
        return False


def _decoded(result: subprocess.CompletedProcess[bytes], limit: int = MAX_OUTPUT_CHARS) -> dict[str, object]:
    stdout = result.stdout or b""
    stderr = result.stderr or b""
    truncated = len(stdout) > limit or len(stderr) > limit
    return {
        "code": result.returncode,
        "stdout": stdout[:limit].decode("utf-8", "replace"),
        "stderr": stderr[:limit].decode("utf-8", "replace"),
        "truncated": truncated,
    }


class WorkspacePolicy:
    def __init__(self, home: Path, installed_package: Path) -> None:
        self.home, self.installed_package = home.resolve(), installed_package.resolve()

    def validate(self, value: str) -> None:
        if not value:
            return
        path = Path(value).expanduser()
        if not path.is_absolute() or not path.is_dir() or path.is_symlink() or path.is_junction():
            raise BusinessError("invalid_workspace", "Choose an existing absolute workspace directory", status=422)
        path = path.resolve()
        dedicated = self.home / "workspace"
        if path != dedicated and (path.is_relative_to(self.home) or self.home.is_relative_to(path)):
            raise BusinessError(
                "private_workspace", "Workspace cannot expose instance control or private data", status=422
            )
        if path.is_relative_to(self.installed_package) or self.installed_package.is_relative_to(path):
            raise BusinessError("installed_workspace", "Workspace cannot expose the running installation", status=422)


class WorkerWorkspaces:
    def __init__(self, home: Path) -> None:
        self._root = home.resolve() / "owa-workspaces"

    def prepare(self, run_id: str) -> str:
        try:
            if not _canonical_run_id(run_id):
                raise ValueError("Expected a canonical Worker identity")
            folder = self._root / run_id
            for path in (self._root, folder):
                if path.is_symlink() or path.is_junction() or path.resolve() != path:
                    raise OSError("Worker workspace cannot contain links")
                path.mkdir(mode=0o700, exist_ok=True)
                private_path(path, directory=True)
        except (OSError, ValueError):
            raise BusinessError(
                "owa_workspace_unavailable", "The private Worker workspace cannot be prepared"
            ) from None
        return str(folder)

    async def _git(
        self,
        cwd: Path | str,
        args: list[str],
        *,
        stdin: bytes | None = None,
        timeout_s: float = 30.0,
        extra_env: Mapping[str, str] | None = None,
    ) -> dict[str, object]:
        argv = git_argv(*args)
        env = git_env(os.environ)
        if extra_env:
            env.update(extra_env)

        def run() -> subprocess.CompletedProcess[bytes]:
            return subprocess.run(
                argv,
                check=False,
                cwd=str(cwd),
                input=stdin,
                capture_output=True,
                timeout=timeout_s,
                env=env,
            )

        try:
            return _decoded(await asyncio.to_thread(run))
        except FileNotFoundError:
            return {"code": None, "stdout": "", "stderr": "", "truncated": False, "unavailable": True}
        except subprocess.TimeoutExpired:
            return {"code": None, "stdout": "", "stderr": "", "truncated": False, "timed_out": True}
        except OSError as exc:
            return {"code": None, "stdout": "", "stderr": str(exc), "truncated": False}

    @staticmethod
    def _git_root(repo: Path) -> str:
        try:
            resolved = repo.resolve(strict=True)
        except OSError:
            raise BusinessError(
                "owa_checkout_not_repository", "The selected workspace directory no longer exists", status=409
            ) from None
        if not resolved.is_dir() or repo.is_symlink() or repo.is_junction():
            raise BusinessError(
                "owa_checkout_not_repository", "The selected workspace must be a plain directory", status=409
            )
        return str(resolved)

    async def prepare_repository(self, run_id: str, repo: str, base: str) -> dict[str, JSON]:
        """Create (idempotently) the private detached checkout for one Worker task."""
        if not _canonical_run_id(run_id):
            raise BusinessError("owa_workspace_unavailable", "Expected a canonical Worker identity")
        root = Path(self._git_root(Path(repo)))
        top = await self._git(root, ["rev-parse", "--show-toplevel"])
        if top.get("code") != 0:
            raise BusinessError(
                "owa_checkout_not_repository", "The selected workspace is not a git repository root", status=409
            )
        try:
            toplevel = Path(str(top["stdout"]).strip()).resolve(strict=True)
        except (OSError, ValueError):
            raise BusinessError(
                "owa_checkout_not_repository", "The selected workspace repository root cannot be resolved", status=409
            ) from None
        if os.path.normcase(str(toplevel)) != os.path.normcase(str(root)):
            raise BusinessError(
                "owa_checkout_not_repository",
                "The selected workspace must be the git repository root",
                status=409,
            )
        resolved = await self._git(root, ["rev-parse", "--verify", base + "^{commit}"])
        baseline = normalize_baseline(resolved.get("stdout", "")) if resolved.get("code") == 0 else ""
        if resolved.get("unavailable") or resolved.get("timed_out"):
            raise BusinessError("owa_checkout_unavailable", "git is unavailable for the engineering copy", status=503)
        if not baseline:
            raise BusinessError(
                "owa_checkout_base_invalid", "The requested repository revision does not exist", status=409
            )
        target = self._root / run_id
        existing = self._existing_checkout(target, baseline)
        if existing is not None:
            return existing
        try:
            self._root.mkdir(mode=0o700, exist_ok=True)
            private_path(self._root, directory=True)
            if target.exists():
                if any(target.iterdir()):
                    raise OSError("target is not empty")
                target.rmdir()
            created = await self._git(root, ["worktree", "add", "--detach", str(target), baseline])
            if created.get("code") != 0:
                exists = target.exists()
                raise BusinessError(
                    "owa_checkout_failed",
                    "The independent repository copy could not be created"
                    + ("; the target directory appeared and needs review" if exists else ""),
                    status=409,
                )
            landed = await self._git(target, ["rev-parse", "HEAD"])
            landed_baseline = normalize_baseline(landed.get("stdout", "")) if landed.get("code") == 0 else ""
            if landed_baseline != baseline:
                raise BusinessError(
                    "owa_checkout_failed", "The independent repository copy landed on another revision", status=409
                )
        except (OSError, ValueError):
            raise BusinessError(
                "owa_workspace_unavailable", "The private engineering copy cannot be prepared"
            ) from None
        return {
            "workspace": str(target),
            "baseline": baseline,
            "repo": str(root),
            "base": base,
            "worktree": "linked",
        }

    def _existing_checkout(self, target: Path, baseline: str) -> dict[str, JSON] | None:
        if not target.is_dir() or target.is_symlink() or target.is_junction():
            return None
        try:
            head = subprocess.run(
                git_argv("rev-parse", "HEAD"),
                check=False,
                cwd=str(target),
                capture_output=True,
                timeout=10,
                env=git_env(os.environ),
            )
        except (OSError, subprocess.SubprocessError):
            return None
        landed = normalize_baseline(head.stdout.decode("utf-8", "replace")) if head.returncode == 0 else ""
        if landed != baseline:
            return None
        return {
            "workspace": str(target),
            "baseline": landed,
            "base": baseline,
            "worktree": "linked",
            "reused": True,
        }

    async def _untracked(self, root: Path) -> list[str]:
        listed = await self._git(root, ["ls-files", "--others", "--exclude-standard", "-z"])
        if listed.get("code") != 0 or listed.get("unavailable") or listed.get("timed_out"):
            # A failed enumeration must not silently drop new files from the patch; the
            # caller retries once the repository is readable again.
            raise BusinessError(
                "owa_patch_unavailable",
                "The pending new files could not be enumerated; retry the patch capture",
                retryable=True,
                status=503,
            )
        return [item for item in str(listed.get("stdout") or "").split("\x00") if item]

    async def capture_patch(self, workspace: str, baseline: str) -> dict[str, JSON]:
        """Read the settled unified patch of a coding copy against its admitted baseline.

        The patch is generated against a private temporary index seeded from the real one,
        so intent-to-add marking of new files never mutates the working copy's actual index:
        staged deletions, additions and edits survive the capture byte-for-byte, and a held
        real index lock cannot block or corrupt the export.
        """
        root = Path(self._git_root(Path(workspace)))
        expected = normalize_baseline(baseline)
        if not expected:
            raise BusinessError("owa_patch_baseline_invalid", "The capture baseline is invalid", status=409)
        head = await self._git(root, ["rev-parse", "HEAD"])
        landed = normalize_baseline(head.get("stdout", "")) if head.get("code") == 0 else ""
        if landed != expected:
            raise BusinessError(
                "owa_patch_baseline_changed", "The engineering copy moved off its admitted baseline", status=409
            )
        untracked = await self._untracked(root)
        located = await self._git(root, ["rev-parse", "--absolute-git-dir"])
        if located.get("code") != 0:
            raise BusinessError(
                "owa_patch_unavailable", "The repository index location could not be read", retryable=True, status=503
            )
        git_dir = Path(str(located["stdout"]).strip())
        handle, temp_name = tempfile.mkstemp(prefix="owa-capture-index-")
        os.close(handle)
        temp_index = Path(temp_name)
        private = {"GIT_INDEX_FILE": str(temp_index)}
        try:
            real_index = git_dir / "index"
            if real_index.is_file():
                shutil.copyfile(real_index, temp_index)
            else:
                seeded = await self._git(root, ["read-tree", expected], extra_env=private)
                if seeded.get("code") != 0:
                    raise BusinessError(
                        "owa_patch_unavailable",
                        "The capture index could not be seeded",
                        retryable=True,
                        status=503,
                    )
            if untracked:
                # `git diff` never shows new files; mark them intent-to-add in the private
                # index so the settled patch carries their full content.
                added = await self._git(root, ["add", "-N", "--", *untracked], extra_env=private)
                if added.get("code") != 0:
                    raise BusinessError(
                        "owa_patch_index_busy",
                        "New files could not be marked in the capture index; retry the patch capture",
                        retryable=True,
                        status=503,
                    )
            diff = await self._git(
                root,
                [
                    "diff",
                    "--no-color",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--unified=3",
                    "--src-prefix=a/",
                    "--dst-prefix=b/",
                    expected,
                ],
                extra_env=private,
            )
        finally:
            for path in (temp_index, Path(temp_name + ".lock")):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
        if diff.get("unavailable") or diff.get("timed_out"):
            raise BusinessError("owa_patch_unavailable", "git is unavailable to capture the pending patch", status=503)
        if diff.get("code") != 0:
            raise BusinessError("owa_patch_unavailable", "The pending patch could not be read", status=503)
        patch = str(diff["stdout"])[:MAX_PATCH_CHARS]
        truncated = bool(diff.get("truncated")) or len(str(diff["stdout"])) > MAX_PATCH_CHARS
        changed = parse_patch_files(patch)
        return {
            "patch": patch,
            "patch_sha256": patch_digest(patch) if patch else "",
            "changed_files": cast(JSON, changed),
            "truncated": truncated,
            "baseline": expected,
            "workspace": str(root),
        }

    async def materialize_verification(
        self, run_id: str, repo: str, baseline: str, patches: Sequence[Mapping[str, JSON]]
    ) -> dict[str, JSON]:
        """Create the verification copy and apply the pending patches without merging them."""
        prepared = await self.prepare_repository(run_id, repo, baseline)
        expected = str(prepared["baseline"])
        workspace = Path(str(prepared["workspace"]))
        requested = [
            {"task_key": str(item.get("task_key", "")), "patch_sha256": str(item.get("patch_sha256", ""))}
            for item in patches
        ]
        stored = self._read_pending(workspace)
        if stored is not None and stored.get("baseline") == expected and stored.get("patches") == cast(JSON, requested):
            return {**stored, "workspace": str(workspace), "reused": True}
        applied: list[str] = []
        conflicts: list[dict[str, JSON]] = []
        for item in patches:
            key = str(item.get("task_key", ""))
            text = str(item.get("patch", ""))
            digest = str(item.get("patch_sha256", ""))
            if not text:
                applied.append(key)
                continue
            checked = await self._git(
                workspace,
                ["apply", "--check", "--whitespace=nowarn", "-"],
                stdin=text.encode("utf-8"),
            )
            if checked.get("code") != 0:
                conflicts.append(
                    {
                        "task_key": key,
                        "patch_sha256": digest,
                        "reason": "patch_conflict",
                        "detail": str(checked.get("stderr") or checked.get("stdout"))[:200],
                    }
                )
                continue
            applied_result = await self._git(
                workspace,
                ["apply", "--whitespace=nowarn", "-"],
                stdin=text.encode("utf-8"),
            )
            if applied_result.get("code") == 0:
                applied.append(key)
            else:
                conflicts.append(
                    {
                        "task_key": key,
                        "patch_sha256": digest,
                        "reason": "patch_apply_unknown",
                        "detail": str(applied_result.get("stderr") or applied_result.get("stdout"))[:200],
                    }
                )
        summary: dict[str, JSON] = {
            "baseline": expected,
            "applied": cast(JSON, applied),
            "conflicts": cast(JSON, conflicts),
            "patches": cast(JSON, requested),
            "workspace": str(workspace),
        }
        self._write_pending(workspace, summary)
        return summary

    @staticmethod
    def _read_pending(workspace: Path) -> dict[str, JSON] | None:
        target = workspace / PENDING_FILE
        try:
            if target.is_symlink() or not target.is_file():
                return None
            value = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return cast(dict[str, JSON], value) if isinstance(value, dict) else None

    @staticmethod
    def _write_pending(workspace: Path, summary: dict[str, JSON]) -> None:
        target = workspace / PENDING_FILE
        try:
            if target.is_symlink():
                return
            target.write_text(json.dumps(summary, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        except OSError:
            return

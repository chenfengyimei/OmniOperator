"""Local container-engine isolation backend. Never starts, installs or pulls an engine or image.

The backend only speaks the documented local container command-line contract. Every
engine invocation is a bounded owned child process, and a missing engine or image is
reported as unavailable instead of downgrading to trusted host execution.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import shutil
import stat
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from omni.application.ports import Record
from omni.domain.contracts import BusinessError
from omni.domain.execution_isolation import (
    DEFAULT_CPU,
    DEFAULT_DISK,
    DEFAULT_MEMORY,
    DEFAULT_PIDS,
    FORMAT_PROBE,
    PROTOCOL,
    probe_declarations,
    probe_limitations,
    probe_record,
    target_record,
)

from .permissions import private_path
from .processes import OwnedProcess

DEFAULT_IMAGE = "omnioperator:v2-local"
ENGINE_ENV = "OMNI_ISOLATION_ENGINE"
IMAGE_ENV = "OMNI_ISOLATION_IMAGE"
MAX_COMMAND_OUTPUT = 65536
PROBE_TTL_S = 5.0
CONTAINER_NAME = "omni-isolation-"
OUTPUT_TARGET = "/output"
INPUT_TARGET = "/inputs"
MAX_OUTPUT_FILES = 64
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
JOB_PATTERN = re.compile(r"^[0-9a-f-]{36}$")


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


CommandRunner = Callable[[list[str], float], Awaitable[CommandResult]]


class EngineCommandError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def job_container_name(job_id: str) -> str:
    if JOB_PATTERN.fullmatch(job_id) is None:
        raise BusinessError("isolation_job_invalid", "Isolation job identity is invalid", status=422)
    return CONTAINER_NAME + job_id


def _bounded(text: str, limit: int = MAX_COMMAND_OUTPUT) -> str:
    raw = text.encode("utf-8", errors="replace")
    return raw[:limit].decode("utf-8", errors="replace")


async def run_owned_command(argv: list[str], timeout: float) -> CommandResult:
    """One bounded owned child; a timeout terminates the whole owned process group."""
    process = await OwnedProcess.spawn(
        argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        limit=MAX_COMMAND_OUTPUT,
    )
    assert process.process.stdout is not None and process.process.stderr is not None
    try:
        stdout, stderr = await asyncio.wait_for(
            asyncio.gather(process.process.stdout.read(), process.process.stderr.read()),
            max(0.1, timeout),
        )
        code = process.process.returncode
        if code is None:
            await process.process.wait()
            code = process.process.returncode
        if code is None:
            raise EngineCommandError("isolation_engine_failed")
        return CommandResult(
            code, _bounded(stdout.decode("utf-8", errors="replace")), _bounded(stderr.decode("utf-8", errors="replace"))
        )
    except TimeoutError as exc:
        await process.terminate(5)
        raise EngineCommandError("isolation_engine_timeout") from exc
    except BaseException:
        if not process.reclaimed:
            await process.terminate(5)
        raise
    finally:
        if not process.reclaimed:
            await process.terminate(1)


class ContainerIsolationBackend:
    """Fixed image plus fixed container flags; the model never chooses an image or a mount."""

    kind = "container"

    def __init__(
        self,
        *,
        platform: str,
        output_root: str,
        image: str = "",
        engine: str = "",
        command_runner: CommandRunner | None = None,
        clock: Callable[[], float] = time.monotonic,
        instance_id: str = "",
    ) -> None:
        self.platform = platform
        self.image = (image or os.environ.get(IMAGE_ENV, "") or DEFAULT_IMAGE).strip()
        self.engine = (engine or os.environ.get(ENGINE_ENV, "")).strip()
        self.output_root = output_root
        self.instance_id = instance_id
        self._runner = command_runner or run_owned_command
        self._clock = clock
        self._probe_at = -PROBE_TTL_S
        self._probe: Record | None = None
        self._closed = False
        if "\x00" in self.image or not self.image or len(self.image) > 200:
            raise BusinessError("isolation_image_invalid", "The pinned isolation image is invalid", status=422)

    # ------------------------------------------------------------ discovery

    def declaration(self) -> Record:
        return {
            "kind": "container",
            "platform": self.platform,
            "image": self.image,
            "engine": self.engine or None,
            "declared": list(probe_declarations()),
            "limitations": list(probe_limitations()),
            "verified": False,
        }

    def _resolve_engine(self) -> tuple[str, str]:
        if self.engine:
            resolved = shutil.which(self.engine) if not os.path.isabs(self.engine) else self.engine
            if not resolved or not Path(resolved).is_file():
                return "", self.engine
            return resolved, self.engine
        for candidate in ("docker", "podman"):
            resolved = shutil.which(candidate)
            if resolved:
                return resolved, candidate
        return "", ""

    def _engine_kind(self, resolved: str) -> str:
        name = Path(resolved).stem.casefold()
        return "podman" if "podman" in name else "docker"

    async def _run(self, argv: list[str], timeout: float) -> CommandResult:
        return await self._runner(argv, timeout)

    async def _server_version(self, engine: str) -> str:
        result = await self._run([engine, "version", "--format", "{{.Server.Version}}"], 5)
        if result.returncode != 0:
            raise EngineCommandError("container_engine_unavailable")
        version = result.stdout.strip().splitlines()[-1].strip() if result.stdout.strip() else ""
        if not version or len(version) > 80 or "\x00" in version:
            raise EngineCommandError("container_engine_unavailable")
        return version

    async def _image_id(self, engine: str) -> str:
        result = await self._run([engine, "image", "inspect", "--format", "{{.Id}}", self.image], 10)
        if result.returncode != 0:
            raise EngineCommandError("isolation_image_missing")
        image_id = result.stdout.strip().splitlines()[-1].strip() if result.stdout.strip() else ""
        if re.fullmatch(r"sha256:[0-9a-f]{64}", image_id) is None:
            raise EngineCommandError("isolation_image_missing")
        return image_id

    async def probe(self) -> Record:
        now = self._clock()
        if self._probe is not None and self._probe.get("state") != "not_probed" and now - self._probe_at < PROBE_TTL_S:
            return self._probe
        probe = await self._probe_uncached()
        self._probe, self._probe_at = probe, self._clock()
        return probe

    async def _probe_uncached(self) -> Record:
        resolved, requested = self._resolve_engine()
        backend = (
            self._engine_kind(resolved) if resolved else (requested if requested in {"docker", "podman"} else None)
        )
        checked_at = _now()
        if not resolved:
            return probe_record(
                {
                    "format": FORMAT_PROBE,
                    "platform": self.platform,
                    "backend": backend,
                    "state": "unavailable",
                    "engine_version": "",
                    "image": self.image,
                    "image_id": "",
                    "reason": "container_engine_unavailable",
                    "limitations": list(probe_limitations()),
                    "checked_at": checked_at,
                }
            )
        try:
            version = await self._server_version(resolved)
            image_id = await self._image_id(resolved)
        except EngineCommandError as exc:
            return probe_record(
                {
                    "format": FORMAT_PROBE,
                    "platform": self.platform,
                    "backend": backend,
                    "state": "unavailable",
                    "engine_version": "",
                    "image": self.image,
                    "image_id": "",
                    "reason": exc.code,
                    "limitations": list(probe_limitations()),
                    "checked_at": checked_at,
                }
            )
        return probe_record(
            {
                "format": FORMAT_PROBE,
                "platform": self.platform,
                "backend": backend,
                "state": "available",
                "engine_version": version,
                "image": self.image,
                "image_id": image_id,
                "reason": "",
                "limitations": list(probe_limitations()),
                "checked_at": checked_at,
            }
        )

    async def target(self) -> Record:
        probe = await self.probe()
        if probe["state"] != "available":
            raise BusinessError(
                "isolation_unavailable",
                "Isolated execution is unavailable on this host",
                status=503,
                retryable=False,
            )
        return target_record(
            {
                "backend": probe["backend"],
                "platform": self.platform,
                "image": self.image,
                "image_id": probe["image_id"],
                "engine_version": probe["engine_version"],
                "protocol": PROTOCOL,
            }
        )

    async def health(self) -> Record:
        probe = await self.probe()
        return {
            "backend": probe["backend"],
            "state": probe["state"],
            "reason": probe["reason"],
            "image": probe["image"],
            "engine_version": probe["engine_version"],
            "checked_at": probe["checked_at"],
        }

    # ------------------------------------------------------------- execution

    def _output_root(self) -> Path:
        root = Path(self.output_root)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if root.is_symlink() or root.is_junction():
            raise BusinessError("isolation_output_unsafe", "Isolation output root cannot be a link", status=503)
        private_path(root, directory=True)
        return root.resolve(strict=True)

    def _output_dir(self, job_id: str) -> Path:
        root = self._output_root()
        target = root / job_id
        if target.exists():
            raise BusinessError("isolation_output_conflict", "Isolation output directory already exists", status=409)
        target.mkdir(mode=0o700)
        private_path(target, directory=True)
        resolved = target.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise BusinessError("isolation_output_unsafe", "Isolation output directory escapes its root", status=503)
        return resolved

    def _mount_source(self, workspace_root: str, relative: str) -> Path:
        if not workspace_root:
            raise BusinessError("isolation_workspace_required", "Read-only inputs require a workspace", status=422)
        workspace = Path(workspace_root).resolve(strict=True)
        candidate = (workspace / relative).resolve(strict=True)
        current = candidate
        while True:
            if current.is_symlink() or current.is_junction():
                raise BusinessError("isolation_input_unsafe", "Task inputs cannot contain links", status=422)
            if current == workspace or current.parent == current:
                break
            current = current.parent
        if not candidate.is_relative_to(workspace):
            raise BusinessError("isolation_input_unsafe", "Task input escapes the allowed workspace", status=422)
        return candidate

    def _create_argv(self, request: Record, output: Path, inputs: list[tuple[Path, str]]) -> list[str]:
        engine = cast(str, request["engine"])
        limits = cast(Record, request["limits"])
        target = target_record(request["target"])
        cpu = float(cast(float, limits["cpu"]))
        memory = int(cast(int, limits["memory_bytes"]))
        pids = int(cast(int, limits["pids"]))
        disk = int(cast(int, limits["disk_bytes"]))
        name = job_container_name(cast(str, request["job_id"]))
        argv: list[str] = [
            engine,
            "create",
            "--pull",
            "never",
            "--name",
            name,
            "--label",
            "org.omnioperator.isolation=" + cast(str, request["job_id"]),
            "--label",
            "org.omnioperator.instance=" + re.sub(r"[^A-Za-z0-9_.-]", "", self.instance_id)[:80],
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(pids),
            "--memory",
            str(memory),
            "--memory-swap",
            str(memory),
            "--cpus",
            f"{cpu:.2f}",
            "--user",
            cast(str, request["user"]),
            "--init",
            "--workdir",
            OUTPUT_TARGET,
            "--tmpfs",
            f"{OUTPUT_TARGET}:rw,noexec,nosuid,size={disk},mode=0700",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=67108864,mode=1777",
        ]
        for index, (source, _relative) in enumerate(inputs):
            argv.extend(["--mount", f"type=bind,source={source},target={INPUT_TARGET}/{index},readonly"])
        argv.append(target["image"])
        argv.extend(cast(list[str], request["argv"]))
        return argv

    async def _cleanup_container(self, engine: str, name: str) -> tuple[bool, str]:
        try:
            removed = await self._run([engine, "rm", "--force", name], 30)
        except EngineCommandError as exc:
            return False, exc.code
        if removed.returncode != 0:
            if _absent(removed.stderr):
                return True, "isolation_container_absent"
            return False, "isolation_cleanup_failed"
        try:
            inspected = await self._run([engine, "inspect", "--format", "{{.Id}}", name], 10)
        except EngineCommandError as exc:
            # Absence proof is produced by the engine refusing an unknown container.
            return (exc.code == "isolation_engine_failed", "isolation_cleanup_unproven")
        if inspected.returncode == 0:
            return False, "isolation_cleanup_unconfirmed"
        return (
            (True, "isolation_container_absent") if _absent(inspected.stderr) else (False, "isolation_cleanup_unproven")
        )

    async def execute(
        self,
        request: Record,
        *,
        on_started: Callable[[Record], Awaitable[None]],
        before_dispatch: Callable[[], Awaitable[None]],
    ) -> Record:
        probe = await self.probe()
        if probe["state"] != "available":
            return {
                "dispatched": False,
                "error_code": probe["reason"] or "isolation_unavailable",
                "container_ref": None,
                "cleanup_complete": False,
                "receipt": None,
            }
        engine_path, _ = self._resolve_engine()
        engine = engine_path or cast(str, request.get("engine", ""))
        if not engine:
            return {
                "dispatched": False,
                "error_code": "container_engine_unavailable",
                "container_ref": None,
                "cleanup_complete": False,
                "receipt": None,
            }
        target = target_record(request["target"])
        if target["image_id"] != probe["image_id"] or target["image"] != self.image:
            return {
                "dispatched": False,
                "error_code": "isolation_target_changed",
                "container_ref": None,
                "cleanup_complete": False,
                "receipt": None,
            }
        job_id = cast(str, request["job_id"])
        try:
            output = self._output_dir(job_id)
            inputs = [
                (self._mount_source(cast(str, request["workspace_root"]), relative), relative)
                for relative in cast(list[str], request["input_paths"])
            ]
        except OSError as exc:
            return {
                "dispatched": False,
                "error_code": "isolation_input_unsafe",
                "container_ref": None,
                "cleanup_complete": False,
                "receipt": None,
                "cleanup_reason": type(exc).__name__,
            }
        create = self._create_argv({**request, "engine": engine}, output, inputs)
        name = job_container_name(job_id)
        started = time.monotonic()
        container = ""
        try:
            await before_dispatch()
            try:
                created = await self._run(create, 30)
            except EngineCommandError as exc:
                # A create timeout is ambiguous; prove absence instead of assuming it.
                cleanup = await self._cleanup_container(engine, name)
                return {
                    "dispatched": True,
                    "error_code": exc.code,
                    "container_ref": None,
                    "cleanup_complete": cleanup[0],
                    "cleanup_reason": cleanup[1],
                    "receipt": None,
                }
            if created.returncode != 0:
                cleanup = await self._cleanup_container(engine, name)
                return {
                    "dispatched": True,
                    "error_code": "isolation_create_failed",
                    "container_ref": None,
                    "cleanup_complete": cleanup[0],
                    "cleanup_reason": cleanup[1],
                    "receipt": None,
                }
            container = self._parse_container_id(created.stdout)
            await on_started({"container_ref": container or name})
            started_run = await self._run([engine, "start", container or name], 30)
            if started_run.returncode != 0:
                cleanup = await self._cleanup_container(engine, name)
                return {
                    "dispatched": True,
                    "error_code": "isolation_start_failed",
                    "container_ref": container or name,
                    "cleanup_complete": cleanup[0],
                    "cleanup_reason": cleanup[1],
                    "receipt": None,
                }
            timed_out = False
            cancelled = False
            exit_code: int | None = None
            try:
                waited = await self._run([engine, "wait", container or name], float(request["timeout_s"]))
            except EngineCommandError as exc:
                timed_out = exc.code == "isolation_engine_timeout"
                cancelled = False
                if not timed_out:
                    cleanup = await self._cleanup_container(engine, name)
                    return {
                        "dispatched": True,
                        "error_code": exc.code,
                        "container_ref": container or name,
                        "cleanup_complete": cleanup[0],
                        "cleanup_reason": cleanup[1],
                        "receipt": None,
                    }
                await self._run([engine, "kill", container or name], 10)
                timed_out = True
                try:
                    inspected = await self._run(
                        [engine, "inspect", "--format", "{{.State.ExitCode}}", container or name], 10
                    )
                    exit_code = int(inspected.stdout.strip().splitlines()[-1].strip())
                except (EngineCommandError, ValueError, IndexError):
                    exit_code = None
            else:
                exit_code = self._parse_exit(waited.stdout)
            logs = await self._collect_logs(engine, container or name)
            await self._copy_outputs(engine, container or name, output)
            outputs = self._outputs(output)
            duration = int((time.monotonic() - started) * 1000)
            cleanup = await self._cleanup_container(engine, name)
            return {
                "dispatched": True,
                "error_code": "",
                "container_ref": container or name,
                "timed_out": timed_out,
                "cancelled": cancelled,
                "receipt": {
                    "exit_code": exit_code,
                    "timed_out": timed_out,
                    "cancelled": cancelled,
                    "stdout": logs[0],
                    "stderr": logs[1],
                    "outputs": outputs,
                    "duration_ms": duration,
                    "cleanup": "complete" if cleanup[0] else "failed",
                    "error_code": "isolation_timeout" if timed_out else "",
                },
                "cleanup_complete": cleanup[0],
                "cleanup_reason": cleanup[1],
            }
        except asyncio.CancelledError:
            await self._run_cancelled(engine, name)
            raise
        except BusinessError:
            raise
        except (OSError, ValueError) as exc:
            cleanup = await self._cleanup_container(engine, name) if container else (False, "isolation_create_failed")
            return {
                "dispatched": bool(container),
                "error_code": "isolation_engine_failed",
                "container_ref": container or None,
                "cleanup_complete": cleanup[0],
                "cleanup_reason": cleanup[1] or type(exc).__name__,
                "receipt": None,
            }

    async def _run_cancelled(self, engine: str, name: str) -> None:
        try:
            await self._run([engine, "stop", "--time", "2", name], 10)
        except EngineCommandError:
            pass
        await self._cleanup_container(engine, name)

    async def _collect_logs(self, engine: str, name: str) -> tuple[str, str]:
        try:
            logs = await self._run([engine, "logs", name], 15)
        except EngineCommandError:
            return "", ""
        if logs.returncode != 0:
            return "", ""
        return _bounded(logs.stdout, 4000), _bounded(logs.stderr, 4000)

    async def _copy_outputs(self, engine: str, name: str, output: Path) -> None:
        try:
            await self._run([engine, "cp", f"{name}:{OUTPUT_TARGET}/.", str(output)], 30)
        except EngineCommandError:
            return

    def _outputs(self, output: Path) -> list[Record]:
        rows: list[Record] = []
        root = output.resolve(strict=True)
        for path in sorted(root.rglob("*")):
            if len(rows) >= MAX_OUTPUT_FILES:
                break
            if path.is_symlink() or not path.is_file():
                continue
            info = path.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_OUTPUT_BYTES:
                continue
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            rows.append(
                {
                    "name": path.relative_to(root).as_posix()[:200],
                    "bytes": info.st_size,
                    "sha256": digest.hexdigest(),
                }
            )
        return rows

    @staticmethod
    def _parse_container_id(stdout: str) -> str:
        candidate = stdout.strip().splitlines()[-1].strip() if stdout.strip() else ""
        return candidate if re.fullmatch(r"[0-9a-f]{12,64}", candidate) else ""

    @staticmethod
    def _parse_exit(stdout: str) -> int:
        text = stdout.strip().splitlines()[-1].strip() if stdout.strip() else ""
        try:
            return int(text)
        except ValueError:
            return 255

    # ------------------------------------------------------ cancel/cleanup

    async def cancel(self, job_id: str, timeout_s: float = 10) -> Record:
        resolved, _ = self._resolve_engine()
        if not resolved:
            return {"complete": False, "reason_code": "container_engine_unavailable", "container_ref": None}
        name = job_container_name(job_id)
        try:
            await asyncio.wait_for(self._run([resolved, "stop", "--time", "2", name], timeout_s), max(0.1, timeout_s))
        except (EngineCommandError, TimeoutError):
            pass
        complete, reason = await self._cleanup_container(resolved, name)
        return {"complete": complete, "reason_code": reason, "container_ref": name}

    async def cleanup(self, job_id: str, timeout_s: float = 30) -> Record:
        resolved, _ = self._resolve_engine()
        if not resolved:
            return {"complete": False, "reason_code": "container_engine_unavailable", "container_ref": None}
        name = job_container_name(job_id)
        complete, reason = await self._cleanup_container(resolved, name)
        return {"complete": complete, "reason_code": reason, "container_ref": name}

    async def close(self, timeout_s: float) -> bool:
        self._closed = True
        return True


def _now() -> str:
    import datetime as dt

    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="microseconds")


def _absent(stderr: str) -> bool:
    """The local engine's documented refusal for an unknown container; never a success guess."""
    lowered = stderr.casefold()
    return any(
        marker in lowered for marker in ("no such container", "no such object", "no container with name", "not found")
    )


def default_cpu() -> float:
    return DEFAULT_CPU


def default_limits() -> Record:
    return {
        "cpu": default_cpu(),
        "memory_bytes": DEFAULT_MEMORY,
        "pids": DEFAULT_PIDS,
        "disk_bytes": DEFAULT_DISK,
    }

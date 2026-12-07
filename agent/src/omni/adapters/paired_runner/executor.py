"""Paired-runner executor process: a separate host serving signed engineering operations.

Run one executor per paired machine (``omni-v2 paired-executor --config <file>``). The
process owns its minimal record store and its host-configured workspace roots; it never
opens the control instance database and never stores a pairing secret in SQLite. The
pairing secret is read from a host-managed file and rotated atomically in place.

Trust model (protocol v1): the control and executor share one explicit pairing secret.
Pairing proves knowledge in both directions; every later envelope is signed the same way
and bound to the machine identity, pairing generation and a freshness window. Loopback
HTTP is the first transport; a real cross-machine rollout must add TLS or an authenticated
tunnel, which stays recorded as an unverified condition.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import socket
import sys
import tempfile
import time
from pathlib import Path
from typing import cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ...domain.contracts import BusinessError
from ...domain.paired_runner import (
    FORMAT_CAPABILITIES,
    ISOLATION_TIERS,
    OPERATIONS,
    OS_ISOLATED,
    PROTOCOL,
    REMOTE_COMPLETED,
    REMOTE_NOT_SEEN,
    REMOTE_RUNNING,
    REMOTE_UNKNOWN,
    RUNNER_VERSION,
    TRUSTED_HOST,
    capabilities_sha256,
    control_notice_body,
    fresh_enough,
    now_text,
    pair_response_body,
    receipt_body,
    rotate_body,
    signed,
    status_request_body,
    validate_capabilities,
    validate_dispatch_envelope,
    validate_identity,
    validate_secret,
    validate_timestamp,
    verify_signed,
)
from ..persistence.paired_runner_store import RunnerStore
from .operations import execute_async, validate_workspace

MAX_BODY_BYTES = 524_288
NONCE_WINDOW_S = 300
NONCE_RETENTION_S = 86_400


class ExecutorConfig:
    def __init__(self, document: object) -> None:
        if not isinstance(document, dict):
            raise BusinessError("runner_config_invalid", "Executor configuration must be a JSON object", status=422)
        values = cast(dict[str, object], document)
        self.machine_id = validate_identity(values.get("machine_id"))
        self.name = str(values.get("name") or self.machine_id)
        self.host = str(values.get("host") or "127.0.0.1")
        self.port = int(cast(int, values.get("port", 0)))
        self.port_file = str(values.get("port_file") or "")
        self.store_path = Path(str(values.get("store") or "runner.db"))
        self.secret_file = Path(str(values.get("secret_file") or "pairing.secret"))
        self.control_identity = str(values.get("control_identity") or "")
        raw_tiers = values.get("isolation_tiers") or [TRUSTED_HOST]
        tiers = [str(item) for item in cast(list[object], raw_tiers)]
        for tier in tiers:
            if tier not in ISOLATION_TIERS:
                raise BusinessError("runner_config_invalid", "Unknown isolation tier", status=422)
        # This executor build only implements direct trusted-host execution. It refuses to
        # advertise OS isolation it cannot actually provide (the control keeps the
        # requirement instead of silently downgrading).
        if tiers != [TRUSTED_HOST]:
            raise BusinessError(
                "runner_config_invalid",
                "This executor build provides only trusted_host isolation; os_isolated stays unverified",
                status=422,
            )
        self.isolation_tiers = [TRUSTED_HOST]
        raw_repos = values.get("repos")
        if not isinstance(raw_repos, dict) or not raw_repos:
            raise BusinessError("runner_config_invalid", "At least one repository must be registered", status=422)
        self.repos: dict[str, dict[str, object]] = {}
        for key, raw in cast(dict[str, object], raw_repos).items():
            if not isinstance(raw, dict):
                raise BusinessError("runner_config_invalid", "Repository entry must be an object", status=422)
            row = cast(dict[str, object], raw)
            repo_path = Path(str(row.get("path") or ""))
            if not repo_path.is_absolute() or not repo_path.is_dir():
                raise BusinessError(
                    "runner_config_invalid", "Repository path must be an absolute directory", status=422
                )
            repo_operations = [str(item) for item in cast(list[object], row.get("operations") or list(OPERATIONS))]
            for operation in repo_operations:
                if operation not in OPERATIONS:
                    raise BusinessError("runner_config_invalid", "Unknown repository operation", status=422)
            self.repos[str(key)] = {
                "path": repo_path.resolve(),
                "operations": repo_operations,
                "isolation_tiers": [TRUSTED_HOST],
            }
        repos = self.repos
        self.capabilities = validate_capabilities(
            {
                "format": FORMAT_CAPABILITIES,
                "operations": sorted(
                    {operation for repo in repos.values() for operation in cast(list[str], repo["operations"])}
                ),
                "isolation_tiers": [TRUSTED_HOST],
                "repos": [
                    {
                        "key": key,
                        "operations": repo["operations"],
                        "isolation_tiers": repo["isolation_tiers"],
                    }
                    for key, repo in repos.items()
                ],
                "platform": sys.platform,
                "runner_version": RUNNER_VERSION,
                "max_timeout_s": 300,
            }
        )
        self.capabilities_sha256 = capabilities_sha256(self.capabilities)
        for key, repo in repos.items():
            try:
                validate_workspace(cast(Path, repo["path"]))
            except (OSError, ValueError) as exc:
                raise BusinessError(
                    "runner_config_invalid", f"Repository {key} is not a usable Git work tree", status=422
                ) from exc

    @classmethod
    def load(cls, path: Path) -> ExecutorConfig:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BusinessError("runner_config_invalid", "Executor configuration cannot be read", status=422) from exc
        return cls(document)

    def repo_root(self, key: str) -> Path:
        repo = self.repos.get(key)
        if repo is None:
            raise BusinessError("paired_runner_repo_unknown", "This repository is not registered", status=404)
        return cast(Path, repo["path"])


def _read_secret(path: Path) -> str:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BusinessError(
            "runner_secret_missing", "The host-managed pairing secret file is unavailable", status=503
        ) from exc
    return validate_secret(raw.strip())


def _write_secret(path: Path, value: str) -> None:
    validate_secret(value)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".secret-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(name, 0o600)
        except OSError:
            pass
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _secret_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _now_document(value: str) -> str:
    return validate_timestamp(value, field="issued_at")


def _fresh(value: object, *, now: str | None = None) -> None:
    fresh_enough(value, now=now or now_text(), window_s=NONCE_WINDOW_S)


async def _body(request: Request) -> dict[str, object]:
    length = request.headers.get("content-length")
    if length is not None and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise BusinessError("runner_request_too_large", "Signed runner envelope is too large", status=413)
    parts: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise BusinessError("runner_request_too_large", "Signed runner envelope is too large", status=413)
        parts.append(chunk)
    try:
        value = json.loads(b"".join(parts).decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise BusinessError("paired_runner_request_invalid", "A UTF-8 JSON envelope is required", status=422) from exc
    if not isinstance(value, dict):
        raise BusinessError("paired_runner_request_invalid", "A JSON object envelope is required", status=422)
    return cast(dict[str, object], value)


def _error_response(exc: BusinessError, secret: str | None) -> JSONResponse:
    status = exc.status or 400
    payload: dict[str, object] = {
        "protocol": PROTOCOL,
        "error_code": exc.code,
        "message": exc.message,
    }
    if secret is not None:
        payload = signed(secret, payload)
    return JSONResponse(payload, status_code=status)


def build_app(config: ExecutorConfig) -> FastAPI:
    store = RunnerStore(config.store_path)
    store.initialize()
    store.recover_running(now_text())
    store.prune_nonces(
        _shift(now_text(), -NONCE_RETENTION_S),
    )
    execution_lock = asyncio.Lock()

    def _pairing() -> dict[str, object]:
        row = store.pairing()
        if row is None:
            raise BusinessError("runner_not_paired", "This executor has no active pairing", status=409)
        if row.get("state") != "paired":
            raise BusinessError("runner_pairing_inactive", "This pairing is disconnected or revoked", status=409)
        return row

    app = FastAPI(title="Omni paired runner executor", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(BusinessError)
    async def business_error(_request: Request, error: BusinessError) -> JSONResponse:
        try:
            secret: str | None = _read_secret(config.secret_file)
        except BusinessError:
            secret = None
        return _error_response(error, secret)

    @app.get("/v1/health")
    async def health():
        pairing = store.pairing()
        return {
            "protocol": PROTOCOL,
            "runner_version": RUNNER_VERSION,
            "machine_id": config.machine_id,
            "platform": sys.platform,
            "paired": pairing is not None and pairing.get("state") == "paired",
            "pairing_epoch": int(str(pairing["pairing_epoch"])) if pairing is not None else 0,
            "capabilities_sha256": config.capabilities_sha256,
        }

    @app.post("/v1/pair")
    async def pair(request: Request):
        body = await _body(request)
        secret = _read_secret(config.secret_file)
        verify_signed(secret, body)
        _fresh(body.get("issued_at"))
        machine_id = validate_identity(body.get("machine_id"))
        if machine_id != config.machine_id:
            raise BusinessError("paired_runner_identity_mismatch", "Pairing addresses another machine", status=409)
        control_identity = validate_identity(body.get("control_identity"), field="control_identity")
        if config.control_identity and control_identity != config.control_identity:
            raise BusinessError(
                "runner_control_identity_mismatch", "Another control identity owns this executor", status=403
            )
        challenge = str(body.get("challenge") or "")
        epoch = int(cast(int, body.get("pairing_epoch", 1)))
        prior = store.pairing()
        if prior is not None:
            if str(prior["control_identity"]) != control_identity:
                raise BusinessError("runner_paired_elsewhere", "This executor is paired to another control", status=409)
            if epoch < int(str(prior["pairing_epoch"])):
                raise BusinessError(
                    "paired_runner_epoch_stale", "Pairing generation is older than the stored one", status=409
                )
        store.upsert_pairing(
            control_identity=control_identity,
            pairing_epoch=epoch,
            secret_sha256=_secret_sha256(secret),
            now=now_text(),
        )
        executor_challenge = secrets.token_hex(32)
        response = pair_response_body(
            machine_id=config.machine_id,
            control_identity=control_identity,
            control_challenge=challenge,
            executor_challenge=executor_challenge,
            capabilities=config.capabilities,
            platform=sys.platform,
        )
        return signed(secret, response)

    @app.post("/v1/dispatch")
    async def dispatch(request: Request):
        body = await _body(request)
        secret = _read_secret(config.secret_file)
        pairing = _pairing()
        verify_signed(secret, body)
        _fresh(body.get("issued_at"))
        now = now_text()
        envelope = validate_dispatch_envelope(
            body,
            capabilities=config.capabilities,
            machine_id=config.machine_id,
            pairing_epoch=int(str(pairing["pairing_epoch"])),
            now=now,
        )
        request_id = cast(str, envelope["request_id"])
        action_id = cast(str, envelope["action_id"])
        request_sha256 = cast(str, envelope["request_sha256"])
        prior = store.dispatch(request_id, action_id)
        if prior is not None:
            if str(prior["request_sha256"]) != request_sha256:
                raise BusinessError("idempotency_conflict", "This request already answers another payload", status=409)
            return _replay(secret, prior)
        nonce = cast(str, envelope["nonce"])
        if store.nonce_seen(nonce):
            raise BusinessError("paired_runner_replay", "Signed runner envelope was already used", status=409)
        fence = cast(int, envelope["fence"])
        if fence <= store.max_fence():
            raise BusinessError(
                "paired_runner_fence_superseded", "A newer dispatch already owns this machine", status=409
            )
        if execution_lock.locked():
            raise BusinessError("paired_runner_busy", "The executor is still finishing another dispatch", status=429)
        store.record_nonce(nonce, now)
        store.set_max_fence(fence)
        root = config.repo_root(cast(str, envelope["repo_key"]))
        if not store.begin_dispatch(
            request_id=request_id,
            action_id=action_id,
            request_sha256=request_sha256,
            operation=cast(str, envelope["operation"]),
            repo_key=cast(str, envelope["repo_key"]),
            fence=fence,
            issued_at=cast(str, envelope["issued_at"]),
            deadline_at=cast(str, envelope["deadline_at"]),
            now=now,
        ):
            raise BusinessError("idempotency_conflict", "This dispatch identity already exists", status=409)
        started = time.monotonic()
        try:
            async with execution_lock:
                receipt = await _execute(config, store, secret, envelope, root, started=started)
        except asyncio.CancelledError:
            store.unknown_dispatch(
                request_id=request_id, action_id=action_id, error_code="runner_interrupted", now=now_text()
            )
            raise
        return signed(secret, receipt)

    @app.post("/v1/status")
    async def status(request: Request):
        body = await _body(request)
        secret = _read_secret(config.secret_file)
        _pairing()
        verify_signed(secret, body)
        _fresh(body.get("issued_at"))
        signed_request = status_request_body(
            machine_id=validate_identity(body.get("machine_id")),
            request_id=cast(str, body.get("request_id")),
            action_id=cast(str, body.get("action_id")),
            issued_at=cast(str, body.get("issued_at")),
            nonce=cast(str, body.get("nonce")),
        )
        prior = store.dispatch(signed_request["request_id"], signed_request["action_id"])  # type: ignore[arg-type]
        if prior is None:
            response = {
                "protocol": PROTOCOL,
                "request_id": signed_request["request_id"],
                "action_id": signed_request["action_id"],
                "state": REMOTE_NOT_SEEN,
                "receipt": None,
                "error_code": "",
            }
        elif prior["state"] == "completed":
            response = {
                "protocol": PROTOCOL,
                "request_id": signed_request["request_id"],
                "action_id": signed_request["action_id"],
                "state": REMOTE_COMPLETED,
                "receipt": prior["receipt"],
                "error_code": "",
            }
        elif prior["state"] == "running":
            response = {
                "protocol": PROTOCOL,
                "request_id": signed_request["request_id"],
                "action_id": signed_request["action_id"],
                "state": REMOTE_RUNNING,
                "receipt": None,
                "error_code": "",
            }
        else:
            response = {
                "protocol": PROTOCOL,
                "request_id": signed_request["request_id"],
                "action_id": signed_request["action_id"],
                "state": REMOTE_UNKNOWN,
                "receipt": prior["receipt"],
                "error_code": str(prior.get("error_code") or "runner_execution_unknown"),
            }
        return signed(secret, response)

    @app.post("/v1/rotate")
    async def rotate(request: Request):
        body = await _body(request)
        secret = _read_secret(config.secret_file)
        pairing = _pairing()
        verify_signed(secret, body)
        _fresh(body.get("issued_at"))
        checked = rotate_body(
            machine_id=validate_identity(body.get("machine_id")),
            pairing_epoch=cast(int, body.get("pairing_epoch")),
            new_secret=cast(str, body.get("new_secret")),
            new_pairing_epoch=cast(int, body.get("new_pairing_epoch")),
            issued_at=cast(str, body.get("issued_at")),
            nonce=cast(str, body.get("nonce")),
        )
        if checked["machine_id"] != config.machine_id:
            raise BusinessError("paired_runner_identity_mismatch", "Rotation addresses another machine", status=409)
        if checked["pairing_epoch"] != int(str(pairing["pairing_epoch"])):
            raise BusinessError("paired_runner_epoch_stale", "Rotation does not bind the current pairing", status=409)
        new_secret = cast(str, checked["new_secret"])
        _write_secret(config.secret_file, new_secret)
        store.update_pairing(
            pairing_epoch=cast(int, checked["new_pairing_epoch"]),
            secret_sha256=_secret_sha256(new_secret),
            state="paired",
            now=now_text(),
        )
        return signed(
            new_secret,
            {
                "protocol": PROTOCOL,
                "machine_id": config.machine_id,
                "rotated": True,
                "pairing_epoch": checked["new_pairing_epoch"],
            },
        )

    @app.post("/v1/disconnect")
    async def disconnect(request: Request):
        body = await _body(request)
        secret = _read_secret(config.secret_file)
        pairing = _pairing()
        verify_signed(secret, body)
        _fresh(body.get("issued_at"))
        checked = control_notice_body(
            machine_id=validate_identity(body.get("machine_id")),
            pairing_epoch=cast(int, body.get("pairing_epoch")),
            issued_at=cast(str, body.get("issued_at")),
            nonce=cast(str, body.get("nonce")),
        )
        if checked["machine_id"] != config.machine_id:
            raise BusinessError("paired_runner_identity_mismatch", "Notice addresses another machine", status=409)
        if checked["pairing_epoch"] != int(str(pairing["pairing_epoch"])):
            raise BusinessError("paired_runner_epoch_stale", "Notice does not bind the current pairing", status=409)
        store.deactivate_pairing(now_text())
        return signed(secret, {"protocol": PROTOCOL, "disconnected": True})

    @app.post("/v1/revoke")
    async def revoke(request: Request):
        body = await _body(request)
        secret = _read_secret(config.secret_file)
        pairing = _pairing()
        verify_signed(secret, body)
        _fresh(body.get("issued_at"))
        checked = control_notice_body(
            machine_id=validate_identity(body.get("machine_id")),
            pairing_epoch=cast(int, body.get("pairing_epoch")),
            issued_at=cast(str, body.get("issued_at")),
            nonce=cast(str, body.get("nonce")),
        )
        if checked["machine_id"] != config.machine_id:
            raise BusinessError("paired_runner_identity_mismatch", "Notice addresses another machine", status=409)
        if checked["pairing_epoch"] != int(str(pairing["pairing_epoch"])):
            raise BusinessError("paired_runner_epoch_stale", "Notice does not bind the current pairing", status=409)
        store.delete_pairing()
        return signed(secret, {"protocol": PROTOCOL, "revoked": True})

    return app


def _replay(secret: str, prior: dict[str, object]) -> JSONResponse:
    """A duplicate request returns the stored receipt; it never runs the operation again."""
    if prior.get("state") == "completed":
        return JSONResponse(signed(secret, cast(dict[str, object], prior["receipt"])))
    if prior.get("state") == "running":
        return JSONResponse(
            signed(
                secret,
                {
                    "protocol": PROTOCOL,
                    "request_id": prior["request_id"],
                    "action_id": prior["action_id"],
                    "state": REMOTE_RUNNING,
                    "receipt": None,
                    "error_code": "",
                },
            )
        )
    # A rejected or interrupted attempt may have an unknown effect; the control decides.
    return JSONResponse(
        signed(
            secret,
            {
                "protocol": PROTOCOL,
                "request_id": prior["request_id"],
                "action_id": prior["action_id"],
                "state": REMOTE_UNKNOWN,
                "receipt": prior.get("receipt"),
                "error_code": str(prior.get("error_code") or "runner_execution_unknown"),
            },
        )
    )


async def _execute(
    config: ExecutorConfig,
    store: RunnerStore,
    secret: str,
    envelope: dict[str, object],
    root: Path,
    *,
    started: float,
) -> dict[str, object]:
    request_id = cast(str, envelope["request_id"])
    action_id = cast(str, envelope["action_id"])
    now = now_text()
    if envelope["isolation"] == OS_ISOLATED:
        result_error = "isolation_unavailable"
        receipt = receipt_body(
            request_id=request_id,
            action_id=action_id,
            machine_id=config.machine_id,
            request_sha256=cast(str, envelope["request_sha256"]),
            state="failed",
            operation=cast(str, envelope["operation"]),
            repo_key=cast(str, envelope["repo_key"]),
            baseline={},
            result={"exit_code": None, "timed_out": False, "cancelled": False},
            artifacts=[],
            error_code=result_error,
            duration_ms=0,
            finished_at=now,
        )
        store.complete_dispatch(
            request_id=request_id,
            action_id=action_id,
            receipt=receipt,
            receipt_sha256=cast(str, receipt["receipt_sha256"]),
            now=now,
        )
        return receipt
    deadline_left = max(
        0.0,
        (_epoch(envelope["deadline_at"]) - time.time()),
    )
    try:
        outcome, baseline_document = await execute_async(
            root,
            cast(str, envelope["operation"]),
            cast(dict[str, object], envelope["arguments"]),
            deadline_left_s=min(deadline_left, 300.0),
        )
        error_code = outcome.error_code
        if not error_code and outcome.exit_code not in (None, 0):
            error_code = "repo_check_failed"
        state = "failed" if error_code or outcome.timed_out else "succeeded"
        receipt = receipt_body(
            request_id=request_id,
            action_id=action_id,
            machine_id=config.machine_id,
            request_sha256=cast(str, envelope["request_sha256"]),
            state=state,
            operation=cast(str, envelope["operation"]),
            repo_key=cast(str, envelope["repo_key"]),
            baseline=baseline_document,
            result=outcome.receipt_result(),
            artifacts=outcome.artifacts(),
            error_code=error_code,
            duration_ms=int((time.monotonic() - started) * 1000),
            finished_at=now_text(),
        )
    except asyncio.CancelledError:
        raise
    except (OSError, ValueError, TimeoutError, BusinessError) as exc:
        error_code = exc.code if isinstance(exc, BusinessError) else "runner_execution_unknown"
        receipt = receipt_body(
            request_id=request_id,
            action_id=action_id,
            machine_id=config.machine_id,
            request_sha256=cast(str, envelope["request_sha256"]),
            state="unknown",
            operation=cast(str, envelope["operation"]),
            repo_key=cast(str, envelope["repo_key"]),
            baseline={},
            result={"exit_code": None, "timed_out": False, "cancelled": False},
            artifacts=[],
            error_code=error_code,
            duration_ms=int((time.monotonic() - started) * 1000),
            finished_at=now_text(),
        )
        store.complete_dispatch(
            request_id=request_id,
            action_id=action_id,
            receipt=receipt,
            receipt_sha256=cast(str, receipt["receipt_sha256"]),
            now=now_text(),
        )
        return receipt
    store.complete_dispatch(
        request_id=request_id,
        action_id=action_id,
        receipt=receipt,
        receipt_sha256=cast(str, receipt["receipt_sha256"]),
        now=now_text(),
    )
    return receipt


def _epoch(value: object) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _shift(now: str, seconds: int) -> str:
    from datetime import datetime, timedelta

    return (datetime.fromisoformat(now) + timedelta(seconds=seconds)).isoformat()


def _write_port_file(path: str, host: str, port: int, machine_id: str) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=".port-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            json.dump({"host": host, "port": port, "machine_id": machine_id}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="omni-v2 paired-executor", description="Serve one paired remote runner")
    parser.add_argument("--config", type=Path, required=True, help="Executor JSON configuration")
    parser.add_argument("--check", action="store_true", help="Validate the configuration and print its capabilities")
    arguments = parser.parse_args(argv)
    try:
        config = ExecutorConfig.load(arguments.config)
        _read_secret(config.secret_file)
    except BusinessError as exc:
        print(f"paired-executor: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    if arguments.check:
        print(
            json.dumps(
                {
                    "machine_id": config.machine_id,
                    "capabilities_sha256": config.capabilities_sha256,
                    "capabilities": config.capabilities,
                    "store": str(config.store_path),
                    "endpoint": f"http://{config.host}:{config.port}",
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0
    import uvicorn

    app = build_app(config)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((config.host, config.port))
    sock.listen(2048)
    actual_host, actual_port = cast(tuple[str, int], sock.getsockname()[:2])
    _write_port_file(config.port_file, actual_host, actual_port, config.machine_id)
    server = uvicorn.Server(
        uvicorn.Config(app, log_config=None, access_log=False, lifespan="off", server_header=False, date_header=False)
    )
    server.run(sockets=[sock])
    return 0


if __name__ == "__main__":  # pragma: no cover - process entry point
    raise SystemExit(main())


__all__ = ["ExecutorConfig", "build_app", "main"]

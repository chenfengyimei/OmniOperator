"""Observe Web admissions and expose scoped planning controls to Router runs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import cast

from ..domain.contracts import JSON, ActionResult, BusinessError, InvocationContext, Outcome, ToolSpec
from ..domain.objects import Blob
from ..domain.omniweave import (
    BODY_WORKER_TOOLS,
    JOB_LIVE_STATES,
    OWA_ANDROID_EXECUTE,
    OWA_BODY_EXECUTE,
    OWA_BODY_OBSERVE,
    OWA_BROWSER_EXECUTE,
    OWA_JOB_START,
    OWA_PLAN,
    OWA_STATUS,
    OWA_TERMINAL_CANCEL,
    OWA_TERMINAL_OBSERVE,
    OWA_TERMINAL_OPEN,
    PEER_TOOL_NAMES,
    PEER_TOOLS,
    RULE_MODES,
    RULE_SOURCES,
    WORKER_JOB_ONLY_TOOLS,
    WORKER_WORKSPACE_TOOLS,
    WORKER_WRITE_TOOLS,
    GoalUpdate,
    OmniWeaveMode,
    goal_fingerprint,
)
from ..domain.omniweave_artifacts import (
    ARTIFACT_TOOLS,
    PUBLISH_ARTIFACT,
    READ_SHARED,
    SUBSCRIBE_ARTIFACTS,
    checked_artifact,
)
from .body_runtime import BodyRuntime
from .objects import ObjectService
from .ports import DatabasePort, Record, TurnAdmissionObserver, TurnCancellation, UnitOfWork, WorkerCheckoutPort
from .watchdog import Watchdog


@dataclass(frozen=True)
class OmniWeaveService:
    mode: OmniWeaveMode
    database: DatabasePort
    notify: Callable[[], None]
    objects: ObjectService
    cancel_run: Callable[[str, str], Awaitable[None]]
    worker_tool_specs: tuple[ToolSpec, ...] = ()
    body: BodyRuntime | None = None
    watchdog: Watchdog | None = None
    checkouts: WorkerCheckoutPort | None = None

    def _worker_catalog(self) -> dict[str, ToolSpec]:
        workspace = {
            spec.name: spec
            for spec in self.worker_tool_specs
            if spec.name in WORKER_WORKSPACE_TOOLS and spec.writes == (spec.name in WORKER_WRITE_TOOLS)
        }
        catalog = {**workspace, **{spec.name: spec for spec in (*PEER_TOOLS, *ARTIFACT_TOOLS, OWA_JOB_START)}}
        catalog.update({spec.name: spec for spec in self.worker_tool_specs if spec.name in WORKER_JOB_ONLY_TOOLS})
        if self.body is not None:
            # Registered body capabilities join the worker plan vocabulary; the root
            # Mandate capture and the plan admission still gate every grant by policy.
            catalog.update(
                {
                    OWA_BODY_OBSERVE.name: OWA_BODY_OBSERVE,
                    OWA_BODY_EXECUTE.name: OWA_BODY_EXECUTE,
                    OWA_BROWSER_EXECUTE.name: OWA_BROWSER_EXECUTE,
                    OWA_TERMINAL_OPEN.name: OWA_TERMINAL_OPEN,
                    OWA_TERMINAL_OBSERVE.name: OWA_TERMINAL_OBSERVE,
                    OWA_TERMINAL_CANCEL.name: OWA_TERMINAL_CANCEL,
                    OWA_ANDROID_EXECUTE.name: OWA_ANDROID_EXECUTE,
                }
            )
        return catalog

    def worker_catalog(self) -> dict[str, ToolSpec]:
        """The plan-time worker tool catalog; the takeover admission captures it into the
        root Mandate inside the enqueue transaction."""
        return self._worker_catalog()

    def worker_readonly_catalog(self) -> dict[str, ToolSpec]:
        """The plan-time catalog restricted to read-only tools for external auto sources.

        The proactive pilot stays read-only (spec §8): no workspace writes, no body
        dispatch and no managed jobs, so neither the root Mandate nor any Worker plan
        derived from it can ever hold a write grant."""
        return {
            name: spec for name, spec in self.worker_catalog().items() if not spec.writes and name != OWA_JOB_START.name
        }

    async def set_rule(
        self,
        agent_id: str,
        source: str,
        source_key: object,
        mode: str,
        external_thread_key: str | None = None,
    ) -> Record:
        """Owner-registered proactive rule for one external source scope (spec §8)."""
        if mode not in RULE_MODES:
            raise BusinessError("owa_rule_mode_invalid", "Rule mode must be off, observe or auto", status=422)
        if source not in RULE_SOURCES:
            raise BusinessError("owa_rule_source_invalid", "Rule source must be qq or schedule", status=422)
        if not isinstance(source_key, str) or not 1 <= len(source_key) <= 200:
            raise BusinessError("owa_rule_source_key_invalid", "Rule source key is out of bounds", status=422)
        rule = await self.database.write(
            lambda unit: unit.omniweave_rule_put(
                agent_id,
                {
                    "mode": mode,
                    "source": source,
                    "source_key": source_key,
                    "external_thread_key": external_thread_key,
                },
            )
        )
        return {"rule_id": str(rule["id"]), "mode": str(rule["mode"]), "revision": int(str(rule["revision"]))}

    async def rules(self, agent_id: str) -> Record:
        rows = await self.database.read(lambda unit: unit.omniweave_rules(agent_id))
        return {"items": list(rows)}

    async def main_session(self, agent_id: str) -> Record:
        session_id = await self.database.read(lambda unit: unit.omniweave_main_session(agent_id))
        return {"enabled": self.mode == "dispatch", "session_id": session_id}

    async def select_main_session(self, agent_id: str, session_id: str | None, owner_token: str) -> Record:
        if self.mode != "dispatch":
            raise BusinessError(
                "owa_dispatch_disabled", "Enable OmniWeave before selecting a main conversation", status=409
            )
        digest = hashlib.sha256(owner_token.encode()).hexdigest()

        def select_main(unit: UnitOfWork) -> str:
            if not unit.token_valid(digest):
                raise BusinessError("unauthenticated", "A valid owner token is required", status=401)
            return unit.omniweave_select_main(agent_id, session_id)

        return {"enabled": True, "session_id": await self.database.write(select_main)}

    def web_admission(
        self, agent_id: str, key: str, owner_token: str, goal_update: GoalUpdate | None = None
    ) -> TurnAdmissionObserver | None:
        if goal_update is not None and self.mode != "dispatch":
            raise BusinessError("owa_dispatch_disabled", "Goal updates require OmniWeave dispatch", status=409)
        if self.mode == "off":
            return None
        digest = hashlib.sha256(owner_token.encode()).hexdigest()

        def observe(unit: UnitOfWork, receipt: Record) -> TurnCancellation | None:
            # A token revoked while the request waited for the writer cannot authorize a new Ticket.
            if not unit.token_valid(digest):
                raise BusinessError("unauthenticated", "A valid owner token is required", status=401)
            return unit.omniweave_observe(
                agent_id,
                key,
                str(receipt["run_id"]),
                str(receipt["session_id"]),
                duplicate=receipt["duplicate"] is True,
                dispatch=self.mode == "dispatch",
                catalog=self._worker_catalog(),
                goal_update=goal_update,
            )

        return observe

    async def _body_dispatch(self, agent_id: str, run_id: str, name: str, arguments: Record) -> ActionResult:
        if self.body is None:
            return ActionResult(Outcome.DENIED, "The body runtime is unavailable", error_code="owa_body_unavailable")
        # The pre-dispatch gate re-checks the Worker Mandate, the root Ticket and the
        # current goal version; registration, the epoch stamp, the lease chain and the
        # owner approval stay with the body pipelines (spec §13).
        await self.database.write(lambda unit: unit.omniweave_body_gate(agent_id, run_id))
        if name == OWA_BODY_OBSERVE.name:
            view = await self.body.observe(agent_id, arguments)
            nodes = view.get("nodes")
            node_ids: list[str] = []
            if isinstance(nodes, list):
                for node in nodes:
                    if isinstance(node, dict) and (node_id := cast(Record, node).get("node_id")):
                        node_ids.append(str(node_id))
            pointers = {
                "observation_id": str(view.get("observation_id", "")),
                "node_ids": node_ids,
            }
            return ActionResult(Outcome.OK, json.dumps(pointers, ensure_ascii=False), data=view)
        if name == OWA_TERMINAL_OBSERVE.name:
            # The recorded ledger rows are the receipt; a page read writes nothing.
            view = await self.body.terminal_records(
                agent_id,
                after=max(0, int(str(arguments.get("after") or 0))),
                limit=min(50, max(1, int(str(arguments.get("limit") or 20)))),
            )
            return ActionResult(Outcome.OK, json.dumps(view, ensure_ascii=False), data=view)
        if name == OWA_TERMINAL_CANCEL.name:
            # Closing runs through the same review pipeline; terminal_mark_closed is
            # the executed receipt and the tool result judges from it directly.
            receipt = await self.body.cancel_terminal(agent_id, str(arguments.get("identity") or ""))
            return ActionResult(
                Outcome.OK if receipt.get("cancelled") else Outcome.ERROR,
                "Terminal session close recorded: " + json.dumps(receipt, ensure_ascii=False),
                data=receipt,
            )
        if name == OWA_ANDROID_EXECUTE.name:
            # The Android pipeline owns the device grant, the owner approval and
            # its own Run; the device body registers per granted physical device.
            receipt = await self.body.execute_android(agent_id, arguments)
        elif name == OWA_BROWSER_EXECUTE.name:
            # The browser pipeline owns the managed worker, approval and its own Run.
            receipt = await self.body.execute_browser(agent_id, arguments)
        elif name == OWA_TERMINAL_OPEN.name:
            # The terminal review pipeline records the session itself; opening returns
            # the actual executed receipt (the terminal_sessions row is the ledger).
            receipt = await self.body.open_terminal(agent_id, arguments)
            state = str(receipt.get("state") or "")
            return ActionResult(
                Outcome.OK if state == "running" else Outcome.ERROR,
                "Terminal session recorded: "
                + json.dumps(
                    {key: receipt.get(key) for key in ("id", "state", "body_id", "body_epoch")}, ensure_ascii=False
                ),
                data=receipt,
            )
        else:
            receipt = await self.body.execute(agent_id, arguments)
        # The accepted dispatch parks as a managed receipt slot so the Worker ends this
        # turn at a safe boundary and the actual native outcome reaches it through the
        # mailbox (spec §9).
        request_key = str(arguments.get("request_id") or "")
        registered = await self.database.write(
            lambda unit: unit.omniweave_body_action_register(agent_id, run_id, name, request_key, dict(receipt))
        )
        summary = {key: receipt[key] for key in ("body_id", "body_epoch", "run_id") if key in receipt}
        summary["accepted"] = registered.get("duplicate") is not True
        notice = "Body dispatch accepted; finish this turn at a safe boundary. The native outcome arrives as the next mailbox turn. "
        return ActionResult(Outcome.OK, notice + json.dumps(summary, ensure_ascii=False), data=receipt)

    async def tools_for_run(self, agent_id: str, run_id: str) -> tuple[ToolSpec, ...]:
        if self.mode != "dispatch":
            return ()

        def offered(unit: UnitOfWork) -> tuple[ToolSpec, ...]:
            execution = unit.omniweave_router(agent_id, run_id)
            return (
                (OWA_PLAN, OWA_STATUS)
                if execution and not execution["cancelled_at"]
                else unit.omniweave_worker_tools(agent_id, run_id)
            )

        return await self.database.read(offered)

    async def invoke(
        self, name: str, arguments: Mapping[str, JSON], *, operation_id: str, context: InvocationContext
    ) -> ActionResult:
        if self.mode != "dispatch":
            return ActionResult(Outcome.DENIED, "OmniWeave dispatch is disabled", error_code="owa_dispatch_disabled")
        agent_id, run_id = context.agent_id, context.run_id

        def read_status(unit: UnitOfWork) -> Record:
            unit.assert_run_authorized(agent_id, run_id)
            router = unit.omniweave_router(agent_id, run_id)
            if router is None or router["cancelled_at"] or router["main_session_id"] != context.session_id:
                raise BusinessError("owa_router_not_active", "Status is available from the owning main conversation")
            return unit.omniweave_ticket(
                agent_id,
                context.session_id,
                str(
                    arguments.get("ticket_id", "") or (router["root_ticket_id"] if router["goal_version"] != 1 else "")
                ),
                include_results=True,
            )

        try:
            if name == OWA_PLAN.name:
                catalog = self._worker_catalog()
                result = await self.database.write(
                    lambda unit: unit.omniweave_plan(agent_id, run_id, dict(arguments), catalog)
                )
                self.notify()
            elif name == OWA_STATUS.name:
                result = await self.database.read(read_status)
            elif name in PEER_TOOL_NAMES:
                result = await self.database.write(
                    lambda unit: unit.omniweave_peer_command(agent_id, run_id, name, dict(arguments))
                )
                self.notify()
            elif name == OWA_JOB_START.name:
                result = await self.database.write(
                    lambda unit: unit.omniweave_job_start(agent_id, run_id, dict(arguments))
                )
                self.notify()
            elif name in BODY_WORKER_TOOLS:
                # The body dispatch renders its own machine-readable receipt text.
                return await self._body_dispatch(agent_id, run_id, name, dict(arguments))
            elif name == PUBLISH_ARTIFACT.name:
                result = await self._publish_artifact(agent_id, run_id, operation_id, dict(arguments))
                self.notify()
            elif name == READ_SHARED.name:
                result = await self._read_artifact(agent_id, run_id, str(arguments.get("artifact_id", "")))
            elif name == SUBSCRIBE_ARTIFACTS.name:
                result = await self.database.write(
                    lambda unit: unit.omniweave_artifact_subscribe(
                        agent_id,
                        run_id,
                        str(arguments.get("producer", "")),
                        arguments.get("enabled") is True,
                    )
                )
            else:
                return ActionResult(Outcome.ERROR, "Unknown OmniWeave tool", error_code="tool_not_found")
        except BusinessError as exc:
            return ActionResult(Outcome.ERROR, exc.message, error_code=exc.code)
        return ActionResult(Outcome.OK, json.dumps(result, ensure_ascii=False), data=result)

    async def _publish_artifact(self, agent_id: str, run_id: str, action_id: str, arguments: Record) -> Record:
        draft = checked_artifact(arguments)
        info = await self.database.read(lambda unit: unit.omniweave_artifact_prepare(agent_id, run_id, draft))
        if isinstance(receipt := info.get("receipt"), dict):
            return receipt

        async def check() -> None:
            await self.database.read(lambda unit: unit.omniweave_artifact_prepare(agent_id, run_id, draft))

        return await self.objects.publish_linked(
            agent_id,
            draft.object_bytes(str(info["producer_id"])),
            before_publish=check,
            attach=lambda unit, blob, expires: unit.omniweave_artifact_attach(
                agent_id, run_id, action_id, draft, blob, expires
            ),
        )

    async def _read_artifact(self, agent_id: str, run_id: str, artifact_id: str) -> Record:
        row, data = await self.objects.read_linked(
            lambda unit: unit.omniweave_artifact_read(agent_id, run_id, artifact_id)
        )
        return {**{key: item for key, item in row.items() if key != "agent_id"}, "text": self._artifact_text(data)}

    @staticmethod
    def _artifact_text(data: bytes) -> str:
        try:
            value: object = json.loads(data)
        except (ValueError, UnicodeError) as exc:
            raise BusinessError("object_integrity_failed", "Stored artifact envelope is invalid", status=503) from exc
        payload = cast(dict[str, object], value) if isinstance(value, dict) else {}
        text = payload.get("text")
        if payload.get("format") != "owa-text-v1" or not isinstance(text, str):
            raise BusinessError("object_integrity_failed", "Stored artifact envelope is invalid", status=503)
        return text

    async def owner_artifact(
        self, agent_id: str, session_id: str, artifact_id: str, owner_token: str
    ) -> tuple[Record, str]:
        digest = hashlib.sha256(owner_token.encode()).hexdigest()

        def authorize(unit: UnitOfWork) -> Record:
            if not unit.token_valid(digest):
                raise BusinessError("unauthenticated", "A valid owner token is required", status=401)
            return unit.omniweave_owner_artifact(agent_id, session_id, artifact_id)

        row, data = await self.objects.read_linked(authorize)
        return row, self._artifact_text(data)

    async def delivery_links(self, agent_id: str, session_id: str, rows: list[Record]) -> list[Record]:
        if self.mode == "off":
            return rows
        receipts = await self.database.read(
            lambda unit: unit.omniweave_delivery_links(
                agent_id, session_id, [str(row["id"]) for row in rows if row["role"] == "assistant"]
            )
        )
        return [
            {**row, "omniweave_delivery": receipts[str(row["id"])]} if str(row["id"]) in receipts else row
            for row in rows
        ]

    async def owner_artifact_shares(
        self, agent_id: str, session_id: str, artifact_id: str, owner_token: str
    ) -> list[str]:
        await self.owner_artifact(agent_id, session_id, artifact_id, owner_token)
        return await self.database.read(lambda unit: unit.omniweave_artifact_reader_keys(agent_id, artifact_id))

    async def revoke_artifact(
        self, agent_id: str, session_id: str, artifact_id: str, reader: str, owner_token: str
    ) -> None:
        digest = hashlib.sha256(owner_token.encode()).hexdigest()

        def revoke(unit: UnitOfWork) -> None:
            if not unit.token_valid(digest):
                raise BusinessError("unauthenticated", "A valid owner token is required", status=401)
            unit.omniweave_artifact_revoke(agent_id, session_id, artifact_id, reader)

        await self.database.write(revoke)

    async def public_ticket(self, agent_id: str, session_id: str, ticket_id: str, run_id: str) -> Record:
        if ticket_id and run_id:
            raise BusinessError("owa_ticket_filter_invalid", "Select either a Ticket or a root Run", status=422)
        return await self.database.read(
            lambda unit: unit.omniweave_ticket(agent_id, session_id, ticket_id, run_id=run_id)
        )

    async def job_status(self, agent_id: str, job_id: str) -> Record:
        """Owner job detail keyed by the public job identity alone."""
        return await self.database.read(lambda unit: unit.omniweave_job_public(agent_id, job_id))

    async def cancel_job(self, agent_id: str, job_id: str) -> Record:
        """Cancel one managed job by its public identity through the same state machine as run cancellation.

        The first view validates ownership and captures the internal Run; terminal jobs return the
        recorded receipt unchanged, so repeated cancels answer with one consistent receipt.
        """

        def locate(unit: UnitOfWork) -> tuple[Record, str]:
            view = unit.omniweave_job_public(agent_id, job_id)
            return view, unit.omniweave_job_run(agent_id, job_id) if view["state"] in JOB_LIVE_STATES else ""

        view, run_id = await self.database.read(locate)
        if run_id:
            await self.cancel_run(agent_id, run_id)
            view = await self.database.read(lambda unit: unit.omniweave_job_public(agent_id, job_id))
        return view

    async def ticket_options(self, agent_id: str, session_id: str) -> list[Record]:
        if self.mode != "dispatch":
            return []
        return await self.database.read(lambda unit: unit.omniweave_ticket_options(agent_id, session_id))

    async def finish_delivery(self, agent_id: str, run_id: str, token: str, fence: int) -> None:
        manifest = await self.database.read(
            lambda unit: unit.omniweave_delivery_manifest(agent_id, run_id, token, fence)
        )
        missing: set[str] = set()
        if manifest is not None:
            for key in ("artifacts", "retained_artifacts"):
                for artifact in cast(list[Record], manifest.get(key) or []):
                    try:
                        await self.objects.verify_linked_blob(
                            Blob(agent_id, str(artifact["sha256"]), cast(int, artifact["bytes"]))
                        )
                    except (BusinessError, OSError):
                        missing.add(str(artifact["artifact_id"]))
        await self.database.write(
            lambda unit: unit.omniweave_finish_delivery(
                agent_id,
                run_id,
                token,
                fence,
                goal_fingerprint(manifest) if manifest is not None else "",
                frozenset(missing),
            )
        )

    async def require_public_scope(self, agent_id: str, resources: Mapping[str, str]) -> None:
        if await self.database.read(
            lambda unit: any(
                unit.omniweave_private_scope(agent_id, field, identity) for field, identity in resources.items()
            )
        ):
            raise BusinessError("not_found", "Resource does not exist in this Agent space", status=404)

    async def _capture_isolated(self, agent_id: str, binding: Record) -> Record:
        """Capture (or return) the settled patch of one coding copy, recording the durable facts."""
        if self.checkouts is None:
            raise BusinessError("owa_checkout_unavailable", "The engineering copy backend is unavailable", status=503)
        if binding["status"] == "failed":
            raise BusinessError("owa_checkout_failed", "The engineering copy failed before verification", status=409)
        if binding["status"] == "captured":
            return binding
        workspace, baseline = str(binding["workspace"]), str(binding["baseline"])
        if not workspace or not baseline:
            raise BusinessError("owa_checkout_missing", "The engineering copy was never prepared", status=409)
        try:
            captured = await self.checkouts.capture_patch(workspace, baseline)
        except BusinessError as exc:
            # A retryable capture failure (e.g. a held index lock) leaves the binding
            # usable so a later attempt after the lock releases can still export the
            # complete patch; only a permanent failure marks the binding failed.
            if not exc.retryable:
                await self.database.write(
                    lambda unit: unit.omniweave_workspace_failed(agent_id, str(binding["id"]), exc.code)
                )
            raise
        return await self.database.write(
            lambda unit: unit.omniweave_workspace_captured(
                agent_id,
                str(binding["id"]),
                patch_sha256=str(captured.get("patch_sha256") or ""),
                changed_files=cast(list[JSON], captured.get("changed_files") or []),
                detail={
                    "patch": str(captured.get("patch") or ""),
                    "truncated": captured.get("truncated") is True,
                    "captured_from": str(binding.get("task_run_id") or ""),
                },
            )
        )

    async def _record_workspace_failure(self, agent_id: str, binding: Record, error_code: str) -> None:
        binding_id = str(binding["id"])
        await self.database.write(lambda unit: unit.omniweave_workspace_failed(agent_id, binding_id, error_code))

    async def _materialize_verification(self, agent_id: str, binding: Record) -> str:
        """Bind the pending patches to the verification Worker's own read-only copy."""
        if self.checkouts is None:
            raise BusinessError("owa_checkout_unavailable", "The engineering copy backend is unavailable", status=503)
        sources = await self.database.read(lambda unit: unit.omniweave_workspace_sources_for(agent_id, binding))
        if not sources:
            raise BusinessError(
                "owa_verify_source_missing", "The verification copy has no pending patch binding", status=409
            )
        sources = sorted(sources, key=lambda row: str(row["task_key"]))
        patches: list[Record] = []
        for source in sources:
            try:
                captured = await self._capture_isolated(agent_id, source)
            except BusinessError as exc:
                await self._record_workspace_failure(agent_id, binding, exc.code)
                raise
            detail = cast(Record, captured["detail"]) if isinstance(captured["detail"], dict) else {}
            patches.append(
                {
                    "task_key": str(source["task_key"]),
                    "patch": str(detail.get("patch") or ""),
                    "patch_sha256": str(captured["patch_sha256"]),
                    "baseline": str(captured["baseline"]),
                    "changed_files": cast(list[JSON], captured["changed_files"]),
                }
            )
        try:
            materialized = await self.checkouts.materialize_verification(
                str(binding["task_run_id"]), str(binding["repo"]), str(binding["base"]), patches
            )
        except BusinessError as exc:
            await self._record_workspace_failure(agent_id, binding, exc.code)
            raise
        payload: list[JSON] = [
            {
                "task_key": patch["task_key"],
                "patch_sha256": patch["patch_sha256"],
                "baseline": patch["baseline"],
                "changed_files": patch["changed_files"],
            }
            for patch in patches
        ]
        await self.database.write(
            lambda unit: unit.omniweave_workspace_prepared(
                agent_id,
                str(binding["id"]),
                workspace=str(materialized["workspace"]),
                baseline=str(materialized["baseline"]),
                detail={
                    "patches": cast(JSON, payload),
                    "applied": cast(JSON, materialized.get("applied") or []),
                    "conflicts": cast(JSON, materialized.get("conflicts") or []),
                },
            )
        )
        return str(materialized["workspace"])

    async def prepare_worker_workspace(self, agent_id: str, task_run_id: str) -> str | None:
        """Prepare an engineering-split Worker copy; ``None`` keeps the ordinary private workspace."""
        if self.mode != "dispatch" or self.checkouts is None:
            return None
        binding = await self.database.read(lambda unit: unit.omniweave_workspace_binding(agent_id, task_run_id))
        if binding is None:
            return None
        try:
            if binding["mode"] == "isolated":
                prepared = await self.checkouts.prepare_repository(
                    task_run_id, str(binding["repo"]), str(binding["base"])
                )
                await self.database.write(
                    lambda unit: unit.omniweave_workspace_prepared(
                        agent_id,
                        str(binding["id"]),
                        workspace=str(prepared["workspace"]),
                        baseline=str(prepared["baseline"]),
                        detail={
                            "requested_revision": str(binding["base"]),
                            "worktree": str(prepared.get("worktree") or "linked"),
                        },
                    )
                )
                return str(prepared["workspace"])
            if binding["mode"] == "verify":
                return await self._materialize_verification(agent_id, binding)
        except BusinessError:
            raise
        return None

    async def finish_worker_turn(self, agent_id: str, run_id: str) -> None:
        """Capture the settled patch after a coding Worker attempt ends (idempotent)."""
        if self.mode != "dispatch" or self.checkouts is None:
            return
        binding = await self.database.read(lambda unit: unit.omniweave_worker_workspace_binding(agent_id, run_id))
        if binding is None or binding["mode"] != "isolated" or binding["status"] in ("failed",):
            return
        if not binding["workspace"] or not binding["baseline"]:
            return
        try:
            await self._capture_isolated(agent_id, binding)
        except BusinessError as exc:
            await self._record_capture_error(agent_id, binding, run_id, exc.code)

    async def _record_capture_error(self, agent_id: str, binding: Record, run_id: str, error_code: str) -> None:
        binding_id = str(binding["id"])
        await self.database.write(
            lambda unit: unit.omniweave_workspace_detail(
                agent_id, binding_id, {"capture_error": error_code, "capture_run": run_id}
            )
        )

    def start_watchdog(self) -> None:
        if self.mode == "dispatch" and self.watchdog is not None:
            self.watchdog.start()

    def stop_watchdog(self) -> None:
        if self.watchdog is not None:
            self.watchdog.stop()

    async def close(self, timeout_s: float) -> bool:
        if self.watchdog is not None:
            await self.watchdog.close()
        return True

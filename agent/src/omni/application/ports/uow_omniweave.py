"""UnitOfWork protocol mixin: omniweave methods."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal, Protocol

from ...domain.contracts import JSON, ToolSpec
from ...domain.objects import Blob
from ...domain.omniweave import GoalUpdate
from ...domain.omniweave_artifacts import ArtifactDraft
from .base import Record, TurnCancellation


class UowOmniweave(Protocol):
    def omniweave_main_session(self, agent_id: str) -> str | None: ...

    def omniweave_select_main(self, agent_id: str, session_id: str | None) -> str: ...

    def omniweave_observe(
        self,
        agent_id: str,
        key: str,
        run_id: str,
        main_session_id: str,
        *,
        duplicate: bool,
        dispatch: bool = False,
        catalog: Mapping[str, ToolSpec] | None = None,
        goal_update: GoalUpdate | None = None,
        source: str = "owner_web",
        source_key: str | None = None,
        external_thread_key: str | None = None,
        decision: str = "observe",
        rule_id: str | None = None,
    ) -> TurnCancellation | None: ...

    def omniweave_rule_put(self, agent_id: str, rule: Record) -> Record: ...

    def omniweave_rule_get(self, agent_id: str, source: str, source_key: str) -> Record | None: ...

    def omniweave_rules(self, agent_id: str) -> list[Record]: ...

    def omniweave_router(self, agent_id: str, run_id: str) -> Record | None: ...

    def omniweave_body_register(
        self,
        agent_id: str,
        body_id: str,
        kind: str,
        capability_version: int,
        capabilities: Record,
        physical_scope: str,
        writable: bool,
    ) -> Record: ...

    def omniweave_body_epoch_by_scope(self, agent_id: str, physical_scope: str) -> int | None: ...

    def omniweave_body_observe(self, agent_id: str, body_id: str, online_state: str) -> Record: ...

    def omniweave_body_epoch_advance(self, agent_id: str, body_id: str) -> Record: ...

    def omniweave_body_gate(self, agent_id: str, run_id: str) -> Record: ...

    def omniweave_body_action_register(
        self, agent_id: str, run_id: str, tool: str, request_key: str, receipt: Record
    ) -> Record: ...

    def omniweave_worker_tools(self, agent_id: str, run_id: str) -> tuple[ToolSpec, ...]: ...

    def omniweave_peer_command(self, agent_id: str, run_id: str, name: str, arguments: Record) -> Record: ...

    def omniweave_mailbox_tick(self) -> None: ...

    def omniweave_sanitize_mailbox_context(
        self, agent_id: str, run_id: str, messages: list[Record]
    ) -> list[Record]: ...

    def omniweave_delivery_tick(self, after: str) -> str: ...

    def omniweave_delivery_links(self, agent_id: str, session_id: str, messages: list[str]) -> dict[str, Record]: ...

    def omniweave_owner_artifact(self, agent_id: str, session_id: str, artifact_id: str) -> Record: ...

    def omniweave_delivery_manifest(self, agent_id: str, run_id: str, token: str, fence: int) -> Record | None: ...

    def omniweave_defer_delivery(self, agent_id: str, run_id: str, token: str, fence: int) -> None: ...

    def omniweave_finish_delivery(
        self, agent_id: str, run_id: str, token: str, fence: int, fingerprint: str, missing_artifacts: frozenset[str]
    ) -> None: ...

    def omniweave_job_start(self, agent_id: str, run_id: str, request: Record) -> Record: ...

    def omniweave_job_manifest(self, agent_id: str, run_id: str, token: str, fence: int) -> Record: ...

    def omniweave_job_dispatch(self, agent_id: str, run_id: str, token: str, fence: int, job_id: str) -> None: ...

    def omniweave_job_bind(self, agent_id: str, run_id: str, action_id: str) -> None: ...

    def omniweave_job_settle(
        self, agent_id: str, run_id: str, token: str, fence: int, outcome: str, error_code: str, receipt: Record
    ) -> Record: ...

    def omniweave_job_defer(self, agent_id: str, run_id: str, token: str, fence: int) -> None: ...

    def omniweave_job_public(self, agent_id: str, job_id: str) -> Record: ...

    def omniweave_job_run(self, agent_id: str, job_id: str) -> str: ...

    def omniweave_watchdog_scan(self) -> Record: ...

    def omniweave_artifact_prepare(self, agent_id: str, run_id: str, draft: ArtifactDraft) -> Record: ...

    def omniweave_artifact_attach(
        self, agent_id: str, run_id: str, action_id: str, draft: ArtifactDraft, blob: Blob, expires_at: str
    ) -> Record: ...

    def omniweave_artifact_read(self, agent_id: str, run_id: str, artifact_id: str) -> Record: ...

    def omniweave_artifact_subscribe(self, agent_id: str, run_id: str, producer: str, enabled: bool) -> Record: ...

    def omniweave_artifact_revoke(self, agent_id: str, session_id: str, artifact_id: str, reader: str) -> None: ...

    def omniweave_artifact_reader_keys(self, agent_id: str, artifact_id: str) -> list[str]: ...

    def omniweave_assert_model_tools(self, agent_id: str, run_id: str, tools: Sequence[ToolSpec]) -> None: ...

    def omniweave_plan(
        self, agent_id: str, run_id: str, arguments: Record, catalog: Mapping[str, ToolSpec]
    ) -> Record: ...

    def omniweave_ticket_options(self, agent_id: str, session_id: str) -> list[Record]: ...

    def omniweave_ticket(
        self, agent_id: str, session_id: str, ticket_id: str = "", *, include_results: bool = False, run_id: str = ""
    ) -> Record: ...

    def omniweave_private_scope(self, agent_id: str, field: str, identity: str) -> bool: ...

    def omniweave_worker_gate(self, agent_id: str, run_id: str) -> Literal["legacy", "waiting", "blocked", "ready"]: ...

    def omniweave_workspace_binding(self, agent_id: str, task_run_id: str) -> Record | None: ...

    def omniweave_worker_workspace_binding(self, agent_id: str, run_id: str) -> Record | None: ...

    def omniweave_workspace_sources_for(self, agent_id: str, binding: Record) -> list[Record]: ...

    def omniweave_workspace_prepared(
        self,
        agent_id: str,
        binding_id: str,
        *,
        workspace: str,
        baseline: str,
        detail: Mapping[str, JSON] | None = None,
    ) -> Record: ...

    def omniweave_workspace_captured(
        self,
        agent_id: str,
        binding_id: str,
        *,
        patch_sha256: str,
        changed_files: list[JSON],
        detail: Mapping[str, JSON] | None = None,
    ) -> Record: ...

    def omniweave_workspace_detail(self, agent_id: str, binding_id: str, detail: Mapping[str, JSON]) -> None: ...

    def omniweave_workspace_failed(self, agent_id: str, binding_id: str, error_code: str) -> None: ...

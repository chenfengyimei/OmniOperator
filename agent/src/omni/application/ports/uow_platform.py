"""UnitOfWork protocol mixin: platform methods."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from ...domain.delivery import OutboundMessage
from ...domain.qq import QQEvent
from .base import Record, TurnAdmissionObserver


class UowPlatform(Protocol):
    def bilibili_read_authorized(self, agent_id: str, config_id: str, revision_id: str = "") -> Record: ...

    def bilibili_profile_get(self, agent_id: str, config_id: str) -> Record: ...

    def bilibili_risk_get(self, agent_id: str, config_id: str) -> Record | None: ...

    def bilibili_risk_pause(self, agent_id: str, config_id: str, code: int) -> Record: ...

    def bilibili_risk_resume(self, agent_id: str, config_id: str) -> Record: ...

    def bilibili_profile_save(
        self,
        agent_id: str,
        config_id: str,
        enabled: bool,
        forms: dict[str, object],
        revision: int,
        headless: bool = True,
    ) -> Record: ...

    def bilibili_prepare(
        self,
        agent_id: str,
        message_id: str,
        config_id: str,
        kind: str,
        url: str,
        mentions: list[dict[str, object]],
        key: str,
    ) -> Record: ...

    def bilibili_publication_get(self, agent_id: str, identity: str) -> Record: ...

    def bilibili_publication_page(self, agent_id: str, after: str = "", limit: int = 50) -> list[Record]: ...

    def bilibili_outbound_authorized(self, message: OutboundMessage) -> Record: ...

    def media_source_register(self, agent_id: str, row: Record) -> Record: ...

    def media_source_register_upload(self, agent_id: str, object_id: str, title: str) -> Record: ...

    def media_source_page(self, agent_id: str, after: str = "", limit: int = 50) -> list[Record]: ...

    def media_source_get(self, agent_id: str, source_id: str) -> Record: ...

    def media_source_delete(self, agent_id: str, source_id: str) -> None: ...

    def media_job_create(self, agent_id: str, source_id: str, operation: str, plan: Record) -> Record: ...

    def media_job_get(self, job_id: str) -> Record: ...

    def media_job_page(self, agent_id: str, source_id: str, after: str = "", limit: int = 50) -> list[Record]: ...

    def media_job_start(self, job_id: str) -> Record: ...

    def media_job_cancel(self, job_id: str) -> Record: ...

    def media_job_finish(self, job_id: str, state: str, error_code: str = "") -> Record: ...

    def media_job_complete_transcript(self, job_id: str, info: Record) -> Record: ...

    def media_job_complete_frames(self, job_id: str, info: Record) -> Record: ...

    def media_transcript_get(self, agent_id: str, transcript_id: str) -> Record: ...

    def media_transcript_latest(self, agent_id: str, source_id: str) -> Record: ...

    def media_frames_get(self, agent_id: str, frames_id: str) -> Record: ...

    def media_frames_for_job(self, agent_id: str, job_id: str) -> Record: ...

    def media_recover(self) -> Record: ...

    def qq_binding_page(self, agent_id: str, after: str = "", limit: int = 50) -> list[Record]: ...

    def qq_binding_put(
        self, agent_id: str, config_id: str, value: Record, binding_id: str = "", revision: int = 0
    ) -> Record: ...

    def qq_connections(self) -> list[Record]: ...

    def qq_cooldowns(self, agent_id: str) -> list[Record]: ...

    def qq_connection_authorized(self, agent_id: str, config_id: str, revision_id: str) -> Record: ...

    def qq_accept(
        self,
        agent_id: str,
        config_id: str,
        revision_id: str,
        event: QQEvent,
        transport_revision: str = "",
        admission_observer: TurnAdmissionObserver | None = None,
    ) -> Record: ...

    def qq_run(self, agent_id: str, run_id: str) -> Record | None: ...

    def qq_outbound_authorized(self, message: OutboundMessage) -> str: ...

    def android_access_create(self, agent_id: str, run_id: str, action_id: str, value: Record) -> Record: ...

    def android_access_authorize(self, agent_id: str, run_id: str, access_id: str) -> Record: ...

    def android_access_revoke(self, agent_id: str, access_id: str, revision: int) -> Record: ...

    def android_access_page(self, agent_id: str, after: str, limit: int) -> list[Record]: ...

    def android_connection(self, agent_id: str, config_id: str) -> Record: ...

    def android_unicode_profile(self, agent_id: str, grant_id: str) -> Record: ...

    def android_unicode_save(self, agent_id: str, grant_id: str, value: Record, revision: int) -> Record: ...

    def android_unicode_authority(self, agent_id: str, grant_id: str) -> Record: ...

    def android_unicode_begin(
        self, agent_id: str, run_id: str, action_id: str, arguments: Record, profile_id: str, snapshot: Record
    ) -> Record: ...

    def android_unicode_environment(self, agent_id: str, environment_id: str) -> Record: ...

    def android_unicode_environments(self, agent_id: str, after: str, limit: int) -> list[Record]: ...

    def android_unicode_observed(self, agent_id: str, environment_id: str, value: Record) -> Record: ...

    def android_unicode_recovery_dispatch(
        self, agent_id: str, run_id: str, action_id: str, arguments: Record
    ) -> Record: ...

    def android_grant(self, agent_id: str, config_id: str, revision_id: str, device: Record) -> Record: ...

    def android_authorize(self, agent_id: str, grant_id: str) -> Record: ...

    def android_dispatch(self, agent_id: str, grant_id: str, action_id: str, body_epoch: int | None = None) -> None: ...

    def android_revoke(self, agent_id: str, grant_id: str, revision: int) -> Record: ...

    def android_grants(self, agent_id: str, after: str, limit: int) -> list[Record]: ...

    def desktop_dispatch(self, agent_id: str, run_id: str, action_id: str, arguments: Record) -> None: ...

    def browser_dispatch(self, agent_id: str, run_id: str, action_id: str, arguments: Record) -> None: ...

    def terminal_get(self, agent_id: str, session_id: str) -> Record: ...

    def terminal_page(self, agent_id: str, after: int = 0, limit: int = 20) -> list[Record]: ...

    def terminal_open_replay(self, agent_id: str, request: Record) -> Record | None: ...

    def terminal_open_begin(self, agent_id: str, request: Record, spec: Record, permission_epoch: int) -> Record: ...

    def terminal_operation_get(self, agent_id: str, session_id: str, operation_id: str) -> Record: ...

    def terminal_operation_lookup(self, agent_id: str, operation_id: str) -> Record: ...

    def terminal_review_detail(self, agent_id: str, operation_id: str) -> Record: ...

    def terminal_review_page(self, agent_id: str, after: str = "", limit: int = 20) -> list[Record]: ...

    def terminal_review_replay(self, agent_id: str, operation_id: str, data: Record) -> Record | None: ...

    def terminal_review_commit(self, agent_id: str, operation_id: str, data: Record) -> Record: ...

    def terminal_review_history(
        self, agent_id: str, operation_id: str, after: int = 0, limit: int = 20
    ) -> list[Record]: ...

    def terminal_review_erase_evidence(self, agent_id: str, operation_id: str, review_id: str) -> Record: ...

    def terminal_operation_begin(
        self,
        agent_id: str,
        session_id: str,
        operation_id: str,
        kind: str,
        payload_sha256: str,
        size: int,
        revision: int | None = None,
    ) -> Record: ...

    def terminal_operation_settle(
        self, agent_id: str, session_id: str, operation_id: str, state: str, error_code: str = ""
    ) -> Record: ...

    def terminal_mark_running(self, agent_id: str, session_id: str, pid: int, created: float) -> Record: ...

    def terminal_mark_resized(self, agent_id: str, session_id: str, cols: int, rows: int) -> Record: ...

    def terminal_mark_closed(
        self, agent_id: str, session_id: str, reclaimed: bool, exit_code: int | None, error_code: str = ""
    ) -> Record: ...

    def terminal_assert_control(self, agent_id: str, session_id: str) -> Record: ...

    def terminal_assert_start(self, agent_id: str, session_id: str) -> Record: ...

    def isolation_authorization(self, agent_id: str, action_id: str) -> Record: ...

    def isolation_permit_begin(
        self,
        agent_id: str,
        run_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        arguments_sha256: str,
        target: object,
        scope: object,
    ) -> Record: ...

    def isolation_permit_assert(self, agent_id: str, action_id: str, fingerprint: str) -> Record: ...

    def isolation_permit_cancel(self, agent_id: str, action_id: str, reason: str) -> Record: ...

    def isolation_permits(self, agent_id: str, run_id: str = "") -> list[Record]: ...

    def isolation_job_unavailable(
        self,
        agent_id: str,
        *,
        run_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        backend: str,
        platform: str,
        image: str,
        reason_code: str,
        scope: object,
    ) -> Record: ...

    def isolation_job_begin(
        self,
        agent_id: str,
        *,
        permit_id: str,
        run_id: str,
        action_id: str,
        tool: str,
        environment_value: str,
        target: Record,
        scope: object,
        backend: str,
        platform: str,
    ) -> Record: ...

    def isolation_job_running(self, agent_id: str, job_id: str, container_ref: str) -> Record: ...

    def isolation_job_settle(
        self,
        agent_id: str,
        job_id: str,
        *,
        state: str,
        receipt: object | None,
        reason_code: str = "",
        container_ref: str | None = None,
    ) -> Record: ...

    def isolation_job_cleanup(
        self,
        agent_id: str,
        job_id: str,
        *,
        complete: bool,
        reason_code: str,
        container_ref: str | None = None,
    ) -> Record: ...

    def isolation_job_get(self, agent_id: str, job_id: str) -> Record: ...

    def isolation_jobs(self, agent_id: str, run_id: str = "", limit: int = 50) -> list[Record]: ...

    def isolation_occupancy(self, agent_id: str = "") -> Record: ...

    def isolation_run_report(self, agent_id: str, run_id: str) -> Record: ...

    def isolation_pending_cleanup(self, limit: int = 100) -> list[Record]: ...

    def isolation_unsettled(self) -> list[Record]: ...

    def isolation_recover(self) -> Record: ...

    def isolation_health(self, agent_id: str = "") -> Record: ...

    def paired_runner_machine(self, agent_id: str, machine_id: str) -> Record | None: ...

    def paired_runner_machines(self, agent_id: str) -> list[Record]: ...

    def paired_runner_machine_put(
        self,
        agent_id: str,
        *,
        machine_id: str,
        name: str,
        endpoint: str,
        credential_reference: str,
        credential_sha256: str,
        control_identity: str,
        capabilities: Mapping[str, object],
        capabilities_sha256: str,
        platform: str,
        now: str,
    ) -> Record: ...

    def paired_runner_machine_rotate(
        self,
        agent_id: str,
        machine_id: str,
        *,
        credential_reference: str,
        credential_sha256: str,
        capabilities: Mapping[str, object],
        capabilities_sha256: str,
        platform: str,
        now: str,
    ) -> Record: ...

    def paired_runner_machine_disconnect(self, agent_id: str, machine_id: str, *, now: str) -> Record: ...

    def paired_runner_machine_revoke(self, agent_id: str, machine_id: str, *, now: str) -> Record: ...

    def paired_runner_machine_remove(self, agent_id: str, machine_id: str) -> None: ...

    def paired_runner_machine_observe(self, agent_id: str, machine_id: str, *, now: str) -> None: ...

    def paired_runner_next_fence(self, agent_id: str, machine_id: str) -> int: ...

    def paired_runner_live_dispatch(self, agent_id: str, machine_id: str) -> Record | None: ...

    def paired_runner_dispatch_begin(
        self,
        agent_id: str,
        *,
        dispatch_id: str,
        machine_id: str,
        pairing_epoch: int,
        action_id: str,
        run_id: str,
        request_sha256: str,
        operation: str,
        repo_key: str,
        fence: int,
        lease_token: str,
        deadline_at: str,
        request: Mapping[str, object],
        now: str,
    ) -> Record: ...

    def paired_runner_dispatch(self, agent_id: str, dispatch_id: str) -> Record | None: ...

    def paired_runner_dispatch_envelope(self, agent_id: str, dispatch_id: str) -> Record | None: ...

    def paired_runner_dispatches_for_run(self, agent_id: str, run_id: str) -> list[Record]: ...

    def paired_runner_dispatch_page(self, agent_id: str, after: int = 0, limit: int = 50) -> list[Record]: ...

    def paired_runner_dispatch_sent(self, agent_id: str, dispatch_id: str, *, now: str) -> Record: ...

    def paired_runner_dispatch_settle(
        self,
        agent_id: str,
        dispatch_id: str,
        *,
        state: str,
        receipt: Mapping[str, object] | None,
        receipt_sha256: str | None,
        artifacts: list[Mapping[str, object]],
        baseline: Mapping[str, object] | None,
        error_code: str,
        reconciled: bool,
        now: str,
    ) -> Record: ...

    def paired_runner_dispatch_unknown(
        self, agent_id: str, dispatch_id: str, *, error_code: str, now: str
    ) -> Record: ...

    def paired_runner_dispatch_reset(self, agent_id: str, dispatch_id: str, *, now: str) -> Record: ...

    def paired_runner_dispatch_reconciled(
        self, agent_id: str, dispatch_id: str, *, state: str, error_code: str, now: str
    ) -> Record: ...

    def paired_runner_unsettled(self) -> list[Record]: ...

    def paired_runner_run_active(self, agent_id: str, run_id: str) -> int: ...

    def paired_runner_run_unresolved(self, agent_id: str, run_id: str) -> int: ...

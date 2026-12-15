"""Schema follow-up statements: indexes, appended columns/constraints and loops."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)

from .actions import action_objects, action_review_heads, action_reviews, actions, audit
from .base import scoped_fk
from .delivery import delivery_attempts, model_calls, outbox
from .documents import (
    context_documents,
    document_chunks,
    document_revisions,
    media_jobs,
    model_call_images,
    source_documents,
)
from .execution import (
    context_messages,
    context_snapshots,
    message_parts,
    messages,
    objects,
    project_handoffs,
    run_delegations,
    run_events,
    runs,
    session_captures,
    summaries,
    summary_messages,
    work_items,
)
from .extensions import extension_revisions, extensions, grants, mcp_calls, mcp_grants, skill_revisions
from .identity import configuration_revisions, configurations, instances, people, settings
from .memory import (
    background_review_batches,
    background_review_candidates,
    context_memories,
    memory_embeddings,
    memory_entries,
    memory_organization_batches,
    memory_organization_candidates,
    memory_organization_sources,
    memory_revisions,
    memory_semantic_batches,
    memory_semantic_links,
    memory_semantic_sources,
    reflection_document_links,
    reflection_media_links,
    source_anchors,
    tombstone_sources,
    tombstones,
)
from .owa import owa_body_endpoints, owa_jobs, owa_threads, owa_tickets
from .platform import (
    android_unicode_environments,
    isolation_jobs,
    isolation_permits,
    paired_runner_dispatches,
    paired_runner_machines,
    terminal_operations,
    terminal_reviews,
    terminal_sessions,
)
from .retention import (
    audit_retention_targets,
    event_retention_targets,
    maintenance_attempts,
    maintenance_jobs,
    reference_release_targets,
    retention_targets,
)
from .schedules import occurrences, schedule_progress, schedules
from .security import credential_operations, credential_references, leases

Index(
    "uq_configuration_name",
    configurations.c.agent_id,
    configurations.c.kind,
    configurations.c.name_key,
    unique=True,
    sqlite_where=configurations.c.deleted_at.is_(None),
)


Index("ix_configuration_cursor", configurations.c.agent_id, configurations.c.kind, configurations.c.id)


Index("ix_run_delegations_parent", run_delegations.c.agent_id, run_delegations.c.parent_run_id)


summaries.append_column(Column("anchors", JSON))


Index(
    "ix_project_handoffs_scope",
    project_handoffs.c.agent_id,
    project_handoffs.c.project_key,
    project_handoffs.c.revision,
)


Index(
    "uq_owa_threads_external",
    owa_threads.c.agent_id,
    owa_threads.c.source_key,
    owa_threads.c.external_thread_key,
    unique=True,
    sqlite_where=owa_threads.c.external_thread_key.is_not(None),
)


Index(
    "uq_owa_threads_selected_main",
    owa_threads.c.agent_id,
    unique=True,
    sqlite_where=owa_threads.c.main_selected_at.is_not(None),
)


Index("uq_owa_tickets_goal_version", owa_tickets.c.root_ticket_id, owa_tickets.c.goal_version, unique=True)


Index(
    "uq_configuration_revision_owner",
    configuration_revisions.c.id,
    configuration_revisions.c.config_id,
    configuration_revisions.c.agent_id,
    unique=True,
)


Index("ix_delivery_pending", outbox.c.state, outbox.c.queue_sequence)


Index("ix_delivery_account", outbox.c.resource_key, outbox.c.queue_sequence)


Index("ix_delivery_cursor", outbox.c.agent_id, outbox.c.queue_sequence)


Index(
    "ix_delivery_attempt_cursor", delivery_attempts.c.agent_id, delivery_attempts.c.delivery_id, delivery_attempts.c.seq
)


Index("ix_schedule_due", schedule_progress.c.next_at, schedule_progress.c.schedule_id)


Index("ix_schedule_cursor", schedules.c.agent_id, schedules.c.id)


Index("ix_occurrence_cursor", occurrences.c.agent_id, occurrences.c.schedule_id, occurrences.c.sequence)


Index("ix_lease_owner", leases.c.boot_id, leases.c.state, leases.c.expires_at)


Index("ix_schedule_call_state", model_calls.c.run_id, model_calls.c.state)


Index("ix_schedule_action_state", actions.c.run_id, actions.c.state)


Index("ix_schedule_delivery_state", outbox.c.run_id, outbox.c.state)


Index("ix_run_session_state", runs.c.session_id, runs.c.state)


Index("ix_extensions_agent_sequence", extensions.c.agent_id, extensions.c.sequence)


Index("ix_grants_review_audit", grants.c.agent_id, grants.c.review_audit_id)


Index("ix_events_run_cursor", run_events.c.agent_id, run_events.c.run_id, run_events.c.seq)


Index("ix_runs_session", runs.c.agent_id, runs.c.session_id, runs.c.created_at)


Index("ix_work_pending", work_items.c.state, work_items.c.created_at)


Index("ix_memory_live", memory_entries.c.agent_id, memory_entries.c.kind, memory_entries.c.deleted_at)


Index("ix_objects_agent_cursor", objects.c.agent_id, objects.c.id)


Index("ix_message_parts_object", message_parts.c.agent_id, message_parts.c.object_id)


Index("ix_source_anchors_object", source_anchors.c.agent_id, source_anchors.c.object_id)


Index("ix_skill_revisions_object", skill_revisions.c.agent_id, skill_revisions.c.object_id)


Index("ix_action_objects_object", action_objects.c.agent_id, action_objects.c.object_id)


Index("uq_people_owner", people.c.agent_id, people.c.owner_id, unique=True)


Index("ix_people_cursor", people.c.agent_id, people.c.deleted_at, people.c.id)


Index(
    "uq_memory_document",
    memory_entries.c.agent_id,
    memory_entries.c.person_id,
    memory_entries.c.kind,
    unique=True,
    sqlite_where=(memory_entries.c.deleted_at.is_(None) & memory_entries.c.kind.in_(["profile", "resident"])),
)


Index("ix_memory_person", memory_entries.c.agent_id, memory_entries.c.person_id, memory_entries.c.deleted_at)


Index(
    "uq_memory_revision_identity",
    memory_revisions.c.id,
    memory_revisions.c.memory_id,
    memory_revisions.c.agent_id,
    unique=True,
)


Index("ix_tombstones_content", tombstones.c.agent_id, tombstones.c.content_hash)


Index("ix_tombstone_sources_hash", tombstone_sources.c.agent_id, tombstone_sources.c.source_hash)


Index("ix_context_memories_snapshot", context_memories.c.agent_id, context_memories.c.snapshot_id)


messages.append_constraint(scoped_fk("run_id", "runs"))


messages.append_constraint(UniqueConstraint("id", "session_id", "agent_id"))


Index(
    "ix_summaries_ready",
    summaries.c.agent_id,
    summaries.c.session_id,
    summaries.c.session_epoch,
    summaries.c.state,
    summaries.c.last_seq,
)


Index("ix_summary_messages_source", summary_messages.c.agent_id, summary_messages.c.message_id)


Index("ix_context_messages_snapshot", context_messages.c.agent_id, context_messages.c.snapshot_id)


audit.append_constraint(UniqueConstraint("id", "agent_id"))


source_anchors.append_constraint(ForeignKeyConstraint(["manual_audit_id", "agent_id"], ["audit.id", "audit.agent_id"]))


source_anchors.append_constraint(
    ForeignKeyConstraint(
        ["memory_revision_id", "memory_id", "agent_id"],
        ["memory_revisions.id", "memory_revisions.memory_id", "memory_revisions.agent_id"],
        name="fk_source_anchors_revision",
        ondelete="RESTRICT",
    )
)


Index(
    "uq_owa_jobs_live",
    owa_jobs.c.task_id,
    unique=True,
    sqlite_where=owa_jobs.c.state.in_(("queued", "running", "cancelling")),
)


Index(
    "uq_owa_body_writable",
    owa_body_endpoints.c.physical_scope,
    unique=True,
    sqlite_where=owa_body_endpoints.c.writable == 1,
)


Index("ix_documents_cursor", source_documents.c.agent_id, source_documents.c.id)


Index(
    "ix_document_chunks_revision", document_chunks.c.agent_id, document_chunks.c.revision_id, document_chunks.c.position
)


Index("ix_document_reads_revision", context_documents.c.agent_id, context_documents.c.document_revision_id)


Index("ix_source_anchors_document", source_anchors.c.agent_id, source_anchors.c.document_revision_id)


Index("ix_document_revisions_object", document_revisions.c.agent_id, document_revisions.c.object_id)


Index("uq_context_snapshots_ordinal", context_snapshots.c.run_id, context_snapshots.c.ordinal, unique=True)


runs.append_column(Column("settings_revision_id", String(36)))


runs.append_column(
    Column(
        "execution_kind",
        String(12),
        CheckConstraint("execution_kind IN ('model','owner')", name="execution_kind"),
        nullable=False,
        server_default="model",
    )
)


runs.append_column(Column("model_revision_id", String(36)))


runs.append_column(Column("model_permission_epoch", Integer))


runs.append_constraint(ForeignKeyConstraint(["settings_revision_id"], ["settings_revisions.id"], ondelete="RESTRICT"))


runs.append_constraint(ForeignKeyConstraint(["model_revision_id"], ["configuration_revisions.id"], ondelete="RESTRICT"))


model_calls.append_column(
    Column(
        "input_token_estimate",
        Integer,
        CheckConstraint("input_token_estimate IS NULL OR input_token_estimate>=0", name="token_estimate"),
    )
)


model_calls.append_column(Column("counting_method", String(20), nullable=False, server_default="unmeasured"))


model_calls.append_column(Column("counter_id", String(100), nullable=False, server_default=""))


model_calls.append_column(Column("output_token_limit", Integer))


model_calls.append_column(Column("capacity_tokens", Integer))


model_calls.append_column(
    Column(
        "cached_prompt_tokens",
        Integer,
        CheckConstraint("cached_prompt_tokens IS NULL OR cached_prompt_tokens>=0", name="cached_tokens"),
    )
)


model_calls.append_column(
    Column(
        "cache_creation_tokens",
        Integer,
        CheckConstraint("cache_creation_tokens IS NULL OR cache_creation_tokens>=0", name="cache_created_tokens"),
    )
)


context_snapshots.append_column(Column("input_token_estimate", Integer))


context_snapshots.append_column(Column("counting_method", String(20), nullable=False, server_default="unmeasured"))


context_snapshots.append_column(Column("counter_id", String(100), nullable=False, server_default=""))


context_snapshots.append_column(Column("output_token_limit", Integer))


runs.append_column(Column("policy_epoch", Integer))


settings.append_constraint(
    ForeignKeyConstraint(
        ["agent_id", "revision"],
        ["settings_revisions.agent_id", "settings_revisions.revision"],
        deferrable=True,
        initially="DEFERRED",
    )
)


instances.append_column(
    Column(
        "next_work_sequence",
        Integer,
        CheckConstraint("next_work_sequence>=0", name="work_sequence"),
        nullable=False,
        server_default="0",
    )
)


credential_references.append_constraint(
    ForeignKeyConstraint(
        ["current_operation_id", "id", "owner_id"],
        ["credential_operations.id", "credential_operations.credential_id", "credential_operations.owner_id"],
        ondelete="RESTRICT",
    )
)


Index("ix_credential_references_state", credential_references.c.state)


Index("ix_credential_operations_state", credential_operations.c.state, credential_operations.c.boot_id)


runs.append_column(Column("retention_pinned", Boolean, nullable=False, server_default="0"))


runs.append_column(Column("retention_revision", Integer, nullable=False, server_default="1"))


runs.append_constraint(CheckConstraint("retention_pinned IN (0,1) AND retention_revision>0", name="retention"))


Index("ix_runs_retention", runs.c.ended_at, runs.c.id)


Index(
    "ix_retention_targets_pending_run",
    retention_targets.c.run_id,
    unique=True,
    sqlite_where=retention_targets.c.state == "pending",
)


runs.append_column(Column("body_pruned_at", String(40)))


runs.append_column(Column("body_pruned_plan_id", String(36), ForeignKey("retention_batches.id")))


runs.append_column(Column("body_sha256", String(64)))


runs.append_constraint(
    CheckConstraint(
        "(body_pruned_at IS NULL AND body_pruned_plan_id IS NULL AND body_sha256 IS NULL) OR (body_pruned_at IS NOT NULL AND body_pruned_plan_id IS NOT NULL AND body_sha256 IS NOT NULL AND length(body_sha256)=64)",
        name="body_pruned",
    )
)


for table, digest in ((actions, "result_sha256"), (run_events, "data_sha256")):
    table.append_column(Column("body_pruned_at", String(40)))
    table.append_column(Column(digest, String(64)))
    table.append_constraint(
        CheckConstraint(
            f"(body_pruned_at IS NULL AND {digest} IS NULL) OR (body_pruned_at IS NOT NULL AND {digest} IS NOT NULL AND length({digest})=64)",
            name="body_pruned",
        )
    )


Index(
    "ix_reference_release_pending",
    reference_release_targets.c.reference_id,
    unique=True,
    sqlite_where=reference_release_targets.c.state == "pending",
)


Index(
    "ix_audit_retention_pending_audit",
    audit_retention_targets.c.audit_id,
    unique=True,
    sqlite_where=audit_retention_targets.c.state == "pending",
)


Index(
    "ix_event_retention_pending_sequence",
    event_retention_targets.c.sequence,
    unique=True,
    sqlite_where=event_retention_targets.c.state == "pending",
)


Index("ix_maintenance_jobs_agent_sequence", maintenance_jobs.c.agent_id, maintenance_jobs.c.sequence)


Index(
    "ix_maintenance_jobs_active_document",
    maintenance_jobs.c.agent_id,
    maintenance_jobs.c.document_id,
    unique=True,
    sqlite_where=maintenance_jobs.c.state.in_(["claimed", "running", "cancelling"]),
)


Index(
    "ix_maintenance_attempts_active_job",
    maintenance_attempts.c.job_id,
    unique=True,
    sqlite_where=maintenance_attempts.c.state.in_(["claimed", "running"]),
)


Index(
    "ix_memory_organization_batches_agent_sequence",
    memory_organization_batches.c.agent_id,
    memory_organization_batches.c.sequence,
)


Index(
    "ix_memory_organization_sources_memory",
    memory_organization_sources.c.agent_id,
    memory_organization_sources.c.memory_id,
)


for source in (memory_organization_candidates.c.keep_source_id, memory_organization_candidates.c.duplicate_source_id):
    Index(
        "ix_memory_organization_applied_" + source.name.removesuffix("_source_id"),
        memory_organization_candidates.c.agent_id,
        source,
        unique=False,
        sqlite_where=memory_organization_candidates.c.state == "applied",
    )


Index(
    "ix_memory_organization_review_audit",
    memory_organization_candidates.c.agent_id,
    memory_organization_candidates.c.review_audit_id,
)


Index(
    "ix_background_review_batches_agent_sequence",
    background_review_batches.c.agent_id,
    background_review_batches.c.sequence,
)


Index(
    "ix_background_review_candidates_batch",
    background_review_candidates.c.agent_id,
    background_review_candidates.c.batch_id,
)


Index(
    "ix_background_review_review_audit",
    background_review_candidates.c.agent_id,
    background_review_candidates.c.review_audit_id,
)


Index("ix_extension_revisions_object", extension_revisions.c.agent_id, extension_revisions.c.object_id)


runs.append_column(
    Column(
        "extension_capture_epoch",
        String(36),
        CheckConstraint(
            "extension_capture_epoch IS NULL OR length(extension_capture_epoch)=36", name="extension_capture"
        ),
    )
)


Index("uq_actions_run_identity", actions.c.id, actions.c.run_id, actions.c.agent_id, unique=True)


Index("ix_action_review_heads_agent_sequence", action_review_heads.c.agent_id, action_review_heads.c.sequence)


Index("ix_action_review_heads_run", action_review_heads.c.agent_id, action_review_heads.c.run_id)


Index("ix_action_reviews_action", action_reviews.c.agent_id, action_reviews.c.action_id, action_reviews.c.head_revision)


Index("ix_action_reviews_review_audit", action_reviews.c.agent_id, action_reviews.c.review_audit_id)


Index("ix_terminal_sessions_agent_sequence", terminal_sessions.c.agent_id, terminal_sessions.c.sequence)


Index("ix_terminal_sessions_state", terminal_sessions.c.boot_id, terminal_sessions.c.state)


Index(
    "ix_terminal_operations_session",
    terminal_operations.c.agent_id,
    terminal_operations.c.session_id,
    terminal_operations.c.created_at,
)


Index("ix_terminal_operations_audit", terminal_operations.c.agent_id, terminal_operations.c.intent_audit_id)


Index(
    "ix_terminal_operations_review_cursor",
    terminal_operations.c.agent_id,
    terminal_operations.c.state,
    terminal_operations.c.id,
)


Index(
    "uq_terminal_operations_review_scope",
    terminal_operations.c.id,
    terminal_operations.c.session_id,
    terminal_operations.c.agent_id,
    unique=True,
)


Index("ix_terminal_reviews_audit", terminal_reviews.c.agent_id, terminal_reviews.c.audit_id)


Index("ix_session_captures_cursor", session_captures.c.agent_id, session_captures.c.session_id, session_captures.c.id)


Index("ix_session_captures_object", session_captures.c.agent_id, session_captures.c.object_id)


Index(
    "ix_android_unicode_environments_device",
    android_unicode_environments.c.device_serial,
    android_unicode_environments.c.state,
)


Index("ix_model_call_images_call", model_call_images.c.agent_id, model_call_images.c.call_id)


Index("ix_media_jobs_source", media_jobs.c.agent_id, media_jobs.c.source_id)


Index(
    "ix_memory_embeddings_active",
    memory_embeddings.c.memory_revision_id,
    memory_embeddings.c.version,
    unique=True,
    sqlite_where=memory_embeddings.c.state.in_(["building", "ready"]),
)


for semantic_table, integer_columns in (
    (memory_embeddings, ("revision", "dimension")),
    (memory_semantic_batches, ("dimension", "source_count", "candidate_count")),
    (memory_semantic_sources, ("revision", "position")),
    (memory_semantic_links, ("similarity_micro", "revision")),
):
    semantic_table.append_constraint(
        CheckConstraint(" AND ".join(f"typeof({name})='integer'" for name in integer_columns), name="integers")
    )


runs.append_column(Column("skill_capture_epoch", String(36)))


Index("ix_mcp_grants_review_audit", mcp_grants.c.agent_id, mcp_grants.c.review_audit_id)


Index(
    "uq_mcp_grants_active",
    mcp_grants.c.agent_id,
    mcp_grants.c.server_id,
    mcp_grants.c.tool_id,
    unique=True,
    sqlite_where=mcp_grants.c.revoked_at.is_(None),
)


Index("ix_mcp_calls_server", mcp_calls.c.agent_id, mcp_calls.c.server_id, mcp_calls.c.id)


Index("ix_reflection_capture", reflection_document_links.c.capture_id)


Index("ix_reflection_media_source", reflection_media_links.c.source_id)


Index("ix_isolation_permits_run", isolation_permits.c.agent_id, isolation_permits.c.run_id)


Index("ix_isolation_jobs_run", isolation_jobs.c.agent_id, isolation_jobs.c.run_id)


Index("ix_isolation_jobs_state", isolation_jobs.c.agent_id, isolation_jobs.c.state)


Index("ix_isolation_jobs_cleanup", isolation_jobs.c.cleanup_required, isolation_jobs.c.cleanup_state)


Index("ix_paired_runner_machines_state", paired_runner_machines.c.agent_id, paired_runner_machines.c.state)


Index(
    "ix_paired_runner_dispatches_run",
    paired_runner_dispatches.c.agent_id,
    paired_runner_dispatches.c.run_id,
)


Index(
    "ix_paired_runner_dispatches_live",
    paired_runner_dispatches.c.agent_id,
    paired_runner_dispatches.c.state,
)


PATCHES_APPLIED = True

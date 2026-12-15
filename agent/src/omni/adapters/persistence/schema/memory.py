"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from .base import metadata, scope, scoped, scoped_fk, stamp

memory_entries = scoped(
    "memory_entries",
    Column("kind", String(30), nullable=False),
    Column("content", Text, nullable=False),
    Column("person_id", String(36)),
    Column("session_id", String(36)),
    Column("revision", Integer, nullable=False, default=1),
    Column("deleted_at", String(40)),
    Column(
        "content_hash",
        String(64),
        CheckConstraint(
            "length(content_hash) IN (0,64) AND revision > 0 AND (kind NOT IN ('profile','resident') OR (person_id IS NOT NULL AND session_id IS NULL AND length(content)<=8000))",
            name="document_scope",
        ),
        nullable=False,
        server_default="",
    ),
    scoped_fk("person_id", "people"),
    scoped_fk("session_id", "sessions"),
    CheckConstraint("kind IN ('fact','profile','resident','journal','note')", name="kind"),
    Column("importance", Integer, nullable=False, server_default="50"),
    Column("clarity", String(12), nullable=False, server_default="vivid"),
    Column("recall_count", Integer, nullable=False, server_default="0"),
    Column("decay_steps", Integer, nullable=False, server_default="0"),
    Column("pinned", Boolean, nullable=False, server_default="0"),
    Column("last_seen_at", String(40)),
)


memory_decay_state = scoped(
    "memory_decay_state",
    Column("last_decay_date", String(10)),
    Column("last_decay_at", String(40)),
    Column("decayed", Integer, nullable=False, server_default="0"),
    Column("forgotten", Integer, nullable=False, server_default="0"),
    UniqueConstraint("agent_id"),
    CheckConstraint(
        "decayed>=0 AND forgotten>=0 AND (last_decay_date IS NULL OR length(last_decay_date)=10)", name="payload"
    ),
)


source_anchors = scoped(
    "source_anchors",
    Column("memory_id", String(36), nullable=False),
    Column("memory_revision_id", String(36), nullable=False),
    Column(
        "source_hash",
        String(64),
        CheckConstraint("length(source_hash) IN (0,64)", name="source_hash"),
        nullable=False,
        server_default="",
    ),
    Column("message_id", String(36)),
    Column("action_id", String(36)),
    Column("object_id", String(36)),
    Column("manual_audit_id", String(36)),
    Column("document_revision_id", String(36)),
    Column("source_start", Integer),
    Column("source_end", Integer),
    scoped_fk("document_revision_id", "document_revisions"),
    Column("quote", Text, nullable=False),
    CheckConstraint(
        "(document_revision_id IS NULL AND source_start IS NULL AND source_end IS NULL) OR (document_revision_id IS NOT NULL AND source_start IS NOT NULL AND source_end IS NOT NULL AND source_start>=0 AND source_end>source_start AND length(quote)=source_end-source_start)",
        name="document_range",
    ),
    scoped_fk("memory_id", "memory_entries"),
    scoped_fk("message_id", "messages"),
    scoped_fk("action_id", "actions"),
    scoped_fk("object_id", "objects"),
    CheckConstraint(
        "(message_id IS NOT NULL) + (action_id IS NOT NULL) + (object_id IS NOT NULL) + (manual_audit_id IS NOT NULL) + (document_revision_id IS NOT NULL) = 1",
        name="exactly_one_source",
    ),
)


memory_revisions = scoped(
    "memory_revisions",
    Column("memory_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("content", Text, nullable=False),
    scoped_fk("memory_id", "memory_entries"),
    UniqueConstraint("memory_id", "revision"),
)


tombstones = scoped(
    "tombstones",
    Column("memory_id", String(36), nullable=False),
    Column("reason", Text, nullable=False),
    Column(
        "content_hash",
        String(64),
        CheckConstraint("length(content_hash) IN (0,64)", name="content_hash"),
        nullable=False,
        server_default="",
    ),
    scoped_fk("memory_id", "memory_entries"),
    UniqueConstraint("memory_id"),
)


tombstone_sources = scoped(
    "tombstone_sources",
    Column("tombstone_id", String(36), nullable=False),
    Column("source_hash", String(64), CheckConstraint("length(source_hash) = 64", name="source_hash"), nullable=False),
    scoped_fk("tombstone_id", "tombstones"),
    UniqueConstraint("tombstone_id", "source_hash"),
)


context_memories = scoped(
    "context_memories",
    Column("snapshot_id", String(36), nullable=False),
    Column("memory_id", String(36), nullable=False),
    Column("memory_revision_id", String(36)),
    Column("state", String(24), nullable=False),
    scoped_fk("snapshot_id", "context_snapshots"),
    scoped_fk("memory_id", "memory_entries"),
    ForeignKeyConstraint(
        ["memory_revision_id", "memory_id", "agent_id"],
        ["memory_revisions.id", "memory_revisions.memory_id", "memory_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("snapshot_id", "memory_id"),
    CheckConstraint(
        "(state='captured' AND memory_revision_id IS NOT NULL) OR (state='legacy_unresolved' AND memory_revision_id IS NULL)",
        name="resolution",
    ),
)


memory_organization_batches = Table(
    "memory_organization_batches",
    metadata,
    Column("sequence", Integer, primary_key=True),
    Column("id", String(36), CheckConstraint("length(id)=36", name="uuid_length"), nullable=False),
    scope(),
    stamp(),
    Column("request_key", String(200), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("policy", String(48), nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("budget_micro", Integer, nullable=False),
    Column("source_count", Integer, nullable=False),
    Column("candidate_count", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("prepared_at", String(40)),
    Column("error_code", String(80), nullable=False, server_default=""),
    UniqueConstraint("id"),
    UniqueConstraint("id", "agent_id"),
    UniqueConstraint("agent_id", "request_key"),
    CheckConstraint(
        "sequence>0 AND length(request_key) BETWEEN 1 AND 200 AND length(request_sha256)=64 AND "
        "policy='exact-fact-duplicates-v1' AND length(history_epoch)=36 AND length(error_code)<=80",
        name="identity",
    ),
    CheckConstraint(
        "typeof(budget_micro)='integer' AND budget_micro=0 AND "
        "typeof(source_count)='integer' AND source_count BETWEEN 2 AND 32 AND "
        "typeof(candidate_count)='integer' AND candidate_count BETWEEN 0 AND 31 AND candidate_count<source_count AND "
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "state IN ('queued','ready','complete','cancelled','invalidated','failed') AND "
        "(state NOT IN ('ready','complete') OR prepared_at IS NOT NULL)",
        name="state",
    ),
    sqlite_autoincrement=True,
)


memory_organization_sources = scoped(
    "memory_organization_sources",
    Column("batch_id", String(36), nullable=False),
    scoped_fk("batch_id", "memory_organization_batches"),
    Column("memory_id", String(36), nullable=False),
    scoped_fk("memory_id", "memory_entries"),
    Column("memory_revision_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("position", Integer, nullable=False),
    Column("raw_sha256", String(64), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("person_id", String(36)),
    scoped_fk("person_id", "people"),
    Column("session_id", String(36)),
    scoped_fk("session_id", "sessions"),
    ForeignKeyConstraint(
        ["memory_revision_id", "memory_id", "agent_id"],
        ["memory_revisions.id", "memory_revisions.memory_id", "memory_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("batch_id", "memory_id"),
    UniqueConstraint("batch_id", "position"),
    UniqueConstraint("id", "batch_id", "agent_id"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807 AND "
        "typeof(position)='integer' AND position BETWEEN 0 AND 31 AND length(raw_sha256)=64 AND length(evidence_sha256)=64",
        name="bounds",
    ),
)


memory_organization_candidates = scoped(
    "memory_organization_candidates",
    Column("batch_id", String(36), nullable=False),
    scoped_fk("batch_id", "memory_organization_batches"),
    Column("keep_source_id", String(36), nullable=False),
    Column("duplicate_source_id", String(36), nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("reviewed_at", String(40)),
    Column("review_audit_id", String(36)),
    scoped_fk("review_audit_id", "audit"),
    Column("error_code", String(80), nullable=False, server_default=""),
    ForeignKeyConstraint(
        ["keep_source_id", "batch_id", "agent_id"],
        [
            "memory_organization_sources.id",
            "memory_organization_sources.batch_id",
            "memory_organization_sources.agent_id",
        ],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["duplicate_source_id", "batch_id", "agent_id"],
        [
            "memory_organization_sources.id",
            "memory_organization_sources.batch_id",
            "memory_organization_sources.agent_id",
        ],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("batch_id", "duplicate_source_id"),
    CheckConstraint(
        "keep_source_id!=duplicate_source_id AND typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807 "
        "AND length(fingerprint)=64 AND length(error_code)<=80",
        name="identity",
    ),
    CheckConstraint(
        "(state='pending' AND reviewed_at IS NULL AND review_audit_id IS NULL) OR "
        "(state IN ('applied','rejected','revoked') AND reviewed_at IS NOT NULL AND review_audit_id IS NOT NULL) OR "
        "(state IN ('invalidated','cancelled') AND ((reviewed_at IS NULL AND review_audit_id IS NULL) OR "
        "(reviewed_at IS NOT NULL AND review_audit_id IS NOT NULL)))",
        name="state",
    ),
)


background_review_batches = Table(
    "background_review_batches",
    metadata,
    Column("sequence", Integer, primary_key=True),
    Column("id", String(36), CheckConstraint("length(id)=36", name="uuid_length"), nullable=False),
    scope(),
    stamp(),
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    Column("request_key", String(200), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("policy", String(48), nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("budget_micro", Integer, nullable=False),
    Column("call_count", Integer, nullable=False),
    Column("candidate_count", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("prepared_at", String(40)),
    Column("error_code", String(80), nullable=False, server_default=""),
    UniqueConstraint("id"),
    UniqueConstraint("id", "agent_id"),
    UniqueConstraint("agent_id", "request_key"),
    UniqueConstraint("agent_id", "run_id"),
    CheckConstraint(
        "sequence>0 AND length(request_key) BETWEEN 1 AND 200 AND length(request_sha256)=64 AND "
        "policy='post-turn-review-v1' AND length(history_epoch)=36 AND length(error_code)<=80",
        name="identity",
    ),
    CheckConstraint(
        "typeof(budget_micro)='integer' AND budget_micro>=0 AND "
        "typeof(call_count)='integer' AND call_count BETWEEN 0 AND 8 AND "
        "typeof(candidate_count)='integer' AND candidate_count BETWEEN 0 AND 16 AND "
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "state IN ('queued','running','ready','complete','cancelled','invalidated','failed') AND "
        "(state NOT IN ('ready','complete') OR prepared_at IS NOT NULL)",
        name="state",
    ),
    sqlite_autoincrement=True,
)


background_review_candidates = scoped(
    "background_review_candidates",
    Column("batch_id", String(36), nullable=False),
    scoped_fk("batch_id", "background_review_batches"),
    Column("position", Integer, nullable=False),
    Column("kind", String(10), nullable=False),
    Column("tool", String(40), nullable=False),
    Column("proposal", Text, nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("reviewed_at", String(40)),
    Column("review_audit_id", String(36)),
    scoped_fk("review_audit_id", "audit"),
    Column("applied_memory_id", String(36)),
    Column("applied_memory_revision", Integer),
    Column("applied_skill_id", String(36)),
    Column("applied_skill_revision_id", String(36)),
    Column("error_code", String(80), nullable=False, server_default=""),
    UniqueConstraint("batch_id", "position"),
    CheckConstraint(
        "kind IN ('memory','skill') AND length(tool) BETWEEN 1 AND 40 AND length(fingerprint)=64 AND "
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807 AND "
        "typeof(position)='integer' AND position BETWEEN 0 AND 15 AND length(error_code)<=80",
        name="identity",
    ),
    CheckConstraint(
        "(state='pending' AND reviewed_at IS NULL AND review_audit_id IS NULL) OR "
        "(state IN ('applied','rejected','revoked') AND reviewed_at IS NOT NULL AND review_audit_id IS NOT NULL) OR "
        "(state IN ('invalidated','cancelled') AND ((reviewed_at IS NULL AND review_audit_id IS NULL) OR "
        "(reviewed_at IS NOT NULL AND review_audit_id IS NOT NULL)))",
        name="state",
    ),
)


memory_embeddings = scoped(
    "memory_embeddings",
    Column("memory_id", String(36), nullable=False),
    scoped_fk("memory_id", "memory_entries"),
    Column("memory_revision_id", String(36), nullable=False),
    scoped_fk("memory_revision_id", "memory_revisions"),
    Column("revision", Integer, nullable=False),
    Column("version", String(100), nullable=False),
    Column("dimension", Integer, nullable=False),
    Column("raw_sha256", String(64), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("state", String(20), nullable=False),
    Column("embedding", JSON(none_as_null=True)),
    Column("finished_at", String(40)),
    Column("error_code", String(80), nullable=False),
    CheckConstraint(
        "revision>0 AND dimension BETWEEN 1 AND 512 AND length(version) BETWEEN 1 AND 100 AND length(raw_sha256)=64 AND length(evidence_sha256)=64 AND length(boot_id)=36",
        name="identity",
    ),
    CheckConstraint(
        "(state='building' AND embedding IS NULL AND finished_at IS NULL) OR (state='ready' AND embedding IS NOT NULL AND finished_at IS NOT NULL) OR (state IN ('failed','invalidated') AND embedding IS NULL AND finished_at IS NOT NULL)",
        name="state",
    ),
)


memory_semantic_batches = scoped(
    "memory_semantic_batches",
    Column("request_key", String(200), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("policy", String(48), nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("version", String(100), nullable=False),
    Column("dimension", Integer, nullable=False),
    Column("source_count", Integer, nullable=False),
    Column("candidate_count", Integer, nullable=False),
    UniqueConstraint("agent_id", "request_key"),
    CheckConstraint(
        "length(request_key) BETWEEN 1 AND 200 AND length(request_sha256)=64 AND policy='local-related-facts-v1' AND length(history_epoch)=36 AND length(version) BETWEEN 1 AND 100 AND dimension BETWEEN 1 AND 512 AND source_count BETWEEN 2 AND 32 AND candidate_count BETWEEN 0 AND 31",
        name="manifest",
    ),
)


memory_semantic_sources = scoped(
    "memory_semantic_sources",
    Column("batch_id", String(36), nullable=False),
    scoped_fk("batch_id", "memory_semantic_batches"),
    Column("memory_id", String(36), nullable=False),
    scoped_fk("memory_id", "memory_entries"),
    Column("memory_revision_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("position", Integer, nullable=False),
    Column("raw_sha256", String(64), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("person_id", String(36)),
    scoped_fk("person_id", "people"),
    Column("session_id", String(36)),
    scoped_fk("session_id", "sessions"),
    ForeignKeyConstraint(
        ["memory_revision_id", "memory_id", "agent_id"],
        ["memory_revisions.id", "memory_revisions.memory_id", "memory_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("batch_id", "memory_id"),
    UniqueConstraint("batch_id", "position"),
    UniqueConstraint("id", "batch_id", "agent_id"),
    CheckConstraint(
        "revision>0 AND position BETWEEN 0 AND 31 AND length(raw_sha256)=64 AND length(evidence_sha256)=64",
        name="manifest",
    ),
)


memory_semantic_links = scoped(
    "memory_semantic_links",
    Column("batch_id", String(36), nullable=False),
    scoped_fk("batch_id", "memory_semantic_batches"),
    Column("left_source_id", String(36), nullable=False),
    Column("right_source_id", String(36), nullable=False),
    Column("similarity_micro", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("review_audit_id", String(36)),
    Column("undo_audit_id", String(36)),
    scoped_fk("review_audit_id", "audit"),
    scoped_fk("undo_audit_id", "audit"),
    Column("updated_at", String(40), nullable=False),
    ForeignKeyConstraint(
        ["left_source_id", "batch_id", "agent_id"],
        ["memory_semantic_sources.id", "memory_semantic_sources.batch_id", "memory_semantic_sources.agent_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["right_source_id", "batch_id", "agent_id"],
        ["memory_semantic_sources.id", "memory_semantic_sources.batch_id", "memory_semantic_sources.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("batch_id", "left_source_id", "right_source_id"),
    CheckConstraint(
        "left_source_id!=right_source_id AND similarity_micro BETWEEN 850000 AND 1000000 AND length(fingerprint)=64 AND revision>0",
        name="identity",
    ),
    CheckConstraint(
        "(state='pending' AND review_audit_id IS NULL AND undo_audit_id IS NULL) OR (state IN ('accepted','rejected') AND review_audit_id IS NOT NULL AND undo_audit_id IS NULL) OR (state='revoked' AND review_audit_id IS NOT NULL AND undo_audit_id IS NOT NULL) OR state='invalidated'",
        name="state",
    ),
)


reflection_journals = scoped(
    "reflection_journals",
    Column("source_day", String(10), nullable=False),
    Column("slot", Integer, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("state", String(16), nullable=False),
    Column("body", JSON(none_as_null=True)),
    Column("fingerprint", String(64)),
    UniqueConstraint("agent_id", "source_day", "slot", name="uq_reflection_daily_slot"),
    UniqueConstraint("agent_id", "fingerprint", name="uq_reflection_fingerprint"),
    CheckConstraint("slot IN (1,2) AND revision>0", name="quota"),
    CheckConstraint(
        "(state='pending' AND body IS NOT NULL AND fingerprint IS NOT NULL AND length(fingerprint)=64) OR (state='erased' AND body IS NULL AND fingerprint IS NULL)",
        name="state",
    ),
)


reflection_document_links = scoped(
    "reflection_document_links",
    Column("journal_id", String(36), nullable=False),
    Column("capture_id", String(36), nullable=False),
    Column("field", String(32), nullable=False),
    Column("sha256", String(64), nullable=False),
    scoped_fk("journal_id", "reflection_journals"),
    scoped_fk("capture_id", "context_documents"),
    UniqueConstraint("journal_id", "capture_id", "field"),
)


reflection_media_links = scoped(
    "reflection_media_links",
    Column("journal_id", String(36), nullable=False),
    Column("source_id", String(36), nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("position", Integer, nullable=False),
    Column("field", String(32), nullable=False),
    Column("receipt", JSON, nullable=False),
    scoped_fk("journal_id", "reflection_journals"),
    scoped_fk("source_id", "media_sources"),
    scoped_fk("action_id", "actions"),
    UniqueConstraint("journal_id", "action_id", "position", "field"),
)


reflection_reads = scoped(
    "reflection_reads",
    Column("journal_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    scoped_fk("journal_id", "reflection_journals"),
    scoped_fk("run_id", "runs"),
    UniqueConstraint("journal_id", "run_id", "revision"),
)


reflection_candidates = scoped(
    "reflection_candidates",
    Column("journal_id", String(36), nullable=False),
    Column("read_id", String(36), nullable=False),
    Column("journal_revision", Integer, nullable=False),
    Column("field", String(32), nullable=False),
    Column("start", Integer, nullable=False),
    Column("end", Integer, nullable=False),
    Column("digest", String(64), nullable=False),
    Column("state", String(16), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("reason", String(32), nullable=False),
    Column("replaces", String(36)),
    scoped_fk("journal_id", "reflection_journals"),
    scoped_fk("read_id", "reflection_reads"),
    UniqueConstraint("journal_id", "journal_revision"),
    CheckConstraint(
        "state IN ('proposed','skipped','approved','rejected','superseded','retracted') AND revision>0", name="state"
    ),
)


reflection_slots = scoped(
    "reflection_slots",
    Column("journal_id", String(36), nullable=False),
    Column("source_day", String(10), nullable=False),
    Column("approved_day", String(10), nullable=False),
    Column("active_candidate", String(36)),
    Column("withdrawn", Boolean, nullable=False),
    UniqueConstraint("agent_id", "approved_day", name="uq_reflection_approval_day"),
    UniqueConstraint("agent_id", "source_day", name="uq_reflection_source_day"),
    UniqueConstraint("journal_id"),
    scoped_fk("journal_id", "reflection_journals"),
    scoped_fk("active_candidate", "reflection_candidates"),
)

"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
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

from .base import metadata, scope, scoped, scoped_fk

schedules = scoped(
    "schedules",
    Column("name", String(100), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("deleted_at", String(40)),
    CheckConstraint("revision>0 AND enabled IN (0,1) AND length(trim(name)) BETWEEN 1 AND 100", name="bounds"),
    ForeignKeyConstraint(
        ["id", "revision", "agent_id"],
        ["schedule_revisions.schedule_id", "schedule_revisions.revision", "schedule_revisions.agent_id"],
        deferrable=True,
        initially="DEFERRED",
    ),
)


schedule_revisions = scoped(
    "schedule_revisions",
    Column("schedule_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("name", String(100), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("kind", String(20), nullable=False),
    Column("timezone", String(100), nullable=False),
    Column("tzdb_version", String(100), nullable=False),
    Column("expression", String(100), nullable=False),
    Column("interval_seconds", Integer),
    Column("start_at", String(40)),
    Column("session_id", String(36), nullable=False),
    Column("prompt", Text, nullable=False),
    Column("misfire", String(20), nullable=False),
    Column(
        "continuity",
        Integer,
        CheckConstraint("continuity IN (0,1)", name="continuity"),
        nullable=False,
        server_default="0",
    ),
    scoped_fk("schedule_id", "schedules"),
    scoped_fk("session_id", "sessions"),
    UniqueConstraint("schedule_id", "revision", "agent_id"),
    UniqueConstraint("id", "schedule_id", "agent_id"),
    CheckConstraint(
        "revision>0 AND length(prompt) BETWEEN 1 AND 20000 AND misfire='latest' AND length(tzdb_version)>0",
        name="bounds",
    ),
    CheckConstraint(
        "(kind='cron' AND interval_seconds IS NULL AND start_at IS NULL) OR (kind='interval' AND expression='' AND interval_seconds BETWEEN 60 AND 31536000 AND start_at IS NOT NULL) OR (kind='once' AND expression='' AND interval_seconds IS NULL AND start_at IS NOT NULL)",
        name="kind",
    ),
)


schedule_progress = Table(
    "schedule_progress",
    metadata,
    Column("schedule_id", String(36), primary_key=True),
    scope(),
    Column("revision_id", String(36), nullable=False),
    Column("next_at", String(40)),
    Column("last_scheduled_at", String(40)),
    Column("sequence", Integer, nullable=False),
    Column("reviewed_sequence", Integer, nullable=False),
    Column("review_epoch", Integer, nullable=False, server_default="1"),
    Column("revision", Integer, nullable=False),
    Column("error_code", String(100), nullable=False),
    Column("updated_at", String(40), nullable=False),
    scoped_fk("schedule_id", "schedules"),
    ForeignKeyConstraint(
        ["revision_id", "schedule_id", "agent_id"],
        ["schedule_revisions.id", "schedule_revisions.schedule_id", "schedule_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "revision>0 AND sequence>=0 AND reviewed_sequence>=0 AND reviewed_sequence<=sequence AND review_epoch>0",
        name="bounds",
    ),
)


occurrences = scoped(
    "occurrences",
    Column("schedule_id", String(36), nullable=False),
    Column("revision_id", String(36), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("scheduled_at", String(40), nullable=False),
    Column("local_time", String(48), nullable=False),
    Column("coalesced_from", String(40)),
    Column("state", String(20), nullable=False),
    Column("error_code", String(100), nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("run_id", String(36), unique=True),
    scoped_fk("schedule_id", "schedules"),
    scoped_fk("run_id", "runs"),
    ForeignKeyConstraint(
        ["revision_id", "schedule_id", "agent_id"],
        ["schedule_revisions.id", "schedule_revisions.schedule_id", "schedule_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("schedule_id", "scheduled_at"),
    UniqueConstraint("schedule_id", "sequence"),
    CheckConstraint(
        "sequence>0 AND state IN ('pending','enqueued','blocked','cancelled','legacy') AND (state!='enqueued' OR run_id IS NOT NULL)",
        name="state",
    ),
)


schedule_reviews = scoped(
    "schedule_reviews",
    Column("occurrence_id", String(36), nullable=False),
    Column("model_call_id", String(36)),
    Column("action_id", String(36)),
    Column("delivery_id", String(36)),
    Column("delivery_revision", Integer),
    Column("state", String(20), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("review_epoch", Integer, nullable=False),
    scoped_fk("occurrence_id", "occurrences"),
    scoped_fk("model_call_id", "model_calls"),
    scoped_fk("action_id", "actions"),
    scoped_fk("delivery_id", "outbox"),
    CheckConstraint(
        "(model_call_id IS NOT NULL)+(action_id IS NOT NULL)+(delivery_id IS NOT NULL)=1 AND length(fingerprint)=64 AND review_epoch>0 AND state IN ('reserved','unknown','executing','sending')",
        name="intent",
    ),
    UniqueConstraint("occurrence_id", "model_call_id", "state", "review_epoch"),
    UniqueConstraint("occurrence_id", "action_id", "state", "review_epoch"),
    UniqueConstraint("occurrence_id", "delivery_id", "state", "review_epoch", "delivery_revision"),
)


schedule_skills = scoped(
    "schedule_skills",
    Column("schedule_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("position", Integer, nullable=False),
    Column("skill_id", String(36), nullable=False),
    Column("revision_id", String(36), nullable=False),
    ForeignKeyConstraint(
        ["schedule_id", "revision", "agent_id"],
        ["schedule_revisions.schedule_id", "schedule_revisions.revision", "schedule_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    scoped_fk("skill_id", "skills"),
    scoped_fk("revision_id", "skill_revisions"),
    UniqueConstraint("schedule_id", "revision", "position"),
    CheckConstraint("revision>0 AND position BETWEEN 1 AND 4", name="bounds"),
)


schedule_context_refs = scoped(
    "schedule_context_refs",
    Column("schedule_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("position", Integer, nullable=False),
    Column("ref_schedule_id", String(36), nullable=False),
    ForeignKeyConstraint(
        ["schedule_id", "revision", "agent_id"],
        ["schedule_revisions.schedule_id", "schedule_revisions.revision", "schedule_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    scoped_fk("ref_schedule_id", "schedules"),
    UniqueConstraint("schedule_id", "revision", "position"),
    CheckConstraint("revision>0 AND position BETWEEN 1 AND 4 AND ref_schedule_id<>schedule_id", name="bounds"),
)

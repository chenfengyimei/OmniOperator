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

outbox = scoped(
    "outbox",
    Column("run_id", String(36), nullable=False),
    Column("message_id", String(36), nullable=False),
    Column("channel", String(40), nullable=False),
    Column("target", String(512), nullable=False),
    Column("config_id", String(36)),
    Column("config_revision_id", String(36)),
    Column("config_kind", String(20), nullable=False, server_default="channel"),
    Column("adapter_id", String(100)),
    Column("account_key", String(200)),
    Column("resource_key", String(64)),
    Column("session_epoch", Integer),
    Column("body_hash", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("policy", String(50), nullable=False),
    Column("key", String(200), nullable=False),
    Column("parent_id", String(36)),
    Column("queue_sequence", Integer, nullable=False, unique=True),
    Column("state", String(24), nullable=False),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("attempt_seq", Integer, nullable=False, server_default="0"),
    Column("outcome_revision", Integer, nullable=False, server_default="1"),
    Column("latest_attempt_id", String(36)),
    Column("next_attempt_at", String(40)),
    Column("approval_until", String(40)),
    Column("error_code", String(80), nullable=False, server_default=""),
    Column("review_epoch", Integer, nullable=False, server_default="1"),
    Column("reviewed_epoch", Integer, nullable=False, server_default="0"),
    Column("last_review_id", String(36)),
    Column("resolution", String(24)),
    Column("archived_at", String(40)),
    Column("legacy", Boolean, nullable=False, server_default="0"),
    Column("legacy_state", String(20)),
    scoped_fk("run_id", "runs"),
    scoped_fk("message_id", "messages"),
    scoped_fk("parent_id", "outbox"),
    ForeignKeyConstraint(
        ["config_id", "agent_id", "config_kind"],
        ["configurations.id", "configurations.agent_id", "configurations.kind"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["config_revision_id", "config_id", "agent_id"],
        ["configuration_revisions.id", "configuration_revisions.config_id", "configuration_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["latest_attempt_id", "id", "agent_id"],
        ["delivery_attempts.id", "delivery_attempts.delivery_id", "delivery_attempts.agent_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["last_review_id", "id", "agent_id"],
        ["delivery_reviews.id", "delivery_reviews.delivery_id", "delivery_reviews.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("agent_id", "key"),
    CheckConstraint(
        "state IN ('awaiting_approval','approved','claimed','sending','retry_wait','sent','unknown','cancelled','rejected','blocked')",
        name="state",
    ),
    CheckConstraint(
        "revision>0 AND outcome_revision>0 AND queue_sequence>0 AND attempt_seq BETWEEN 0 AND 3 AND review_epoch>0 AND reviewed_epoch BETWEEN 0 AND review_epoch AND length(body_hash)=64 AND length(fingerprint)=64 AND config_kind='channel' AND length(trim(target)) BETWEEN 1 AND 512 AND legacy IN (0,1)",
        name="bounds",
    ),
    CheckConstraint(
        "legacy=1 OR (config_id IS NOT NULL AND config_revision_id IS NOT NULL AND adapter_id IS NOT NULL AND account_key IS NOT NULL AND resource_key IS NOT NULL AND session_epoch>0 AND policy='delivery-policy-v1')",
        name="authority",
    ),
    CheckConstraint(
        "resolution IS NULL OR resolution IN ('confirmed_sent','confirmed_not_sent','allow_future')", name="resolution"
    ),
)


delivery_approvals = scoped(
    "delivery_approvals",
    Column("delivery_id", String(36), nullable=False, unique=True),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("approved_at", String(40)),
    Column("revoked_at", String(40)),
    scoped_fk("delivery_id", "outbox"),
    CheckConstraint(
        "revision>0 AND length(fingerprint)=64 AND state IN ('pending','approved','denied','revoked')", name="state"
    ),
)


delivery_attempts = scoped(
    "delivery_attempts",
    Column("delivery_id", String(36), nullable=False),
    Column("seq", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("token", String(36), nullable=False),
    Column("fence", Integer, nullable=False),
    Column("started_at", String(40)),
    Column("ended_at", String(40)),
    Column("error_code", String(80), nullable=False, server_default=""),
    scoped_fk("delivery_id", "outbox"),
    UniqueConstraint("delivery_id", "seq"),
    UniqueConstraint("id", "delivery_id", "agent_id"),
    CheckConstraint(
        "seq BETWEEN 1 AND 3 AND fence>0 AND length(boot_id)=36 AND length(token)=36 AND state IN ('claimed','sending','sent','not_sent','unknown','cancelled')",
        name="state",
    ),
)


delivery_results = scoped(
    "delivery_results",
    Column("delivery_id", String(36), nullable=False),
    Column("attempt_id", String(36), nullable=False),
    Column("observation_key", String(100), nullable=False),
    Column("status", String(20), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("receipt_id", String(200), nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("retryable", Boolean, nullable=False),
    Column("late", Boolean, nullable=False),
    ForeignKeyConstraint(
        ["attempt_id", "delivery_id", "agent_id"],
        ["delivery_attempts.id", "delivery_attempts.delivery_id", "delivery_attempts.agent_id"],
        ondelete="RESTRICT",
    ),
    scoped_fk("delivery_id", "outbox"),
    UniqueConstraint("attempt_id", "observation_key"),
    CheckConstraint(
        "status IN ('sent','not_sent','unknown') AND length(fingerprint)=64 AND (status!='sent' OR length(receipt_id)>0) AND (status='sent' OR receipt_id='') AND (retryable=0 OR status='not_sent') AND retryable IN (0,1) AND late IN (0,1)",
        name="result",
    ),
)


delivery_reviews = scoped(
    "delivery_reviews",
    Column("delivery_id", String(36), nullable=False),
    Column("attempt_id", String(36)),
    Column("review_epoch", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("decision", String(24), nullable=False),
    Column("evidence", String(2000), nullable=False),
    scoped_fk("delivery_id", "outbox"),
    ForeignKeyConstraint(
        ["attempt_id", "delivery_id", "agent_id"],
        ["delivery_attempts.id", "delivery_attempts.delivery_id", "delivery_attempts.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("id", "delivery_id", "agent_id"),
    CheckConstraint(
        "review_epoch>0 AND length(fingerprint)=64 AND length(trim(evidence)) BETWEEN 1 AND 2000 AND decision IN ('confirmed_sent','confirmed_not_sent','allow_future')",
        name="review",
    ),
)


dispatch_resources = Table(
    "dispatch_resources",
    metadata,
    Column("resource_key", String(64), primary_key=True),
    scope(),
    Column("attempt_id", String(36), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("token", String(36), nullable=False),
    Column("fence", Integer, nullable=False),
    Column("expires_at", String(40), nullable=False),
    Column("state", String(20), nullable=False),
    scoped_fk("attempt_id", "delivery_attempts"),
    CheckConstraint(
        "fence>0 AND length(resource_key)=64 AND length(boot_id)=36 AND length(token)=36 AND state IN ('held','released')",
        name="bounds",
    ),
)


budget_accounts = Table(
    "budget_accounts",
    metadata,
    scope(),
    Column("day", String(10), nullable=False),
    Column("currency", String(3), nullable=False, default="USD"),
    Column("held_micro", Integer, nullable=False, default=0),
    Column("spent_micro", Integer, nullable=False, default=0),
    UniqueConstraint("agent_id", "day", "currency"),
    CheckConstraint("held_micro >= 0 AND spent_micro >= 0", name="nonnegative"),
)


model_calls = scoped(
    "model_calls",
    Column("run_id", String(36), nullable=False),
    Column("model", Text, nullable=False),
    Column("day", String(10), nullable=False),
    Column("state", String(20), nullable=False),
    Column("reserved_micro", Integer, nullable=False),
    Column("cost_micro", Integer),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("ended_at", String(40)),
    Column(
        "purpose",
        String(20),
        CheckConstraint("purpose IN ('turn','summary')", name="purpose"),
        nullable=False,
        server_default="turn",
    ),
    scoped_fk("run_id", "runs"),
    CheckConstraint("reserved_micro >= 0", name="nonnegative_reservation"),
    CheckConstraint("cost_micro IS NULL OR cost_micro >= 0", name="nonnegative_cost"),
    CheckConstraint("state IN ('reserved','settled','unknown','not_sent')", name="state"),
)

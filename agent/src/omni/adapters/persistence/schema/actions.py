"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from .base import metadata, scope, scoped, scoped_fk, stamp

actions = scoped(
    "actions",
    Column("run_id", String(36), nullable=False),
    Column("tool", String(100), nullable=False),
    Column("arguments", JSON, nullable=False),
    Column("arguments_sha256", String(64), nullable=False),
    Column("writes", Boolean, nullable=False),
    Column("state", String(30), nullable=False),
    Column("effect", String(20), nullable=False, default="none"),
    Column("policy_revision", Integer, nullable=False),
    Column("result", JSON),
    Column("started_at", String(40)),
    Column("ended_at", String(40)),
    scoped_fk("run_id", "runs"),
    CheckConstraint(
        "state IN ('pending','approved','denied','executing','ok','error','cancelled','unknown')", name="state"
    ),
    CheckConstraint("effect IN ('none','applied','unknown')", name="effect"),
)


approvals = scoped(
    "approvals",
    Column("action_id", String(36), nullable=False, unique=True),
    Column("state", String(20), nullable=False),
    Column("expires_at", String(40), nullable=False),
    Column("resolved_at", String(40)),
    scoped_fk("action_id", "actions"),
    CheckConstraint("state IN ('pending','approved','denied','expired','cancelled')", name="state"),
)


clarifications = scoped(
    "clarifications",
    Column("run_id", String(36), nullable=False),
    Column("questions", JSON, nullable=False),
    Column("state", String(20), nullable=False),
    Column("answers", JSON),
    Column("outcome", String(20)),
    Column("notice", Text),
    Column("revision", Integer, nullable=False, default=1),
    Column("policy_revision", Integer, nullable=False),
    Column("expires_at", String(40), nullable=False),
    Column("resolved_at", String(40)),
    scoped_fk("run_id", "runs"),
    CheckConstraint("state IN ('pending','answered','cancelled','timed_out')", name="state"),
    CheckConstraint(
        "(state = 'pending' AND answers IS NULL AND outcome IS NULL AND resolved_at IS NULL) "
        "OR (state <> 'pending' AND outcome IS NOT NULL AND resolved_at IS NOT NULL)",
        name="resolution",
    ),
)


action_objects = scoped(
    "action_objects",
    Column("action_id", String(36), nullable=False),
    Column("object_id", String(36), nullable=False),
    scoped_fk("action_id", "actions"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("action_id", "object_id"),
)


audit = Table(
    "audit",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    scope(),
    stamp(),
    Column("id", String(36), nullable=False, unique=True),
    Column("kind", String(80), nullable=False),
    Column("operation_id", String(36)),
    Column("data", JSON, nullable=False),
)


instance_audit = Table(
    "instance_audit",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("id", String(36), nullable=False, unique=True),
    stamp(),
    Column("owner_id", String(36), ForeignKey("principals.id", ondelete="RESTRICT"), nullable=False),
    Column("operation_id", String(36), nullable=False),
    Column("kind", String(40), nullable=False),
    Column("outcome", String(20), nullable=False),
    Column("data", JSON, nullable=False),
    UniqueConstraint("operation_id", "kind"),
    CheckConstraint("length(id)=36 AND length(operation_id)=36", name="identities"),
    CheckConstraint(
        "(kind='credential.requested' AND outcome='requested') OR (kind='credential.resolved' AND outcome IN ('applied','not_applied','unknown')) OR (kind='credential.registered' AND outcome='registered') OR (kind='credential.reviewed' AND outcome IN ('allowed','revoked')) OR (kind='credential.recovered' AND outcome IN ('not_applied','unknown')) OR (kind='credential.restored' AND outcome='unknown')",
        name="event",
    ),
    sqlite_autoincrement=True,
)


action_review_heads = Table(
    "action_review_heads",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("id", String(36), CheckConstraint("length(id)=36", name="uuid_length"), nullable=False),
    scope(),
    stamp(),
    Column("action_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("policy", String(40), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("arguments_sha256", String(64), nullable=False),
    Column("result_sha256", String(64), nullable=False),
    Column("session_epoch", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("resolution", String(20)),
    Column("last_review_id", String(36)),
    Column("updated_at", String(40), nullable=False),
    Column("error_code", String(80), nullable=False, server_default=""),
    UniqueConstraint("id"),
    UniqueConstraint("id", "agent_id"),
    UniqueConstraint("action_id"),
    UniqueConstraint("id", "action_id", "run_id", "agent_id"),
    ForeignKeyConstraint(
        ["action_id", "run_id", "agent_id"], ["actions.id", "actions.run_id", "actions.agent_id"], ondelete="RESTRICT"
    ),
    ForeignKeyConstraint(
        ["last_review_id", "id", "agent_id"],
        ["action_reviews.id", "action_reviews.head_id", "action_reviews.agent_id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    ),
    CheckConstraint(
        "sequence>0 AND typeof(revision)='integer' AND revision BETWEEN 0 AND 9223372036854775807 AND typeof(session_epoch)='integer' AND session_epoch BETWEEN 1 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "policy='action-review-1' AND length(history_epoch)=36 AND length(error_code)<=80 AND length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*' AND length(arguments_sha256)=64 AND arguments_sha256 NOT GLOB '*[^0-9a-f]*' AND length(result_sha256)=64 AND result_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="identity",
    ),
    CheckConstraint(
        "(state IN ('pending','invalidated') AND resolution IS NULL AND last_review_id IS NULL) OR (state='reviewed' AND resolution IN ('applied','not_applied','still_unknown') AND last_review_id IS NOT NULL)",
        name="resolution",
    ),
    sqlite_autoincrement=True,
)


action_reviews = scoped(
    "action_reviews",
    Column("head_id", String(36), nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("head_revision", Integer, nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("policy", String(40), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("proof", JSON, nullable=False),
    Column("decision", String(20), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("review_audit_id", String(36), nullable=False),
    ForeignKeyConstraint(
        ["head_id", "action_id", "run_id", "agent_id"],
        [
            "action_review_heads.id",
            "action_review_heads.action_id",
            "action_review_heads.run_id",
            "action_review_heads.agent_id",
        ],
        ondelete="RESTRICT",
    ),
    scoped_fk("review_audit_id", "audit"),
    UniqueConstraint("head_id", "head_revision"),
    UniqueConstraint("id", "head_id", "agent_id"),
    CheckConstraint(
        "typeof(head_revision)='integer' AND head_revision BETWEEN 0 AND 9223372036854775807 AND policy='action-review-1' AND length(history_epoch)=36 AND decision IN ('applied','not_applied','still_unknown')",
        name="decision",
    ),
    CheckConstraint(
        "length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*' AND length(request_sha256)=64 AND request_sha256 NOT GLOB '*[^0-9a-f]*' AND length(evidence_sha256)=64 AND evidence_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="fingerprints",
    ),
    CheckConstraint("json_valid(proof) AND json_type(proof)='object'", name="proof"),
)


action_review_evidence = scoped(
    "action_review_evidence",
    Column("review_id", String(36), nullable=False),
    Column("body", Text, nullable=False),
    Column("body_sha256", String(64), nullable=False),
    Column("erased_at", String(40)),
    scoped_fk("review_id", "action_reviews"),
    UniqueConstraint("review_id"),
    CheckConstraint(
        "length(body_sha256)=64 AND body_sha256 NOT GLOB '*[^0-9a-f]*' AND ((erased_at IS NULL AND length(body) BETWEEN 1 AND 2000) OR (erased_at IS NOT NULL AND body=''))",
        name="body",
    ),
)

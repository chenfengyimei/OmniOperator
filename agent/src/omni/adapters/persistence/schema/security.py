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
    LargeBinary,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from .base import ident, metadata, scoped, scoped_fk, stamp

leases = Table(
    "leases",
    metadata,
    Column("agent_id", String(36), ForeignKey("agents.id", ondelete="RESTRICT"), primary_key=True),
    Column("resource", String(200), primary_key=True),
    Column("token", String(36), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("fence", Integer, nullable=False),
    Column("expires_at", String(40), nullable=False),
    Column("state", String(20), nullable=False),
    Column("run_id", String(36)),
    scoped_fk("run_id", "runs"),
    CheckConstraint(
        "fence>0 AND length(token)=36 AND length(boot_id)=36 AND length(resource) BETWEEN 1 AND 200 AND state IN ('held','released')",
        name="bounds",
    ),
)


auth_sessions = Table(
    "auth_sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    stamp(),
    Column("expires_at", String(40), nullable=False),
    Column("revoked_at", String(40)),
)


vault = Table(
    "vault",
    metadata,
    Column("reference", String(200), primary_key=True),
    Column("ciphertext", LargeBinary, nullable=False),
    Column("revision", Integer, nullable=False),
)


credential_references = Table(
    "credential_references",
    metadata,
    ident(),
    stamp(),
    Column("owner_id", String(36), ForeignKey("principals.id", ondelete="RESTRICT"), nullable=False),
    Column("reference", String(200), unique=True),
    Column("reference_sha256", String(64), nullable=False, unique=True),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("authority_epoch", Integer, nullable=False, server_default="1"),
    Column("current_operation_id", String(36)),
    Column("updated_at", String(40), nullable=False),
    UniqueConstraint("id", "owner_id"),
    CheckConstraint(
        "state IN ('ready','changing','unknown','revoked') AND revision>0 AND authority_epoch>0 AND length(reference_sha256)=64",
        name="state",
    ),
    CheckConstraint("reference IS NULL OR length(reference) BETWEEN 1 AND 200", name="reference"),
    CheckConstraint("state!='ready' OR reference IS NOT NULL", name="ready_reference"),
    CheckConstraint("state!='changing' OR current_operation_id IS NOT NULL", name="changing_operation"),
)


credential_operations = Table(
    "credential_operations",
    metadata,
    ident(),
    stamp(),
    Column("owner_id", String(36), nullable=False),
    Column("credential_id", String(36), nullable=False),
    Column("operation", String(20), nullable=False),
    Column("state", String(20), nullable=False),
    Column("prior_state", String(20), nullable=False),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("authority_epoch", Integer, nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("execution_token", String(36), nullable=False),
    Column("started_at", String(40)),
    Column("ended_at", String(40)),
    Column("error_code", String(100), nullable=False, server_default=""),
    Column("legacy", Boolean, nullable=False, server_default="0"),
    UniqueConstraint("id", "credential_id", "owner_id"),
    ForeignKeyConstraint(
        ["credential_id", "owner_id"],
        ["credential_references.id", "credential_references.owner_id"],
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "operation IN ('set','delete','legacy') AND state IN ('prepared','running','applied','not_applied','unknown') AND prior_state IN ('ready','revoked','unknown') AND revision>0 AND authority_epoch>0 AND length(boot_id)=36 AND length(execution_token)=36 AND legacy IN (0,1)",
        name="state",
    ),
    CheckConstraint("legacy=0 OR state IN ('applied','not_applied','unknown')", name="legacy_terminal"),
)


credential_reviews = Table(
    "credential_reviews",
    metadata,
    ident(),
    stamp(),
    Column("owner_id", String(36), nullable=False),
    Column("credential_id", String(36), nullable=False),
    Column("operation_id", String(36)),
    Column("reference_revision", Integer, nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("policy", String(40), nullable=False),
    Column("decision", String(20), nullable=False),
    Column("evidence", Text, nullable=False),
    UniqueConstraint("credential_id", "authority_epoch", "reference_revision"),
    ForeignKeyConstraint(
        ["credential_id", "owner_id"],
        ["credential_references.id", "credential_references.owner_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["operation_id", "credential_id", "owner_id"],
        ["credential_operations.id", "credential_operations.credential_id", "credential_operations.owner_id"],
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "reference_revision>0 AND authority_epoch>0 AND length(fingerprint)=64 AND policy='credential-authority-v1' AND decision IN ('allow_current','revoke') AND length(trim(evidence)) BETWEEN 1 AND 2000",
        name="review",
    ),
)


owner_commands = scoped(
    "owner_commands",
    Column("run_id", String(36), nullable=False),
    Column("request_id", String(36), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("session_epoch", Integer, nullable=False),
    Column("tool", String(100), nullable=False),
    Column("arguments", JSON(none_as_null=True)),
    Column("action_id", String(36)),
    scoped_fk("run_id", "runs"),
    scoped_fk("action_id", "actions"),
    UniqueConstraint("agent_id", "request_id"),
    UniqueConstraint("run_id"),
    UniqueConstraint("action_id"),
    CheckConstraint("length(request_id)=36 AND length(boot_id)=36 AND length(request_sha256)=64", name="identity"),
    CheckConstraint(
        "session_epoch>0 AND tool IN ('desktop_semantic','android_input','android_restore_ime','browser_command')",
        name="command",
    ),
    CheckConstraint("action_id IS NULL OR arguments IS NULL", name="single_body"),
)

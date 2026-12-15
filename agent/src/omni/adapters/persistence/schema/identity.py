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
    text,
)

from .base import ident, metadata, option_columns, preference_columns, scope, scoped, scoped_fk, stamp

principals = Table(
    "principals",
    metadata,
    ident(),
    stamp(),
    Column("role", String(20), nullable=False),
    Column("name", Text, nullable=False),
    UniqueConstraint("role"),
    CheckConstraint("role = 'owner'", name="single_owner"),
)


instances = Table(
    "instances",
    metadata,
    ident(),
    stamp(),
    Column("slot", Integer, nullable=False, unique=True),
    Column("owner_id", String(36), ForeignKey("principals.id"), nullable=False),
    CheckConstraint("slot = 1", name="singleton"),
)


agents = Table(
    "agents",
    metadata,
    ident(),
    stamp(),
    Column("name", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("revision", Integer, nullable=False, default=1),
    CheckConstraint("revision > 0", name="revision"),
)


settings = Table(
    "settings",
    metadata,
    scope(),
    Column("revision", Integer, nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("permission_epoch", Integer, CheckConstraint("permission_epoch>0", name="permission_epoch"), nullable=False),
    *preference_columns(),
    UniqueConstraint("agent_id"),
    CheckConstraint("revision>0", name="revision"),
)


settings_disabled_tools = Table(
    "settings_disabled_tools",
    metadata,
    Column("agent_id", String(36), ForeignKey("settings.agent_id", ondelete="RESTRICT"), primary_key=True),
    Column("tool", String(100), CheckConstraint("length(tool) BETWEEN 1 AND 100", name="tool"), primary_key=True),
)


settings_revisions = scoped(
    "settings_revisions",
    Column("revision", Integer, CheckConstraint("revision>0", name="revision"), nullable=False),
    *preference_columns(),
    Column("permission_epoch", Integer, nullable=False),
    Column("disabled_tools", JSON, nullable=False),
    UniqueConstraint("agent_id", "revision"),
)


configurations = scoped(
    "configurations",
    Column("kind", String(20), nullable=False),
    Column("name", String(100), nullable=False),
    Column("name_key", String(200), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("permission_epoch", Integer, nullable=False),
    Column("deleted_at", String(40)),
    UniqueConstraint("id", "agent_id", "kind"),
    CheckConstraint("kind IN ('model','channel','mcp','preset')", name="kind"),
    CheckConstraint(
        "revision>0 AND permission_epoch>0 AND enabled IN (0,1) AND length(trim(name)) BETWEEN 1 AND 100", name="bounds"
    ),
    ForeignKeyConstraint(
        ["id", "revision", "agent_id"],
        ["configuration_revisions.config_id", "configuration_revisions.revision", "configuration_revisions.agent_id"],
        deferrable=True,
        initially="DEFERRED",
    ),
)


configuration_revisions = scoped(
    "configuration_revisions",
    Column("config_id", String(36), nullable=False),
    Column("kind", String(20), nullable=False),
    Column("revision", Integer, CheckConstraint("revision>0", name="revision"), nullable=False),
    Column("name", String(100), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("fingerprint", String(64), CheckConstraint("length(fingerprint)=64", name="fingerprint"), nullable=False),
    ForeignKeyConstraint(
        ["config_id", "agent_id", "kind"],
        ["configurations.id", "configurations.agent_id", "configurations.kind"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("config_id", "revision", "agent_id"),
    UniqueConstraint("id", "agent_id", "kind"),
)


model_options = Table(
    "model_options",
    metadata,
    *option_columns("model"),
    Column("model", String(200), nullable=False),
    Column("base_url", String(2000), nullable=False),
    Column("credential_ref", String(200), nullable=False),
    Column("context_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("summary_tokens", Integer, nullable=False),
    Column("margin_tokens", Integer, nullable=False),
    Column("counter_mode", String(30), nullable=False),
    Column("counter_ref", String(100), nullable=False),
    Column("extra_headers", JSON, nullable=False, server_default=text("'{}'")),
    CheckConstraint(
        "context_tokens BETWEEN 1024 AND 2000000 AND output_tokens>0 AND summary_tokens>0 AND margin_tokens>=128 AND output_tokens+margin_tokens<context_tokens AND summary_tokens+margin_tokens<context_tokens",
        name="capacity",
    ),
    CheckConstraint("counter_mode IN ('utf8_upper_bound','required') AND length(counter_ref)>0", name="counter"),
    CheckConstraint("json_valid(extra_headers) AND json_type(extra_headers)='object'", name="headers"),
)


channel_options = Table(
    "channel_options",
    metadata,
    *option_columns("channel"),
    Column("driver", String(20), nullable=False),
    Column("endpoint", String(2000), nullable=False),
    Column("account", String(200), nullable=False),
    Column("credential_ref", String(200), nullable=False),
    CheckConstraint("driver IN ('qq','bilibili','android')", name="driver"),
)


preset_options = Table(
    "preset_options",
    metadata,
    *option_columns("preset"),
    Column("content", Text, CheckConstraint("length(content)<=50000", name="length"), nullable=False),
)


people = scoped(
    "people",
    Column("name", Text, nullable=False),
    Column("owner_id", String(36), ForeignKey("principals.id")),
    Column("revision", Integer, nullable=False, default=1),
    Column(
        "deleted_at",
        String(40),
        CheckConstraint(
            "revision > 0 AND (owner_id IS NULL OR deleted_at IS NULL) AND (deleted_at IS NOT NULL OR length(trim(name)) BETWEEN 1 AND 100)",
            name="person_state",
        ),
    ),
)


accounts = scoped(
    "accounts",
    Column("person_id", String(36), nullable=False),
    Column("channel", String(40), nullable=False),
    Column("external_id", Text, nullable=False),
    Column(
        "revision",
        Integer,
        CheckConstraint(
            "revision > 0 AND length(channel) BETWEEN 1 AND 32 AND length(trim(external_id)) BETWEEN 1 AND 200",
            name="account_state",
        ),
        nullable=False,
        server_default="1",
    ),
    Column(
        "verification",
        String(16),
        CheckConstraint("verification IN ('manual','verified')", name="verification"),
        nullable=False,
        server_default="manual",
    ),
    scoped_fk("person_id", "people"),
    UniqueConstraint("agent_id", "channel", "external_id"),
)

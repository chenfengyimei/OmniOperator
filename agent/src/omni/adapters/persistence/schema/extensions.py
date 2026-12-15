"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
)

from .base import metadata, option_columns, scope, scoped, scoped_fk, stamp

mcp_options = Table(
    "mcp_options",
    metadata,
    *option_columns("mcp"),
    Column("transport", String(30), nullable=False),
    Column("command", String(4000), nullable=False),
    Column("arguments", JSON, nullable=False),
    Column("endpoint", String(2000), nullable=False),
    Column("auth_mode", String(20), nullable=False),
    Column("credential_ref", String(200), nullable=False),
    CheckConstraint("auth_mode IN ('none','bearer','oauth')", name="auth_mode"),
    CheckConstraint(
        "(transport='stdio' AND endpoint='' AND auth_mode='none') OR (transport='streamable_http' AND command='' AND json_array_length(arguments)=0 AND length(endpoint)>0)",
        name="transport",
    ),
)


extensions = Table(
    "extensions",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("id", String(36), CheckConstraint("length(id)=36", name="uuid_length"), nullable=False),
    scope(),
    stamp(),
    Column("name", String(32), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False, default=False),
    Column("state", String(20), nullable=False),
    Column("current_revision_id", String(36), nullable=False),
    Column("updated_at", String(40), nullable=False),
    Column("error_code", String(80), nullable=False, server_default=""),
    UniqueConstraint("id"),
    UniqueConstraint("id", "agent_id"),
    UniqueConstraint("agent_id", "name"),
    ForeignKeyConstraint(
        ["current_revision_id", "id", "agent_id"],
        ["extension_revisions.id", "extension_revisions.extension_id", "extension_revisions.agent_id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    ),
    CheckConstraint(
        "sequence>0 AND length(name) BETWEEN 1 AND 32 AND name GLOB '[a-z]*' AND name NOT GLOB '*[^a-z0-9_]*' AND length(error_code)<=80",
        name="identity",
    ),
    CheckConstraint(
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807 AND typeof(authority_epoch)='integer' AND authority_epoch BETWEEN 1 AND 9223372036854775807",
        name="revision",
    ),
    CheckConstraint(
        "enabled IN (0,1) AND ((enabled=1 AND state='enabled') OR (enabled=0 AND state IN ('disabled','drifted','missing')))",
        name="state",
    ),
    sqlite_autoincrement=True,
)


grants = scoped(
    "grants",
    Column("extension_id", String(36), nullable=False),
    Column("extension_revision_id", String(36), nullable=False),
    Column("tool_id", String(36), nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("revoked_at", String(40)),
    Column("review_audit_id", String(36), nullable=False),
    ForeignKeyConstraint(
        ["tool_id", "extension_revision_id", "extension_id", "agent_id"],
        [
            "extension_tools.id",
            "extension_tools.extension_revision_id",
            "extension_tools.extension_id",
            "extension_tools.agent_id",
        ],
        ondelete="RESTRICT",
    ),
    scoped_fk("review_audit_id", "audit"),
    UniqueConstraint("extension_id", "authority_epoch", "tool_id"),
    UniqueConstraint("id", "tool_id", "authority_epoch", "agent_id"),
    CheckConstraint(
        "typeof(authority_epoch)='integer' AND authority_epoch BETWEEN 1 AND 9223372036854775807 AND length(history_epoch)=36",
        name="authority",
    ),
)


skill_revisions = scoped(
    "skill_revisions",
    Column("name", String(100), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("object_id", String(36), nullable=False),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("agent_id", "name", "revision"),
)


extension_revisions = scoped(
    "extension_revisions",
    Column("extension_id", String(36), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("version", String(64), nullable=False),
    Column("protocol", String(40), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("package_sha256", String(64), nullable=False),
    Column("catalog_sha256", String(64), nullable=False),
    Column("manifest", JSON, nullable=False),
    Column("files", JSON, nullable=False),
    Column("entry", String(200), nullable=False),
    Column("file_count", Integer, nullable=False),
    Column("total_bytes", Integer, nullable=False),
    scoped_fk("extension_id", "extensions"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("extension_id", "ordinal"),
    UniqueConstraint("id", "extension_id", "agent_id"),
    CheckConstraint(
        "typeof(ordinal)='integer' AND ordinal BETWEEN 1 AND 9223372036854775807 AND length(version) BETWEEN 1 AND 64 AND protocol='omni-python-extension-ipc-1' AND length(entry) BETWEEN 1 AND 200",
        name="identity",
    ),
    CheckConstraint(
        "length(package_sha256)=64 AND package_sha256 NOT GLOB '*[^0-9a-f]*' AND length(catalog_sha256)=64 AND catalog_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="fingerprints",
    ),
    CheckConstraint(
        "typeof(file_count)='integer' AND file_count BETWEEN 1 AND 64 AND typeof(total_bytes)='integer' AND total_bytes BETWEEN 0 AND 8388608",
        name="bounds",
    ),
    CheckConstraint(
        "json_valid(manifest) AND json_type(manifest)='object' AND json_valid(files) AND json_type(files)='array' AND json_array_length(files)=file_count",
        name="metadata",
    ),
)


extension_tools = scoped(
    "extension_tools",
    Column("extension_id", String(36), nullable=False),
    Column("extension_revision_id", String(36), nullable=False),
    Column("name", String(100), nullable=False),
    Column("local_name", String(32), nullable=False),
    Column("description", String(512), nullable=False),
    Column("parameters", JSON, nullable=False),
    Column("timeout_s", Integer, nullable=False),
    Column("writes", Boolean, nullable=False),
    Column("spec_sha256", String(64), nullable=False),
    ForeignKeyConstraint(
        ["extension_revision_id", "extension_id", "agent_id"],
        ["extension_revisions.id", "extension_revisions.extension_id", "extension_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("extension_revision_id", "name"),
    UniqueConstraint("extension_revision_id", "local_name"),
    UniqueConstraint("id", "extension_revision_id", "extension_id", "agent_id"),
    CheckConstraint(
        "length(name) BETWEEN 1 AND 64 AND length(local_name) BETWEEN 1 AND 32 AND local_name GLOB '[a-z]*' AND local_name NOT GLOB '*[^a-z0-9_]*' AND length(description) BETWEEN 1 AND 512",
        name="identity",
    ),
    CheckConstraint(
        "typeof(timeout_s)='integer' AND timeout_s BETWEEN 1 AND 300 AND writes=1 AND length(spec_sha256)=64 AND spec_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="behavior",
    ),
    CheckConstraint(
        "json_valid(parameters) AND json_type(parameters)='object'",
        name="parameters",
    ),
)


action_extension_bindings = scoped(
    "action_extension_bindings",
    Column("action_id", String(36), nullable=False),
    Column("run_tool_id", String(36), nullable=False),
    scoped_fk("action_id", "actions"),
    scoped_fk("run_tool_id", "run_extension_tools"),
    UniqueConstraint("action_id"),
)


extension_install_requests = scoped(
    "extension_install_requests",
    Column("request_key", String(200), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("extension_id", String(36), nullable=False),
    Column("extension_revision_id", String(36), nullable=False),
    ForeignKeyConstraint(
        ["extension_revision_id", "extension_id", "agent_id"],
        ["extension_revisions.id", "extension_revisions.extension_id", "extension_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("agent_id", "request_key"),
    CheckConstraint(
        "length(request_key) BETWEEN 1 AND 200 AND length(request_sha256)=64 AND request_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="identity",
    ),
)


skills = scoped(
    "skills",
    Column("name", String(40), nullable=False),
    Column("current_revision_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("state", String(12), nullable=False),
    Column("review_audit_id", String(36)),
    scoped_fk("review_audit_id", "audit"),
    UniqueConstraint("agent_id", "name"),
    ForeignKeyConstraint(
        ["current_revision_id", "id", "agent_id"],
        ["skill_manifests.revision_id", "skill_manifests.skill_id", "skill_manifests.agent_id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    ),
    CheckConstraint(
        "length(name) BETWEEN 3 AND 40 AND typeof(revision)='integer' AND revision>0 AND typeof(authority_epoch)='integer' AND authority_epoch>0 AND state IN ('disabled','enabled','archived')",
        name="head",
    ),
)


skill_manifests = Table(
    "skill_manifests",
    metadata,
    Column("revision_id", String(36), primary_key=True),
    scope(),
    scoped_fk("revision_id", "skill_revisions"),
    Column("skill_id", String(36), nullable=False),
    scoped_fk("skill_id", "skills"),
    Column("description", String(120), nullable=False),
    Column("manifest_sha256", String(64), nullable=False),
    Column("windows", Boolean, nullable=False),
    Column("macos", Boolean, nullable=False),
    Column("linux", Boolean, nullable=False),
    UniqueConstraint("revision_id", "skill_id", "agent_id"),
    UniqueConstraint("revision_id", "agent_id"),
    CheckConstraint(
        "length(description) BETWEEN 1 AND 120 AND length(manifest_sha256)=64 AND windows IN (0,1) AND macos IN (0,1) AND linux IN (0,1) AND windows+macos+linux>0",
        name="manifest",
    ),
)


skill_files = scoped(
    "skill_files",
    Column("revision_id", String(36), nullable=False),
    scoped_fk("revision_id", "skill_revisions"),
    Column("path", String(180), nullable=False),
    Column("object_id", String(36), nullable=False),
    scoped_fk("object_id", "objects"),
    Column("sha256", String(64), nullable=False),
    Column("bytes", Integer, nullable=False),
    UniqueConstraint("revision_id", "path"),
    ForeignKeyConstraint(
        ["revision_id", "agent_id"], ["skill_manifests.revision_id", "skill_manifests.agent_id"], ondelete="RESTRICT"
    ),
    CheckConstraint(
        "length(path) BETWEEN 1 AND 180 AND length(sha256)=64 AND typeof(bytes)='integer' AND bytes BETWEEN 1 AND 131072",
        name="file",
    ),
)


run_skill_catalog = scoped(
    "run_skill_catalog",
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    Column("skill_id", String(36), nullable=False),
    scoped_fk("skill_id", "skills"),
    Column("revision_id", String(36), nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("review_audit_id", String(36), nullable=False),
    scoped_fk("review_audit_id", "audit"),
    Column("position", Integer, nullable=False),
    ForeignKeyConstraint(
        ["revision_id", "skill_id", "agent_id"],
        ["skill_manifests.revision_id", "skill_manifests.skill_id", "skill_manifests.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("run_id", "skill_id"),
    UniqueConstraint("run_id", "position"),
    UniqueConstraint("id", "run_id", "skill_id", "agent_id"),
    CheckConstraint(
        "typeof(authority_epoch)='integer' AND authority_epoch>0 AND typeof(position)='integer' AND position BETWEEN 0 AND 31",
        name="capture",
    ),
)


run_skill_activations = scoped(
    "run_skill_activations",
    Column("catalog_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    Column("skill_id", String(36), nullable=False),
    scoped_fk("skill_id", "skills"),
    Column("position", Integer, nullable=False),
    Column("platform", String(12), nullable=False),
    Column("source", String(12), nullable=False),
    Column("action_id", String(36)),
    scoped_fk("action_id", "actions"),
    ForeignKeyConstraint(
        ["catalog_id", "run_id", "skill_id", "agent_id"],
        [
            "run_skill_catalog.id",
            "run_skill_catalog.run_id",
            "run_skill_catalog.skill_id",
            "run_skill_catalog.agent_id",
        ],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("run_id", "skill_id"),
    UniqueConstraint("run_id", "position"),
    CheckConstraint(
        "typeof(position)='integer' AND position BETWEEN 0 AND 3 AND platform IN ('windows','macos','linux') AND ((source='owner' AND action_id IS NULL) OR (source='model' AND action_id IS NOT NULL))",
        name="activation",
    ),
)


mcp_servers = scoped(
    "mcp_servers",
    Column("config_id", String(36), nullable=False),
    Column("config_revision_id", String(36), nullable=False),
    Column("state", String(12), nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("tool_count", Integer, nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("connected_at", String(40)),
    scoped_fk("config_id", "configurations"),
    scoped_fk("config_revision_id", "configuration_revisions"),
    UniqueConstraint("agent_id", "config_id"),
    CheckConstraint(
        "state IN ('idle','starting','ready','failed','unknown') AND typeof(authority_epoch)='integer' AND authority_epoch BETWEEN 1 AND 9223372036854775807 AND (fingerprint='' OR (length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*')) AND typeof(tool_count)='integer' AND tool_count BETWEEN 0 AND 256 AND length(error_code)<=80 AND (state!='ready' OR (length(fingerprint)=64 AND connected_at IS NOT NULL))",
        name="runtime",
    ),
)


mcp_catalogs = scoped(
    "mcp_catalogs",
    Column("server_id", String(36), nullable=False),
    Column("config_revision_id", String(36), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("tool_count", Integer, nullable=False),
    scoped_fk("server_id", "mcp_servers"),
    scoped_fk("config_revision_id", "configuration_revisions"),
    UniqueConstraint("agent_id", "server_id", "fingerprint"),
    UniqueConstraint("id", "server_id", "fingerprint", "agent_id"),
    UniqueConstraint("id", "server_id", "agent_id"),
    CheckConstraint(
        "length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*' AND typeof(tool_count)='integer' AND tool_count BETWEEN 0 AND 256",
        name="catalog",
    ),
)


mcp_tools = scoped(
    "mcp_tools",
    Column("server_id", String(36), nullable=False),
    Column("catalog_id", String(36), nullable=False),
    Column("name", String(64), nullable=False),
    Column("exposed_name", String(100), nullable=False),
    Column("description", String(1024), nullable=False),
    Column("input_schema", JSON, nullable=False),
    Column("tool_fingerprint", String(64), nullable=False),
    Column("position", Integer, nullable=False),
    scoped_fk("server_id", "mcp_servers"),
    ForeignKeyConstraint(
        ["catalog_id", "server_id", "agent_id"],
        ["mcp_catalogs.id", "mcp_catalogs.server_id", "mcp_catalogs.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("catalog_id", "name"),
    UniqueConstraint("catalog_id", "exposed_name"),
    UniqueConstraint("id", "catalog_id", "server_id", "agent_id"),
    CheckConstraint(
        "length(name) BETWEEN 1 AND 64 AND name NOT GLOB '*[^A-Za-z0-9_-]*' AND length(exposed_name) BETWEEN 1 AND 100 AND length(description)<=1024 AND length(tool_fingerprint)=64 AND tool_fingerprint NOT GLOB '*[^0-9a-f]*' AND typeof(position)='integer' AND position BETWEEN 0 AND 255",
        name="tool",
    ),
    CheckConstraint("json_valid(input_schema) AND json_type(input_schema)='object'", name="schema"),
)


mcp_grants = scoped(
    "mcp_grants",
    Column("server_id", String(36), nullable=False),
    Column("catalog_id", String(36), nullable=False),
    Column("tool_id", String(36), nullable=False),
    Column("catalog_fingerprint", String(64), nullable=False),
    Column("tool_fingerprint", String(64), nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("read_only", Boolean, nullable=False),
    Column("revoked_at", String(40)),
    Column("review_audit_id", String(36), nullable=False),
    scoped_fk("server_id", "mcp_servers"),
    scoped_fk("review_audit_id", "audit"),
    ForeignKeyConstraint(
        ["tool_id", "catalog_id", "server_id", "agent_id"],
        ["mcp_tools.id", "mcp_tools.catalog_id", "mcp_tools.server_id", "mcp_tools.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("server_id", "authority_epoch", "tool_id"),
    UniqueConstraint("id", "tool_id", "authority_epoch", "agent_id"),
    CheckConstraint(
        "typeof(authority_epoch)='integer' AND authority_epoch BETWEEN 1 AND 9223372036854775807 AND read_only IN (0,1) AND length(catalog_fingerprint)=64 AND length(tool_fingerprint)=64",
        name="grant",
    ),
)


mcp_run_tools = scoped(
    "mcp_run_tools",
    Column("run_id", String(36), nullable=False),
    Column("server_id", String(36), nullable=False),
    Column("tool_id", String(36), nullable=False),
    Column("grant_id", String(36), nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("name", String(100), nullable=False),
    Column("writes", Boolean, nullable=False),
    scoped_fk("run_id", "runs"),
    scoped_fk("server_id", "mcp_servers"),
    ForeignKeyConstraint(
        ["tool_id", "grant_id", "authority_epoch", "agent_id"],
        ["mcp_grants.tool_id", "mcp_grants.id", "mcp_grants.authority_epoch", "mcp_grants.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("run_id", "name"),
    UniqueConstraint("run_id", "tool_id"),
    UniqueConstraint("id", "run_id", "agent_id"),
    CheckConstraint(
        "typeof(authority_epoch)='integer' AND authority_epoch BETWEEN 1 AND 9223372036854775807 AND length(name) BETWEEN 1 AND 100 AND writes IN (0,1)",
        name="capture",
    ),
)


mcp_action_bindings = scoped(
    "mcp_action_bindings",
    Column("action_id", String(36), nullable=False),
    Column("run_tool_id", String(36), nullable=False),
    scoped_fk("action_id", "actions"),
    scoped_fk("run_tool_id", "mcp_run_tools"),
    UniqueConstraint("action_id"),
)


mcp_calls = scoped(
    "mcp_calls",
    Column("server_id", String(36), nullable=False),
    Column("tool_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("name", String(100), nullable=False),
    Column("writes", Boolean, nullable=False),
    Column("state", String(12), nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("text_chars", Integer, nullable=False),
    Column("truncated", Boolean, nullable=False),
    Column("duration_ms", Integer, nullable=False),
    Column("finished_at", String(40)),
    scoped_fk("server_id", "mcp_servers"),
    scoped_fk("tool_id", "mcp_tools"),
    scoped_fk("run_id", "runs"),
    scoped_fk("action_id", "actions"),
    UniqueConstraint("action_id"),
    CheckConstraint(
        "state IN ('prepared','dispatched','done','failed','denied','unknown','cancelled') AND length(error_code)<=80 AND typeof(text_chars)='integer' AND text_chars BETWEEN 0 AND 12000 AND truncated IN (0,1) AND typeof(duration_ms)='integer' AND duration_ms BETWEEN 0 AND 86400000 AND (state IN ('prepared','dispatched') OR finished_at IS NOT NULL) AND (state NOT IN ('unknown','failed','denied') OR length(error_code)>0)",
        name="call",
    ),
)


hook_subscriptions = scoped(
    "hook_subscriptions",
    Column("name", String(64), nullable=False),
    Column("event", String(24), nullable=False),
    Column("task_key", String(100), nullable=False, server_default=""),
    Column("handler_id", String(64), nullable=False),
    Column("handler_revision", Integer, nullable=False),
    Column("role", String(10), nullable=False),
    Column("scope", JSON, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("revision", Integer, nullable=False),
    UniqueConstraint("agent_id", "name"),
    CheckConstraint(
        "length(name) BETWEEN 1 AND 64 AND event IN ('tool.before_dispatch','action.settled','run.end') "
        "AND length(task_key)<=100 AND length(handler_id) BETWEEN 1 AND 64 AND role IN ('observe','guard') "
        "AND enabled IN (0,1) AND typeof(handler_revision)='integer' AND handler_revision BETWEEN 1 AND 1000000 "
        "AND typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000",
        name="identity",
    ),
    CheckConstraint(
        "json_valid(scope) AND json_type(scope)='object' AND length(CAST(scope AS BLOB))<=4096", name="scope"
    ),
)


hook_subscription_revisions = scoped(
    "hook_subscription_revisions",
    Column("subscription_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("snapshot", JSON, nullable=False),
    Column("enabled", Boolean, nullable=False),
    scoped_fk("subscription_id", "hook_subscriptions"),
    UniqueConstraint("subscription_id", "revision"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000 AND enabled IN (0,1) "
        "AND json_valid(snapshot) AND json_type(snapshot)='object' AND length(CAST(snapshot AS BLOB))<=4096",
        name="bounds",
    ),
)


hook_invocations = scoped(
    "hook_invocations",
    Column("subscription_id", String(36), nullable=False),
    Column("subscription_revision", Integer, nullable=False),
    Column("handler_id", String(64), nullable=False),
    Column("handler_revision", Integer, nullable=False),
    Column("event", String(24), nullable=False),
    Column("event_id", String(64), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("tool", String(100), nullable=False, server_default=""),
    Column("role", String(10), nullable=False),
    Column("state", String(20), nullable=False),
    Column("summary", JSON(none_as_null=True)),
    Column("error_code", String(64), nullable=False, server_default=""),
    Column("duration_ms", Integer, nullable=False, server_default="0"),
    scoped_fk("subscription_id", "hook_subscriptions"),
    UniqueConstraint("agent_id", "event_id", "subscription_id", "handler_revision"),
    CheckConstraint(
        "event IN ('tool.before_dispatch','action.settled','run.end') "
        "AND length(event_id)=64 AND event_id NOT GLOB '*[^0-9a-f]*' AND length(run_id)=36 "
        "AND length(tool)<=100 AND role IN ('observe','guard') "
        "AND state IN ('ok','failed','blocked','guard_failed','skipped') "
        "AND typeof(subscription_revision)='integer' AND subscription_revision BETWEEN 1 AND 1000000 "
        "AND typeof(handler_revision)='integer' AND handler_revision BETWEEN 1 AND 1000000 "
        "AND length(error_code)<=64 AND typeof(duration_ms)='integer' AND duration_ms BETWEEN 0 AND 300000 "
        "AND (summary IS NULL OR (json_valid(summary) AND json_type(summary)='object' "
        "AND length(CAST(summary AS BLOB))<=4096))",
        name="bounds",
    ),
    Index("ix_hook_invocations_run", "agent_id", "run_id", "created_at"),
    Index("ix_hook_invocations_subscription", "agent_id", "subscription_id", "created_at"),
)


task_extension_bindings = scoped(
    "task_extension_bindings",
    Column("task_key", String(100), nullable=False),
    Column("kind", String(12), nullable=False),
    Column("target_id", String(36), nullable=False),
    Column("target_revision_id", String(36), nullable=False),
    Column("target_sha256", String(64), nullable=False),
    Column("tool_name", String(100), nullable=False, server_default=""),
    Column("label", String(160), nullable=False, server_default=""),
    Column("revision", Integer, nullable=False),
    UniqueConstraint("agent_id", "task_key", "kind"),
    CheckConstraint(
        "length(task_key) BETWEEN 1 AND 100 AND kind IN ('skill','extension','mcp') "
        "AND length(target_id) BETWEEN 1 AND 36 AND length(target_revision_id) BETWEEN 1 AND 36 "
        "AND length(target_sha256)=64 AND target_sha256 NOT GLOB '*[^0-9a-f]*' "
        "AND length(tool_name)<=100 AND length(label)<=160 "
        "AND typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000",
        name="identity",
    ),
    Index("ix_task_extension_bindings_task", "agent_id", "task_key"),
)


run_task_bindings = scoped(
    "run_task_bindings",
    Column("run_id", String(36), nullable=False),
    Column("task_key", String(100), nullable=False),
    Column("bindings_sha256", String(64), nullable=False),
    scoped_fk("run_id", "runs"),
    UniqueConstraint("run_id"),
    CheckConstraint(
        "length(task_key) BETWEEN 1 AND 100 AND length(bindings_sha256)=64 AND bindings_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="identity",
    ),
)

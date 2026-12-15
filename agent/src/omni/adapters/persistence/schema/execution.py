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

sessions = scoped(
    "sessions",
    Column("title", Text, nullable=False),
    Column("revision", Integer, nullable=False, default=1),
    Column("next_seq", Integer, nullable=False, default=0),
    Column("deleted_at", String(40)),
    Column(
        "content_epoch",
        Integer,
        CheckConstraint("content_epoch > 0", name="content_epoch"),
        nullable=False,
        server_default="1",
    ),
    Column(
        "context_floor_seq",
        Integer,
        CheckConstraint("context_floor_seq >= 0 AND context_floor_seq <= next_seq", name="context_floor"),
        nullable=False,
        server_default="0",
    ),
)


session_todos = scoped(
    "session_todos",
    Column("session_id", String(36), nullable=False),
    Column("session_epoch", Integer, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("items", JSON, nullable=False),
    Column("updated_at", String(40), nullable=False),
    scoped_fk("session_id", "sessions"),
    UniqueConstraint("session_id"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision>0 AND typeof(session_epoch)='integer' AND session_epoch>0 AND json_valid(items) AND json_type(items)='array' AND json_array_length(items)<=256 AND length(CAST(items AS BLOB))<=65536",
        name="bounds",
    ),
)


messages = scoped(
    "messages",
    Column("session_id", String(36), nullable=False),
    Column("seq", Integer, nullable=False),
    Column("run_id", String(36)),
    Column("role", String(20), nullable=False),
    Column("content", Text, nullable=False),
    Column("deleted_at", String(40)),
    scoped_fk("session_id", "sessions"),
    UniqueConstraint("session_id", "seq"),
    CheckConstraint("role IN ('user','assistant','system')", name="role"),
)


objects = scoped(
    "objects",
    Column("sha256", String(64), nullable=False),
    Column("bytes", Integer, nullable=False),
    Column("media_type", String(100), nullable=False),
    Column("pinned", Boolean, nullable=False, default=False),
    Column("expires_at", String(40)),
    Column("revision", Integer, nullable=False, server_default="1"),
    UniqueConstraint("agent_id", "sha256"),
    CheckConstraint("bytes >= 0", name="nonnegative_size"),
    CheckConstraint("revision > 0", name="revision"),
)


message_parts = scoped(
    "message_parts",
    Column("message_id", String(36), nullable=False),
    Column("position", Integer, nullable=False),
    Column("kind", String(30), nullable=False),
    Column("object_id", String(36)),
    scoped_fk("message_id", "messages"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("message_id", "position"),
)


runs = scoped(
    "runs",
    Column("session_id", String(36), nullable=False),
    Column("parent_id", String(36)),
    Column("input_message_id", String(36), nullable=False),
    Column("state", String(30), nullable=False),
    Column("config_revision", Integer, nullable=False),
    Column("last_seq", Integer, nullable=False, default=0),
    Column("error_code", String(100), nullable=False, default=""),
    Column("ended_at", String(40)),
    scoped_fk("session_id", "sessions"),
    scoped_fk("parent_id", "runs"),
    scoped_fk("input_message_id", "messages"),
    CheckConstraint(
        "state IN ('queued','running','waiting_approval','cancelling','succeeded','failed','cancelled','interrupted')",
        name="state",
    ),
)


run_delegations = scoped(
    "run_delegations",
    Column("parent_run_id", String(36), nullable=False),
    Column("child_run_id", String(36), nullable=False),
    Column("parent_session_id", String(36), nullable=False),
    Column("child_session_id", String(36), nullable=False),
    Column("parent_epoch", Integer, nullable=False),
    Column("parent_snapshot_id", String(36), nullable=False),
    Column("source_snapshot_id", String(36), nullable=False),
    Column("max_calls", Integer, nullable=False),
    Column("budget_micro", Integer, nullable=False),
    Column("tree_budget_micro", Integer, nullable=False),
    Column("tools", JSON, nullable=False),
    Column("boot_id", String(36), nullable=False),
    *(
        scoped_fk(column, target)
        for column, target in (
            ("parent_run_id", "runs"),
            ("child_run_id", "runs"),
            ("parent_session_id", "sessions"),
            ("child_session_id", "sessions"),
            ("parent_snapshot_id", "context_snapshots"),
            ("source_snapshot_id", "model_call_routes"),
        )
    ),
    UniqueConstraint("child_run_id"),
    UniqueConstraint("child_session_id"),
    CheckConstraint(
        "parent_run_id!=child_run_id AND parent_session_id!=child_session_id AND typeof(parent_epoch)='integer' AND parent_epoch>0 AND typeof(max_calls)='integer' AND max_calls BETWEEN 1 AND 8 AND typeof(budget_micro)='integer' AND budget_micro BETWEEN 1 AND 1000000 AND typeof(tree_budget_micro)='integer' AND tree_budget_micro BETWEEN 1 AND 1000000 AND json_valid(tools) AND json_type(tools)='object' AND length(CAST(tools AS BLOB))<=131072 AND length(boot_id)=36",
        name="bounds",
    ),
)


run_events = Table(
    "run_events",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    scope(),
    Column("run_id", String(36), nullable=False),
    Column("seq", Integer, nullable=False),
    stamp(),
    Column("kind", String(80), nullable=False),
    Column("data", JSON, nullable=False),
    scoped_fk("run_id", "runs"),
    UniqueConstraint("run_id", "seq"),
)


context_snapshots = scoped(
    "context_snapshots",
    Column("ordinal", Integer, CheckConstraint("ordinal>0", name="ordinal"), nullable=False, server_default="1"),
    Column("run_id", String(36), nullable=False),
    Column(
        "session_epoch",
        Integer,
        CheckConstraint("session_epoch>=0", name="session_epoch"),
        nullable=False,
        server_default="0",
    ),
    Column(
        "mode",
        String(20),
        CheckConstraint(
            "mode IN ('complete','summary','truncated','redacted','blocked','preparing','legacy')", name="mode"
        ),
        nullable=False,
        server_default="legacy",
    ),
    Column(
        "omitted_count",
        Integer,
        CheckConstraint("omitted_count >= 0", name="omitted_count"),
        nullable=False,
        server_default="0",
    ),
    Column("reason", String(80), nullable=False, server_default=""),
    Column(
        "input_chars",
        Integer,
        CheckConstraint("input_chars >= 0", name="input_chars"),
        nullable=False,
        server_default="0",
    ),
    scoped_fk("run_id", "runs"),
)


summaries = scoped(
    "summaries",
    Column("session_id", String(36), nullable=False),
    Column("first_seq", Integer, nullable=False),
    Column("last_seq", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("session_epoch", Integer, nullable=False, server_default="1"),
    Column("parent_id", String(36)),
    Column("run_id", String(36)),
    Column("model_call_id", String(36)),
    Column("state", String(20), nullable=False),
    Column(
        "source_hash",
        String(64),
        CheckConstraint("length(source_hash) IN (0,64)", name="summary_source_hash"),
        nullable=False,
    ),
    Column("covered_count", Integer, nullable=False),
    Column("error_code", String(80), nullable=False, server_default=""),
    scoped_fk("session_id", "sessions"),
    scoped_fk("run_id", "runs"),
    scoped_fk("model_call_id", "model_calls"),
    ForeignKeyConstraint(
        ["parent_id", "session_id", "agent_id"],
        ["summaries.id", "summaries.session_id", "summaries.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("id", "session_id", "agent_id"),
    CheckConstraint("first_seq <= last_seq", name="valid_interval"),
    CheckConstraint(
        "revision > 0 AND session_epoch > 0 AND covered_count >= 0 AND length(content)<=4000", name="bounds"
    ),
    CheckConstraint("state IN ('building','ready','failed','unknown','invalidated')", name="state"),
    CheckConstraint(
        "state!='ready' OR (model_call_id IS NOT NULL AND run_id IS NOT NULL AND length(content)>0 AND length(source_hash)=64)",
        name="published",
    ),
)


summary_messages = scoped(
    "summary_messages",
    Column("summary_id", String(36), nullable=False),
    Column("message_id", String(36), nullable=False),
    Column("session_id", String(36), nullable=False),
    ForeignKeyConstraint(
        ["summary_id", "session_id", "agent_id"],
        ["summaries.id", "summaries.session_id", "summaries.agent_id"],
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["message_id", "session_id", "agent_id"],
        ["messages.id", "messages.session_id", "messages.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("summary_id", "message_id"),
)


context_messages = scoped(
    "context_messages",
    Column("snapshot_id", String(36), nullable=False),
    Column("message_id", String(36), nullable=False),
    Column("position", Integer, CheckConstraint("position>=0", name="position"), nullable=False),
    scoped_fk("snapshot_id", "context_snapshots"),
    scoped_fk("message_id", "messages"),
    UniqueConstraint("snapshot_id", "message_id"),
    UniqueConstraint("snapshot_id", "position"),
)


context_summaries = scoped(
    "context_summaries",
    Column("snapshot_id", String(36), nullable=False),
    Column("summary_id", String(36), nullable=False),
    scoped_fk("snapshot_id", "context_snapshots"),
    scoped_fk("summary_id", "summaries"),
    UniqueConstraint("snapshot_id"),
)


project_handoffs = scoped(
    "project_handoffs",
    Column("project_key", String(200), nullable=False, server_default=""),
    Column("kind", String(16), nullable=False, server_default="workspace"),
    Column("scope_id", String(200), nullable=False, server_default=""),
    Column("revision", Integer, nullable=False),
    Column("state", String(16), nullable=False, server_default="ready"),
    Column("error_code", String(80), nullable=False, server_default=""),
    Column("session_epoch", Integer, nullable=False, server_default="0"),
    Column("goal_version", Integer, nullable=False, server_default="0"),
    Column("goal_ticket_id", String(36)),
    Column("goal_run_id", String(36)),
    Column("goal_sha256", String(64), nullable=False, server_default=""),
    Column("baseline_ref", String(200), nullable=False, server_default=""),
    Column("baseline_sha256", String(64), nullable=False, server_default=""),
    Column("facts", JSON, nullable=False),
    Column("chars", Integer, nullable=False, server_default="0"),
    Column("fact_count", Integer, nullable=False, server_default="0"),
    Column("stale", JSON, nullable=False),
    Column("audience", String(16), nullable=False, server_default="owner"),
    UniqueConstraint("agent_id", "project_key", "revision"),
    CheckConstraint(
        "revision>0 AND chars>=0 AND fact_count>=0 AND session_epoch>=0 AND goal_version>=0 "
        "AND json_valid(facts) AND json_type(facts)='array' "
        "AND json_valid(stale) AND json_type(stale)='array' "
        "AND state IN ('ready','invalidated','failed') "
        "AND audience IN ('owner','worker') "
        "AND length(goal_sha256) IN (0,64) AND length(baseline_sha256) IN (0,64)",
        name="bounds",
    ),
)


project_handoff_sources = scoped(
    "project_handoff_sources",
    Column("handoff_id", String(36), nullable=False),
    Column("position", Integer, nullable=False),
    Column("source_kind", String(20), nullable=False),
    Column("source_id", String(36), nullable=False),
    Column("source_version", String(80), nullable=False, server_default=""),
    scoped_fk("handoff_id", "project_handoffs"),
    UniqueConstraint("handoff_id", "position"),
    CheckConstraint("position>=0", name="position"),
)


work_items = scoped(
    "work_items",
    Column("run_id", String(36)),
    Column("kind", String(40), nullable=False),
    Column("state", String(20), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("claimed_by", String(36)),
    Column("claim_token", String(36)),
    Column("lease_fence", Integer),
    Column("queue_sequence", Integer, nullable=False, unique=True),
    CheckConstraint("queue_sequence>0 AND attempt>=0 AND (kind!='turn' OR run_id IS NOT NULL)", name="queue"),
    CheckConstraint(
        "kind!='turn' OR state NOT IN ('claimed','running') OR (claimed_by IS NOT NULL AND claim_token IS NOT NULL AND length(claim_token)=36 AND lease_fence IS NOT NULL AND lease_fence>0)",
        name="claim",
    ),
    Column("attempt", Integer, nullable=False, default=0),
    scoped_fk("run_id", "runs"),
    UniqueConstraint("run_id", "kind"),
    CheckConstraint("state IN ('pending','claimed','running','done','failed','cancelled','unknown')", name="state"),
)


inbox = scoped(
    "inbox",
    Column("channel", String(40), nullable=False),
    Column("key", String(200), nullable=False),
    Column("request_fingerprint", String(64), nullable=False),
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    UniqueConstraint("agent_id", "channel", "key"),
)


run_extension_tools = scoped(
    "run_extension_tools",
    Column("run_id", String(36), nullable=False),
    Column("extension_id", String(36), nullable=False),
    Column("extension_revision_id", String(36), nullable=False),
    Column("tool_id", String(36), nullable=False),
    Column("grant_id", String(36), nullable=False),
    Column("authority_epoch", Integer, nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("name", String(100), nullable=False),
    scoped_fk("run_id", "runs"),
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
    ForeignKeyConstraint(
        ["grant_id", "tool_id", "authority_epoch", "agent_id"],
        ["grants.id", "grants.tool_id", "grants.authority_epoch", "grants.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("run_id", "name"),
    UniqueConstraint("id", "run_id", "agent_id"),
    CheckConstraint(
        "typeof(authority_epoch)='integer' AND authority_epoch BETWEEN 1 AND 9223372036854775807 AND length(history_epoch)=36 AND length(name) BETWEEN 1 AND 64",
        name="identity",
    ),
)


session_captures = scoped(
    "session_captures",
    Column("session_id", String(36), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("operation_id", String(36), nullable=False),
    Column("content_epoch", Integer, nullable=False),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    Column("method", String(32), nullable=False),
    scoped_fk("session_id", "sessions"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("agent_id", "operation_id"),
    CheckConstraint("length(operation_id)=36 AND typeof(content_epoch)='integer' AND content_epoch>0", name="identity"),
    CheckConstraint(
        "typeof(width)='integer' AND typeof(height)='integer' AND width BETWEEN 1 AND 8192 AND height BETWEEN 1 AND 8192 AND width*height<=16000000",
        name="dimensions",
    ),
    CheckConstraint(
        "method IN ('print_window','screen_capture_kit','x11_composite','pipewire_window','adb_screencap')",
        name="method",
    ),
)


task_plans = scoped(
    "task_plans",
    Column("session_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("goal_revision", Integer, nullable=False, server_default="0"),
    Column("goal", Text, nullable=False, server_default=""),
    Column("items", JSON, nullable=False),
    Column("plan_sha256", String(64), nullable=False, server_default=""),
    Column("session_epoch", Integer, nullable=False, server_default="0"),
    Column("state", String(16), nullable=False, server_default="active"),
    Column("updated_at", String(40), nullable=False),
    scoped_fk("session_id", "sessions"),
    UniqueConstraint("session_id"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000000 "
        "AND typeof(goal_revision)='integer' AND goal_revision BETWEEN 0 AND 1000000000 "
        "AND length(goal)<=4000 AND json_valid(items) AND json_type(items)='array' "
        "AND json_array_length(items)<=32 AND length(CAST(items AS BLOB))<=48000 "
        "AND (length(plan_sha256)=0 OR (length(plan_sha256)=64 AND plan_sha256 NOT GLOB '*[^0-9a-f]*')) "
        "AND typeof(session_epoch)='integer' AND session_epoch>=0 "
        "AND length(state) BETWEEN 1 AND 16 AND length(updated_at) BETWEEN 1 AND 40",
        name="bounds",
    ),
)

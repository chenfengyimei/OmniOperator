"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import JSON, BigInteger, Boolean, CheckConstraint, Column, Integer, String, UniqueConstraint

from .base import scoped, scoped_fk

model_route_policies = scoped(
    "model_route_policies",
    Column("kernel", JSON, nullable=False, server_default="{}"),
    Column("revision", Integer, nullable=False),
    Column("default_mode", String(16), nullable=False),
    Column("allow_escalation", Boolean, nullable=False),
    *(Column(f"{mode}_model_id", String(36)) for mode in ("chat", "retrieval", "agent")),
    *(Column(f"{mode}_reservation_micro", BigInteger) for mode in ("chat", "retrieval", "agent")),
    *(scoped_fk(f"{mode}_model_id", "configurations") for mode in ("chat", "retrieval", "agent")),
    UniqueConstraint("agent_id", "revision"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision>0 AND default_mode IN ('auto','chat','retrieval','agent') AND allow_escalation IN (0,1)",
        name="policy",
    ),
    *(
        CheckConstraint(
            f"{mode}_reservation_micro IS NULL OR (typeof({mode}_reservation_micro)='integer' AND {mode}_reservation_micro BETWEEN 1 AND 1000000000000)",
            name=f"{mode}_amount",
        )
        for mode in ("chat", "retrieval", "agent")
    ),
)


run_routes = scoped(
    "run_routes",
    Column("kernel", JSON, nullable=False, server_default="{}"),
    Column("run_id", String(36), nullable=False),
    Column("policy_id", String(36)),
    Column("requested_mode", String(16), nullable=False),
    Column("initial_mode", String(16), nullable=False),
    Column("source", String(16), nullable=False),
    Column("reason", String(80), nullable=False),
    Column("allow_escalation", Boolean, nullable=False),
    Column("reservation_micro", BigInteger, nullable=False),
    scoped_fk("run_id", "runs"),
    scoped_fk("policy_id", "model_route_policies"),
    UniqueConstraint("run_id"),
    CheckConstraint(
        "requested_mode IN ('default','auto','chat','retrieval','agent') AND initial_mode IN ('chat','retrieval','agent') AND source IN ('manual','default','rule','fallback','channel','baseline') AND allow_escalation IN (0,1) AND typeof(reservation_micro)='integer' AND reservation_micro BETWEEN 1 AND 1000000000000",
        name="route",
    ),
)


route_changes = scoped(
    "route_changes",
    Column("run_id", String(36), nullable=False),
    Column("route_id", String(36), nullable=False),
    Column("source_snapshot_id", String(36), nullable=False),
    Column("from_mode", String(16), nullable=False),
    Column("to_mode", String(16), nullable=False),
    scoped_fk("run_id", "runs"),
    scoped_fk("route_id", "run_routes"),
    scoped_fk("source_snapshot_id", "model_call_routes"),
    UniqueConstraint("run_id"),
    CheckConstraint(
        "(from_mode='chat' AND to_mode IN ('retrieval','agent')) OR (from_mode='retrieval' AND to_mode='agent')",
        name="upward",
    ),
)


model_call_routes = scoped(
    "model_call_routes",
    Column("model_revision_id", String(36)),
    Column("call_id", String(36), nullable=False),
    Column("route_id", String(36), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("mode", String(16), nullable=False),
    Column("tool_count", Integer, nullable=False),
    Column("full_tool_count", Integer, nullable=False),
    Column("tool_bytes", Integer, nullable=False),
    Column("full_tool_bytes", Integer, nullable=False),
    Column("manifest_sha256", String(64), nullable=False),
    scoped_fk("call_id", "model_calls"),
    scoped_fk("route_id", "run_routes"),
    UniqueConstraint("call_id"),
    UniqueConstraint("route_id", "ordinal"),
    CheckConstraint("typeof(ordinal)='integer' AND ordinal BETWEEN 1 AND 64", name="ordinal"),
    CheckConstraint(
        "mode IN ('chat','retrieval','agent') AND tool_count BETWEEN 0 AND 513 AND full_tool_count BETWEEN 0 AND 512 AND tool_bytes>=0 AND full_tool_bytes>=0 AND length(manifest_sha256)=64",
        name="snapshot",
    ),
)


model_call_route_tools = scoped(
    "model_call_route_tools",
    Column("snapshot_id", String(36), nullable=False),
    Column("position", Integer, nullable=False),
    Column("name", String(100), nullable=False),
    Column("spec_sha256", String(64), nullable=False),
    scoped_fk("snapshot_id", "model_call_routes"),
    UniqueConstraint("snapshot_id", "position"),
    UniqueConstraint("snapshot_id", "name"),
    CheckConstraint(
        "typeof(position)='integer' AND position BETWEEN 0 AND 512 AND length(name) BETWEEN 1 AND 100 AND length(spec_sha256)=64",
        name="tool",
    ),
)

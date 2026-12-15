"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, CheckConstraint, Column, Integer, String, Text, UniqueConstraint

from .base import scoped, scoped_fk

qq_bindings = scoped(
    "qq_bindings",
    Column("config_id", String(36), nullable=False),
    Column("session_id", String(36), nullable=False),
    Column("scene", String(12), nullable=False),
    Column("peer_id", String(19), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("persona", Text, nullable=False),
    Column("cooldown_s", Integer, nullable=False),
    Column("revision", Integer, nullable=False),
    Column("last_received_at", String(40)),
    scoped_fk("config_id", "configurations"),
    scoped_fk("session_id", "sessions"),
    UniqueConstraint("agent_id", "config_id", "scene", "peer_id"),
    UniqueConstraint("session_id"),
    CheckConstraint("scene IN ('private','group') AND enabled IN (0,1)", name="scope"),
    CheckConstraint(
        "length(peer_id) BETWEEN 1 AND 19 AND peer_id NOT GLOB '*[^0-9]*' AND substr(peer_id,1,1)!='0' AND CAST(peer_id AS INTEGER)>0",
        name="peer",
    ),
    CheckConstraint("length(persona) BETWEEN 1 AND 8000 AND instr(persona,char(0))=0", name="persona"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision>0 AND typeof(cooldown_s)='integer' AND cooldown_s BETWEEN 1 AND 3600",
        name="revision",
    ),
)


qq_runs = scoped(
    "qq_runs",
    Column("run_id", String(36), nullable=False),
    Column("binding_id", String(36), nullable=False),
    Column("binding_revision", Integer, nullable=False),
    Column("config_revision_id", String(36), nullable=False),
    Column("account_binding_id", String(36), nullable=False),
    Column("person_id", String(36), nullable=False),
    Column("sender_id", String(19), nullable=False),
    Column("event_key", String(64), nullable=False),
    Column("event_fingerprint", String(64), nullable=False),
    Column("persona", Text, nullable=False),
    scoped_fk("run_id", "runs"),
    scoped_fk("binding_id", "qq_bindings"),
    scoped_fk("config_revision_id", "configuration_revisions"),
    scoped_fk("person_id", "people"),
    UniqueConstraint("run_id"),
    UniqueConstraint("agent_id", "event_key"),
    CheckConstraint("binding_revision>0 AND length(event_key)=64 AND length(event_fingerprint)=64", name="identity"),
    CheckConstraint("length(persona) BETWEEN 1 AND 8000 AND length(sender_id) BETWEEN 1 AND 19", name="content"),
)


bilibili_profiles = scoped(
    "bilibili_profiles",
    Column("config_id", String(36), nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("headless", Boolean, nullable=False),
    Column("revision", Integer, nullable=False),
    scoped_fk("config_id", "configurations"),
    UniqueConstraint("agent_id", "config_id"),
    CheckConstraint(
        "enabled IN (0,1) AND headless IN (0,1) AND typeof(revision)='integer' AND revision>0", name="revision"
    ),
)


bilibili_profile_revisions = scoped(
    "bilibili_profile_revisions",
    Column("profile_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("headless", Boolean, nullable=False),
    Column("forms", JSON, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    scoped_fk("profile_id", "bilibili_profiles"),
    UniqueConstraint("profile_id", "revision"),
    CheckConstraint(
        "revision>0 AND enabled IN (0,1) AND headless IN (0,1) AND json_valid(forms) AND length(CAST(forms AS BLOB))<=32768 AND length(fingerprint)=64",
        name="payload",
    ),
)


bilibili_risk_pauses = scoped(
    "bilibili_risk_pauses",
    Column("config_id", String(36), nullable=False),
    Column("code", Integer, nullable=False),
    Column("paused_at", String(40), nullable=False),
    Column("resumed_at", String(40)),
    scoped_fk("config_id", "configurations"),
    UniqueConstraint("agent_id", "config_id"),
    CheckConstraint("code IN (12015,-105,-101,401)", name="risk_code"),
    CheckConstraint(
        "typeof(code)='integer' AND length(paused_at) BETWEEN 1 AND 40 AND (resumed_at IS NULL OR length(resumed_at) BETWEEN 1 AND 40)",
        name="payload",
    ),
)


bilibili_publications = scoped(
    "bilibili_publications",
    Column("message_id", String(36), nullable=False),
    Column("config_id", String(36), nullable=False),
    Column("config_revision_id", String(36), nullable=False),
    Column("profile_revision_id", String(36), nullable=False),
    Column("kind", String(20), nullable=False),
    Column("target", Text, nullable=False),
    Column("target_key", String(32), nullable=False),
    Column("mentions", JSON, nullable=False),
    Column("body_hash", String(64), nullable=False),
    Column("key", String(200), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    scoped_fk("message_id", "messages"),
    scoped_fk("config_id", "configurations"),
    scoped_fk("config_revision_id", "configuration_revisions"),
    scoped_fk("profile_revision_id", "bilibili_profile_revisions"),
    UniqueConstraint("agent_id", "key"),
    CheckConstraint(
        "kind IN ('comment','private_message') AND length(target) BETWEEN 1 AND 500 AND length(target_key) BETWEEN 1 AND 32",
        name="target",
    ),
    UniqueConstraint("agent_id", "request_sha256"),
    CheckConstraint(
        "json_valid(mentions) AND json_type(mentions)='array' AND json_array_length(mentions)<=10 AND length(CAST(mentions AS BLOB))<=8192 AND length(body_hash)=64 AND length(request_sha256)=64 AND length(key) BETWEEN 1 AND 200",
        name="payload",
    ),
)


bilibili_deliveries = scoped(
    "bilibili_deliveries",
    Column("publication_id", String(36), nullable=False),
    Column("delivery_id", String(36), nullable=False),
    scoped_fk("publication_id", "bilibili_publications"),
    scoped_fk("delivery_id", "outbox"),
    UniqueConstraint("delivery_id"),
)

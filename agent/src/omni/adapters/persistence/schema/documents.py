"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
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

source_documents = scoped(
    "source_documents",
    Column("title", String(200), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("deleted_at", String(40)),
    CheckConstraint("revision>0 AND length(title) BETWEEN 1 AND 200", name="bounds"),
    ForeignKeyConstraint(
        ["id", "revision", "agent_id"],
        ["document_revisions.document_id", "document_revisions.revision", "document_revisions.agent_id"],
        deferrable=True,
        initially="DEFERRED",
    ),
)


document_revisions = scoped(
    "document_revisions",
    Column("document_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("title", String(200), nullable=False),
    Column("object_id", String(36)),
    Column("sha256", String(64), nullable=False),
    Column("bytes", Integer, nullable=False),
    Column("chars", Integer, nullable=False),
    Column("authored_audit_id", String(36), nullable=False),
    Column("redacted_at", String(40)),
    Column("text_index_version", String(100), nullable=False),
    Column("active_vector_build_id", String(36)),
    scoped_fk("document_id", "source_documents"),
    scoped_fk("object_id", "objects"),
    ForeignKeyConstraint(["authored_audit_id", "agent_id"], ["audit.id", "audit.agent_id"], ondelete="RESTRICT"),
    ForeignKeyConstraint(
        ["active_vector_build_id", "id", "agent_id"],
        ["document_index_builds.id", "document_index_builds.revision_id", "document_index_builds.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("document_id", "revision", "agent_id"),
    UniqueConstraint("id", "document_id", "agent_id"),
    CheckConstraint(
        "revision>0 AND length(sha256)=64 AND bytes BETWEEN 1 AND 262144 AND chars BETWEEN 1 AND 100000 AND ((redacted_at IS NULL AND object_id IS NOT NULL) OR (redacted_at IS NOT NULL AND object_id IS NULL))",
        name="bounds",
    ),
)


document_chunks = scoped(
    "document_chunks",
    Column("revision_id", String(36), nullable=False),
    Column("document_id", String(36), nullable=False),
    Column("position", Integer, nullable=False),
    Column("start", Integer, nullable=False),
    Column("end", Integer, nullable=False),
    Column("content", Text, nullable=False),
    ForeignKeyConstraint(
        ["revision_id", "document_id", "agent_id"],
        ["document_revisions.id", "document_revisions.document_id", "document_revisions.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("revision_id", "position"),
    CheckConstraint(
        "position BETWEEN 0 AND 99 AND start>=0 AND end>start AND end<=100000 AND length(content)=end-start AND length(content)<=1000",
        name="bounds",
    ),
)


document_index_builds = scoped(
    "document_index_builds",
    Column("revision_id", String(36), nullable=False),
    Column("kind", String(20), nullable=False),
    Column("version", String(100), nullable=False),
    Column("dimension", Integer),
    Column("state", String(20), nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("completed_at", String(40)),
    scoped_fk("revision_id", "document_revisions"),
    UniqueConstraint("id", "revision_id", "agent_id"),
    CheckConstraint("state IN ('building','ready','failed','invalidated')", name="state"),
    CheckConstraint(
        "length(version) BETWEEN 1 AND 100 AND ((kind='full_text' AND dimension IS NULL) OR (kind='vector' AND dimension IS NOT NULL AND dimension BETWEEN 1 AND 512))",
        name="kind",
    ),
)


document_vectors = Table(
    "document_vectors",
    metadata,
    Column("build_id", String(36), primary_key=True),
    Column("chunk_id", String(36), primary_key=True),
    scope(),
    Column("embedding", JSON, nullable=False),
    ForeignKeyConstraint(
        ["build_id", "agent_id"], ["document_index_builds.id", "document_index_builds.agent_id"], ondelete="RESTRICT"
    ),
    ForeignKeyConstraint(
        ["chunk_id", "agent_id"], ["document_chunks.id", "document_chunks.agent_id"], ondelete="RESTRICT"
    ),
    CheckConstraint("json_array_length(embedding) BETWEEN 1 AND 512", name="dimension"),
)


context_documents = scoped(
    "context_documents",
    Column("snapshot_id", String(36), nullable=False),
    Column("document_revision_id", String(36), nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("source_start", Integer, nullable=False),
    Column("source_end", Integer, nullable=False),
    CheckConstraint("source_start>=0 AND source_end>source_start AND source_end<=100000", name="range"),
    scoped_fk("snapshot_id", "context_snapshots"),
    scoped_fk("document_revision_id", "document_revisions"),
    scoped_fk("action_id", "actions"),
    UniqueConstraint("action_id", "document_revision_id", "source_start", "source_end"),
)


document_erasure_jobs = scoped(
    "document_erasure_jobs",
    Column("document_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("updated_at", String(40), nullable=False),
    scoped_fk("document_id", "source_documents"),
    UniqueConstraint("document_id", "revision"),
    CheckConstraint("revision>0 AND attempt>0 AND state IN ('pending','done','failed')", name="bounds"),
)


image_objects = scoped(
    "image_objects",
    Column("object_id", String(36), nullable=False),
    Column("media_type", String(30), nullable=False),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    ForeignKeyConstraint(["object_id", "agent_id"], ["objects.id", "objects.agent_id"], ondelete="CASCADE"),
    UniqueConstraint("object_id"),
    CheckConstraint(
        "media_type IN ('image/png','image/jpeg','image/webp') AND typeof(width)='integer' AND typeof(height)='integer' AND width BETWEEN 1 AND 8192 AND height BETWEEN 1 AND 8192 AND width*height<=16000000",
        name="image",
    ),
)
image_objects.info["object_metadata"] = True


model_image_policies = scoped(
    "model_image_policies",
    Column("revision_id", String(36), nullable=False),
    Column("protocol", String(30), nullable=False),
    Column("per_call_limit", Integer, nullable=False),
    Column("run_budget", Integer, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    scoped_fk("revision_id", "configuration_revisions"),
    UniqueConstraint("revision_id"),
    CheckConstraint(
        "protocol IN ('disabled','openai_low') AND typeof(per_call_limit)='integer' AND typeof(run_budget)='integer' AND per_call_limit BETWEEN 1 AND 4 AND run_budget BETWEEN per_call_limit AND 64 AND length(fingerprint)=64",
        name="policy",
    ),
)


model_call_images = scoped(
    "model_call_images",
    Column("call_id", String(36), nullable=False),
    Column("snapshot_id", String(36), nullable=False),
    Column("policy_id", String(36), nullable=False),
    # Tool-result images live only in the in-run transcript; their ledger rows have no message.
    Column("message_id", String(36)),
    Column("part_id", String(36), nullable=False),
    Column("object_id", String(36)),
    Column("sha256", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("erased_at", String(40)),
    scoped_fk("call_id", "model_calls"),
    scoped_fk("snapshot_id", "context_snapshots"),
    scoped_fk("policy_id", "model_image_policies"),
    scoped_fk("message_id", "messages"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("call_id", "part_id"),
    CheckConstraint(
        "state IN ('prepared','dispatched','attached','not_sent','unknown') AND length(part_id)=36 AND length(sha256)=64 AND (erased_at IS NULL OR object_id IS NULL)",
        name="image",
    ),
)


media_sources = scoped(
    "media_sources",
    Column("kind", String(20), nullable=False),
    Column("bvid", String(12)),
    Column("aid", String(19)),
    Column("cid", String(19)),
    Column("title", String(300), nullable=False),
    Column("duration_s", Integer),
    Column("config_id", String(36)),
    Column("config_revision_id", String(36)),
    Column("object_id", String(36)),
    scoped_fk("config_id", "configurations"),
    scoped_fk("config_revision_id", "configuration_revisions"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("agent_id", "bvid"),
    UniqueConstraint("agent_id", "object_id"),
    CheckConstraint(
        "length(title)<=300 AND ((kind='bilibili_video' AND bvid IS NOT NULL AND aid IS NOT NULL AND cid IS NOT NULL AND config_id IS NOT NULL AND config_revision_id IS NOT NULL AND object_id IS NULL AND length(bvid)=12 AND substr(bvid,1,2)='BV' AND substr(bvid,3) NOT GLOB '*[^0-9A-Za-z]*' AND length(aid) BETWEEN 1 AND 19 AND length(cid) BETWEEN 1 AND 19 AND typeof(duration_s)='integer' AND duration_s BETWEEN 1 AND 7200) OR (kind IN ('object_audio','object_video') AND object_id IS NOT NULL AND bvid IS NULL AND aid IS NULL AND cid IS NULL AND config_id IS NULL AND config_revision_id IS NULL AND duration_s IS NULL))",
        name="source",
    ),
)


media_jobs = scoped(
    "media_jobs",
    Column("source_id", String(36), nullable=False),
    Column("operation", String(12), nullable=False),
    Column("state", String(12), nullable=False),
    Column("params", JSON(none_as_null=True)),
    Column("error_code", String(80), nullable=False),
    Column("finished_at", String(40)),
    scoped_fk("source_id", "media_sources"),
    CheckConstraint(
        "operation IN ('subtitle','transcribe','frames') AND state IN ('queued','running','done','failed','cancelled','unknown') AND length(error_code)<=80 AND (state IN ('queued','running') OR finished_at IS NOT NULL)",
        name="job",
    ),
)


media_transcripts = scoped(
    "media_transcripts",
    Column("source_id", String(36), nullable=False),
    Column("job_id", String(36), nullable=False),
    Column("kind", String(12), nullable=False),
    Column("language", String(16), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("bytes", Integer, nullable=False),
    scoped_fk("source_id", "media_sources"),
    scoped_fk("job_id", "media_jobs"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("job_id"),
    CheckConstraint(
        "kind IN ('subtitle','asr') AND length(language)<=16 AND typeof(bytes)='integer' AND bytes BETWEEN 1 AND 4194304",
        name="transcript",
    ),
)


media_frames = scoped(
    "media_frames",
    Column("source_id", String(36), nullable=False),
    Column("job_id", String(36), nullable=False),
    Column("object_id", String(36), nullable=False),
    Column("frame_count", Integer, nullable=False),
    Column("width", Integer, nullable=False),
    Column("height", Integer, nullable=False),
    Column("timestamps", JSON(none_as_null=True)),
    scoped_fk("source_id", "media_sources"),
    scoped_fk("job_id", "media_jobs"),
    scoped_fk("object_id", "objects"),
    UniqueConstraint("job_id"),
    CheckConstraint(
        "typeof(frame_count)='integer' AND frame_count BETWEEN 1 AND 12 AND typeof(width)='integer' AND typeof(height)='integer' AND width BETWEEN 1 AND 8192 AND height BETWEEN 1 AND 8192 AND width*height<=16000000",
        name="frames",
    ),
)

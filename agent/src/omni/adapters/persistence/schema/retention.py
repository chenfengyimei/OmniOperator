"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from .base import ident, metadata, scope, scoped, scoped_fk, stamp

retention_batches = Table(
    "retention_batches",
    metadata,
    ident(),
    stamp(),
    Column("instance_id", String(36), ForeignKey("instances.id"), nullable=False),
    Column("plan_sha256", String(64), nullable=False),
    Column("policy", String(40), nullable=False),
    Column("cutoff", String(40), nullable=False),
    Column("schema_version", String(40), nullable=False),
    Column("backup_path", Text, nullable=False),
    Column("backup_sha256", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("completed_at", String(40)),
    CheckConstraint(
        "length(plan_sha256)=64 AND length(backup_sha256)=64 AND policy='execution-body-v1'", name="identity"
    ),
    CheckConstraint(
        "(state='prepared' AND completed_at IS NULL) OR (state IN ('complete','cancelled') AND completed_at IS NOT NULL)",
        name="state",
    ),
)


retention_targets = Table(
    "retention_targets",
    metadata,
    Column("batch_id", String(36), ForeignKey("retention_batches.id"), primary_key=True),
    scope(),
    Column("run_id", String(36), primary_key=True),
    Column("fingerprint", String(64), nullable=False),
    Column("retention_revision", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("pruned_at", String(40)),
    scoped_fk("run_id", "runs"),
    CheckConstraint("length(fingerprint)=64 AND retention_revision>0", name="identity"),
    CheckConstraint(
        "(state IN ('pending','cancelled') AND pruned_at IS NULL) OR (state='pruned' AND pruned_at IS NOT NULL)",
        name="state",
    ),
)


reference_release_batches = Table(
    "reference_release_batches",
    metadata,
    ident(),
    stamp(),
    Column("instance_id", String(36), ForeignKey("instances.id"), nullable=False),
    Column("plan_sha256", String(64), nullable=False),
    Column("policy", String(48), nullable=False),
    Column("schema_version", String(40), nullable=False),
    Column("backup_path", Text, nullable=False),
    Column("backup_sha256", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("completed_at", String(40)),
    CheckConstraint(
        "length(plan_sha256)=64 AND length(backup_sha256)=64 AND policy='execution-artifact-reference-v1'",
        name="identity",
    ),
    CheckConstraint(
        "(state='prepared' AND completed_at IS NULL) OR (state IN ('complete','cancelled') AND completed_at IS NOT NULL)",
        name="state",
    ),
)


reference_release_targets = Table(
    "reference_release_targets",
    metadata,
    Column("batch_id", String(36), ForeignKey("reference_release_batches.id"), primary_key=True),
    Column("reference_id", String(36), primary_key=True),
    scope(),
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    Column("action_id", String(36), nullable=False),
    scoped_fk("action_id", "actions"),
    # Historical identities deliberately do not keep objects/action_objects alive.
    Column("object_id", String(36), nullable=False),
    Column("object_revision", Integer, nullable=False),
    Column("object_sha256", String(64), nullable=False),
    Column("object_bytes", BigInteger, nullable=False),
    Column("prune_plan_id", String(36), ForeignKey("retention_batches.id"), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("ended_at", String(40)),
    CheckConstraint(
        "length(reference_id)=36 AND length(object_id)=36 AND object_revision>0 AND length(fingerprint)=64 "
        "AND length(object_sha256)=64 AND object_bytes>=0",
        name="identity",
    ),
    CheckConstraint(
        "(state='pending' AND ended_at IS NULL) OR (state IN ('released','cancelled') AND ended_at IS NOT NULL)",
        name="state",
    ),
)


history_identity = Table(
    "history_identity",
    metadata,
    Column("slot", Integer, primary_key=True, nullable=False),
    Column("epoch", String(36), nullable=False),
    CheckConstraint("slot=1 AND length(epoch)=36", name="identity"),
)


history_sequences = Table(
    "history_sequences",
    metadata,
    Column("kind", String(20), primary_key=True, nullable=False),
    Column("last_issued", BigInteger, nullable=False),
    CheckConstraint("kind IN ('events','audit') AND last_issued BETWEEN 0 AND 9223372036854775807", name="sequence"),
)


history_scopes = Table(
    "history_scopes",
    metadata,
    Column("kind", String(20), primary_key=True, nullable=False),
    Column("scope_id", String(36), primary_key=True, nullable=False),
    Column("agent_id", String(36), ForeignKey("agents.id", ondelete="RESTRICT")),
    Column("instance_id", String(36), ForeignKey("instances.id", ondelete="RESTRICT")),
    Column("trim_revision", BigInteger, nullable=False),
    Column("deleted_count", BigInteger, nullable=False),
    Column("last_trim_at", String(40)),
    CheckConstraint(
        "(kind IN ('events','audit') AND agent_id IS NOT NULL AND scope_id=agent_id AND instance_id IS NULL) OR "
        "(kind='instance_audit' AND instance_id IS NOT NULL AND scope_id=instance_id AND agent_id IS NULL)",
        name="scope",
    ),
    CheckConstraint(
        "trim_revision>=0 AND deleted_count>=0 AND "
        "((trim_revision=0 AND deleted_count=0 AND last_trim_at IS NULL) OR "
        "(trim_revision>0 AND deleted_count>0 AND last_trim_at IS NOT NULL))",
        name="progress",
    ),
)


def history_retention_batches(name: str, policy: str) -> Table:
    table = scoped(
        name,
        Column("instance_id", String(36), ForeignKey("instances.id"), nullable=False),
        Column("plan_sha256", String(64), nullable=False),
        Column("policy", String(48), nullable=False),
        Column("schema_version", String(40), nullable=False),
        Column("as_of", String(40), nullable=False),
        Column("cutoff", String(40), nullable=False),
        Column("epoch", String(36), nullable=False),
        Column("trim_revision", BigInteger, nullable=False),
        Column("high_water", BigInteger, nullable=False),
        Column("backup_path", Text, nullable=False),
        Column("backup_sha256", String(64), nullable=False),
        Column("state", String(20), nullable=False),
        Column("completed_at", String(40)),
        CheckConstraint(
            f"length(plan_sha256)=64 AND length(backup_sha256)=64 AND length(epoch)=36 AND policy='{policy}'",
            name="identity",
        ),
        CheckConstraint(
            "typeof(trim_revision)='integer' AND trim_revision BETWEEN 0 AND 9223372036854775807 "
            "AND typeof(high_water)='integer' AND high_water BETWEEN 0 AND 9223372036854775807",
            name="bounds",
        ),
        CheckConstraint(
            "(state='prepared' AND completed_at IS NULL) OR "
            "(state IN ('complete','cancelled') AND completed_at IS NOT NULL)",
            name="state",
        ),
    )
    Index(
        f"ix_{name.removesuffix('_batches')}_prepared_agent",
        table.c.agent_id,
        unique=True,
        sqlite_where=table.c.state == "prepared",
    )
    return table


audit_retention_batches = history_retention_batches("audit_retention_batches", "agent-audit-retention-v1")


audit_retention_targets = Table(
    "audit_retention_targets",
    metadata,
    Column("batch_id", String(36), primary_key=True),
    # Historical audit and subject identities never retain rows selected for deletion.
    Column("audit_id", String(36), primary_key=True),
    scope(),
    Column("sequence", BigInteger, nullable=False),
    Column("kind", String(40), nullable=False),
    Column("operation_id", String(36), nullable=False),
    Column("subject_kind", String(20), nullable=False),
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    Column("run_retention_revision", BigInteger, nullable=False),
    Column("prune_plan_id", String(36), ForeignKey("retention_batches.id"), nullable=False),
    Column("body_sha256", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("ended_at", String(40)),
    ForeignKeyConstraint(
        ["batch_id", "agent_id"],
        ["audit_retention_batches.id", "audit_retention_batches.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("batch_id", "sequence"),
    CheckConstraint(
        "length(audit_id)=36 AND length(operation_id)=36 AND length(body_sha256)=64 AND length(fingerprint)=64",
        name="identity",
    ),
    CheckConstraint(
        "typeof(sequence)='integer' AND sequence BETWEEN 1 AND 9223372036854775807 "
        "AND typeof(run_retention_revision)='integer' AND run_retention_revision BETWEEN 1 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "(subject_kind='run' AND kind='run.completed' AND operation_id=run_id) OR "
        "(subject_kind='action' AND kind IN ('action.ok','action.error','action.denied','action.cancelled'))",
        name="subject",
    ),
    CheckConstraint(
        "(state='pending' AND ended_at IS NULL) OR (state IN ('deleted','cancelled') AND ended_at IS NOT NULL)",
        name="state",
    ),
)


event_retention_batches = history_retention_batches("event_retention_batches", "agent-event-retention-v1")


event_retention_targets = Table(
    "event_retention_targets",
    metadata,
    Column("batch_id", String(36), primary_key=True),
    # Historical global and per-run sequence identities do not retain event rows.
    Column("sequence", BigInteger, primary_key=True),
    scope(),
    Column("run_id", String(36), nullable=False),
    scoped_fk("run_id", "runs"),
    Column("seq", BigInteger, nullable=False),
    Column("kind", String(80), nullable=False),
    Column("run_retention_revision", BigInteger, nullable=False),
    Column("prune_plan_id", String(36), ForeignKey("retention_batches.id"), nullable=False),
    Column("body_sha256", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("ended_at", String(40)),
    ForeignKeyConstraint(
        ["batch_id", "agent_id"],
        ["event_retention_batches.id", "event_retention_batches.agent_id"],
        ondelete="RESTRICT",
    ),
    UniqueConstraint("batch_id", "run_id", "seq"),
    CheckConstraint("length(body_sha256)=64 AND length(fingerprint)=64", name="identity"),
    CheckConstraint(
        "typeof(sequence)='integer' AND sequence BETWEEN 1 AND 9223372036854775807 "
        "AND typeof(seq)='integer' AND seq BETWEEN 1 AND 9223372036854775807 "
        "AND typeof(run_retention_revision)='integer' AND run_retention_revision BETWEEN 1 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "kind IN ('run.queued','run.running','run.waiting_approval','run.cancelling','run.succeeded',"
        "'run.failed','run.cancelled','action.prepared','action.executing','action.completed',"
        "'model.started','model.completed')",
        name="kind",
    ),
    CheckConstraint(
        "(state='pending' AND ended_at IS NULL) OR (state IN ('deleted','cancelled') AND ended_at IS NOT NULL)",
        name="state",
    ),
)


maintenance_jobs = Table(
    "maintenance_jobs",
    metadata,
    Column("sequence", Integer, primary_key=True),
    Column("id", String(36), CheckConstraint("length(id)=36", name="uuid_length"), nullable=False),
    scope(),
    stamp(),
    Column("kind", String(40), nullable=False),
    Column("document_id", String(36), nullable=False),
    scoped_fk("document_id", "source_documents"),
    Column("revision_id", String(36), nullable=False),
    scoped_fk("revision_id", "document_revisions"),
    Column("source_revision", Integer, nullable=False),
    Column("erasure_job_id", String(36)),
    scoped_fk("erasure_job_id", "document_erasure_jobs"),
    Column("request_key", String(200), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("index_version", String(80), nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("attempt_count", Integer, nullable=False),
    Column("cancel_requested_at", String(40)),
    Column("updated_at", String(40), nullable=False),
    Column("finished_at", String(40)),
    Column("error_code", String(80), nullable=False, server_default=""),
    Column("result_build_id", String(36)),
    scoped_fk("result_build_id", "document_index_builds"),
    UniqueConstraint("id", name="uq_maintenance_jobs_id"),
    UniqueConstraint("id", "agent_id", name="uq_maintenance_jobs_scope"),
    UniqueConstraint("agent_id", "request_key"),
    CheckConstraint(
        "sequence>0 AND length(request_key) BETWEEN 1 AND 200 AND length(request_sha256)=64",
        name="identity",
    ),
    CheckConstraint(
        "typeof(source_revision)='integer' AND source_revision BETWEEN 1 AND 9223372036854775807 "
        "AND typeof(revision)='integer' AND revision BETWEEN 1 AND 9223372036854775807 "
        "AND typeof(attempt_count)='integer' AND attempt_count BETWEEN 0 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "(kind='document_index_rebuild' AND erasure_job_id IS NULL AND length(index_version) BETWEEN 1 AND 80) OR "
        "(kind='document_erasure_resume' AND erasure_job_id IS NOT NULL AND index_version='')",
        name="kind",
    ),
    CheckConstraint(
        "(state IN ('queued','claimed','running','cancelling') AND finished_at IS NULL) OR "
        "(state IN ('succeeded','failed','cancelled') AND finished_at IS NOT NULL)",
        name="state",
    ),
    sqlite_autoincrement=True,
)


maintenance_attempts = scoped(
    "maintenance_attempts",
    Column("job_id", String(36), nullable=False),
    scoped_fk("job_id", "maintenance_jobs"),
    Column("attempt_no", Integer, nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("token", String(36), nullable=False, unique=True),
    Column("fence", Integer, nullable=False),
    Column("lease_until", String(40), nullable=False),
    Column("state", String(20), nullable=False),
    Column("started_at", String(40)),
    Column("ended_at", String(40)),
    Column("error_code", String(80), nullable=False, server_default=""),
    Column("build_id", String(36)),
    scoped_fk("build_id", "document_index_builds"),
    UniqueConstraint("job_id", "attempt_no"),
    CheckConstraint("length(boot_id)=36 AND length(token)=36", name="identity"),
    CheckConstraint(
        "typeof(attempt_no)='integer' AND attempt_no BETWEEN 1 AND 9223372036854775807 "
        "AND typeof(fence)='integer' AND fence BETWEEN 1 AND 9223372036854775807",
        name="bounds",
    ),
    CheckConstraint(
        "(state='claimed' AND started_at IS NULL AND ended_at IS NULL) OR "
        "(state='running' AND started_at IS NOT NULL AND ended_at IS NULL) OR "
        "(state='succeeded' AND started_at IS NOT NULL AND ended_at IS NOT NULL) OR "
        "(state IN ('failed','cancelled','interrupted') AND ended_at IS NOT NULL)",
        name="state",
    ),
)

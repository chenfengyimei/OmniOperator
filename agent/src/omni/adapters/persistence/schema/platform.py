"""V2 relational schema tables (split by domain); package re-exports the public surface."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Float,
    ForeignKeyConstraint,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from .base import metadata, scope, scoped, scoped_fk, stamp

terminal_sessions = Table(
    "terminal_sessions",
    metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("id", String(36), nullable=False),
    scope(),
    stamp(),
    Column("boot_id", String(36), nullable=False),
    Column("shell", String(32), nullable=False),
    Column("executable", Text, nullable=False),
    Column("cwd", Text, nullable=False),
    Column("workspace_sha256", String(64), nullable=False),
    Column("permission_epoch", Integer, nullable=False),
    Column("cols", Integer, nullable=False),
    Column("rows", Integer, nullable=False),
    Column("state", String(16), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("pid", Integer),
    Column[float]("process_created", Float),
    Column("cleanup_pending", Boolean, nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("exit_code", Integer),
    Column("ended_at", String(40)),
    UniqueConstraint("id"),
    UniqueConstraint("id", "agent_id"),
    CheckConstraint("length(id)=36 AND length(boot_id)=36 AND sequence>0", name="identity"),
    CheckConstraint(
        "shell IN ('powershell','pwsh','cmd','bash','zsh','sh') AND length(executable) BETWEEN 1 AND 4000 AND length(cwd) BETWEEN 1 AND 4000",
        name="profile",
    ),
    CheckConstraint("length(workspace_sha256)=64 AND workspace_sha256 NOT GLOB '*[^0-9a-f]*'", name="workspace"),
    CheckConstraint(
        "typeof(permission_epoch)='integer' AND permission_epoch>0 AND typeof(revision)='integer' AND revision>0",
        name="revision",
    ),
    CheckConstraint(
        "typeof(cols)='integer' AND cols BETWEEN 20 AND 500 AND typeof(rows)='integer' AND rows BETWEEN 5 AND 200",
        name="geometry",
    ),
    CheckConstraint(
        "(pid IS NULL AND process_created IS NULL) OR (typeof(pid)='integer' AND pid>0 AND process_created>0)",
        name="process",
    ),
    CheckConstraint(
        "length(error_code)<=80 AND cleanup_pending IN (0,1) AND state IN ('starting','running','closing','exited','unknown')",
        name="state",
    ),
    CheckConstraint(
        "(state='exited' AND cleanup_pending=0 AND ended_at IS NOT NULL) OR (state!='exited' AND ended_at IS NULL)",
        name="exit",
    ),
    CheckConstraint("state!='running' OR (pid IS NOT NULL AND cleanup_pending=0)", name="running"),
    CheckConstraint("state NOT IN ('starting','closing','unknown') OR cleanup_pending=1", name="cleanup"),
    sqlite_autoincrement=True,
)


terminal_operations = scoped(
    "terminal_operations",
    Column("session_id", String(36), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("payload_sha256", String(64), nullable=False),
    Column("bytes", Integer, nullable=False),
    Column("state", String(16), nullable=False),
    Column("intent_audit_id", String(36), nullable=False),
    Column("error_code", String(80), nullable=False),
    Column("ended_at", String(40)),
    scoped_fk("session_id", "terminal_sessions"),
    scoped_fk("intent_audit_id", "audit"),
    CheckConstraint("length(boot_id)=36 AND kind IN ('open','input','resize','close')", name="identity"),
    CheckConstraint("length(payload_sha256)=64 AND payload_sha256 NOT GLOB '*[^0-9a-f]*'", name="fingerprint"),
    CheckConstraint(
        "typeof(bytes)='integer' AND ((kind='input' AND bytes BETWEEN 1 AND 16384) OR (kind!='input' AND bytes=0))",
        name="bytes",
    ),
    CheckConstraint("state IN ('prepared','accepted','not_sent','unknown') AND length(error_code)<=80", name="state"),
    CheckConstraint(
        "(state='prepared' AND ended_at IS NULL) OR (state!='prepared' AND ended_at IS NOT NULL)", name="settled"
    ),
)


terminal_reviews = scoped(
    "terminal_reviews",
    Column("session_id", String(36), nullable=False),
    Column("operation_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("policy", String(32), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("proof", JSON, nullable=False),
    Column("decision", String(20), nullable=False),
    Column("evidence_sha256", String(64), nullable=False),
    Column("evidence", Text),
    Column("evidence_erased_at", String(40)),
    Column("audit_id", String(36), nullable=False),
    scoped_fk("session_id", "terminal_sessions"),
    ForeignKeyConstraint(
        ["operation_id", "session_id", "agent_id"],
        ["terminal_operations.id", "terminal_operations.session_id", "terminal_operations.agent_id"],
        ondelete="RESTRICT",
    ),
    scoped_fk("audit_id", "audit"),
    UniqueConstraint("agent_id", "operation_id", "revision"),
    CheckConstraint(
        "typeof(revision)='integer' AND revision BETWEEN 1 AND 100 AND length(history_epoch)=36 AND policy='terminal-review-1'",
        name="identity",
    ),
    CheckConstraint("decision IN ('applied','not_applied','still_unknown')", name="decision"),
    CheckConstraint(
        "length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*' AND length(request_sha256)=64 AND request_sha256 NOT GLOB '*[^0-9a-f]*' AND length(evidence_sha256)=64 AND evidence_sha256 NOT GLOB '*[^0-9a-f]*'",
        name="fingerprints",
    ),
    CheckConstraint(
        "(evidence IS NOT NULL AND length(evidence) BETWEEN 1 AND 2000 AND length(CAST(evidence AS BLOB))<=8000 AND instr(evidence,char(0))=0 AND evidence_erased_at IS NULL) OR (evidence IS NULL AND evidence_erased_at IS NOT NULL AND length(evidence_erased_at) BETWEEN 1 AND 40)",
        name="evidence",
    ),
    CheckConstraint(
        "json_valid(proof) AND length(CAST(proof AS BLOB))<=16384 AND COALESCE(json_type(proof,'$.schema')='integer' AND json_extract(proof,'$.schema')=1,0)",
        name="proof",
    ),
)


android_grants = scoped(
    "android_grants",
    Column("config_id", String(36), nullable=False),
    Column("config_revision_id", String(36), nullable=False),
    Column("device", JSON, nullable=False),
    Column("device_sha256", String(64), nullable=False),
    Column("history_epoch", String(36), nullable=False),
    Column("revoked_at", String(40)),
    Column("revision", Integer, nullable=False),
    scoped_fk("config_id", "configurations"),
    scoped_fk("config_revision_id", "configuration_revisions"),
    CheckConstraint(
        "json_valid(device) AND json_type(device)='object' AND length(CAST(device AS BLOB))<=2048 AND length(device_sha256)=64",
        name="device",
    ),
    CheckConstraint("typeof(revision)='integer' AND revision>0", name="revision"),
    CheckConstraint("length(history_epoch)=36", name="history_epoch"),
)


android_access = scoped(
    "android_access",
    Column("grant_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("source_action_id", String(36), nullable=False),
    Column("session_epoch", Integer, nullable=False),
    Column("policy_revision", Integer, nullable=False),
    Column("scope_sha256", String(64), nullable=False),
    Column("expires_at", String(40), nullable=False),
    Column("revoked_at", String(40)),
    Column("revision", Integer, nullable=False),
    scoped_fk("grant_id", "android_grants"),
    scoped_fk("run_id", "runs"),
    scoped_fk("source_action_id", "actions"),
    UniqueConstraint("source_action_id"),
    CheckConstraint(
        "session_epoch>0 AND policy_revision>0 AND revision>0 AND length(expires_at) BETWEEN 20 AND 40", name="identity"
    ),
    CheckConstraint("length(scope_sha256)=64", name="scope"),
)


android_access_packages = scoped(
    "android_access_packages",
    Column("access_id", String(36), nullable=False),
    Column("package", String(200), nullable=False),
    scoped_fk("access_id", "android_access"),
    UniqueConstraint("access_id", "package"),
    CheckConstraint(
        "length(package) BETWEEN 3 AND 200 AND instr(package,'.')>1 AND package NOT GLOB '*[^A-Za-z0-9_.]*'",
        name="package",
    ),
)


android_access_kinds = scoped(
    "android_access_kinds",
    Column("access_id", String(36), nullable=False),
    Column("kind", String(20), nullable=False),
    scoped_fk("access_id", "android_access"),
    UniqueConstraint("access_id", "kind"),
    CheckConstraint(
        "kind IN ('tap','toggle','append_ascii','append_unicode','long_press','swipe','key','launch')", name="kind"
    ),
)


android_unicode_profiles = scoped(
    "android_unicode_profiles",
    Column("grant_id", String(36), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("credential_ref", String(200), nullable=False),
    Column("apk_sha256", String(64), nullable=False),
    Column("certificate_sha256", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    scoped_fk("grant_id", "android_grants"),
    UniqueConstraint("grant_id", "revision"),
    CheckConstraint(
        "revision>0 AND enabled IN (0,1) AND length(apk_sha256) IN (0,64) AND length(certificate_sha256) IN (0,64) AND length(fingerprint)=64 AND (enabled=0 OR (length(credential_ref)>0 AND length(apk_sha256)=64 AND length(certificate_sha256)=64))",
        name="profile",
    ),
)


android_unicode_environments = scoped(
    "android_unicode_environments",
    Column("action_id", String(36), nullable=False),
    Column("grant_id", String(36), nullable=False),
    Column("profile_id", String(36), nullable=False),
    Column("device_serial", String(128), nullable=False),
    Column("server_port", Integer, nullable=False),
    Column("prepare_nonce", String(36), nullable=False),
    Column("original_ime", String(400), nullable=False),
    Column("original_subtype", Integer, nullable=False),
    Column("enabled_sha256", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("current_ime", String(400)),
    Column("current_subtype", Integer),
    Column("result_code", String(80), nullable=False),
    Column("observed_at", String(40)),
    scoped_fk("action_id", "actions"),
    scoped_fk("grant_id", "android_grants"),
    scoped_fk("profile_id", "android_unicode_profiles"),
    UniqueConstraint("action_id"),
    CheckConstraint(
        "state IN ('pending','restored','accepted') AND revision>0 AND server_port BETWEEN 1 AND 65535 AND length(prepare_nonce)=36 AND length(original_ime) BETWEEN 3 AND 400 AND length(enabled_sha256)=64",
        name="environment",
    ),
)


isolation_permits = scoped(
    "isolation_permits",
    Column("run_id", String(36), nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("tool", String(100), nullable=False),
    Column("environment", String(20), nullable=False),
    Column("arguments_sha256", String(64), nullable=False),
    Column("target", JSON, nullable=False),
    Column("scope", JSON, nullable=False),
    Column("authorization", JSON, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("dispatched_at", String(40)),
    Column("ended_at", String(40)),
    scoped_fk("run_id", "runs"),
    scoped_fk("action_id", "actions"),
    UniqueConstraint("action_id"),
    CheckConstraint("environment IN ('trusted_host','os_isolated')", name="environment"),
    CheckConstraint("state IN ('authorized','dispatched','cancelled','superseded')", name="state"),
    CheckConstraint(
        "length(arguments_sha256)=64 AND arguments_sha256 NOT GLOB '*[^0-9a-f]*' "
        "AND length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*'",
        name="fingerprint",
    ),
    CheckConstraint(
        "json_valid(target) AND json_type(target)='object' AND json_valid(scope) AND json_type(scope)='object' "
        "AND json_valid(authorization) AND json_type(authorization)='object' "
        "AND length(boot_id)=36",
        name="binding",
    ),
)


isolation_jobs = scoped(
    "isolation_jobs",
    Column("permit_id", String(36)),
    Column("run_id", String(36), nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("tool", String(100), nullable=False),
    Column("environment", String(20), nullable=False),
    Column("backend", String(20), nullable=False),
    Column("platform", String(20), nullable=False),
    Column("image", String(200), nullable=False),
    Column("target_sha256", String(64), nullable=False),
    Column("container_ref", String(200)),
    Column("state", String(20), nullable=False),
    Column("cleanup_required", Boolean, nullable=False),
    Column("cleanup_state", String(20), nullable=False),
    Column("cleanup_attempts", Integer, nullable=False),
    Column("resource_hold", Boolean, nullable=False),
    Column("scope", JSON, nullable=False),
    Column("receipt", JSON(none_as_null=True)),
    Column("reason_code", String(80), nullable=False),
    Column("boot_id", String(36), nullable=False),
    Column("dispatched_at", String(40)),
    Column("ended_at", String(40)),
    Column("updated_at", String(40), nullable=False),
    scoped_fk("permit_id", "isolation_permits"),
    scoped_fk("run_id", "runs"),
    scoped_fk("action_id", "actions"),
    UniqueConstraint("permit_id"),
    CheckConstraint("environment IN ('trusted_host','os_isolated')", name="environment"),
    CheckConstraint(
        "state IN ('unavailable','dispatched','running','succeeded','failed','cancelled','unknown')", name="state"
    ),
    CheckConstraint("cleanup_state IN ('not_required','pending','complete','failed')", name="cleanup_state"),
    CheckConstraint(
        "cleanup_required IN (0,1) AND resource_hold IN (0,1) AND typeof(cleanup_attempts)='integer' "
        "AND cleanup_attempts BETWEEN 0 AND 1000",
        name="hold",
    ),
    CheckConstraint(
        "(state='unavailable' AND target_sha256='') OR (state!='unavailable' AND length(target_sha256)=64 "
        "AND target_sha256 NOT GLOB '*[^0-9a-f]*')",
        name="target",
    ),
    CheckConstraint(
        "length(boot_id)=36 AND length(reason_code)<=80 "
        "AND (container_ref IS NULL OR length(container_ref) BETWEEN 1 AND 200) "
        "AND json_valid(scope) AND json_type(scope)='object' "
        "AND (receipt IS NULL OR (json_valid(receipt) AND json_type(receipt)='object'))",
        name="binding",
    ),
    CheckConstraint(
        "(cleanup_required=0 AND cleanup_state='not_required' AND resource_hold=0) "
        "OR (cleanup_required=1 AND cleanup_state IN ('pending','failed') AND resource_hold=1) "
        "OR (cleanup_required=1 AND cleanup_state='complete' AND resource_hold=0)",
        name="cleanup",
    ),
)


paired_runner_machines = scoped(
    "paired_runner_machines",
    Column("machine_id", String(80), nullable=False),
    Column("name", String(80), nullable=False),
    Column("endpoint", String(200), nullable=False),
    Column("credential_reference", String(200), nullable=False),
    Column("credential_sha256", String(64), nullable=False),
    Column("credential_generation", Integer, nullable=False),
    Column("pairing_epoch", Integer, nullable=False),
    Column("state", String(12), nullable=False),
    Column("control_identity", String(80), nullable=False),
    Column("capabilities", JSON, nullable=False),
    Column("capabilities_sha256", String(64), nullable=False),
    Column("platform", String(40), nullable=False),
    Column("last_seen_at", String(40)),
    Column("revision", Integer, nullable=False),
    Column("updated_at", String(40), nullable=False),
    UniqueConstraint("agent_id", "machine_id"),
    CheckConstraint(
        "length(machine_id) BETWEEN 1 AND 80 AND length(name) BETWEEN 1 AND 80 "
        "AND length(endpoint) BETWEEN 8 AND 200 "
        "AND length(credential_reference) BETWEEN 1 AND 200 "
        "AND length(credential_sha256)=64 AND credential_sha256 NOT GLOB '*[^0-9a-f]*' "
        "AND length(capabilities_sha256)=64 AND capabilities_sha256 NOT GLOB '*[^0-9a-f]*' "
        "AND length(control_identity) BETWEEN 1 AND 80 "
        "AND state IN ('paired','disconnected','revoked') "
        "AND typeof(credential_generation)='integer' AND credential_generation BETWEEN 1 AND 1000000 "
        "AND typeof(pairing_epoch)='integer' AND pairing_epoch BETWEEN 1 AND 1000000 "
        "AND typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000 "
        "AND json_valid(capabilities) AND json_type(capabilities)='object'",
        name="bounds",
    ),
)


paired_runner_dispatches = scoped(
    "paired_runner_dispatches",
    Column("machine_id", String(80), nullable=False),
    Column("pairing_epoch", Integer, nullable=False),
    Column("action_id", String(36), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("request_sha256", String(64), nullable=False),
    Column("operation", String(24), nullable=False),
    Column("repo_key", String(64), nullable=False),
    Column("state", String(12), nullable=False),
    Column("fence", Integer, nullable=False),
    Column("lease_token", String(36), nullable=False),
    Column("deadline_at", String(40), nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("request", JSON, nullable=False),
    Column("receipt", JSON(none_as_null=True)),
    Column("receipt_sha256", String(64)),
    Column("artifacts", JSON, nullable=False),
    Column("baseline", JSON(none_as_null=True)),
    Column("reconciled_at", String(40)),
    Column("error_code", String(80), nullable=False),
    Column("updated_at", String(40), nullable=False),
    UniqueConstraint("agent_id", "action_id"),
    scoped_fk("action_id", "actions"),
    scoped_fk("run_id", "runs"),
    CheckConstraint(
        "length(machine_id) BETWEEN 1 AND 80 AND length(repo_key) BETWEEN 1 AND 64 "
        "AND length(request_sha256)=64 AND request_sha256 NOT GLOB '*[^0-9a-f]*' "
        "AND length(lease_token)=36 AND length(deadline_at) BETWEEN 20 AND 40 "
        "AND operation IN ('repo_status','repo_check','repo_diff','repo_apply_patch') "
        "AND state IN ('pending','sent','succeeded','failed','unknown','cancelled') "
        "AND typeof(pairing_epoch)='integer' AND pairing_epoch BETWEEN 1 AND 1000000 "
        "AND typeof(fence)='integer' AND fence BETWEEN 1 AND 1000000 "
        "AND typeof(attempts)='integer' AND attempts BETWEEN 1 AND 1000 "
        "AND json_valid(request) AND json_type(request)='object' "
        "AND json_valid(artifacts) AND json_type(artifacts)='array' "
        "AND ((receipt IS NULL AND receipt_sha256 IS NULL) OR "
        "(receipt IS NOT NULL AND json_valid(receipt) AND json_type(receipt)='object' "
        "AND length(receipt_sha256)=64 AND receipt_sha256 NOT GLOB '*[^0-9a-f]*'))",
        name="bounds",
    ),
)

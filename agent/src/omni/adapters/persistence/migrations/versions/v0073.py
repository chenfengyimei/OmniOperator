"""Paired remote runner machines and authoritative control-side dispatch records.

Both tables are additive: an older instance upgrades in place and keeps every existing
Run, action, body endpoint and isolation job. The pairing secret is never stored here;
only the host-managed credential reference, its fingerprint and the rotated generation.
Down-migration is not offered; a failed upgrade is restored from a validated snapshot.
"""

from alembic import op

revision = "v2_0073"
down_revision = "v2_0072"
branch_labels = None
depends_on = None

SQL = (
    """CREATE TABLE paired_runner_machines (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_paired_runner_machines_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    machine_id VARCHAR(80) NOT NULL,
    name VARCHAR(80) NOT NULL,
    endpoint VARCHAR(200) NOT NULL,
    credential_reference VARCHAR(200) NOT NULL,
    credential_sha256 VARCHAR(64) NOT NULL,
    credential_generation INTEGER NOT NULL,
    pairing_epoch INTEGER NOT NULL,
    state VARCHAR(12) NOT NULL,
    control_identity VARCHAR(80) NOT NULL,
    capabilities JSON NOT NULL,
    capabilities_sha256 VARCHAR(64) NOT NULL,
    platform VARCHAR(40) NOT NULL,
    last_seen_at VARCHAR(40),
    revision INTEGER NOT NULL,
    updated_at VARCHAR(40) NOT NULL,
    CONSTRAINT pk_paired_runner_machines PRIMARY KEY (id),
    CONSTRAINT uq_paired_runner_machines_id UNIQUE (id, agent_id),
    CONSTRAINT uq_paired_runner_machines_agent_id UNIQUE (agent_id, machine_id),
    CONSTRAINT fk_paired_runner_machines_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT ck_paired_runner_machines_bounds CHECK (
        length(machine_id) BETWEEN 1 AND 80 AND length(name) BETWEEN 1 AND 80
        AND length(endpoint) BETWEEN 8 AND 200
        AND length(credential_reference) BETWEEN 1 AND 200
        AND length(credential_sha256)=64 AND credential_sha256 NOT GLOB '*[^0-9a-f]*'
        AND length(capabilities_sha256)=64 AND capabilities_sha256 NOT GLOB '*[^0-9a-f]*'
        AND length(control_identity) BETWEEN 1 AND 80
        AND state IN ('paired','disconnected','revoked')
        AND typeof(credential_generation)='integer' AND credential_generation BETWEEN 1 AND 1000000
        AND typeof(pairing_epoch)='integer' AND pairing_epoch BETWEEN 1 AND 1000000
        AND typeof(revision)='integer' AND revision BETWEEN 1 AND 1000000
        AND json_valid(capabilities) AND json_type(capabilities)='object'
    )
)""",
    "CREATE INDEX ix_paired_runner_machines_agent_id ON paired_runner_machines(agent_id)",
    "CREATE INDEX ix_paired_runner_machines_state ON paired_runner_machines(agent_id, state)",
    """CREATE TABLE paired_runner_dispatches (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_paired_runner_dispatches_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    machine_id VARCHAR(80) NOT NULL,
    pairing_epoch INTEGER NOT NULL,
    action_id VARCHAR(36) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    request_sha256 VARCHAR(64) NOT NULL,
    operation VARCHAR(24) NOT NULL,
    repo_key VARCHAR(64) NOT NULL,
    state VARCHAR(12) NOT NULL,
    fence INTEGER NOT NULL,
    lease_token VARCHAR(36) NOT NULL,
    deadline_at VARCHAR(40) NOT NULL,
    attempts INTEGER NOT NULL,
    request JSON NOT NULL,
    receipt JSON,
    receipt_sha256 VARCHAR(64),
    artifacts JSON NOT NULL,
    baseline JSON,
    reconciled_at VARCHAR(40),
    error_code VARCHAR(80) NOT NULL,
    updated_at VARCHAR(40) NOT NULL,
    CONSTRAINT pk_paired_runner_dispatches PRIMARY KEY (id),
    CONSTRAINT uq_paired_runner_dispatches_id UNIQUE (id, agent_id),
    CONSTRAINT uq_paired_runner_dispatches_action_id UNIQUE (agent_id, action_id),
    CONSTRAINT fk_paired_runner_dispatches_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT fk_paired_runner_dispatches_action_id_actions FOREIGN KEY(action_id, agent_id) REFERENCES actions (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_paired_runner_dispatches_run_id_runs FOREIGN KEY(run_id, agent_id) REFERENCES runs (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT ck_paired_runner_dispatches_bounds CHECK (
        length(machine_id) BETWEEN 1 AND 80 AND length(repo_key) BETWEEN 1 AND 64
        AND length(request_sha256)=64 AND request_sha256 NOT GLOB '*[^0-9a-f]*'
        AND length(lease_token)=36 AND length(deadline_at) BETWEEN 20 AND 40
        AND operation IN ('repo_status','repo_check','repo_diff','repo_apply_patch')
        AND state IN ('pending','sent','succeeded','failed','unknown','cancelled')
        AND typeof(pairing_epoch)='integer' AND pairing_epoch BETWEEN 1 AND 1000000
        AND typeof(fence)='integer' AND fence BETWEEN 1 AND 1000000
        AND typeof(attempts)='integer' AND attempts BETWEEN 1 AND 1000
        AND json_valid(request) AND json_type(request)='object'
        AND json_valid(artifacts) AND json_type(artifacts)='array'
        AND ((receipt IS NULL AND receipt_sha256 IS NULL) OR
        (receipt IS NOT NULL AND json_valid(receipt) AND json_type(receipt)='object'
        AND length(receipt_sha256)=64 AND receipt_sha256 NOT GLOB '*[^0-9a-f]*'))
    )
)""",
    "CREATE INDEX ix_paired_runner_dispatches_agent_id ON paired_runner_dispatches(agent_id)",
    "CREATE INDEX ix_paired_runner_dispatches_run ON paired_runner_dispatches(agent_id, run_id)",
    "CREATE INDEX ix_paired_runner_dispatches_live ON paired_runner_dispatches(agent_id, state)",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

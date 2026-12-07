"""Execution isolation: scoped dispatch permits and queryable isolation jobs (additive)."""

from alembic import op

revision = "v2_0069"
down_revision = "v2_0068"
branch_labels = None
depends_on = None

SQL = (
    # One permit per prepared isolated action. It binds the concrete operation, its
    # arguments digest, the observed backend/image target version and the current
    # authorization generation; dispatch revalidates all of them first.
    """CREATE TABLE isolation_permits (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_isolation_permits_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    action_id VARCHAR(36) NOT NULL,
    tool VARCHAR(100) NOT NULL,
    environment VARCHAR(20) NOT NULL,
    arguments_sha256 VARCHAR(64) NOT NULL,
    target JSON NOT NULL,
    scope JSON NOT NULL,
    authorization JSON NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    state VARCHAR(20) NOT NULL,
    boot_id VARCHAR(36) NOT NULL,
    dispatched_at VARCHAR(40),
    ended_at VARCHAR(40),
    CONSTRAINT pk_isolation_permits PRIMARY KEY (id),
    CONSTRAINT uq_isolation_permits_id UNIQUE (id, agent_id),
    CONSTRAINT uq_isolation_permits_action_id UNIQUE (action_id),
    CONSTRAINT fk_isolation_permits_run_id_runs FOREIGN KEY(run_id, agent_id) REFERENCES runs (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_isolation_permits_action_id_actions FOREIGN KEY(action_id, agent_id) REFERENCES actions (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_isolation_permits_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT ck_isolation_permits_environment CHECK (environment IN ('trusted_host','os_isolated')),
    CONSTRAINT ck_isolation_permits_state CHECK (state IN ('authorized','dispatched','cancelled','superseded')),
    CONSTRAINT ck_isolation_permits_fingerprint CHECK (length(arguments_sha256)=64 AND arguments_sha256 NOT GLOB '*[^0-9a-f]*' AND length(fingerprint)=64 AND fingerprint NOT GLOB '*[^0-9a-f]*'),
    CONSTRAINT ck_isolation_permits_binding CHECK (json_valid(target) AND json_type(target)='object' AND json_valid(scope) AND json_type(scope)='object' AND json_valid(authorization) AND json_type(authorization)='object' AND length(boot_id)=36)
)""",
    "CREATE INDEX ix_isolation_permits_agent_id ON isolation_permits (agent_id)",
    "CREATE INDEX ix_isolation_permits_run ON isolation_permits (agent_id, run_id)",
    # One durable record per isolated attempt. A resource hold survives until a
    # verified cleanup proves the container no longer exists.
    """CREATE TABLE isolation_jobs (
    id VARCHAR(36) NOT NULL CONSTRAINT ck_isolation_jobs_uuid_length CHECK (length(id) = 36),
    agent_id VARCHAR(36) NOT NULL,
    created_at VARCHAR(40) NOT NULL,
    permit_id VARCHAR(36),
    run_id VARCHAR(36) NOT NULL,
    action_id VARCHAR(36) NOT NULL,
    tool VARCHAR(100) NOT NULL,
    environment VARCHAR(20) NOT NULL,
    backend VARCHAR(20) NOT NULL,
    platform VARCHAR(20) NOT NULL,
    image VARCHAR(200) NOT NULL,
    target_sha256 VARCHAR(64) NOT NULL,
    container_ref VARCHAR(200),
    state VARCHAR(20) NOT NULL,
    cleanup_required BOOLEAN NOT NULL,
    cleanup_state VARCHAR(20) NOT NULL,
    cleanup_attempts INTEGER NOT NULL,
    resource_hold BOOLEAN NOT NULL,
    scope JSON NOT NULL,
    receipt JSON,
    reason_code VARCHAR(80) NOT NULL,
    boot_id VARCHAR(36) NOT NULL,
    dispatched_at VARCHAR(40),
    ended_at VARCHAR(40),
    updated_at VARCHAR(40) NOT NULL,
    CONSTRAINT pk_isolation_jobs PRIMARY KEY (id),
    CONSTRAINT uq_isolation_jobs_id UNIQUE (id, agent_id),
    CONSTRAINT uq_isolation_jobs_permit_id UNIQUE (permit_id),
    CONSTRAINT fk_isolation_jobs_permit_id_isolation_permits FOREIGN KEY(permit_id, agent_id) REFERENCES isolation_permits (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_isolation_jobs_run_id_runs FOREIGN KEY(run_id, agent_id) REFERENCES runs (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_isolation_jobs_action_id_actions FOREIGN KEY(action_id, agent_id) REFERENCES actions (id, agent_id) ON DELETE RESTRICT,
    CONSTRAINT fk_isolation_jobs_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT,
    CONSTRAINT ck_isolation_jobs_environment CHECK (environment IN ('trusted_host','os_isolated')),
    CONSTRAINT ck_isolation_jobs_state CHECK (state IN ('unavailable','dispatched','running','succeeded','failed','cancelled','unknown')),
    CONSTRAINT ck_isolation_jobs_cleanup_state CHECK (cleanup_state IN ('not_required','pending','complete','failed')),
    CONSTRAINT ck_isolation_jobs_hold CHECK (cleanup_required IN (0,1) AND resource_hold IN (0,1) AND typeof(cleanup_attempts)='integer' AND cleanup_attempts BETWEEN 0 AND 1000),
    CONSTRAINT ck_isolation_jobs_target CHECK ((state='unavailable' AND target_sha256='') OR (state!='unavailable' AND length(target_sha256)=64 AND target_sha256 NOT GLOB '*[^0-9a-f]*')),
    CONSTRAINT ck_isolation_jobs_binding CHECK (length(boot_id)=36 AND length(reason_code)<=80 AND (container_ref IS NULL OR length(container_ref) BETWEEN 1 AND 200) AND json_valid(scope) AND json_type(scope)='object' AND (receipt IS NULL OR (json_valid(receipt) AND json_type(receipt)='object'))),
    CONSTRAINT ck_isolation_jobs_cleanup CHECK ((cleanup_required=0 AND cleanup_state='not_required' AND resource_hold=0) OR (cleanup_required=1 AND cleanup_state IN ('pending','failed') AND resource_hold=1) OR (cleanup_required=1 AND cleanup_state='complete' AND resource_hold=0))
)""",
    "CREATE INDEX ix_isolation_jobs_agent_id ON isolation_jobs (agent_id)",
    "CREATE INDEX ix_isolation_jobs_run ON isolation_jobs (agent_id, run_id)",
    "CREATE INDEX ix_isolation_jobs_state ON isolation_jobs (agent_id, state)",
    "CREATE INDEX ix_isolation_jobs_cleanup ON isolation_jobs (cleanup_required, cleanup_state)",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

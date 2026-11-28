"""OmniWeave digital body endpoints: registered identity, capabilities, epochs and mount exclusivity."""

from alembic import op

revision = "v2_0065"
down_revision = "v2_0064"
branch_labels = None
depends_on = None

SQL = (
    """CREATE TABLE owa_body_endpoints (
       id VARCHAR(36) PRIMARY KEY NOT NULL CHECK(length(id)=36), agent_id VARCHAR(36) NOT NULL REFERENCES agents(id),
       created_at VARCHAR(40) NOT NULL,
       body_id VARCHAR(80) NOT NULL CHECK(length(body_id) BETWEEN 1 AND 80),
       kind VARCHAR(24) NOT NULL CHECK(kind IN ('desktop','terminal','browser','android')),
       capability_version INTEGER NOT NULL CHECK(capability_version>=1),
       capabilities JSON NOT NULL CHECK(json_valid(capabilities) AND json_type(capabilities)='object'),
       physical_scope VARCHAR(120) NOT NULL CHECK(length(physical_scope) BETWEEN 1 AND 120),
       writable INTEGER NOT NULL CHECK(writable IN (0,1)),
       body_epoch INTEGER NOT NULL CHECK(body_epoch>=1),
       online_state VARCHAR(12) CHECK(online_state IS NULL OR online_state IN ('online','offline','unknown')),
       online_observed_at VARCHAR(40),
       UNIQUE(id,agent_id),
       UNIQUE(agent_id,body_id),
       CHECK ((online_state IS NULL) = (online_observed_at IS NULL))
    )""",
    """CREATE UNIQUE INDEX uq_owa_body_writable ON owa_body_endpoints(physical_scope)
       WHERE writable=1""",
    """CREATE TRIGGER owa_body_identity BEFORE UPDATE OF body_id,kind,physical_scope,writable ON owa_body_endpoints
       BEGIN SELECT RAISE(ABORT,'OWA body identity is immutable'); END""",
    """CREATE TRIGGER owa_body_epoch_monotone BEFORE UPDATE OF body_epoch ON owa_body_endpoints
       WHEN new.body_epoch < old.body_epoch
       BEGIN SELECT RAISE(ABORT,'OWA body epoch is monotonic'); END""",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

"""Owner-selectable approval mode on Agent settings (manual/auto/full)."""

from alembic import op

revision = "v2_0075"
down_revision = "v2_0074"
branch_labels = None
depends_on = None

SQL = (
    # Existing spaces keep the current behavior: every write still waits for the
    # owner. "auto" approves each write action at prepare time with the same
    # bounded authorization window as a human approval; "full" is the owner's
    # explicit standing authorization without a practical expiry. Both keep the
    # action ledger, audit trail, policy generations and isolation boundaries.
    "ALTER TABLE settings ADD COLUMN approval_mode VARCHAR(16) NOT NULL DEFAULT 'manual' "
    "CONSTRAINT ck_settings_approval_mode CHECK (approval_mode IN ('manual','auto','full'))",
    "ALTER TABLE settings_revisions ADD COLUMN approval_mode VARCHAR(16) NOT NULL DEFAULT 'manual' "
    "CONSTRAINT ck_settings_revisions_approval_mode CHECK (approval_mode IN ('manual','auto','full'))",
)


def upgrade() -> None:
    for statement in SQL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Restore a validated snapshot into a new home instead of downgrading")

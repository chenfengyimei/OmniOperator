"""Managed browser body: the shared owner-command ledger admits the browser tool."""

from alembic import op

revision = "v2_0067"
down_revision = "v2_0066"
branch_labels = None
depends_on = None

OWNER = (
    "CREATE TRIGGER owner_command_identity BEFORE UPDATE ON owner_commands WHEN new.id IS NOT old.id OR new.agent_id IS NOT old.agent_id OR new.created_at IS NOT old.created_at OR new.run_id IS NOT old.run_id OR new.request_id IS NOT old.request_id OR new.request_sha256 IS NOT old.request_sha256 OR new.boot_id IS NOT old.boot_id OR new.session_epoch IS NOT old.session_epoch OR new.tool IS NOT old.tool OR (old.action_id IS NOT NULL AND new.action_id IS NOT old.action_id) OR (new.arguments IS NOT NULL AND new.arguments IS NOT old.arguments) BEGIN SELECT RAISE(ABORT,'owner command identity is immutable'); END",
    "CREATE TRIGGER owner_command_action BEFORE UPDATE OF action_id ON owner_commands WHEN new.action_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM actions WHERE id=new.action_id AND agent_id=new.agent_id AND run_id=new.run_id AND tool=new.tool AND arguments=old.arguments) BEGIN SELECT RAISE(ABORT,'owner command action binding mismatch'); END",
    "CREATE TRIGGER owner_command_live BEFORE INSERT ON owner_commands WHEN NOT EXISTS(SELECT 1 FROM runs JOIN sessions ON sessions.id=runs.session_id AND sessions.agent_id=runs.agent_id WHERE runs.id=new.run_id AND runs.agent_id=new.agent_id AND runs.state='queued' AND runs.execution_kind='owner' AND sessions.deleted_at IS NULL AND sessions.content_epoch=new.session_epoch) BEGIN SELECT RAISE(ABORT,'owner command session changed'); END",
)


def upgrade():
    for name in ("owner_command_identity", "owner_command_action", "owner_command_live"):
        op.execute("DROP TRIGGER " + name)
    with op.batch_alter_table("owner_commands", recreate="always") as batch:
        batch.drop_constraint("ck_owner_commands_command", type_="check")
        batch.create_check_constraint(
            op.f("ck_owner_commands_command"),
            "session_epoch>0 AND tool IN ('desktop_semantic','android_input','android_restore_ime','browser_command')",
        )
    for statement in OWNER:
        op.execute(statement)


def downgrade():
    raise RuntimeError("Restore a verified backup into a new home instead of downgrading")

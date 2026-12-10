"""Append-only identity audit for owner central scheduler requests and outcomes."""
from alembic import op

revision="core_095"
down_revision="core_068"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("ALTER TABLE gb_identity.audit DROP CONSTRAINT audit_action_check")
    op.execute("""ALTER TABLE gb_identity.audit ADD CONSTRAINT audit_action_check CHECK(action IN
        ('owner_created','invite_created','signup','login','logout','logout_all','deactivate','reactivate',
         'central_scheduler_request','central_scheduler_result'))""")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore a verified backup instead")

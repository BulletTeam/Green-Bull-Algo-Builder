"""Read-only runtime schema verification and existing owner receipt lookup."""
from alembic import op

revision = "core_036"
down_revision = "core_035"
branch_labels = None
depends_on = None


def upgrade():
    # Reuse existing immutable legacy import receipts and their FORCE RLS.
    op.execute("""CREATE INDEX legacy_import_owner_reconciliation ON gb_private.legacy_imports
        (owner_id,created_at DESC,source_id)""")
    op.execute("REVOKE ALL ON public.alembic_version FROM PUBLIC,gb_identity_runtime,gb_core_runtime,gb_account_admin")
    op.execute("GRANT SELECT ON public.alembic_version TO gb_identity_runtime,gb_core_runtime,gb_account_admin")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")

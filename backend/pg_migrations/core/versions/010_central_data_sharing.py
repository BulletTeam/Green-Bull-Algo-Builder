"""Owner-controlled internal central feed preference; not an activation grant."""
from alembic import op

revision="core_010"
down_revision="core_009"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_identity.central_data_sharing(
        singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
        requested boolean NOT NULL,
        revision integer NOT NULL CHECK(revision>0),
        updated_by uuid NOT NULL REFERENCES gb_identity.users(uid),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""")
    op.execute("REVOKE ALL ON gb_identity.central_data_sharing FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT,UPDATE ON gb_identity.central_data_sharing TO gb_identity_runtime")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")

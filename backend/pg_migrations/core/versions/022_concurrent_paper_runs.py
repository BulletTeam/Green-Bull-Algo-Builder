"""Allow four independently fenced active Paper runs per owner."""
from alembic import op
revision="core_022"
down_revision="core_021"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""ALTER TABLE gb_private.strategy_runs ADD COLUMN paper_slot
        smallint NOT NULL DEFAULT 1 CHECK(paper_slot BETWEEN 1 AND 4)""")
    op.execute("DROP INDEX gb_private.strategy_one_active_paper")
    op.execute("""CREATE UNIQUE INDEX strategy_active_paper_slot
        ON gb_private.strategy_runs(owner_id,paper_slot) WHERE status='running'""")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")

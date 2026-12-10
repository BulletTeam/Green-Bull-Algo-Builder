"""Read-only six-slot provider registry; existing account rows remain unchanged."""
from alembic import op
revision="core_067"
down_revision="core_089"
branch_labels=None
depends_on=None

def upgrade():
    op.execute("""CREATE TABLE gb_private.broker_slots(
        slot smallint PRIMARY KEY,
        provider text UNIQUE,
        display_name text NOT NULL,
        reserved boolean NOT NULL,
        CONSTRAINT broker_slots_range CHECK(slot BETWEEN 1 AND 6),
        CONSTRAINT broker_slots_reserved CHECK(reserved=(provider IS NULL)),
        CONSTRAINT broker_slots_known CHECK((slot=1 AND provider IS NOT DISTINCT FROM 'dhan')
            OR (slot=2 AND provider IS NOT DISTINCT FROM 'upstox')
            OR (slot=3 AND provider IS NOT DISTINCT FROM 'kotak')
            OR (slot=4 AND provider IS NOT DISTINCT FROM 'groww')
            OR (slot IN (5,6) AND provider IS NULL))
    )""")
    op.execute("""INSERT INTO gb_private.broker_slots(slot,provider,display_name,reserved) VALUES
        (1,'dhan','Dhan',false),(2,'upstox','Upstox',false),
        (3,'kotak','Kotak Neo',false),(4,'groww','Groww',false),
        (5,NULL,'Reserved 1',true),(6,NULL,'Reserved 2',true)""")
    op.execute("REVOKE ALL ON gb_private.broker_slots FROM PUBLIC")
    op.execute("GRANT SELECT ON gb_private.broker_slots TO gb_core_runtime,gb_account_admin")

def downgrade():
    raise RuntimeError("Destructive downgrade disabled")

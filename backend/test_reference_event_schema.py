"""Offline PostgreSQL-dialect DDL contract tests; live application belongs to PG CI."""
from io import StringIO
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations

from gb_backend.database.reference_event_schema import upgrade_event_schema


class ReferenceEventSchemaTests(unittest.TestCase):
    def test_alembic_postgresql_sql_contract(self):
        buffer = StringIO()
        context = MigrationContext.configure(dialect_name='postgresql',
                    opts={'as_sql':True,'output_buffer':buffer})
        upgrade_event_schema(Operations(context))
        sql = buffer.getvalue()
        for table in ('equity_event_imports','equity_event_observations'):
            with self.subTest(table=table):
                self.assertIn('CREATE TABLE gb_market.'+table,sql)
                self.assertIn('REVOKE ALL ON gb_market.'+table+' FROM PUBLIC',sql)
                self.assertIn('GRANT SELECT,INSERT ON gb_market.'+table+' TO gb_market_ingest',sql)
                self.assertIn('GRANT SELECT ON gb_market.'+table+' TO gb_market_reader',sql)
                self.assertIn('CREATE TRIGGER immutable_'+table+' BEFORE UPDATE OR DELETE OR TRUNCATE',sql)
        self.assertIn('FOREIGN KEY(first_plan_digest,instrument_id)',sql)
        self.assertIn('REFERENCES gb_market.equity_event_imports(plan_digest,instrument_id)',sql)
        self.assertIn('raw_payload text NOT NULL',sql)
        self.assertIn('event_end_day>=event_day',sql)
        self.assertIn("date_kind='fiscal_period_end'",sql)
        self.assertIn("date_kind='expected_earnings_date'",sql)
        self.assertIn("date_kind='publication_date'",sql)
        self.assertNotIn('GRANT UPDATE',sql)
        self.assertNotIn('GRANT DELETE',sql)
        self.assertNotIn('GRANT TRUNCATE',sql)


if __name__ == '__main__':
    unittest.main()

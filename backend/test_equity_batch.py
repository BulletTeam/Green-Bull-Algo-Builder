import datetime as dt
import sqlite3
import sys
import types
import unittest
from unittest.mock import patch

# Tests use a fake ingestion API, avoiding network and external packages.
fake = types.ModuleType('equity_ingest')
fake.DATASETS = ('info','income_stmt')
class InvalidCompletedPriceResponse(ValueError):
    def __init__(self,*,maximum_scope):
        self.maximum_scope=maximum_scope
fake.InvalidCompletedPriceResponse=InvalidCompletedPriceResponse
fake.now = lambda: '2026-12-01T18:00:00+05:30'
def mark(c,i,d,status,detail=''):
    c.execute('INSERT OR REPLACE INTO sync_state VALUES (?,?,?,?)',(i,d,fake.now(),status))
fake.mark=mark
fake.save_prices=lambda *a:1
fake.save_snapshot=lambda *a:True
with patch.dict(sys.modules, {'equity_ingest':fake}):
    import equity_batch as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:')
        self.c.executescript("create table universe(isin,symbol,active); create table sync_state(isin,dataset,last_attempt,status,primary key(isin,dataset)); insert into universe values('A','ABC',1),('B','DEF',1),('C','OLD',0);")
    def tearDown(self): self.c.close()
    def test_rotation(self):
        m.run(self.c,'prices',1,lambda _:None,0)
        self.assertEqual(m.due_tasks(self.c,'prices',10,fake.now()),[('B','DEF','daily_bars')])
    def test_fundamental_independent(self):
        m.run(self.c,'prices',2,lambda _:None,0)
        self.assertEqual(len(m.due_tasks(self.c,'fundamentals',10,fake.now())),4)
    def test_error_backoff(self):
        mark(self.c,'A','daily_bars','error')
        self.assertEqual(m.due_tasks(self.c,'prices',10,fake.now()),[('B','DEF','daily_bars')])
        self.assertEqual(len(m.due_tasks(self.c,'prices',10,'2026-12-01T19:01:00+05:30')),2)
    def test_rate_limit(self):
        class YFRateLimitError(Exception): pass
        def f(_): raise YFRateLimitError()
        self.assertEqual(m.run(self.c,'prices',10,f,0),2)
        self.assertEqual(self.c.execute('select isin,status from sync_state').fetchall(),[('A','error')])
    def test_pause_does_not_advance_to_another_symbol(self):
        with patch.object(fake,'save_prices',side_effect=InterruptedError('paused')) as save:
            self.assertEqual(m.run(self.c,'prices',10,lambda _:None,0),3)
            save.assert_called_once()
        self.assertEqual(self.c.execute('select count(*) from sync_state').fetchone()[0],0)
    def test_bad_max_history_retries_only_with_a_bounded_provider_request(self):
        with patch.object(fake,'save_prices',side_effect=[InvalidCompletedPriceResponse(maximum_scope=True),3]) as save:
            self.assertEqual(m.run(self.c,'prices',1,lambda _:None,0),0)
            self.assertEqual([x.kwargs for x in save.call_args_list],[{},{"recent_only":True}])
            self.assertEqual(self.c.execute('select status from sync_state').fetchone()[0],'ok')

    def test_bad_bounded_response_is_not_retried_as_history(self):
        with patch.object(fake,'save_prices',side_effect=InvalidCompletedPriceResponse(maximum_scope=False)) as save:
            self.assertEqual(m.run(self.c,'prices',1,lambda _:None,0),0)
            save.assert_called_once()
            self.assertEqual(self.c.execute('select status from sync_state').fetchone()[0],'error')

    def test_no_data(self):
        with patch.object(fake,'save_snapshot',return_value=False):
            m.run(self.c,'fundamentals',1,lambda _:None,0)
        self.assertEqual(self.c.execute('select status from sync_state').fetchone()[0],'unavailable')

if __name__=='__main__': unittest.main()

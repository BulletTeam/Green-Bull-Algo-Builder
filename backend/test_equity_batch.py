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


    def test_exact_repair_precedes_refresh_cooldown(self):
        from unittest.mock import MagicMock
        pool=MagicMock()
        recent={('A','ABC'):dict(finished_at=fake.now(),state='imported')}
        with patch.object(m,'eq',fake),patch('gb_backend.database.pg_market.yahoo_attempts',return_value=recent),patch.object(fake,'due_daily_repairs',return_value=[('A','ABC','2026-11-30')],create=True) as repairs:
            self.assertEqual(m.due_tasks(self.c,'prices',2,fake.now(),pool=pool),
                [('A','ABC','repair:2026-11-30'),('B','DEF','daily_bars')])
            self.assertEqual(repairs.call_args.args[1],[('A','ABC'),('B','DEF')])

    def test_exact_repair_is_not_marked_as_bulk_refresh(self):
        from unittest.mock import Mock
        pool=Mock()
        with patch.object(m,'eq',fake),patch.object(m,'due_tasks',return_value=[('A','ABC','repair:2026-11-30')]),patch.object(fake,'save_prices',return_value=1) as save:
            self.assertEqual(m.run(self.c,'prices',1,lambda _:None,0,pool=pool),0)
            self.assertEqual(save.call_args.kwargs,dict(pool=pool,repair_day='2026-11-30'))
            self.assertEqual(self.c.execute('SELECT dataset,status FROM sync_state').fetchall(),[('repair:2026-11-30','ok')])

    def test_final_reference_exact_identity_and_values(self):
        import equity_ingest as real
        values=(100,102,99,101,1234)
        ref=dict(day='2026-12-01',rows={('A','ABC','EQ'):values})
        self.assertEqual(real.verify_final_daily_row(ref,'A','ABC','EQ','2026-12-01',values),values)
        for args in ((None,'A','ABC','EQ','2026-12-01',values),
                     (ref,'A','ABC','BE','2026-12-01',values),
                     (ref,'A','ABC','EQ','2026-12-02',values),
                     (ref,'A','ABC','EQ','2026-12-01',(100,102,99,100,1234)),
                     (ref,'A','ABC','EQ','2026-12-01',(100,102,99,101,None))):
            with self.assertRaises(ValueError):real.verify_final_daily_row(*args)

    def test_final_report_is_not_requested_without_reviewed_session(self):
        import equity_ingest as real
        from unittest.mock import MagicMock,Mock
        pool=MagicMock()
        pool.transaction.return_value.__enter__.return_value.execute.return_value.mappings.return_value.first.return_value=None
        fetch=Mock()
        self.assertIsNone(real.finalized_daily_reference(pool,dt.datetime(2026,12,1,18,tzinfo=real.IST),fetch=fetch))
        fetch.assert_not_called()



    def test_same_day_daily_publication_requires_exact_final_evidence(self):
        import equity_ingest as real
        import pandas as pd
        from unittest.mock import Mock
        from gb_backend.database import pg_market as pg
        today=dt.datetime.now(real.IST).date().isoformat()
        pool=Mock(service='ingest')
        values=(100,102,99,101,1234)
        ref=dict(day=today,rows={('INE000A01001','ABC','EQ'):values},report_digest='a'*64,
                 calendar_digest='b'*64,source_url='https://nsearchives.nseindia.com/fixture')
        ticker=Mock()
        ticker.history.return_value=pd.DataFrame([dict(Open=100,High=102,Low=99,Close=101,Volume=1234)],index=pd.to_datetime([today]))
        c=self.c
        c.executescript('DROP TABLE universe; DROP TABLE sync_state;')
        try:
            c.executescript(real.SCHEMA)
            c.execute("INSERT INTO universe VALUES('INE000A01001','ABC',NULL,'EQ',NULL,1,?, '{}')",(today,))
            with patch.object(pg,'yahoo_acquisition_state',return_value=dict(last=None,full=False,repair=None)),patch.object(
                    pg,'publish_yahoo_rows',return_value=iter([1])) as publish,patch.object(
                    pg,'record_yahoo_attempt') as receipt,patch.object(real,'record_daily_finality') as evidence:
                with self.assertRaisesRegex(ValueError,'same-day repair requires'):
                    real.save_prices(c,'INE000A01001',ticker,pool=pool,repair_day=today,can_continue=lambda:True)
                ticker.history.assert_not_called()
                bad=dict(ref,rows={('INE000A01001','ABC','EQ'):(100,102,99,100,1234)})
                with self.assertRaisesRegex(ValueError,'same-day final report mismatch'):
                    real.save_prices(c,'INE000A01001',ticker,pool=pool,repair_day=today,final_reference=bad,can_continue=lambda:True)
                publish.assert_not_called();evidence.assert_not_called()
                self.assertEqual(c.execute('SELECT count(*) FROM daily_bars').fetchone()[0],0)
                self.assertEqual(real.save_prices(c,'INE000A01001',ticker,pool=pool,repair_day=today,final_reference=ref,can_continue=lambda:True),1)
                evidence.assert_called_once();publish.assert_called_once()
                self.assertEqual(ticker.history.call_args.kwargs['start'],today)
                self.assertEqual(ticker.history.call_args.kwargs['end'],(dt.date.fromisoformat(today)+dt.timedelta(days=1)).isoformat())
                self.assertEqual(c.execute('SELECT day,close,volume FROM daily_bars').fetchall(),[(today,101,1234)])
        finally:
            c.rollback()


if __name__=='__main__': unittest.main()

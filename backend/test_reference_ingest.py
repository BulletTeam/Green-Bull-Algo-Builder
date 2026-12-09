import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import gap_recovery as g
import reference_ingest as m

SRC='https://www.nseindia.com/companies-listing/corporate-filings-actions'
CAL='https://nsearchives.nseindia.com/content/circulars/test.pdf'
AH='SYMBOL,SERIES,PURPOSE,EX-DATE,RECORD DATE\n'
CH='segment,day,status,start,end,source\n'

def actions(rows): return (AH+rows).encode()
def calendar(rows): return (CH+rows).encode()

class Tests(unittest.TestCase):
    def setUp(self): self.a=m.actions_connect(':memory:'); self.c=g.connect(':memory:')
    def tearDown(self): self.a.close(); self.c.close()
    def test_actions_preserve_raw_and_null(self):
        self.assertEqual(m.import_actions(self.a,actions('ABC,EQ,Dividend and Bonus,30-Nov-2026,-\n'),SRC),1)
        r=self.a.execute('select ex_day,record_day,purpose,categories from action_events').fetchone()
        self.assertEqual(r,('2026-11-30',None,'Dividend and Bonus','["dividend", "bonus"]'))
    def test_duplicate_report(self):
        raw=actions('ABC,EQ,Split,2026-11-30,2026-11-30\n')
        self.assertEqual(m.import_actions(self.a,raw,SRC),1); self.assertEqual(m.import_actions(self.a,raw,SRC),0)
    def test_action_replay_rejects_conflicting_source_or_damaged_rows(self):
        raw=actions('ABC,EQ,Split,2026-11-30,2026-11-30\n')
        m.import_actions(self.a,raw,SRC)
        with self.assertRaisesRegex(ValueError,'source conflict'):
            m.import_actions(self.a,raw,SRC+'/other')
        with self.a:
            self.a.execute("UPDATE action_events SET ex_day='2026-11-29'")
        with self.assertRaisesRegex(ValueError,'evidence conflict'):
            m.import_actions(self.a,raw,SRC)
        self.assertFalse(self.a.in_transaction)
    def test_action_import_rejects_rows_canonical_publisher_cannot_replay(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/'actions.db'
            from gb_backend.database.reference_plans import actions_plan
            with contextlib.closing(m.actions_connect(path)) as db:
                for raw in (actions('BAD SYMBOL,EQ,Split,2026-11-30,-\n'),
                            actions('ABC,EQ,'+'x'*4097+',2026-11-30,-\n')):
                    with self.subTest(raw=raw[:32]),self.assertRaises(ValueError):
                        m.import_actions(db,raw,SRC)
                self.assertEqual(db.execute('SELECT count(*) FROM action_reports').fetchone(),(0,))
                good=actions('ABC,EQ,Split,2026-11-30,-\n')
                m.import_actions(db,good,SRC)
                evidence=actions_plan(path)['observations'][0]
                self.assertIsNone(evidence['record_day'])
                self.assertEqual(evidence['source_url'],SRC)
    def test_new_observation_no_overwrite(self):
        for purpose in ('Split','Split corrected'):
            m.import_actions(self.a,actions(f'ABC,EQ,{purpose},2026-11-30,-\n'),SRC)
        self.assertEqual(self.a.execute('select count(*) from action_events').fetchone()[0],2)
    def test_action_invalid_atomic(self):
        with self.assertRaises(ValueError): m.import_actions(self.a,actions('ABC,EQ,Bonus,2026-11-30,-\nXYZ,EQ,Split,bad,-\n'),SRC)
        self.assertEqual(self.a.execute('select count(*) from action_events').fetchone()[0],0)
    def test_invalid_source(self):
        for source in ('http://www.nseindia.com/a','https://www.nseindia.com.evil/a','https://x@www.nseindia.com/a',
                       'https://www.nseindia.com/a?x=private','https://www.nseindia.com/a\n',None):
            with self.assertRaises(ValueError): m.source_url(source,'NSE')
    def test_special_and_closed(self):
        raw=calendar(f'NSE_EQ,2026-11-08,open,18:00,19:00,{CAL}\nNSE_EQ,2026-11-09,closed,,,{CAL}\n')
        self.assertEqual(m.import_sessions(self.c,raw),2); self.assertEqual(m.import_sessions(self.c,raw),2)
        self.assertEqual(self.c.execute('select day,start,end from sessions').fetchall(),[('2026-11-08','18:00:00','19:00:00')])
        self.assertEqual(self.c.execute('select status from reviewed_days order by day').fetchall(),[('open',),('closed',)])
    def test_calendar_revision(self):
        m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,open,18:00,19:00,{CAL}\n'))
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,closed,,,{CAL}\n'))
        self.assertEqual(self.c.execute('select count(*) from sessions').fetchone()[0],1)
    def test_overlap(self):
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,open,09:15,12:00,{CAL}\nNSE_EQ,2026-11-08,open,11:00,13:00,{CAL}\n'))
    def test_legacy_conflict(self):
        g.import_calendar(self.c,[dict(segment='NSE_EQ',day='2026-11-08',start='09:15',end='15:30',source='old')])
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,closed,,,{CAL}\n'))
    def test_wrong_exchange(self):
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'BSE_EQ,2026-11-08,open,09:15,15:30,{CAL}\n'))
    def test_extra_csv_column(self):
        with self.assertRaises(ValueError): m.import_actions(self.a,actions('ABC,EQ,Bonus,2026-11-30,-,extra\n'),SRC)

    def test_financial_preview_reports_known_filing_day_and_missing_dataset(self):
        first,second='INE000A01001','INE000B01002'
        rows=[
            dict(isin=first,dataset='income_stmt',published_day='2026-04-28'),
            dict(isin=first,dataset='quarterly_balance_sheet',published_day=None),
            dict(isin=first,dataset='info',published_day=None),
        ]
        plan=dict(kind='financial',instruments=[first,second],observations=rows,
                  start='2026-01-01',end='2026-04-30')
        out=io.StringIO()
        with patch('gb_backend.database.pg_market.read_plan',return_value=plan) as read, \
                patch('pg_provision.credentials',side_effect=AssertionError('preview contacted vault')), \
                contextlib.redirect_stdout(out):
            m.main(['financial','--file','facts.db','--isin',second,'--isin',first,
                    '--from','2026-01-01','--to','2026-04-30'])
        read.assert_called_once_with(Path('facts.db'),'financial',[second,first],'2026-01-01','2026-04-30')
        import json
        report=json.loads(out.getvalue())
        self.assertEqual(report['state'],'planned')
        self.assertEqual(report['statement_coverage'][first]['income_stmt'],
                         {'state':'available','filing_day_known':1,'filing_day_unknown':0})
        self.assertEqual(report['statement_coverage'][first]['quarterly_balance_sheet'],
                         {'state':'available','filing_day_known':0,'filing_day_unknown':1})
        self.assertEqual(report['statement_coverage'][second]['cashflow']['state'],'missing')

    def test_financial_change_detected_before_opening_credentials(self):
        isin='INE000A01001'
        plan=dict(kind='financial',instruments=[isin],observations=[],
                  start='2026-01-01',end='2026-04-30')
        stderr=io.StringIO()
        with patch('gb_backend.database.pg_market.read_plan',return_value=plan), \
                patch('pg_provision.credentials',side_effect=AssertionError('mismatch contacted vault')), \
                contextlib.redirect_stderr(stderr),self.assertRaises(SystemExit):
            m.main(['financial','--central','--file','facts.db','--isin',isin,
                    '--from','2026-01-01','--to','2026-04-30','--expected-sha256','a'*64])
        self.assertIn('confirmation mismatch',stderr.getvalue())

    def test_late_invalid_event_batch_rolls_back_earlier_instrument(self):
        first,second='INE000A01001','INE000B01002'
        db=self.a
        db.execute('CREATE TABLE receipts(isin text)')
        class Connection:
            def execute(self,sql,args=()):
                if str(sql).startswith('SELECT to_regclass'):
                    return SimpleNamespace(scalar_one=lambda:True)
                return db.execute(sql,args)
        @contextlib.contextmanager
        def transaction():
            with db:
                yield Connection()
        pool=SimpleNamespace(service='ingest',transaction=transaction)
        def apply(scoped,plan,digest,**kwargs):
            with scoped.transaction() as conn:
                if plan['isin']==second:raise ValueError('missing catalog identity')
                conn.execute('INSERT INTO receipts VALUES (?)',(plan['isin'],))
            return {'state':'imported'}
        with patch('gb_backend.database.reference_event_plans.event_plan',
                   side_effect=lambda path,isin,**kw:{'isin':isin,'observations':[]}), \
                patch('gb_backend.database.reference_event_plans.validate_event_plan',return_value='digest'), \
                patch('gb_backend.database.reference_event_store.apply_event_plan',side_effect=apply), \
                patch('gb_backend.database.reference_event_store.ingest_equity_events',
                      side_effect=lambda p,path,isin,**kw:apply(p,{'isin':isin},'digest',**kw)), \
                self.assertRaisesRegex(ValueError,'missing catalog identity'):
            m.load_equity_events(pool,'test.db',[first,second])
        self.assertEqual(db.execute('SELECT count(*) FROM receipts').fetchone(),(0,))

    def test_event_guard_stops_after_review_before_any_transaction(self):
        from unittest.mock import Mock
        from gb_backend.database.reference_event_plans import COVERAGE_KEYS

        first,second='INE000A01001','INE000B01002'
        def read(path,isin,*,now):
            return dict(version=1,isin=isin,captured_at=now.isoformat(),
                        coverage=dict.fromkeys(COVERAGE_KEYS,'missing'),observations=[])
        guard=Mock(side_effect=[None,None,InterruptedError('paused after evidence review')])
        pool=Mock(service='ingest')
        pool.transaction.side_effect=AssertionError('database opened before the checkpoint')
        with patch('gb_backend.database.reference_event_plans.event_plan',side_effect=read) as reader, \
             patch('gb_backend.database.reference_event_store.apply_event_plan') as publish:
            with self.assertRaisesRegex(InterruptedError,'paused after evidence review'):
                m.load_equity_events(pool,'fixture.db',[second,first],check=guard)
            self.assertEqual([call.args[1] for call in reader.call_args_list],[first,second])
            self.assertEqual(reader.call_args_list[0].kwargs['now'],reader.call_args_list[1].kwargs['now'])
            pool.transaction.assert_not_called()
            publish.assert_not_called()

if __name__=='__main__': unittest.main()

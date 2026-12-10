import gzip
import json
import sqlite3
import tempfile
from pathlib import Path
import unittest
import normalize_data as m

class Tests(unittest.TestCase):
    def setUp(self): self.c=m.connect(':memory:')
    def tearDown(self): self.c.close()
    def statement(self, value=100):
        return json.dumps({'index':['Total Revenue','Net Income'],'columns':['2025-03-31T00:00:00.000'],'data':[[value],[None]]})
    def put(self, observed='2026-12-01T18:00:00+05:30', value=100, digest='a', published=None):
        payload=json.loads(self.statement(value))
        if published: payload['filings']=[dict(period='2025-03-31',published_day=published)]
        return m.store(self.c,'yahoo',observed,digest,m.financial_rows('I','income_stmt',observed,json.dumps(payload),digest))
    def test_null_not_zero(self):
        self.put()
        self.assertEqual(self.c.execute('SELECT metric,value FROM facts').fetchall(),[('Total Revenue',100)])
    def test_idempotent(self):
        self.assertTrue(self.put()); self.assertFalse(self.put())
        self.assertEqual(self.c.execute('SELECT count(*) FROM facts').fetchone()[0],1)
    def test_asof_and_revision(self):
        self.put(published='2025-05-20'); self.put('2026-12-03T18:00:00+05:30',120,'b',published='2026-12-02')
        self.assertEqual(m.asof(self.c,'I','income_stmt','2026-12-01'),[])
        self.assertEqual(m.asof(self.c,'I','income_stmt','2026-12-02')[0][2],100)
        self.assertEqual(m.asof(self.c,'I','income_stmt','2026-12-04')[0][2],120)
    def test_filing_and_info_use_ist_acquisition_day(self):
        observed="2025-05-20T20:00:00+00:00"
        payload=json.loads(self.statement())
        payload["filings"]=[dict(period="2025-03-31",published_day="2025-05-21")]
        rows=list(m.financial_rows("I","income_stmt",observed,json.dumps(payload),"a"))
        self.assertEqual(rows[0][9],"2025-05-21")
        info=list(m.financial_rows("I","info",observed,'{"trailingPE":12}',"b"))
        self.assertEqual(info[0][3],"2025-05-21")
        with self.assertRaisesRegex(ValueError,"filing outside observation bounds"):
            list(m.financial_rows("I","income_stmt","2025-05-21T01:00:00+10:00",json.dumps(payload),"c"))

    def test_asof_orders_acquisitions_across_explicit_offsets(self):
        self.put("2025-05-20T20:00:00+00:00",100,"a","2025-05-20")
        self.put("2025-05-21T01:00:00+03:00",120,"b","2025-05-20")
        self.put("2025-05-21T01:00:00-08:00",140,"c","2025-05-20")
        self.assertEqual(m.asof(self.c,"I","income_stmt","2025-05-21"),[])
        (row,)=m.asof(self.c,"I","income_stmt","2025-05-22")
        self.assertEqual(row[2],140)
        self.assertEqual(row[4],"2025-05-21T01:00:00-08:00")

    def test_ist_midnight_keeps_next_day_revision_out_of_prior_cutoff(self):
        before="2025-05-20T18:29:59.999999+00:00"
        midnight="2025-05-20T18:30:00+00:00"
        self.assertTrue(self.put(before,100,"prior","2025-05-20"))
        self.assertTrue(self.put(midnight,125,"revision","2025-05-20"))
        (prior,)=m.asof(self.c,"I","income_stmt","2025-05-21")
        (later,)=m.asof(self.c,"I","income_stmt","2025-05-22")
        self.assertEqual((prior[2],prior[4]),(100,before))
        self.assertEqual((later[2],later[4]),(125,midnight))
        self.assertEqual(self.c.execute("SELECT count(*) FROM facts").fetchone()[0],2)

    def test_ownership_cannot_claim_filing_after_acquisition(self):
        row=("f","I","2025-03-31","2025-05-22",60,None,"2025-05-20T20:00:00+00:00",None)
        with self.assertRaisesRegex(ValueError,"ownership filing outside observation bounds"):
            list(m.ownership_rows(row,"digest"))
        self.assertEqual(list(m.ownership_rows(row[:3]+(None,)+row[4:],"digest"))[0][9],None)

    def test_bad_shape(self):
        rows=m.financial_rows('I','income_stmt','2026-12-01','{}','a')
        self.assertFalse(m.store(self.c,'yahoo','x','a',rows))
        self.assertEqual(self.c.execute('SELECT status FROM normalized_inputs').fetchone()[0],'error')
    def test_info(self):
        rows=list(m.financial_rows('I','info','2026-12-01','{"returnOnEquity":0.15,"trailingPE":0}','a'))
        self.assertEqual({r[5]:r[7] for r in rows},{'roe_fraction':0.15,'pe':0})
    def test_ownership(self):
        raw=gzip.compress(json.dumps({'contexts':{'a':'<context><period><instant>2026-09-30</instant></period></context>'},'facts':[{'tag':'MF','context':'a','unit':'shares','value':'12'}]}).encode())
        row=('f','I','2026-09-30','2026-10-20',60,None,'2026-12-01',raw)
        facts=list(m.ownership_rows(row,'a'))
        self.assertEqual([(r[5],r[7]) for r in facts],[('promoter_pct',60),('MF',12)])
    def test_no_future_period(self):
        self.assertEqual(list(m.financial_rows('I','income_stmt','2024-01-01',self.statement(),'a')),[])
    def test_conflict(self):
        row=('yahoo','I','info','2026-12-01','2026-12-01','pe','',10,None,None,'a')
        other=row[:7]+(11,)+row[8:]
        self.assertFalse(m.store(self.c,'yahoo','x','a',[row,other]))
        self.assertEqual(self.c.execute('SELECT count(*) FROM facts').fetchone()[0],0)


    def test_attachment_revision_preserves_scalar_version(self):
        observed='2025-10-20T18:00:00+05:30'
        filing=('f','I','2025-09-30','2025-10-20',60,None,observed,None)
        self.assertTrue(m.store(self.c,'nse','f','a',m.ownership_rows(filing,'a')))
        raw=gzip.compress(json.dumps({'contexts':{'a':'<context><period><instant>2025-09-30</instant></period></context>'},
            'facts':[{'tag':'MF','context':'a','unit':'shares','value':'12'}]}).encode())
        self.assertTrue(m.store(self.c,'nse','f','b',m.ownership_rows((*filing[:-1],raw),'b')))
        self.assertEqual(self.c.execute("SELECT dataset,metric,value,version FROM facts ORDER BY dataset").fetchall(),
                         [('ownership','promoter_pct',60,'a'),('ownership_xbrl','MF',12,'b')])

    def test_retained_conflict_rolls_back_new_facts(self):
        row=('yahoo','I','info','2025-12-01','2025-12-01','pe','',10,None,None,'a')
        self.assertTrue(m.store(self.c,'yahoo','x','a',[row]))
        new=('yahoo','I','info','2025-12-01','2025-12-01','pb','',2,None,None,'b')
        conflict=row[:7]+(11,)+row[8:10]+('b',)
        self.assertFalse(m.store(self.c,'yahoo','x','b',[new,conflict]))
        self.assertEqual(self.c.execute('SELECT metric,value,version FROM facts').fetchall(),[('pe',10,'a')])
        self.assertEqual(self.c.execute('SELECT status FROM normalized_inputs').fetchone(),('error',))
        # A reused digest with different evidence must not silently replace a row.
        conflict=row[:7]+(12,)+row[8:]
        self.assertFalse(m.store(self.c,'yahoo','x','c',[conflict]))

    def test_legacy_attachment_duplicate_import_and_conflict(self):
        from gb_backend.database.financial_facts import read_facts
        observed='2025-10-20T18:00:00+05:30'
        row=('nse','INE000A01001','ownership','2025-09-30',observed,'promoter_pct','',60,'percent','2025-10-20','f'*64)
        self.c.executemany('INSERT INTO facts VALUES (?,?,?,?,?,?,?,?,?,?,?)',[row,row[:-1]+('a'*64,)])
        def read():
            return read_facts(self.c,[row[1]],'2025-09-01','2025-09-30')
        facts=read()
        self.assertEqual(len(facts),1)
        self.assertEqual(facts[0]['version'],'f'*64)
        self.assertEqual(facts[0]['observed_at'],'2025-10-20T12:30:00+00:00')
        self.c.execute('INSERT INTO facts VALUES (?,?,?,?,?,?,?,?,?,?,?)',row[:7]+(61,)+row[8:10]+('b'*64,))
        with self.assertRaisesRegex(ValueError,'Conflicting financial observations'):
            read()

class FinancialWriteEvidence(unittest.TestCase):
    def fact(self, **fields):
        return dict(dict(isin="INE000A01001",source="yahoo",dataset="income_stmt",metric="Net Income",
                         period="2025-03-31",published_day="2025-05-01",
                         observed_at="2025-05-01T17:00:00+05:30",version="a"*64,value="0",unit=None),
                    **fields)

    def assert_not_written(self, rows, error):
        from gb_backend.database.financial_facts import insert_facts
        from unittest.mock import Mock
        connection=Mock()
        connection.execute.return_value.scalar_one.return_value=len(rows)
        with self.assertRaisesRegex(ValueError,error):
            insert_facts(connection,rows)
        connection.execute.assert_not_called()

    def test_writes_reject_acquisition_before_reported_filing(self):
        self.assert_not_written([self.fact(published_day="2025-05-02")],"financial observation timestamp")

    def test_duplicate_acquisition_instants_cannot_inflate_receipt(self):
        self.assert_not_written([self.fact(),self.fact(observed_at="2025-05-01T11:30:00Z",
                                  version="b"*64)],"Duplicate financial observation")

    def test_writes_reject_empty_or_impossible_ownership(self):
        self.assert_not_written([],"nonempty")
        fact=self.fact(source="nse",dataset="ownership",metric="promoter_pct",value="100.01",unit="percent")
        self.assert_not_written([fact],"Invalid ownership percentage")

    def test_batch_validation_keeps_unpublished_and_zero_without_inventing_unit(self):
        from gb_backend.database.financial_facts import insert_facts
        from unittest.mock import Mock
        connection=Mock()
        connection.execute.return_value.scalar_one.return_value=1
        original=self.fact(published_day=None)
        insert_facts(connection,[original])
        write=connection.execute.call_args_list[0].args[1]
        (row,)=json.loads(write["batch"])
        self.assertEqual(row["observed_at"],"2025-05-01T11:30:00+00:00")
        self.assertIsNone(row["published_day"])
        self.assertIsNone(row["unit"])
        self.assertEqual(row["value"],"0")
        self.assertEqual(original["observed_at"],"2025-05-01T17:00:00+05:30")


class FilingDates(unittest.TestCase):
    def setUp(self):
        self.c = m.connect(':memory:')
    def tearDown(self):
        self.c.close()

    def test_all_statement_frequencies_from_archive(self):
        metrics = {'income_stmt':'Total Revenue', 'balance_sheet':'Total Assets', 'cashflow':'Operating Cash Flow'}
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with sqlite3.connect(home/'gb_equity.db') as src:
                src.execute('CREATE TABLE snapshots(isin,dataset,observed_on,source,payload,fetched_at)')
                for prefix in ('', 'quarterly_'):
                    for name, metric in metrics.items():
                        dataset = prefix+name
                        period = '2025-09-30' if prefix else '2025-03-31'
                        older = '2025-06-30' if prefix else '2024-03-31'
                        payload = dict(index=[metric], columns=[period,older], data=[[100,80]],
                                       filings=[dict(period=period,broadcastDate='20-Oct-2025 12:30:00')])
                        src.execute('INSERT INTO snapshots VALUES (?,?,?,?,?,?)',
                                    ('I',dataset,'2025-10-21','yahoo',json.dumps(payload),'2025-10-21T18:00:00+05:30'))
            m.normalize(self.c,home)
            m.normalize(self.c,home)
        for prefix in ('', 'quarterly_'):
            for name, metric in metrics.items():
                dataset = prefix+name
                with self.subTest(dataset=dataset):
                    facts = self.c.execute('SELECT value,published_day FROM facts WHERE dataset=? ORDER BY value',(dataset,)).fetchall()
                    self.assertEqual(facts,[(80,None),(100,'2025-10-20')])
                    self.assertEqual(m.asof(self.c,'I',dataset,'2025-10-21'),[])
                    self.assertEqual([(r[0],r[2]) for r in m.asof(self.c,'I',dataset,'2025-10-22')],[(metric,100)])
        self.assertEqual(self.c.execute("SELECT count(*) FROM normalized_inputs WHERE status='ok' AND detail='2; publication_unknown=1'").fetchone()[0],6)

    def test_missing_revision_does_not_shadow_known(self):
        for observed, value, filings, version in [('2025-10-21',100,[dict(period='2025-09-30',published_day='2025-10-20')],'a'),
                                                  ('2025-10-22',120,[],'b')]:
            raw=json.dumps(dict(index=['Net Income'],columns=['2025-09-30'],data=[[value]],filings=filings))
            self.assertTrue(m.store(self.c,'yahoo',version,version,m.financial_rows('I','quarterly_income_stmt',observed,raw,version)))
        self.assertEqual([r[2] for r in m.asof(self.c,'I','quarterly_income_stmt','2025-10-23')],[100])
        self.assertEqual(self.c.execute("SELECT published_day FROM facts WHERE version='b'").fetchone(),(None,))

    def test_bad_or_ambiguous_publication_fails(self):
        for filings in ([dict(period='2025-09-30',published_day='2025-09-29')],
                        [dict(period='2025-09-30',broadcastDate='2025-10-22')],
                        [dict(period='2025-09-30',published_day='not-a-date')],
                        [dict(period='2025-09-30',published_day='2025-10-18'),dict(period='2025-09-30',published_day='2025-10-19')]):
            with self.subTest(filings=filings):
                raw=json.dumps(dict(index=['Net Income'],columns=['2025-09-30'],data=[[100]],filings=filings))
                self.assertFalse(m.store(self.c,'yahoo','bad','a',m.financial_rows('I','quarterly_income_stmt','2025-10-21',raw,'a')))
                self.assertEqual(self.c.execute('SELECT status FROM normalized_inputs').fetchone(),('error',))
                self.assertEqual(self.c.execute('SELECT count(*) FROM facts').fetchone(),(0,))

    def test_legacy_null_and_info(self):
        raw=json.dumps(dict(index=['Net Income'],columns=['2025-09-30'],data=[[100]]))
        self.assertTrue(m.store(self.c,'yahoo','unknown','a',m.financial_rows('I','income_stmt','2025-10-21',raw,'a')))
        self.assertEqual(m.asof(self.c,'I','income_stmt','2025-10-22'),[])
        self.assertTrue(m.store(self.c,'yahoo','info','b',m.financial_rows('I','info','2025-10-21','{"trailingPE":12}','b')))
        self.assertEqual([r[2] for r in m.asof(self.c,'I','info','2025-10-22')],[12])


if __name__=='__main__': unittest.main()

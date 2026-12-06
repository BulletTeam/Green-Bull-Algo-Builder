import gzip
import json
import unittest
import normalize_data as m

class Tests(unittest.TestCase):
    def setUp(self): self.c=m.connect(':memory:')
    def tearDown(self): self.c.close()
    def statement(self, value=100):
        return json.dumps({'index':['Total Revenue','Net Income'],'columns':['2025-03-31T00:00:00.000'],'data':[[value],[None]]})
    def put(self, observed='2026-12-01T18:00:00+05:30', value=100, digest='a'):
        return m.store(self.c,'yahoo',observed,digest,m.financial_rows('I','income_stmt',observed,self.statement(value),digest))
    def test_null_not_zero(self):
        self.put()
        self.assertEqual(self.c.execute('SELECT metric,value FROM facts').fetchall(),[('Total Revenue',100)])
    def test_idempotent(self):
        self.assertTrue(self.put()); self.assertFalse(self.put())
        self.assertEqual(self.c.execute('SELECT count(*) FROM facts').fetchone()[0],1)
    def test_asof_and_revision(self):
        self.put(); self.put('2026-12-03T18:00:00+05:30',120,'b')
        self.assertEqual(m.asof(self.c,'I','income_stmt','2026-12-01'),[])
        self.assertEqual(m.asof(self.c,'I','income_stmt','2026-12-02')[0][2],100)
        self.assertEqual(m.asof(self.c,'I','income_stmt','2026-12-04')[0][2],120)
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

if __name__=='__main__': unittest.main()

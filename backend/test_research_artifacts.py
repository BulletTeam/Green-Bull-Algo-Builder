from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.research_artifacts import notebook, literal_csv, dataset, pinned_results, board
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.lab_layout import validate

class ResearchArtifactsTests(TestCase):
    def setUp(self):
        self.ids=[str(uuid4()) for _ in range(4)]
        self.members=[dict(exchange='NSE',symbol='ABC',weight='1'),dict(exchange='NSE',symbol='XYZ',weight='3')]
        self.rows=[dict(day=f'2025-01-{i:02}',open='100',high='125',low='90',close=str(100+i),volume='50' if i!=2 else None,fetched_at='2025-02-01T00:00:00Z') for i in range(1,13)]
        self.receipt=dict(report_id=self.ids[0],evidence_sha256='a'*64,report=dict(exchange='NSE',symbol='ABC',timeframe='daily',bars=self.rows))

    def test_snapshot_exact_date_and_transitive_evidence(self):
        mapped=dataset(self.receipt,'2025-01-01','2025-01-12')
        r=pinned_results(self.members,[self.receipt]);cells=mapped['cells']
        cells['F12']='=SUM(C10:C12)'
        v=evaluate_sheet(cells,r)
        self.assertEqual(v['cells']['F12']['value'],'333')
        self.assertEqual(v['cells']['D2']['error'],'UNAVAILABLE')
        self.assertEqual(v['lineage']['F12'][0]['report_id'],self.ids[0])
        self.assertEqual({x['day'] for x in v['lineage']['F12']},{'2025-01-10','2025-01-11','2025-01-12'})
        self.assertEqual(evaluate_sheet(cells,[dict(r[0],report_id=None)])['cells']['C1']['error'],'UNAVAILABLE')
        with self.assertRaises(ValueError):pinned_results(self.members,[self.receipt,self.receipt])
        with self.assertRaises(ValueError):pinned_results(self.members[1:],[self.receipt])
        with self.assertRaises(ValueError):dataset(self.receipt,'2025-02-01','2025-02-02')

    def test_csv_and_bounded_grid(self):
        self.assertEqual(literal_csv('ABC,"a,b"\n-2,3'),{'A1':'ABC','B1':'a,b','A2':'-2','B2':'3'})
        for raw in ('=1+2',' @CMD','a,b,c,d,e,f,g','"unterminated','\n'*13,'a\x00'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):literal_csv(raw)
        self.assertEqual(evaluate_sheet({'A10':'1','A11':'2','A12':'3','F12':'=SUM(A10:A12)'},[])['cells']['F12']['value'],'6')

    def test_note_fields_and_panel_scope(self):
        n=dict(title='Thesis',tags=['Research'],hypothesis='Verify',decision='',tasks=[dict(text='Read source',done=True)],reports=[self.ids[0]])
        p=dict(id=self.ids[1],tool='notes',wide=False,note='private',notebook=n)
        lab=dict(id=self.ids[2],name='Portfolio',kind='portfolio',members=self.members,strategy=None,panels=[p])
        layout=dict(active=lab['id'],labs=[lab])
        self.assertEqual(validate(layout),layout)
        p['sheet_pins']=[self.ids[0]]
        with self.assertRaises(ValueError):validate(layout)
        with self.assertRaises(ValueError):notebook(dict(n,tags=['A','a']))
        with self.assertRaises(ValueError):notebook(dict(n,reports=[self.ids[0]]*2))

    def test_scenario_branch_receipts_and_isolation(self):
        a=dict(spot_shift_pct=0,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0)
        row=dict(name='Stress',assumptions=a,shocks={'NSE:ABC':-20,'NSE:XYZ':10})
        result=board('portfolio',self.members,None,[row])
        self.assertEqual(result['branches'][0]['result']['after_return_pct'],'2.500000')
        self.assertEqual(result,board('portfolio',self.members,None,[row]))
        self.assertFalse(result['execution_eligible'])
        self.assertEqual(self.members[0]['weight'],'1')
        for rows in ([row,row],[dict(row,shocks={'NSE:OTHER':1})],[dict(row,assumptions=dict(a,elapsed_days=True))]):
            with self.assertRaises(ValueError):board('portfolio',self.members,None,rows)

    def test_scenario_hash_tracks_assumptions_even_when_basket_result_matches(self):
        from copy import deepcopy

        assumptions = dict(spot_shift_pct=0, iv_shift_pp=0, elapsed_days=0, rate_shift_pp=0, cost=0)
        first = dict(name="Review", assumptions=assumptions, shocks={"NSE:ABC": -6, "NSE:XYZ": 2})
        second = dict(first, shocks={"NSE:ABC": 6, "NSE:XYZ": -2})
        saved = deepcopy(first)
        left, right = [board("portfolio", self.members, None, [case])["branches"][0] for case in (first, second)]
        self.assertEqual(left["result"]["after_return_pct"], right["result"]["after_return_pct"])
        self.assertNotEqual(left["result"]["contributions"], right["result"]["contributions"])
        self.assertNotEqual(left["evidence_sha256"], right["evidence_sha256"])
        rekeyed = dict(first, shocks=dict(reversed(list(first["shocks"].items()))))
        self.assertEqual(left["evidence_sha256"], board("portfolio", self.members, None, [rekeyed])["branches"][0]["evidence_sha256"])
        self.assertFalse(left["live"] or right["execution_eligible"])
        self.assertEqual(first, saved)

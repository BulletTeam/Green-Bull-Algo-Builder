from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.research_artifacts import notebook, literal_csv, dataset, pinned_results, board
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.lab_layout import validate
from gb_backend.ai.research_evidence import canonical

class ResearchArtifactsTests(TestCase):
    def setUp(self):
        self.ids=[str(uuid4()) for _ in range(4)]
        self.members=[dict(exchange='NSE',symbol='ABC',weight='1'),dict(exchange='NSE',symbol='XYZ',weight='3')]
        self.rows=[dict(day=f'2025-01-{i:02}',open='100',high='125',low='90',close=str(100+i),volume='50' if i!=2 else None,fetched_at='2025-02-01T00:00:00Z') for i in range(1,13)]
        report=dict(exchange="NSE",symbol="ABC",timeframe="daily",bars=self.rows,
                    as_of=self.rows[-1]["day"],live=False,execution_eligible=False)
        self.receipt=dict(report_id=self.ids[0],evidence_sha256=canonical(report)[1],report=report)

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

    def test_structured_notebook_blocks_roundtrip_and_bounds(self):
        base=dict(title='Journal',tags=[],hypothesis='',decision='',tasks=[],reports=[])
        blocks=[dict(kind='heading',text='Source notes'),dict(kind='paragraph',text='<script>literal</script>'),
                dict(kind='table',rows=[['Risk','P/L'],['low','=1+2']])]
        note=dict(base,blocks=blocks)
        p=dict(id=self.ids[1],tool='notes',wide=False,note='private',notebook=note)
        layout=dict(active=self.ids[2],labs=[dict(id=self.ids[2],name='Portfolio',kind='portfolio',members=self.members,strategy=None,panels=[p])])
        self.assertEqual(validate(layout),layout)
        copied=notebook(note);copied['blocks'][2]['rows'][0][0]='changed';self.assertEqual(blocks[2]['rows'][0][0],'Risk')
        for bad in ([dict(kind='html',text='bad')],[dict(kind='heading',text='a'*121)],
                    [dict(kind='table',rows=[['a'],['b','c']])],[dict(kind='table',rows=[['x']*5])],blocks*3):
            with self.assertRaises(ValueError):notebook(dict(base,blocks=bad))

    def test_citation_strategy_picker_requires_composite_exact_revision(self):
        import shutil,subprocess
        from gb_backend.web.desk.lab_artifacts import JS
        if not shutil.which('node'):self.skipTest('Node required for citation picker')
        js=r"""
const assert=require('node:assert/strict'),id='12345678-1234-4234-8234-123456789abc';
const a={strategy_id:id,snapshot_hash:'a'.repeat(64)}, b={strategy_id:id,snapshot_hash:'b'.repeat(64)};
assert.notEqual(dockCitationStrategyKey(a),dockCitationStrategyKey(b));
assert.equal(dockCitationStrategySelected([b,a],dockCitationStrategyKey(a)),a);
assert.equal(dockCitationStrategySelected([a,b],dockCitationStrategyKey(b)),b);
assert.equal(dockCitationStrategySelected([a,b],id),null);
"""
        result=subprocess.run(['node'],input=JS+'\n'+js,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_notebook_typed_citations_exact_fields_and_scope_validation(self):
        from gb_backend.ai.research_artifacts import notebook_citations
        base=dict(title='Journal',tags=[],hypothesis='',decision='',tasks=[],reports=[])
        timestamp='2026-01-01T12:00:00Z'
        refs=[dict(kind='strategy_revision',strategy_id=self.ids[0],snapshot_hash='a'*64),
              dict(kind='backtest_run',run_id=self.ids[1],strategy_id=self.ids[0],snapshot_hash='a'*64,created_at=timestamp),
              dict(kind='scan_definition',scan_id=self.ids[2],digest='b'*64,created_at=timestamp),
              dict(kind='research_range',report_id=self.ids[1],evidence_sha256='c'*64,created_at=timestamp,first='2025-01-01',last='2025-01-02')]
        self.assertEqual(notebook(dict(base,citations=refs))['citations'],refs)
        for bad in ([dict(refs[0],account_id='foreign')],[dict(refs[2],kind='scan_match')],[dict(refs[1],created_at='2026-01-01')],
                    [dict(refs[3],first='2025-01-03')],[dict(refs[0],snapshot_hash='x')],[refs[0],refs[0]],refs*3):
            with self.assertRaises(ValueError):notebook_citations(bad)

    def test_historical_chart_and_exact_selected_scan_match_citations(self):
        from copy import deepcopy
        from gb_backend.ai.research_artifacts import notebook_citations,retained_scan_matches
        from gb_backend.ai.scan_result_snapshot import prepare
        from gb_backend.ai.scan_receipts import seal_page
        from gb_backend.ai.research_evidence import canonical
        stamp='2026-01-01T12:00:00Z'
        chart=dict(kind='chart_drawing_revision',instrument_id=self.ids[0],revision=1,
                   evidence_sha256='a'*64,created_at=stamp)
        self.assertEqual(notebook_citations([chart]),[chart])
        for revision in (0,True,-1,2**53):
            with self.assertRaises(ValueError):notebook_citations([dict(chart,revision=revision)])
        criteria=dict(exchange='NSE',as_of=None)
        items=[dict(instrument_id=i,exchange='NSE',symbol=s,state=state,day='2025-01-01',
                    close='101',change_pct=None,volume='100',observation_sha256='b'*64,
                    conditions=[]) for i,s,state in zip(self.ids,('ABC','XYZ','OTHER'),('match','no_match','unknown'))]
        page=seal_page(dict(criteria=criteria,criteria_sha256=canonical(criteria)[1],method='fixture',
            items=items,source='stored_yahoo_daily',scanned=3,as_of_cutoff_exclusive='2025-01-02',
            live=False,execution_eligible=False))
        report=prepare(page,self.ids[:3],None)
        receipt=dict(private=True,report_id=self.ids[1],created_at=stamp,
                     evidence_sha256=canonical(report)[1],report=report)
        matches=retained_scan_matches(receipt)
        self.assertEqual(len(matches),1)
        self.assertEqual(matches[0]['ref']['instrument_id'],self.ids[0])
        self.assertEqual(matches[0]['ref']['row_sha256'],canonical(items[0])[1])
        self.assertEqual(matches[0]['scan_page_sha256'],page['evidence_sha256'])
        self.assertEqual(notebook_citations([matches[0]['ref']]),[matches[0]['ref']])
        tampered=deepcopy(receipt);tampered['report']['bars'][0]['state']='no_match'
        with self.assertRaises(ValueError):retained_scan_matches(tampered)
        with self.assertRaises(ValueError):retained_scan_matches(dict(receipt,private=False))
        with self.assertRaises(ValueError):notebook_citations([dict(matches[0]['ref'],row_sha256='unverified')])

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

    def test_reject_tampered_or_noncanonical_saved_evidence(self):
        from copy import deepcopy
        wrong=deepcopy(self.receipt);wrong["report"]["bars"][0]["close"]="120"
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            dataset(wrong,"2025-01-01","2025-01-02")
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            pinned_results(self.members,[wrong])
        for changes in (dict(live=True),dict(execution_eligible=True),
                        dict(as_of="2025-01-11"),dict(timeframe="weekly")):
            bad=deepcopy(self.receipt);bad["report"].update(changes)
            bad["evidence_sha256"]=canonical(bad["report"])[1]
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                pinned_results(self.members,[bad])
        bad=deepcopy(self.receipt);bad["report"]["bars"].append(bad["report"]["bars"][-1])
        bad["evidence_sha256"]=canonical(bad["report"])[1]
        with self.assertRaises(ValueError):dataset(bad,"2025-01-01","2025-01-02")

    def test_cross_tool_views_detach_source_and_reject_duplicate_receipt_id(self):
        first=dataset(self.receipt,"2025-01-01","2025-01-02")
        first["rows"][0]["close"]="tampered"
        pinned=pinned_results(self.members,[self.receipt])
        pinned[0]["bars"][0]["close"]="tampered"
        self.assertEqual(self.receipt["report"]["bars"][0]["close"],"101")
        second=dict(self.receipt,report=dict(self.receipt["report"],symbol="XYZ"))
        second["evidence_sha256"]=canonical(second["report"])[1]
        with self.assertRaises(ValueError):pinned_results(self.members,[self.receipt,second])

    def test_signed_receipt_does_not_certify_invalid_acquisition_or_volume(self):
        from copy import deepcopy
        for changes in (dict(fetched_at=None),dict(fetched_at="2025-02-01"),
                        dict(fetched_at="2025-02-01T00:00:00"),
                        dict(volume="-1"),dict(volume="1.5"),dict(volume=True),
                        dict(volume="9223372036854775808")):
            bad=deepcopy(self.receipt)
            bad["report"]["bars"][0].update(changes)
            bad["evidence_sha256"]=canonical(bad["report"])[1]
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                pinned_results(self.members,[bad])
            with self.assertRaises(ValueError):dataset(bad,"2025-01-01","2025-01-02")
        good=deepcopy(self.receipt)
        good["report"]["bars"][0]["volume"]="9007199254740993"
        good["evidence_sha256"]=canonical(good["report"])[1]
        pinned=pinned_results(self.members,[good])
        grid=dataset(good,"2025-01-01","2025-01-02")["cells"]
        evaluated=evaluate_sheet(grid,pinned)["cells"]
        self.assertEqual(evaluated["D1"]["value"],"9007199254740993")
        self.assertEqual(evaluated["D2"]["error"],"UNAVAILABLE")

    def test_cross_tool_import_rejects_impossible_acquisition_chronology(self):
        from copy import deepcopy
        from datetime import datetime,timedelta,timezone
        future=(datetime.now(timezone.utc)+timedelta(days=2)).isoformat()
        for stamp in ("2024-12-31T17:00:00Z",future):
            broken=deepcopy(self.receipt)
            broken["report"]["bars"][0]["fetched_at"]=stamp
            broken["evidence_sha256"]=canonical(broken["report"])[1]
            with self.subTest(stamp=stamp):
                with self.assertRaisesRegex(ValueError,"acquisition timestamp"):
                    dataset(broken,"2025-01-01","2025-01-02")
                with self.assertRaisesRegex(ValueError,"acquisition timestamp"):
                    pinned_results(self.members,[broken])
        # UTC day rollover must use the exchange clock, not the UTC date.
        valid=deepcopy(self.receipt)
        valid["report"]["bars"][0]["fetched_at"]="2024-12-31T20:00:00Z"
        valid["evidence_sha256"]=canonical(valid["report"])[1]
        self.assertEqual(dataset(valid,"2025-01-01","2025-01-02")["rows"][0]["fetched_at"],
                         "2024-12-31T20:00:00Z")
        self.assertEqual(pinned_results(self.members,[valid])[0]["bars"][0]["day"],"2025-01-01")

    def test_independent_sheet_transfer_does_not_accept_newer_source_revision(self):
        from copy import deepcopy
        first=dataset(self.receipt,"2025-01-01","2025-01-03")
        changed=deepcopy(self.receipt)
        changed["report_id"]=self.ids[1]
        changed["report"]["bars"][0]["close"]="109"
        changed["evidence_sha256"]=canonical(changed["report"])[1]
        self.assertNotEqual(self.receipt["evidence_sha256"],changed["evidence_sha256"])
        from unittest.mock import MagicMock, Mock
        from gb_backend.database.pg_market import MarketMixin
        records={r["report_id"]:r for r in (self.receipt,changed)}
        reads=Mock(side_effect=lambda token,body:records[body["report_id"]])
        service=MagicMock(read_research=reads)
        # Exercise the actual extracted pin resolver; a MagicMock method would skip exact reads.
        service._lab_pinned_sheet_inputs=MarketMixin._lab_pinned_sheet_inputs.__get__(service,MarketMixin)
        request=dict(kind="portfolio",members=self.members,cells=first["cells"],report_ids=[first["report_id"]])
        pinned=MarketMixin.lab_sheet_snapshot(service,"fixture-session",request)
        reads.assert_called_once_with("fixture-session",{"report_id":first["report_id"]})
        self.assertEqual(pinned["cells"]["C1"]["value"],"101")
        self.assertEqual(pinned["report_ids"],[self.receipt["report_id"]])
        refreshed=MarketMixin.lab_sheet_snapshot(service,"fixture-session",dict(request,report_ids=[changed["report_id"]]))
        self.assertEqual(refreshed["cells"]["C1"]["value"],"109")
        self.assertTrue(pinned["snapshot_mode"])
        self.assertFalse(pinned["execution_eligible"])

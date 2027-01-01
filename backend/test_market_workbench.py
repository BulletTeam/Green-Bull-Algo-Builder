"""Deterministic acceptance evidence; fixtures are not broker observations."""
import unittest
from datetime import date,datetime,timedelta
from decimal import Decimal
from unittest.mock import patch
from gb_backend.ai.market_workbench import price_equation,financial_history,transaction_cost,execution_quality
from gb_backend.ai.derivative_research import historical_research,IST
from gb_backend.brokers.groww import groww_historical_research as hist
from gb_backend.brokers.groww.groww_paper_candles import normalize

DAY='2025-01-02';EXP='2025-01-09';BASE=(date.fromisoformat(DAY)-date(1970,1,1)).days*1440+555
CE='NSE-NIFTY-09Jan25-100-CE';PE='NSE-NIFTY-09Jan25-100-PE'
def bar(day,close):return dict(day=day,close=str(close),fetched_at=day+'T18:00:00+05:30')
def equity(symbol,rows):return dict(exchange='NSE',symbol=symbol,source='fixture',bars=[bar(*r) for r in rows])
def sample(rows):return dict(rows=rows,expected_minutes=375,missing_minutes=375-len(rows))
def bundle():
    spots=[(BASE+i,100,103,98,100+i,10) for i in range(3)]
    items=[]
    for side,name in [('CE',CE),('PE',PE)]:
        rows=[(BASE,5,6,4,5,10,100),(BASE+1,5,6,4,5,10,120),(BASE+3,5,6,4,5,10,None)]
        items.append(dict(contract=dict(symbol=name,expiry=EXP,strike='100',option_type=side),sample=sample(rows)))
    return dict(day=DAY,expiry=EXP,underlying='NIFTY',spot=sample(spots),items=items,source='fixture')

class MarketWorkbenchTests(unittest.TestCase):
    def test_exact_common_dates_and_signed_inversion(self):
        rows=[equity('A',[('2025-01-01',10),(DAY,20),('2025-01-03',30)]),equity('B',[(DAY,5),('2025-01-03',10)])]
        a=dict(mode='linear',coefficients={'NSE:A':'2','NSE:B':'-1'},offset='1',solve_for='NSE:A',target='71')
        r=price_equation(rows,a);self.assertEqual([x['day'] for x in r['rows']],[DAY,'2025-01-03']);self.assertEqual(Decimal(r['rows'][-1]['value']),51);self.assertEqual(Decimal(r['inversion']['required_price']),40)
        self.assertFalse(r['execution_eligible']);self.assertEqual(len(r['evidence_sha256']),64)
        a.update(mode='rebased',coefficients={'NSE:A':'1','NSE:B':'1'},offset='0',solve_for=None,target=None)
        r=price_equation(rows,a);self.assertEqual(Decimal(r['rows'][-1]['rebased']['NSE:B']),200);self.assertEqual(Decimal(r['rows'][0]['rebased']['NSE:A']),100)
        a['mode']='ratio';self.assertEqual(Decimal(price_equation(rows,a)['rows'][-1]['value']),3)
        a['coefficients']['NSE:C']='1'
        with self.assertRaises(ValueError):price_equation(rows,a)
    def test_reported_financial_event_and_no_fabricated_release(self):
        facts=[dict(dataset='info',metric='pe',value=str(v),source='yahoo',observed_at=f'2025-01-0{i+1}T12:00:00+05:30',published_day=None,period='2024-12-31',version='a'*64,unit='ratio') for i,v in enumerate([10,20,30,40])]
        r=financial_history([bar('2025-01-01',10),bar(DAY,12),bar('2025-01-03',15)],facts)
        self.assertEqual(Decimal(r['bands'][0]['median']),25);self.assertEqual(Decimal(r['bands'][0]['low']),Decimal('17.5'))
        self.assertTrue(all(e['kind']=='acquisition' for e in r['events']));event=r['events'][1];self.assertEqual(event['pre_event']['day'],'2025-01-01');self.assertEqual(event['after'][0]['day'],'2025-01-03');self.assertEqual(Decimal(event['after'][0]['relative_pct']),50)
        self.assertIsNone(r['bands'][1]['median'])
    def test_valuation_bands_exclude_incomparable_or_ambiguous_observations(self):
        facts=[dict(dataset='info',metric='pe',value=str(v),source='yahoo',
                    observed_at=f'2025-01-0{i+1}T12:00:00+05:30',published_day=None,
                    period='2024-12-31',version='a'*64,unit='ratio') for i,v in enumerate([10,20,30,40])]
        baseline=financial_history([],facts)['bands'][0]
        self.assertEqual(baseline['median'],'25.00000000')
        for label,bad in (
                ('unlabeled ratio',facts[:-1]+[dict(facts[-1],unit=None)]),
                ('mixed source',facts[:-1]+[dict(facts[-1],source='other_fixture')]),
                ('same instant',facts+[dict(facts[-1],observed_at='2025-01-04T06:30:00+00:00',
                                           value='99',version='b'*64)])):
            with self.subTest(label=label):
                band=financial_history([],bad)['bands'][0]
                self.assertIsNone(band['median'])
                self.assertIsNotNone(band['reason'])

    def test_valuation_band_counts_exclude_every_ambiguous_same_instant_report(self):
        from gb_backend.ai.research_evidence import canonical

        facts=[dict(dataset='info',metric='pe',value=str(v),source='yahoo',
                    observed_at=f'2025-01-0{i+1}T12:00:00+05:30',published_day=None,
                    period='2024-12-31',version='a'*64,unit='ratio')
               for i,v in enumerate([10,20,30,40,50,0,-7])]
        # A conflicting collection of the same instant cannot be averaged or
        # resolved by input order, even when a distinct UTC offset is used.
        facts.append(dict(facts[4],observed_at='2025-01-05T06:30:00Z',value='999',version='b'*64))
        report=financial_history([],facts)
        band=report['bands'][0]
        self.assertEqual((band['low'],band['median'],band['high']),('17.50000000','25.00000000','32.50000000'))
        self.assertEqual((band['observations'],band['comparable_observations'],band['positive_observations']),(8,6,4))
        self.assertIsNone(band['reason'])
        self.assertEqual(financial_history([],list(reversed(facts)))['bands'][0],band)
        self.assertEqual(report['evidence_sha256'],canonical({k:v for k,v in report.items() if k!='evidence_sha256'})[1])
        self.assertFalse(report['execution_eligible'])

    def test_financial_asof_cutoff(self):
        from gb_backend.database.financial_facts import financial_cutoff,latest_facts,research_history
        from unittest.mock import MagicMock
        day=date(2025,1,2);scope=financial_cutoff(day)
        self.assertEqual(scope['cutoff'].isoformat(),'2025-01-03T00:00:00+05:30')
        self.assertEqual(financial_cutoff('2025-01-02'),scope)
        for invalid in ('20250102','2025-02-31',datetime(2025,1,2),date(9999,12,31),1):
            with self.assertRaises(ValueError):financial_cutoff(invalid)
        for query in (latest_facts,research_history):
            c=MagicMock();c.execute.return_value.mappings.return_value.all.return_value=[]
            query(c,'fixture',through_day=day)
            statement,params=c.execute.call_args.args
            self.assertEqual(params['through'],day);self.assertEqual(params['cutoff'],scope['cutoff'])
            for term in ('period<=:through','observed_at<:cutoff','published_day<=:through',"dataset='info' AND published_day IS NULL"):
                self.assertIn(term,str(statement))
    def test_explicit_costs_and_verified_fill_scope(self):
        a=dict(side='SELL',quantity=10,reference_price='100',fill_price='99',brokerage='5',charges_pct='1',extra_cost='2')
        from gb_backend.execution.transaction_cost import fill_cost
        r=transaction_cost(a)
        self.assertEqual(Decimal(r['total_cost']),Decimal('26.9'))
        self.assertEqual(Decimal(r['slippage_bps']),100)
        self.assertEqual(set(r['unknown_components']),{'stt','exchange','sebi','stamp','gst'})
        self.assertIsNone(r['actual_fees'])
        with patch('gb_backend.execution.transaction_cost.fill_cost', wraps=fill_cost) as canonical_cost:
            transaction_cost(dict(a,side='BUY'));canonical_cost.assert_called_once()
        source="groww_order_trade_observation"
        chart=dict(run_id='r',execution_mode='live',version=1,marker_source=source,markers_truncated=False,
                   route_binding=dict(execution_account_id="fixture",providers=dict(execution_account_id="groww")),
                   markers=[dict(id='b:f',quantity=10,premium='99',contract_label='CE',time_ms=1000,source=source)],
                   execution_evidence=dict(run_id="r",execution_mode="live",source="live_run_broker_evidence",
                       execution_provider="groww",account_id="fixture",execution_eligible=False,live_orders_enabled=False,
                       markers=[dict(binding_id='b',fill_id='f',side='sell',quantity=10,premium="99",
                                     source=source,timestamp="1970-01-01T00:00:01+00:00")]))
        r=execution_quality(chart,{'b:f':'100'});self.assertEqual(Decimal(r['signed_slippage']),10);self.assertIsNone(r['actual_fees']);self.assertEqual(r['benchmarked_fills'],1)
        with self.assertRaises(ValueError):execution_quality(chart,{'other':'100'})
        chart['marker_source']='unavailable';self.assertEqual(execution_quality(chart,{})['rows'],[])
    def test_exact_matched_close_iv_repricing_and_missing(self):
        from gb_backend.ai.derivative_research import _engine
        engine=_engine()
        b=bundle()
        years=(datetime.fromisoformat(EXP+"T15:30:00+05:30")-
               datetime.fromisoformat(DAY+"T09:16:00+05:30")).total_seconds()/(365*86400)
        price=float(engine.bs_price(100,100,years,.3,"CE",r=.05))
        b["items"]=b["items"][:1]
        b["items"][0]["sample"]=sample([(BASE,price,price,price,price,0,100),
            (BASE+1,200,200,200,200,10,120),(BASE+3,price,price,price,price,10,None)])
        r=historical_research(b,dict(iv_pct="20",rate_pct="5"),engine=engine)
        points=r["series"][0]["points"]
        self.assertAlmostEqual(float(points[0]["implied_volatility_pct"]),30,places=4)
        self.assertEqual(points[0]["iv_state"],"model_implied_from_matched_close")
        self.assertIsNone(points[1]["implied_volatility_pct"])
        self.assertEqual(points[2]["iv_state"],"spot_unavailable")
        self.assertEqual(r["volatility_evidence"]["contracts"][0]["known"],1)
        self.assertFalse(r["volatility_evidence"]["provider_reported"])
        self.assertFalse(r["volatility_evidence"]["execution_eligible"])

    def test_historical_exact_pairs_oi_and_model_accuracy(self):
        r=historical_research(bundle(),dict(iv_pct='20',rate_pct='5'))
        s=r['series'][0];self.assertEqual(s['accuracy']['paired'],2);self.assertEqual(s['points'][1]['oi_delta'],20);self.assertIsNone(s['points'][2]['oi_delta']);self.assertIsNone(s['points'][2]['model_close']);self.assertEqual(r['straddles'][0]['matched'],3);self.assertEqual(Decimal(r['straddles'][0]['points'][0]['observed_straddle']),10);self.assertEqual(r['levels'][0]['support_candidates'][0]['strike'],'100');self.assertFalse(r['observed_tick_ltp_available']);self.assertTrue(r['reversals']);self.assertEqual(r['oi_coverage'][0]['known'],2);self.assertEqual(r['oi_coverage'][0]['consecutive_net_change'],20);self.assertEqual(r['parity_summary'][0]['matched'],2);self.assertFalse(r['parity_summary'][0]['simultaneous_executable_quotes'])
        b=bundle();b['items'].append(b['items'][0]);self.assertRaises(ValueError,historical_research,b,dict(iv_pct='20',rate_pct='5'))
    def test_straddle_without_spot_and_exposure_evidence(self):
        b=bundle(); b['spot']['rows']=b['spot']['rows'][:1]
        b['items'][0]['sample']['rows'][1]=(BASE+1,6,8,5,7,10,120)
        b['items'][1]['sample']['rows'][1]=(BASE+1,3,5,2,4,10,80)
        r=historical_research(b,dict(iv_pct='20',rate_pct='5'))
        pair=r['straddles'][0]; self.assertEqual(pair['matched'],3)
        self.assertEqual(pair['spot_matched'],1)
        p=pair['points'][1]; self.assertEqual(Decimal(p['observed_straddle']),11)
        self.assertEqual(Decimal(p['observed_difference']),3)
        self.assertIsNone(p['spot_close']); self.assertIsNone(p['parity_residual'])
        self.assertIsNone(p['model_straddle']); self.assertEqual(p['parity_state'],'spot_unavailable')
        self.assertEqual(r['parity_summary'][0]['matched'],1)
        self.assertEqual(r['parity_summary'][0]['missing_spot'],2)
        # No spot interpolation, no fabricated quote, and no assumption that
        # open interest implies signed positioning or market-wide exposure.
        m=r['exposure_map']; self.assertFalse(m['market_wide']); self.assertFalse(m['signed_positions_available'])
        rows=m['strikes'][0]['points']; self.assertEqual(rows[1]['call_oi'],120); self.assertEqual(rows[1]['put_oi'],80)
        self.assertEqual(rows[1]['call_volume'],10); self.assertIsNone(rows[2]['call_oi'])
        self.assertIsNone(rows[2]['put_oi']); self.assertEqual(rows[2]['minute'],BASE+3)
        self.assertFalse(r['execution_eligible']); self.assertFalse(r['observed_tick_ltp_available'])
        b['items'][1]['sample']['rows']=b['items'][1]['sample']['rows'][:1]
        r=historical_research(b,dict(iv_pct='20',rate_pct='5'))
        self.assertEqual(r['straddles'][0]['matched'],1)
        self.assertIsNone(r['exposure_map']['strikes'][0]['points'][1]['put_oi'])

    def test_deep_otm_canonical_pricing_tail(self):
        from gb_backend.ai.derivative_research import _engine
        import numpy as np
        eng=_engine()
        strikes=np.array([22000.,24000.,26000.,40000.])
        t=1/365
        ce=eng.bs_price(24000.,strikes,t,.2,'CE',r=.05)
        pe=eng.bs_price(24000.,strikes,t,.2,'PE',r=.05)
        self.assertTrue(np.all(np.isfinite(ce)) and np.all(np.isfinite(pe)))
        self.assertTrue(np.all(ce>=0) and np.all(pe>=0))
        np.testing.assert_allclose(ce-pe,24000.-strikes*np.exp(-.05*t),atol=1e-8)
        self.assertGreater(float(ce[2]),0.)
    def test_catalog_and_parser_fail_closed(self):
        start=datetime(2025,1,2,9,15);end=start+timedelta(minutes=2)
        body={'interval_in_minutes':1,'candles':[[start.isoformat(),5,6,4,5,12,0],[(start+timedelta(minutes=1)).isoformat(),5,6,4,5,12]]}
        r=normalize(body,start,end,segment='FNO',include_oi=True);self.assertEqual(r['rows'][0][6],0);self.assertIsNone(r['rows'][1][6]);self.assertEqual(len(normalize(body,start,end,segment='FNO')['rows'][0]),6)
        body['candles'][0][6]=-1
        with self.assertRaises(ValueError):normalize(body,start,end,segment='FNO',include_oi=True)
        with patch.object(hist,'payload',return_value={'contracts':[CE,PE]}):self.assertEqual(len(hist.contract_list(None,'test','NIFTY',EXP)),2)
        with patch.object(hist,'payload',return_value={'contracts':[CE,CE]}):self.assertRaises(ValueError,hist.contract_list,None,'test','NIFTY',EXP)
        now=datetime(2025,2,1,tzinfo=IST)
        with patch.object(hist,'expiry_list',return_value=[EXP]),patch.object(hist,'contract_list',return_value=[dict(symbol=CE)]),patch.object(hist,'_fetch_verified') as fetch:
            self.assertRaises(ValueError,hist.completed_session,None,'test','NIFTY',EXP,[PE],DAY,now);fetch.assert_not_called()

if __name__=='__main__':unittest.main()


class HistoricalCatalogReceiptTests(unittest.TestCase):
    def test_archive_catalog_receipt_binds_exact_query(self):
        from unittest.mock import patch
        from gb_backend.ai.market_workbench import seal
        from gb_backend.workspace.groww import GrowwMixin
        class Fixture(GrowwMixin):
            def _lab_archived_read(self,token,fn):
                return seal(dict(fn("fixture"),account_id=None,archive_source=True))
        auth=Fixture()
        request={"account_id":None,"underlying":"NIFTY","year":2025,"month":1}
        with patch("gb_backend.database.derivative_reader.lab_expiries",return_value={"underlying":"NIFTY","expiries":["2025-01-23"]}):
            result=auth.lab_historical_expiries("fixture",request)
        self.assertEqual((result["year"],result["month"]),(2025,1))
        request={"account_id":None,"underlying":"NIFTY","expiry":"2025-01-23","prefix":"240","after":100}
        with patch("gb_backend.database.derivative_reader.lab_contracts",return_value={"underlying":"NIFTY","expiry":request["expiry"],"contracts":[],"next":None}):
            result=auth.lab_historical_contracts("fixture",request)
        self.assertEqual((result["prefix"],result["after"]),("240",100))
        self.assertFalse(result["execution_eligible"])

    def test_authorized_catalog_fixture_seals_exact_provider_scope(self):
        from gb_backend.workspace.groww import GrowwMixin
        class Fixture(GrowwMixin):
            def _lab_historical_read(self,token,account_id,reader):
                return dict(reader(None,None,datetime(2025,2,1,tzinfo=IST)),account_id=account_id)
        auth=Fixture()
        base={"account_id":"fixture","underlying":"NIFTY"}
        with patch.object(hist,"expiry_list",return_value=["2025-01-23"]),patch.object(hist,"contract_list",return_value=[]):
            expires=auth.lab_historical_expiries("fixture",dict(base,year=2025,month=1))
            contracts=auth.lab_historical_contracts("fixture",dict(base,expiry="2025-01-23",prefix="240",after=100))
        self.assertEqual((expires["year"],expires["month"],expires["account_id"]),(2025,1,"fixture"))
        self.assertEqual((contracts["prefix"],contracts["after"]),("240",100))
        for r in (expires,contracts):
            self.assertEqual(len(r["evidence_sha256"]),64)
            self.assertFalse(r["live"])
            self.assertFalse(r["execution_eligible"])


class MarketFinancialEvidenceTests(unittest.TestCase):
    def _plan(self):
        isin="INE000A01001"
        return dict(version=1,kind="financial",instruments=[isin],start="2025-03-01",end="2025-03-31",
                    observations=[dict(isin=isin,source="yahoo",dataset="income_stmt",metric="Net Income",
                        period="2025-03-31",published_day=None,observed_at="2025-06-01T12:00:00+00:00",
                        value="1",version="a"*64,unit=None)])

    def test_financial_receipt_digest_does_not_authorize_scope_mismatch(self):
        import contextlib
        from unittest.mock import Mock
        from gb_backend.database import pg_market
        for mutate in (lambda p:p["observations"][0].update(isin="INE000B01002"),
                       lambda p:p["observations"][0].update(period="2025-04-01"),
                       lambda p:p["instruments"].append(p["instruments"][0])):
            p=self._plan()
            mutate(p)
            pool=Mock(service="ingest")
            pool.transaction.return_value=contextlib.nullcontext(Mock())
            with patch.object(pg_market,"q") as query,patch.object(pg_market.financial_facts,"insert_facts") as write:
                query.return_value.scalar.return_value=None
                with self.assertRaisesRegex(ValueError,"financial import scope"):
                    pg_market.apply_plan(pool,p,pg_market.report(p)["sha256"])
            pool.transaction.assert_not_called()
            write.assert_not_called()

    def test_financial_lab_prices_and_facts_share_one_snapshot(self):
        import contextlib
        from unittest.mock import Mock
        from gb_backend.database.pg_market import MarketMixin
        market=MarketMixin()
        market.identity=Mock()
        market.identity.transaction.return_value=contextlib.nullcontext("identity-check")
        market.market_reader=Mock()
        market.market_reader.transaction.return_value=contextlib.nullcontext(Mock())
        market.principal=Mock(return_value={"role":"trader"})
        fixture=dict(exchange="NSE",symbol="FIXTURE",instrument=dict(id="a02d7040-ccba-4554-802e-09025cf3eea5"),
                     bars=[],financial_history=dict(facts=[],truncated=[],per_metric_limit=16))
        market.instrument_research=Mock(return_value=fixture)
        with patch("gb_backend.database.financial_facts.research_history",return_value=fixture["financial_history"]) as second:
            result=market.lab_financial_history("token",dict(member=dict(exchange="NSE",symbol="FIXTURE",weight="1"),
                                                              through_day=DAY))
        self.assertTrue(result["snapshot_atomic"])
        self.assertEqual(result["through_day"],DAY)
        self.assertTrue(market.instrument_research.call_args.kwargs["include_financial_history"])
        market.market_reader.transaction.assert_not_called()
        second.assert_not_called()
        self.assertFalse(market.instrument_research.call_args.kwargs["include_reviewed_actions"])
        self.assertEqual(result["action_history"]["status"],"not_requested")
        self.assertEqual(market.principal.call_count,2)
        market.principal.assert_called_with("identity-check","token")

    def test_reviewed_action_role_downgrade_denied_before_release(self):
        import contextlib
        from unittest.mock import Mock
        from gb_backend.database.pg_market import MarketMixin
        from desk_auth import Denied
        market=MarketMixin();market.identity=Mock()
        market.identity.transaction.return_value=contextlib.nullcontext("identity-check")
        market.principal=Mock(side_effect=[{"role":"owner"},{"role":"trader"}])
        market.instrument_research=Mock(return_value=dict(exchange="NSE",symbol="FIXTURE",instrument={"id":"fixture"},bars=[],
            financial_history=dict(facts=[],truncated=[],per_metric_limit=16),reviewed_actions=dict(status="no_retained_actions")))
        with self.assertRaises(Denied):market.lab_financial_history("token",dict(member=dict(exchange="NSE",symbol="FIXTURE",weight="1"),include_reviewed_actions=True))
        self.assertTrue(market.instrument_research.call_args.kwargs["include_reviewed_actions"])

class DurableExecutionReceiptTests(unittest.TestCase):
    def setUp(self):
        from uuid import uuid4
        from datetime import timedelta
        self.owner,self.run,self.attempt,self.other=(uuid4() for _ in range(4))
        self.base=datetime.fromisoformat("2026-12-10T09:17:00+05:30")
        at=lambda delta:self.base+timedelta(milliseconds=delta)
        self.rows=[dict(attempt_id=self.attempt,symbol="TEST",side="sell",
            reserved_at=at(0),claimed_at=at(25),outcome="acknowledged",outcome_recorded_at=at(270),
            gb_fetch_completed_at=at(400).isoformat(),observation_saved_at=at(470),
            adapter_started_at=at(32),adapter_returned_at=at(88),adapter_elapsed_us=56000,submitted_limit_price="103",
            requested_quantity=5,event_index=2,target_tag="T2",target_quantity=5,
            broker_observation_state="partially_filled",provider_filled_quantity=3,provider_remaining_quantity=2),
            dict(attempt_id=self.other,symbol="OTHER",side="buy",reserved_at=at(0),
                 claimed_at=at(-10),outcome="unknown",outcome_recorded_at=at(20),
                 gb_fetch_completed_at=None,observation_saved_at=None)]
        self.evidence=dict(run_id=str(self.run),execution_mode="live",source="live_run_broker_evidence",
            execution_provider="groww",account_id=str(self.owner),execution_eligible=False,live_orders_enabled=False,
            complete_account_position=False,state="awaiting_reconciliation",recorded_attempts=2,
            dispatch_states={str(self.attempt):"acknowledged",str(self.other):"unknown"},
            pending_bindings=[str(self.attempt),str(self.other)],
            legs=[dict(leg_id=str(uuid4()),remaining_quantity=3,observation_versions={str(self.attempt):1},
                       pending_bindings=[str(self.attempt)]),
                  dict(leg_id=str(uuid4()),remaining_quantity=0,observation_versions={str(self.other):None},
                       pending_bindings=[str(self.other)])],
            markers=[dict(binding_id=str(self.attempt),fill_id="first",side="sell",quantity=2,premium="101",
                          timestamp=at(300).isoformat(),source="groww_order_trade_observation"),
                     dict(binding_id=str(self.attempt),fill_id="last",side="sell",quantity=1,premium="104",
                          timestamp=at(350).isoformat(),source="groww_order_trade_observation")])

    def test_timing_only_uses_exact_owner_scope_and_distinct_clocks(self):
        from unittest.mock import patch
        from gb_backend.workspace.run_diagnostics import read_owner_execution_timing
        with patch("gb_backend.workspace.run_diagnostics.q") as query:
            query.return_value.mappings.return_value.all.return_value=self.rows
            reply=read_owner_execution_timing(None,self.owner,self.run,self.evidence)
            sql=query.call_args.args[1]
            self.assertIn("a.owner_id=:u AND a.run_id=:r",sql)
            self.assertEqual(query.call_args.kwargs,dict(u=self.owner,r=self.run,limit=41))
            self.assertIn("AS submitted_limit_price",sql)
        actual,unconfirmed=reply["attempts"]
        self.assertEqual(actual["gb_reservation_to_claim_ms"],25)
        self.assertEqual(actual["gb_claim_to_outcome_persisted_ms"],245)
        self.assertEqual(actual["provider_first_confirmed_fill_at"],self.evidence["markers"][0]["timestamp"])
        self.assertEqual(actual["provider_last_confirmed_fill_at"],self.evidence["markers"][1]["timestamp"])
        self.assertEqual(actual["gb_latest_fetch_completed_at"],self.rows[0]["gb_fetch_completed_at"])
        self.assertEqual((actual["confirmed_fill_quantity"],actual["confirmed_fill_vwap"]),(3,"102"))
        self.assertIsNone(unconfirmed["confirmed_fill_quantity"])
        self.assertIsNone(unconfirmed["provider_first_confirmed_fill_at"])
        self.assertIsNone(unconfirmed["gb_reservation_to_claim_ms"])
        self.assertEqual(actual["transport_roundtrip_ms"],"56.000")
        self.assertEqual(actual["largest_measured_segment"],"broker_adapter_roundtrip")
        self.assertEqual(actual["submitted_limit_price"],"103")
        self.assertIsNone(actual["comparable_decision_quote"])
        self.assertIsNone(unconfirmed["transport_roundtrip_ms"])
        self.assertIsNone(unconfirmed["largest_measured_segment"])
        self.assertIsNone(actual["market_wait_ms"])
        self.assertIsNone(actual["measured_slippage"])
        self.assertEqual(actual["measured_slippage_state"],"decision_quote_not_persisted")
        lifecycle=actual["lifecycle"]
        self.assertEqual((lifecycle["phase"],lifecycle["transport_state"],lifecycle["broker_state"]),
                         ("exit","acknowledged","partially_filled"))
        self.assertEqual((lifecycle["requested_quantity"],lifecycle["provider_filled_quantity"],
                          lifecycle["provider_remaining_quantity"]),(5,3,2))
        self.assertEqual((lifecycle["target_tag"],lifecycle["target_plan_quantity"]),("T2",5))
        self.assertEqual(unconfirmed["lifecycle"]["transport_state"],"outcome_unknown")
        self.assertEqual(unconfirmed["lifecycle"]["broker_state"],"not_observed")
        self.assertEqual(unconfirmed["lifecycle"]["transport_failure_reason_state"],"not_recorded")
        self.assertEqual(reply["decision_review"]["state"],"not_recorded")
        self.assertEqual(reply["confirmed_fill_source"],"groww_order_trade_observation")
        self.assertEqual(reply["run_uncertainty"]["unobserved_attempts"],1)
        self.assertEqual(reply["run_uncertainty"]["pending_observed_attempts"],1)
        self.assertFalse(reply["execution_eligible"])

    def test_existing_owner_report_seals_timing_separate_from_manual_benchmark(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from gb_backend.workspace.trading import TradingMixin
        from gb_backend.ai.market_workbench import seal
        marker=self.evidence["markers"][0]
        marker_id=marker["binding_id"]+":"+marker["fill_id"]
        chart=dict(run_id=str(self.run),execution_mode="live",version=1,
            marker_source="groww_order_trade_observation",markers_truncated=False,
            route_binding=dict(execution_account_id=str(self.owner),providers=dict(execution_account_id="groww")),
            markers=[dict(id=f["binding_id"]+":"+f["fill_id"],quantity=f["quantity"],premium=f["premium"],
                          contract_label="TEST",time_ms=int(datetime.fromisoformat(f["timestamp"]).timestamp()*1000),
                          source=f["source"]) for f in self.evidence["markers"]],execution_evidence=self.evidence,
            server_review=dict(state="last_review_recorded",reviewed_at=self.base.isoformat(),
                               decision_state="awaiting_entry_signal",candidate_count=0))
        connection=object()
        host=SimpleNamespace(workspace=lambda _:nullcontext((connection,self.owner)))
        with patch("pg_paper_checkpoints.read_chart",return_value=chart) as read, \
                patch("gb_backend.workspace.run_diagnostics.q") as query:
            query.return_value.mappings.return_value.all.return_value=self.rows
            result=TradingMixin.lab_execution_quality(host,"fixture",{
                "run_id":str(self.run),"reference_prices":{marker_id:"103"}})
            read.assert_called_once_with(connection,self.owner,self.run)
            self.assertIs(query.call_args.args[0],connection)
        self.assertEqual(result["rows"][0]["reference_source"],"user_authored")
        self.assertEqual(Decimal(result["rows"][0]["slippage"]),4)
        self.assertIsNone(result["timing_receipt"]["attempts"][0]["measured_slippage"])
        self.assertEqual(result["timing_receipt"]["decision_review"]["classification"],"no_entry_candidate")
        self.assertEqual(result["timing_receipt"]["decision_review"]["condition_results_state"],"not_recorded")
        sha=result.pop("evidence_sha256")
        self.assertEqual(seal(result)["evidence_sha256"],sha)

    def test_unrecognized_and_stale_review_never_release_raw_reason_or_operands(self):
        from gb_backend.workspace.run_diagnostics import execution_review_projection
        raw=dict(state="last_review_recorded",reviewed_at=self.base.isoformat(),decision_state="private_backend_text",
                 candidate_count=3,computed_operands=["secret"],broker_message="raw")
        result=execution_review_projection(raw)
        self.assertEqual(result["classification"],"unclassified")
        self.assertIsNone(result["decision_code"])
        self.assertNotIn("secret",str(result))
        self.assertNotIn("raw",str(result))
        stale=execution_review_projection(dict(raw,state="evidence_changed",decision_state="candidate_ready"))
        self.assertEqual(stale["state"],"evidence_changed")
        self.assertIsNone(stale["decision_code"])
        self.assertIsNone(stale["candidate_count"])

    def test_kotak_owner_quality_uses_exact_confirmed_provider_despite_legacy_chart_label(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from copy import deepcopy
        from gb_backend.workspace.trading import TradingMixin
        from desk_auth import Denied
        evidence=deepcopy(self.evidence)
        evidence["execution_provider"]="kotak"
        for fill in evidence["markers"]:fill["source"]="kotak_order_trade_observation"
        chart=dict(run_id=str(self.run),execution_mode="live",version=1,
            marker_source="groww_order_trade_observation",markers_truncated=False,
            route_binding=dict(execution_account_id=str(self.owner),providers=dict(execution_account_id="kotak")),
            markers=[dict(id=f["binding_id"]+":"+f["fill_id"],quantity=f["quantity"],premium=f["premium"],
                          contract_label="TEST",time_ms=int(datetime.fromisoformat(f["timestamp"]).timestamp()*1000),
                          source=f["source"]) for f in evidence["markers"]],execution_evidence=evidence)
        connection=object()
        host=SimpleNamespace(workspace=lambda token:nullcontext((connection,self.owner if token=="owner" else self.other)))
        def retained(conn,who,rid):
            if (conn,who,rid)!=(connection,self.owner,self.run):raise Denied("not_found")
            return chart
        with patch("pg_paper_checkpoints.read_chart",side_effect=retained),patch("gb_backend.workspace.run_diagnostics.q") as query:
            query.return_value.mappings.return_value.all.return_value=self.rows
            with self.assertRaisesRegex(Denied,"not_found"):
                TradingMixin.lab_execution_quality(host,"stranger",{"run_id":str(self.run),"reference_prices":{}})
            query.assert_not_called()
            result=TradingMixin.lab_execution_quality(host,"owner",{"run_id":str(self.run),"reference_prices":{}})
            self.assertEqual(query.call_args.kwargs["u"],self.owner)
        self.assertEqual(result["source"],"kotak_order_trade_observation")
        self.assertTrue(all(row["source"]=="kotak_order_trade_observation" for row in result["rows"]))
        timing=result["timing_receipt"]
        self.assertEqual(timing["execution_provider"],"kotak")
        self.assertEqual(timing["confirmed_fill_source"],"kotak_order_trade_observation")
        self.assertEqual((timing["attempts"][0]["confirmed_fill_quantity"],timing["attempts"][0]["confirmed_fill_vwap"]),(3,"102"))
        self.assertEqual(timing["attempts"][0]["provider_first_confirmed_fill_at"],evidence["markers"][0]["timestamp"])
        self.assertFalse(timing["execution_eligible"] or timing["run_uncertainty"]["recovery_authority"])
        for mutate in (lambda c:c["route_binding"]["providers"].update(execution_account_id="groww"),
                       lambda c:c["markers"][0].update(source="groww_order_trade_observation"),
                       lambda c:c["execution_evidence"]["markers"][0].update(source="paper_model_ledger"),
                       lambda c:c["markers"][0].update(quantity=999),
                       lambda c:c["markers"].pop()):
            disputed=deepcopy(chart);mutate(disputed)
            with self.assertRaises(ValueError):execution_quality(disputed,{})

    def test_wrong_provider_fill_never_contributes_to_timing(self):
        from copy import deepcopy
        from unittest.mock import patch
        from gb_backend.workspace.run_diagnostics import read_owner_execution_timing
        disputed=deepcopy(self.evidence)
        disputed["markers"].append(dict(disputed["markers"][0],source="paper_model_ledger",fill_id="model"))
        with patch("gb_backend.workspace.run_diagnostics.q") as query:
            query.return_value.mappings.return_value.all.return_value=self.rows
            result=read_owner_execution_timing(None,self.owner,self.run,disputed)
            self.assertIsNone(result["confirmed_fill_source"])
            self.assertEqual(result["confirmed_fill_source_state"],"source_mismatch_or_unavailable")
            self.assertTrue(all(x["confirmed_fill_quantity"] is None for x in result["attempts"]))

    def test_whole_retained_ledger_summary_not_limited_to_recent_timing_page(self):
        from uuid import uuid4
        from copy import deepcopy
        from gb_backend.execution.retained_run_evidence import run_uncertainty
        evidence=deepcopy(self.evidence)
        # 41 attempts plus the existing two: old pending orders omitted from
        # a newest-40 timing page still belong to the complete run summary.
        extra=[str(uuid4()) for _ in range(41)]
        evidence["recorded_attempts"]+=len(extra)
        for i,bid in enumerate(extra):
            evidence["dispatch_states"][bid]="unknown" if i%2==0 else "not_claimed"
            evidence["legs"][1]["observation_versions"][bid]=2 if i<40 else None
        evidence["pending_bindings"].append(extra[-1])
        evidence["legs"][1]["pending_bindings"].append(extra[-1])
        evidence["cancel_states"]={str(self.attempt):dict(state="unknown",execution_eligible=False,live_orders_enabled=False)}
        result=run_uncertainty(evidence,self.run)
        self.assertEqual(result["recorded_attempts"],43)
        self.assertEqual((result["unobserved_attempts"],result["pending_observed_attempts"],result["terminal_observed_attempts"]),(2,1,40))
        self.assertEqual(result["transport_unknown_with_terminal_observation"],20)
        self.assertEqual(result["pending_cancel_receipts"],1)
        self.assertEqual(result["observed_open_legs"],1)
        self.assertEqual(result["state"],"retained_run_review_required")
        self.assertFalse(result["account_position_verified"] or result["retry_authority"])
        self.assertNotIn(extra[-1],str(result))
        for mutate in (lambda e:e.update(recorded_attempts=True),
                       lambda e:e["pending_bindings"].pop(),
                       lambda e:e["legs"][0]["observation_versions"].clear(),
                       lambda e:e["cancel_states"][str(self.attempt)].update(state="cancelled_confirmed"),
                       lambda e:e.update(complete_account_position=True)):
            malformed=deepcopy(evidence);mutate(malformed)
            out=run_uncertainty(malformed,self.run)
            self.assertEqual(out["state"],"unavailable")
            self.assertFalse(out["recovery_authority"] or out["retry_authority"])

    def review_partition_fixture(self):
        from copy import deepcopy
        from uuid import uuid4
        evidence=deepcopy(self.evidence)
        extra=[str(uuid4()) for _ in range(41)]
        evidence["recorded_attempts"]+=len(extra)
        for i,bid in enumerate(extra):
            evidence["dispatch_states"][bid]="unknown" if i%2==0 else "not_claimed"
            evidence["legs"][1]["observation_versions"][bid]=2 if i<40 else None
        evidence["pending_bindings"].append(extra[-1])
        evidence["legs"][1]["pending_bindings"].append(extra[-1])
        def cancel(state):
            return dict(state=state,execution_eligible=False,live_orders_enabled=False)
        evidence["cancel_states"]={str(self.attempt):cancel("acknowledged"),str(self.other):cancel("unknown"),
                                   extra[1]:cancel("cancelled_confirmed")}
        return evidence,extra

    def test_distinct_retained_binding_review_partition_does_not_double_count_overlap(self):
        from gb_backend.execution.retained_run_evidence import run_uncertainty
        evidence,extra=self.review_partition_fixture()
        summary=run_uncertainty(evidence,self.run);p=summary["binding_review_partition"]
        self.assertEqual(p["classified_bindings"],43)
        self.assertEqual(p["distinct_review_bindings"],23)
        self.assertEqual(p["multiple_reason_bindings"],3)
        self.assertEqual(p["no_listed_reason_bindings"],20)
        self.assertEqual(p["reason_counts"],dict(unknown_dispatch=22,unobserved=2,pending_observed=1,pending_cancel=2))
        self.assertEqual(p["cells"]["unknown"]["terminal_observed"]["no_receipt"],20)
        self.assertEqual(p["cells"]["unknown"]["unobserved"]["pending_receipt"],1)
        self.assertEqual(p["cells"]["acknowledged"]["pending_observed"]["pending_receipt"],1)
        self.assertEqual(p["cells"]["not_claimed"]["terminal_observed"]["terminal_receipt"],1)
        self.assertEqual(summary["observed_open_legs"],1)
        self.assertEqual(sum(n for d in p["cells"].values() for o in d.values() for n in o.values()),43)
        self.assertFalse(any(p[k] for k in ("account_position_verified","fresh_broker_verification",
                                           "recovery_authority","retry_authority","execution_eligible","live_orders_enabled")))
        self.assertNotIn(extra[0],str(p))
        evidence["cancel_states"][str(self.other)]["state"]="cancelled_confirmed"
        invalid=run_uncertainty(evidence,self.run)
        self.assertEqual(invalid["state"],"unavailable");self.assertIsNone(invalid["binding_review_partition"])

    def test_actual_recovery_review_renderer_checks_distinct_partition_and_has_no_controls(self):
        import json,shutil,subprocess
        from gb_backend.execution.retained_run_evidence import run_uncertainty
        from gb_backend.web.desk.lab_market_workbench import JS
        if not shutil.which("node"):self.skipTest("Node required")
        evidence,_=self.review_partition_fixture()
        summary=run_uncertainty(evidence,self.run)
        code=JS[JS.index("function dockExecutionTiming("):JS.index("function dockCost(")]
        script=r"""
const assert=require('node:assert/strict');
const node=(tag,text)=>({tag,text,children:[],append(...x){this.children.push(...x);}});
const dockExecutionDecisionReview=()=>{};
const labTable=(out,headers,rows)=>out.append(node('table',JSON.stringify({headers,rows})));
"""+code+"\nconst summary="+json.dumps(summary,allow_nan=False)+";\n"+r"""
const render=u=>{const out=node('div','');dockExecutionTiming(out,{method:'Retained evidence',attempts:[],run_uncertainty:u});return JSON.stringify(out);};
const shown=render(summary);
assert.match(shown,/23 distinct retained bindings/);
assert.match(shown,/3 with multiple reasons/);
assert.match(shown,/20 with none of these reasons/);
assert.match(shown,/Open legs remain separate/);assert.match(shown,/Unknown dispatch with terminal observation 20/);
assert.match(shown,/No current account-position verification, recovery or retry authority/);
assert.doesNotMatch(shown,/"tag":"button"/);
assert.match(shown,/Terminal cancel receipt/);
for(const alter of [
 u=>u.binding_review_partition.distinct_review_bindings++,
 u=>u.binding_review_partition.multiple_reason_bindings++,
 u=>u.binding_review_partition.cells.unknown.unobserved.pending_receipt++,
 u=>u.binding_review_partition.cells.unknown.unobserved.no_receipt='1',
 u=>u.binding_review_partition.cells.unknown.unobserved.terminal_receipt=1,
 u=>u.binding_review_partition.reason_counts.pending_cancel++,
 u=>u.binding_review_partition.recovery_authority=true,
 u=>u.fresh_broker_verification=true,
 u=>u.unobserved_by_dispatch.unknown++,
 u=>u.transport_unknown_with_terminal_observation++,
 u=>u.cancel_counts.unknown++
]){
 const bad=structuredClone(summary);alter(bad);const rendered=render(bad);
 assert.match(rendered,/Distinct binding review partition unavailable/);
 assert.doesNotMatch(rendered,/23 distinct retained bindings/);
 assert.doesNotMatch(rendered,/"tag":"button"/);
}
"""
        proc=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_execution_report_renders_full_retained_summary_without_retry_control(self):
        import shutil,subprocess
        from gb_backend.web.desk.lab_market_workbench import JS
        if not shutil.which("node"):self.skipTest("Node required")
        code=JS[JS.index("function dockExecutionTiming("):JS.index("function dockCost(")]
        script=r"""
const assert=require('node:assert/strict');
const node=(tag,text)=>({tag,text,children:[],append(...x){this.children.push(...x);}});
const out=node('div','');
const dockExecutionDecisionReview=()=>{};
"""+code+r"""
dockExecutionTiming(out,{method:'Retained evidence',attempts:[],confirmed_fill_source_state:'source_mismatch_or_unavailable',
 run_uncertainty:{state:'retained_run_review_required',recorded_attempts:43,unobserved_attempts:2,
 pending_observed_attempts:1,terminal_observed_attempts:40,dispatch_counts:{unknown:22},
 transport_unknown_with_terminal_observation:20,pending_cancel_receipts:1,observed_open_legs:1}});
const rendered=JSON.stringify(out);
assert.match(rendered,/43 attempts/);assert.match(rendered,/Unknown dispatch 22/);
assert.match(rendered,/terminal observation 20/);assert.match(rendered,/Observed open legs 1/);
assert.match(rendered,/No current account-position verification, recovery or retry authority/);
assert.match(rendered,/retained source mismatch/);assert.doesNotMatch(rendered,/"tag":"button"/);
"""
        proc=subprocess.run(["node"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(proc.returncode,0,proc.stderr)

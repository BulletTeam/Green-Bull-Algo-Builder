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
        chart=dict(run_id='r',execution_mode='live',version=1,marker_source='groww_order_trade_observation',markers_truncated=False,markers=[dict(id='b:f',quantity=10,premium='99',contract_label='CE',time_ms=1000,source='broker')],execution_evidence=dict(markers=[dict(binding_id='b',fill_id='f',side='sell')]))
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
            adapter_started_at=at(32),adapter_returned_at=at(88),adapter_elapsed_us=56000,submitted_limit_price="103"),
            dict(attempt_id=self.other,symbol="OTHER",side="buy",reserved_at=at(0),
                 claimed_at=at(-10),outcome="unknown",outcome_recorded_at=at(20),
                 gb_fetch_completed_at=None,observation_saved_at=None)]
        self.evidence=dict(run_id=str(self.run),execution_mode="live",source="live_run_broker_evidence",
            markers=[dict(binding_id=str(self.attempt),fill_id="first",side="sell",quantity=2,premium="101",
                          timestamp=at(300).isoformat(),source="groww_order_trade_observation"),
                     dict(binding_id=str(self.attempt),fill_id="last",side="sell",quantity=1,premium="104",
                          timestamp=at(350).isoformat(),source="groww_order_trade_observation"),
                     dict(binding_id=str(self.other),fill_id="model",side="buy",quantity=20,premium="5",
                          timestamp=at(200).isoformat(),source="paper_model_ledger")])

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
            marker_source="groww_order_trade_observation",markers_truncated=False,markers=[
                dict(id=marker_id,quantity=2,premium="101",contract_label="TEST",time_ms=1000,
                     source="groww_order_trade_observation")],execution_evidence=self.evidence)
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
        sha=result.pop("evidence_sha256")
        self.assertEqual(seal(result)["evidence_sha256"],sha)

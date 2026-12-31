"""Explicit historical Advisor boundary; deterministic synthetic archive only."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import date,timedelta
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as engine
from gb_backend.database import builder_history as history,private_upstox_backtest as private
from gb_backend.database.derivative_plans import wall_timestamp
from gb_backend.workspace.trading import TradingMixin
from gb_backend.strategy import revision_review
from desk_auth import Denied


class ManagedAdvisorTests(unittest.TestCase):
    def setUp(self):
        first=date(2025,10,1);days=[first+timedelta(days=i) for i in range(30) if (first+timedelta(days=i)).weekday()<5]
        self.days=[d.isoformat() for d in days];expiry=(days[-1]+timedelta(days=7)).isoformat()
        spot=[];options=[]
        for index,d in enumerate(self.days):
            minute=engine.day_int(d)*1440+555;ts,_=wall_timestamp(minute)
            base=49+index%3
            for i in range(375):
                spot.append(dict(minute=minute+i,open="100",high="101",low="99",close="100",volume=100))
                # Known recurring synthetic movement; no order/fill or actual market data.
                px=base+10 if i%6==3 else base-5 if i%6==5 else base
                options.append(dict(series_id="a"*64,ts=ts+i*60,trade_day=d,open=str(px),high=str(px+1),
                    low=str(px-1),close=str(px),volume=1000,oi=1000,volume_zero_ambiguous=False,oi_zero_ambiguous=False))
        scope=dict(instrument="N50",first=self.days[0],last=self.days[-1],spot_source="legacy_gb_spot",option_archive="upstox_option")
        contracts=[dict(series_id="a"*64,expiry=expiry,option_type="CE",strike="100",lot_size=5)]
        self.data,self.receipt=history._dataset_receipt(scope,spot,contracts,options,reviewed_open_dates=self.days)
        raw=dict(general=dict(chart="spot",tf=1,win_from="09:16",win_to="09:32",sqoff="09:35",max_dte=45,
                    delay=0,slip=0,brokerage=0,charges_pct=0,max_trades=3,split=70,fresh=False),
                 cases=[dict(name="Selected",trigger="cond",entry=[engine.slot("close","above","number",99)],
                             time_stop=3,exit=[],strike=dict(mode="fixed",fixed=100),sl=dict(mode="pct",val=80),tp=dict(mode="pts",val=20)),
                        dict(name="Unselected",on=False)])
        with patch.object(engine,"BASE_TF",1):
            self.saved=dict(strategy_id="s",snapshot_hash="a"*64,instrument="N50",settings=engine.norm_settings(raw))
        self.scope={k:scope[k] for k in ("instrument","first","last")}

    def direct(self,saved=None,receipt=None):
        with patch.object(history,"_automatic_history",return_value=(self.data,receipt or self.receipt)) as source:
            before=deepcopy(saved or self.saved)
            result=history.run_saved_backtest(None,saved or self.saved,self.scope,today=date(2025,12,1),advisor_case=0)
            self.assertEqual(saved or self.saved,before)
            source.assert_called_once()
        return result

    def test_actual_archive_advisor_and_no_mutation(self):
        result=self.direct()
        self.assertEqual(result["state"],"completed",result)
        self.assertEqual(result["dataset"]["dataset_sha256"],self.receipt["dataset_sha256"])
        self.assertEqual((result["sample"]["total_trades"],result["sample"]["train_trades"]),(66,45))
        self.assertEqual(tuple(result["advisor"]["base"]["all"][k] for k in ("n","net","dd")),(66,-550,-575))
        self.assertTrue(all(tuple(p["pack"]["all"][k] for k in ("n","net","dd"))==(44,2214,0) for p in result["advisor"]["profiles"]))
        self.assertEqual(result["advisor"]["analysis_scope"]["case_index"],0)
        self.assertEqual({p["key"] for p in result["advisor"]["profiles"]},{"safe","bal","agg"})
        self.assertFalse(result["assistant"]["llm_used"])
        self.assertFalse(result["execution_eligible"]);self.assertFalse(result["live_orders_enabled"])
        self.assertNotIn("secs",result["advisor"])

    def test_insufficient_custom_and_missing_data_abstain(self):
        saved=deepcopy(self.saved);saved["settings"]["general"]["max_trades"]=1
        result=self.direct(saved)
        self.assertEqual(result["reason"],"advisor_insufficient_total_trades",result)
        self.assertIsNone(result["advisor"])
        saved=deepcopy(self.saved);saved["settings"]["cases"][0]["entry"][0]["left_formula"]="close + 1"
        self.assertEqual(self.direct(saved)["reason"],"custom_formula_advisor_unsupported")
        with patch.object(history,"_automatic_history",return_value=(None,{"state":"history_unavailable"})):
            result=history.run_saved_backtest(None,self.saved,self.scope,today=date(2025,12,1),advisor_case=0)
            self.assertEqual(result["reason"],"history_unavailable");self.assertIsNone(result["advisor"])

    def test_owner_scope_before_reads_and_revalidate(self):
        class FakeWorkspace(TradingMixin):
            market_reader=object()
            @contextmanager
            def workspace(self,token):
                yield object(),token
        auth=FakeWorkspace();body=dict(strategy_id="s",snapshot_hash="a"*64,days=1,coverage_token="c"*64,
            archive_source="existing_archive",case_index=0,archive_end=self.days[-1])
        def owned(_c,owner,sid,digest):
            if (owner,sid,digest)!=("owner","s","a"*64):raise Denied("not_found")
            return self.saved
        coverage=dict(state="verified",max_days=1,coverage_token="c"*64,covered_dates=[self.days[-1]],through_date=self.days[-1])
        with patch.object(revision_review,"owned_revision",side_effect=owned) as selected, \
             patch.object(history,"saved_backtest_availability",return_value=coverage) as availability, \
             patch.object(history,"run_saved_backtest",return_value=dict(state="unavailable",advisor=None)) as run, \
             patch.object(private,"route",side_effect=AssertionError("No broker route on existing archive")):
            with self.assertRaises(Denied):auth.advisor_saved_strategy("foreign",body)
            with self.assertRaises(Denied):auth.advisor_saved_strategy("owner",dict(body,snapshot_hash="f"*64))
            with self.assertRaises(Denied):auth.advisor_saved_strategy("owner",dict(body,case_index=1))
            with self.assertRaises(ValueError):auth.advisor_saved_strategy("owner",dict(body,case_index=True))
            availability.assert_not_called();run.assert_not_called()
            with self.assertRaises(Denied):auth.advisor_saved_strategy("owner",dict(body,coverage_token="d"*64))
            with self.assertRaises(Denied):auth.advisor_saved_strategy("owner",dict(body,days=2))
            run.assert_not_called()
            result=auth.advisor_saved_strategy("owner",body)
            self.assertEqual((result["archive_source"],result["archive_end"],result["days"]),("existing_archive",self.days[-1],1))
            run.assert_called_once_with(auth.market_reader,self.saved,dict(instrument="N50",first=self.days[-1],last=self.days[-1]),advisor_case=0)
            self.assertEqual(selected.call_args_list[-1].args[1],"owner")
            selected.side_effect=[self.saved,Denied("not_found")]
            with self.assertRaises(Denied):auth.advisor_saved_strategy("owner",body)


if __name__=="__main__":unittest.main()

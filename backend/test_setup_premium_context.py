from datetime import date,datetime,timedelta
from copy import deepcopy
from unittest import TestCase
from gb_backend.database.derivative_identity import upstox_option_identity
from gb_backend.strategy.setup_scan import engine_module,scan
from gb_backend.strategy.setup_premium_context import scan_premium_context
from gb_backend.ai.scan_receipts import seal_page


class ExactPremiumContextTests(TestCase):
    def setUp(self):
        self.engine=engine_module();self.first=date(2025,10,1);self.second=self.first+timedelta(days=1)
        self.settings=self.engine.default_settings()
        self.settings["general"].update(chart="prem",tf=5,fresh=False,win_from="09:20",win_to="09:30")
        case=self.engine.default_case()
        case.update(exp="selected",expiry_date="2025-10-03",strike={"mode":"fixed","fixed":26000},
                    entry=[self.engine.slot("close","above","pdh"),self.engine.slot("rsi","above","number",50)])
        self.settings["cases"]=[case]
        self.saved=dict(strategy_id="exact",snapshot_hash="a"*64,instrument="N50",settings=self.settings)
        self.identity=upstox_option_identity("NSE_FO|101|03-10-2025","N50","2025-10-03",26000,"CE",1,65,"FIXTURE CE")
        self.dataset=dict(scope=dict(instrument="N50",spot_source="legacy_gb_spot",option_archive="upstox_option",
            first=self.first.isoformat(),last=self.second.isoformat()),spot=[],contracts=[self.identity],options=[],option_calendar={})
        for day,price in ((self.first,25),(self.second,35)):
            start=int(datetime.fromisoformat(day.isoformat()+"T09:15:00+05:30").timestamp())
            self.dataset["options"].extend(dict(series_id=self.identity["series_id"],ts=start+i*60,trade_day=day.isoformat(),
                    open=str(price),high=str(price+1),low=str(price-1),close=str(price),volume=10,
                    volume_zero_ambiguous=False,revision_epoch=0,batch_digest="b"*64) for i in range(375))
            self.dataset["option_calendar"][day.isoformat()]=dict(segment="NSE_FNO",trade_day=day.isoformat(),status="open",
                spans=[[555,930]],evidence_digest="c"*64,batch_digest="d"*64)

    def evaluate(self,data=None):
        return scan_premium_context(self.saved,data if data is not None else self.dataset,self.first,self.second,self.second,engine=self.engine)

    def test_old_missing_recursive_new_exact_premium_prefix(self):
        # The old session-local path cannot reconstruct recursive/prior-day
        # conditions. No associated spot data is required for the premium math.
        old=scan(self.saved,[],self.first,self.second,engine=self.engine,contract_data=self.dataset)
        self.assertEqual(old["days"][1]["cases"][0]["state"],"condition_source_or_operator_unavailable")
        r=self.evaluate();self.assertEqual(r,seal_page(r))
        self.assertEqual(r["scope"],"premium_retained_context_entry_conditions")
        self.assertEqual(r["premium_contract"]["series_id"],self.identity["series_id"])
        self.assertEqual(r["associated_spot_observations"],0)
        c=r["days"][0]["cases"][0]
        self.assertEqual(c["matches"],3)
        self.assertEqual(c["state"],"premium_condition_matches")
        sample=c["samples"][0]
        self.assertEqual(sample["conditions"][0]["right"],"26.0")
        self.assertEqual(sample["retained_contract_close"],dict(series_id=self.identity["series_id"],close="35",batch_digest="b"*64))
        self.assertFalse(r["provider_verified"] or r["execution_eligible"] or r["acquisition_cutoff_verified"])

    def test_missing_prefix_and_unknown_reviewed_fno_never_bridge(self):
        missing=deepcopy(self.dataset);missing["options"].pop(0)
        r=self.evaluate(missing)
        self.assertEqual(r["days"][0]["cases"][0]["state"],"prior_context_gap")
        unknown=deepcopy(self.dataset);unknown["option_calendar"][self.first.isoformat()].update(status="unknown",spans=None,evidence_digest=None,batch_digest=None)
        r=self.evaluate(unknown)
        self.assertEqual(r["context_days"][0]["state"],"reviewed_derivative_session_unavailable")
        self.assertEqual(r["days"][0]["cases"][0]["matches"],0)
        wrong=deepcopy(self.dataset);wrong["option_calendar"][self.first.isoformat()]["segment"]="NSE_EQ"
        with self.assertRaisesRegex(ValueError,"segment mismatch"):self.evaluate(wrong)

    def test_dynamic_multi_contract_and_wrong_source_rejected(self):
        with self.assertRaisesRegex(ValueError,"scope mismatch"):scan_premium_context(self.saved,self.dataset,self.first,self.second,self.second,spot_source="upstox_spot")
        self.settings["cases"][0]["strike"]["mode"]="offset"
        with self.assertRaisesRegex(ValueError,"fixed strike"):self.evaluate()
        self.settings["cases"][0]["strike"]={"mode":"fixed","fixed":26000}
        self.settings["cases"].append(deepcopy(self.settings["cases"][0]))
        with self.assertRaisesRegex(ValueError,"one enabled"):self.evaluate()

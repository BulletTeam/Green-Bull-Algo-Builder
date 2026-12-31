from unittest import TestCase
from datetime import date,timedelta
from decimal import Decimal as D,localcontext
from uuid import uuid4
from copy import deepcopy
from gb_backend.ai.portfolio_scenario_risk import pinned_portfolio_risk,modeled_turnover
from gb_backend.ai.research_artifacts import board
from gb_backend.ai.research_evidence import canonical

def receipt(symbol,isin,returns,skip=()):
    rows=[];p=D(100)
    # A synthetic saved archive is acquired after its entire observation window.
    # Longer fixtures must not claim a February acquisition for March rows.
    acquired=(date(2025,1,1)+timedelta(days=len(returns)+1)).isoformat()+"T00:00:00Z"
    with localcontext() as ctx:
        ctx.prec=40
        for i,r in enumerate([0,*returns]):
            p*=1+D(r)/100
            if i in skip:continue
            value=format(p,".20f")
            rows.append(dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                open=value,high=value,low=value,close=value,volume="100",fetched_at=acquired))
    report=dict(exchange="NSE",symbol=symbol,source="stored_yahoo_daily",timeframe="daily",bars=rows,
                as_of=rows[-1]["day"],instrument=dict(id=str(uuid4()),isin=isin),live=False,execution_eligible=False)
    return dict(private=True,report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report)
def ref(r):
    return dict(report_id=r["report_id"],report_sha256=r["evidence_sha256"],exchange=r["report"]["exchange"],symbol=r["report"]["symbol"])

class PortfolioScenarioTests(TestCase):
    def setUp(self):
        returns=[1,-2,3,-1]*5
        self.a=receipt("ABC","INE000A01001",returns)
        self.b=receipt("XYZ","INE000B01002",[-r for r in returns],skip={5})
        self.members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("ABC","XYZ")]
        self.scope=dict(start="2025-01-01",end="2025-01-21",reports=[ref(self.a),ref(self.b)],correlation_stress_pct=100)
        self.inputs=dict(member_weights={"NSE:ABC":75,"NSE:XYZ":25},member_shocks={"NSE:ABC":-10,"NSE:XYZ":10})
        self.by={r["report_id"]:r for r in (self.a,self.b)}
    def test_covariance_uses_only_common_endpoint_cohort_and_stress(self):
        result=pinned_portfolio_risk(self.members,self.inputs,self.scope,self.by.__getitem__)
        self.assertEqual(result["common_intervals"],18)
        self.assertEqual(result["state"],"observed_common_intervals")
        pair=next(r for r in result["matrix"] if r["left"]=="NSE:ABC" and r["right"]=="NSE:XYZ")
        self.assertEqual(pair["correlation"],"-1.00000000")
        self.assertEqual(pair["stressed_correlation"],"1.00000000")
        self.assertLess(D(result["baseline_interval_std_pct"]),D(result["target_interval_std_pct"]))
        self.assertLess(D(result["target_interval_std_pct"]),D(result["stressed_target_interval_std_pct"]))
        self.assertFalse(any(x["start"]=="2025-01-05" or x["end"]=="2025-01-06" for x in result["intervals"]))
        for obs in result["intervals"]:
            for k,source in (("NSE:ABC",self.a),("NSE:XYZ",self.b)):
                rows={r["day"]:r for r in source["report"]["bars"]}
                for r in obs["exact_endpoint_rows"][k]:self.assertEqual(r["source_row_sha256"],canonical(rows[r["day"]])[1])
        self.assertEqual(result["evidence_sha256"],canonical({k:v for k,v in result.items() if k!="evidence_sha256"})[1])
        self.assertEqual(result,pinned_portfolio_risk(self.members,self.inputs,self.scope,self.by.__getitem__))
    def test_turnover_cost_and_full_board_version(self):
        e,net=modeled_turnover(self.members,self.inputs,0,20)
        self.assertEqual(e["one_way_turnover_pct"],"25.00000000")
        self.assertEqual(e["assumed_cost_return_pp"],"0.05000000")
        self.assertEqual(net,D("-5.05"))
        branch=dict(name="Exact risk",assumptions=dict(spot_shift_pct=0,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0,
                    portfolio_inputs=dict(self.inputs,risk_scope=self.scope,rebalance_cost_bps=20)),shocks={})
        result=board("portfolio",self.members,None,[branch],load_receipt=self.by.__getitem__)["branches"][0]
        r=result["result"];self.assertEqual(r["after_return_pct"],-5.05)
        self.assertEqual(r["portfolio_risk"]["state"],"observed_common_intervals")
        self.assertEqual(r["rebalance_evidence"],e)
        self.assertEqual(result["evidence_sha256"],canonical({k:v for k,v in result.items() if k!="evidence_sha256"})[1])
        with self.assertRaises(ValueError):board("portfolio",self.members,None,[branch])
    def test_missing_wrong_owner_hash_and_small_sample_fail_closed(self):
        small=pinned_portfolio_risk(self.members,self.inputs,dict(self.scope,end="2025-01-03"),self.by.__getitem__)
        self.assertEqual(small["state"],"insufficient_pairs");self.assertIsNone(small["target_interval_std_pct"])
        for scope in (dict(self.scope,reports=[ref(self.a)]),dict(self.scope,reports=[ref(self.a),dict(ref(self.b),report_sha256="0"*64)]),
                      dict(self.scope,reports=[ref(self.a),dict(ref(self.b),symbol="WRONG")])):
            with self.assertRaises(ValueError):pinned_portfolio_risk(self.members,self.inputs,scope,self.by.__getitem__)
        bad=dict(self.by);bad[self.b["report_id"]]=dict(self.b,private=False)
        with self.assertRaises(ValueError):pinned_portfolio_risk(self.members,self.inputs,self.scope,bad.__getitem__)
    def test_eight_member_bound_and_narrower_interval_no_truncation(self):
        records=[receipt(f"SYM{i}",f"INE00{i}010011",[1,-2,3,-1]*15) for i in range(8)]
        members=[dict(exchange="NSE",symbol=r["report"]["symbol"],weight="1") for r in records]
        refs=[ref(r) for r in records];by={r["report_id"]:r for r in records}
        scope=dict(start="2025-01-01",end="2025-03-02",reports=refs,correlation_stress_pct=0)
        exact=pinned_portfolio_risk(members,{},scope,by.__getitem__)
        self.assertEqual(exact["common_intervals"],60)
        self.assertEqual(len(exact["matrix"]),64)
        self.assertLessEqual(len(canonical({k:v for k,v in exact.items() if k!="evidence_sha256"})[0].encode()),262144)
        one=dict(name="risk",assumptions=dict(spot_shift_pct=0,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0,
                    portfolio_inputs=dict(risk_scope=scope)),shocks={})
        with self.assertRaisesRegex(ValueError,"compare fewer branches"):
            board("portfolio",members,None,[dict(one,name=f"risk{i}") for i in range(6)],load_receipt=by.__getitem__)

        over=receipt("SYM0","INE000010011",[1,-2,3,-1]*15+[1])
        refs[0]=ref(over);by[over["report_id"]]=over
        with self.assertRaisesRegex(ValueError,"narrower interval"):
            pinned_portfolio_risk(members,{},dict(scope,end="2025-03-03",reports=refs),by.__getitem__)

    def test_constant_member_no_fake_correlation(self):
        constant=receipt("XYZ","INE000B01002",[0]*20)
        result=pinned_portfolio_risk(self.members,self.inputs,dict(self.scope,reports=[ref(self.a),ref(constant)]),
            {self.a["report_id"]:self.a,constant["report_id"]:constant}.__getitem__)
        pair=next(r for r in result["matrix"] if r["left"]=="NSE:ABC" and r["right"]=="NSE:XYZ")
        self.assertIsNone(pair["correlation"]);self.assertIsNotNone(result["target_interval_std_pct"])

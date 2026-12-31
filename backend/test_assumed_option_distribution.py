from copy import deepcopy
from decimal import Decimal
from math import exp
import json,subprocess
from unittest import TestCase
from gb_backend.ai.assumed_option_distribution import lognormal_scenario,retained_assumed_terminal
from gb_backend.ai.derivative_research import historical_research
from gb_backend.web.desk.lab_market_workbench import JS
from gb_backend.ai.research_evidence import canonical
from test_option_density import archive_fixture,MINUTE,CLOSE,END,DAY,EXPIRY


def exact_fixture():
    # Synthetic canonical retained envelope, no DB/real data or provider calls.
    b=archive_fixture()
    b.update(underlying="N50",spot_source="legacy_gb_spot",source_acquisition_available=False)
    def cal(segment,day):
        return dict(segment=segment,trade_day=day,status="open",spans=[[555,930]],
                    evidence_digest="a"*64,source_review=dict(fetched_at="2026-11-25T10:00:00Z",
                        valid_from="2026-11-01",valid_through="2026-11-30"))
    b["spot"]["calendar"]=cal("NSE_EQ",DAY);b["expiry_calendar"]=cal("NSE_FNO",EXPIRY)
    for item in b["items"]:
        item["contract"]["exchange"]="NSE"
        item["sample"]["calendar"]=cal("NSE_FNO",DAY)
    return b


class AssumedOptionDistributionTests(TestCase):
    def test_explicit_model_mass_and_quantiles_known_value(self):
        r=lognormal_scenario(100,0,20,1)
        self.assertEqual(r["model_terminal_mean"],"100.00000000")
        self.assertAlmostEqual(float(r["model_terminal_median"]),100*exp(-.02),places=6)
        self.assertAlmostEqual(float(r["model_probability_above_anchor_pct"]),46.01721627,places=6)
        self.assertEqual(r["unrounded_model_mass_pct"],"100.00000000")
        self.assertEqual(sum(Decimal(row["probability_pct"]) for row in r["return_bins"])+Decimal(r["displayed_rounding_residual_pct"]),Decimal(100))
        prices=[float(row["terminal_price"]) for row in r["terminal_price_quantiles"]]
        self.assertTrue(all(a<b for a,b in zip(prices,prices[1:])))
        self.assertIsNone(r["return_bins"][0]["lower_return_pct"])
        self.assertIsNone(r["return_bins"][-1]["upper_return_pct"])
        for invalid in [(100,0,20,0),(True,0,20,1),(100,False,20,1),(100,0,20,1e-300),
                        (100,0,float("nan"),1)]:
            with self.subTest(inputs=invalid),self.assertRaises(ValueError):lognormal_scenario(*invalid)

    def test_exact_retained_anchor_only_not_market_density_or_future(self):
        bundle=exact_fixture();report=historical_research(bundle,dict(iv_pct="20",rate_pct="0"));r=report["assumed_terminal_price_scenario"]
        self.assertEqual(r["state"],"assumed_terminal_price_scenario",r)
        self.assertEqual(r["anchor_minute"],MINUTE);self.assertEqual(r["anchor_close_time"],CLOSE)
        self.assertEqual(r["anchor_spot"],"100");self.assertEqual(r["expiry_cutoff"],END.isoformat())
        self.assertFalse(r["market_implied"] or r["calibrated"] or r["forecast"] or r["execution_eligible"])
        self.assertFalse(r["point_in_time_verified"] or r["spot_provider_certified"])
        self.assertEqual(len(r["exact_selected_option_rows"]),3)
        self.assertTrue(all(x["source_acquired_at"] is None for x in r["exact_selected_option_rows"]))
        observed=report["probability_distribution_evidence"]
        self.assertFalse(observed["terminal_distribution_complete"]);self.assertIsNone(observed["tail_probability"])
        self.assertEqual(report["evidence_sha256"],canonical({k:v for k,v in report.items() if k!="evidence_sha256"})[1])
        changed=deepcopy(bundle);changed["spot"]["rows"][-1]=(MINUTE+3,"999","999","999","999",100)
        self.assertEqual(historical_research(changed,dict(iv_pct="20",rate_pct="0"))["assumed_terminal_price_scenario"],r)

    def test_missing_calendar_exact_row_proof_and_clock_fail_closed(self):
        b=exact_fixture()
        unknown=deepcopy(b);unknown["expiry_calendar"]=None
        self.assertEqual(historical_research(unknown,dict(iv_pct="20",rate_pct="0"))["assumed_terminal_price_scenario"]["state"],"unavailable")
        for scope in ("spot","expiry","contract"):
            gap=deepcopy(b)
            calendar={"spot":gap["spot"]["calendar"],"expiry":gap["expiry_calendar"],
                      "contract":gap["items"][0]["sample"]["calendar"]}[scope]
            calendar["source_review"]=None
            self.assertEqual(historical_research(gap,dict(iv_pct="20",rate_pct="0"))["assumed_terminal_price_scenario"]["state"],"unavailable")
        bad=deepcopy(b);bad["expiry_calendar"]["source_review"]["fetched_at"]="2026-12-01T00:00:00Z"
        self.assertEqual(historical_research(bad,dict(iv_pct="20",rate_pct="0"))["assumed_terminal_price_scenario"]["state"],"unavailable")
        bad=deepcopy(b);bad["spot_source"]="unproven_provider"
        self.assertEqual(historical_research(bad,dict(iv_pct="20",rate_pct="0"))["assumed_terminal_price_scenario"]["state"],"unavailable")
        missing=deepcopy(b);missing["items"][0]["sample"].pop("source_evidence")
        self.assertEqual(historical_research(missing,dict(iv_pct="20",rate_pct="0"))["assumed_terminal_price_scenario"]["reason"],"exact_retained_row_provenance_unavailable")
        series=historical_research(b,dict(iv_pct="20",rate_pct="0"))["series"]
        bad=retained_assumed_terminal(b,series,{row[0]:row for row in b["spot"]["rows"]},Decimal(0),Decimal(20),END.replace(hour=14))
        self.assertEqual(bad["reason"],"reviewed_expiry_cutoff_mismatch")

    def test_actual_render_separates_assumed_and_observed_distributions(self):
        report=historical_research(exact_fixture(),dict(iv_pct="20",rate_pct="0"))
        start=JS.index("function dockHistoricalResult(");stop=JS.index("function historicalCatalogMatches(",start)
        code=r"""
const assert=require('node:assert/strict'),texts=[],tables=[];
const node=(tag,text)=>({tag,textContent:text,append(){}}),out={append(...x){texts.push(...x.map(v=>v.textContent));}};
const labTable=(host,head,rows)=>tables.push({head,rows}),engineDetails=()=>{},dockNumericChart=()=>{},dockResearchExport=()=>{};
"""+JS[start:stop]+r"""
dockHistoricalResult(out,JSON.parse(process.argv[1]),'historical_options');
assert(texts.some(t=>t.includes('Assumed terminal-price model scenario (not observed probability)')));
assert(texts.some(t=>t.includes('Terminal distribution and unobserved tails unavailable')));
assert(tables.some(t=>t.head.includes('Model probability %')));
assert(tables.some(t=>t.head.includes('Assumed terminal price')));
"""
        subprocess.run(["node","-e",code,json.dumps(dict(report=report,archive_source=True,central_read_at="fixture"))],check=True,timeout=15)

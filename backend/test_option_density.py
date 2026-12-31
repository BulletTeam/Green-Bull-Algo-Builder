"""Retained finite-strike curvature is not a normalized terminal distribution."""
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal as D
import unittest
import json
import subprocess
from zoneinfo import ZoneInfo

from gb_backend.ai.option_density import retained_probability_evidence
from gb_backend.ai.derivative_research import historical_research
from gb_backend.ai.research_evidence import canonical
from gb_backend.web.desk.lab_market_workbench import JS

IST=ZoneInfo("Asia/Kolkata")
DAY="2026-11-26";EXPIRY="2026-11-27"
BASE=(date.fromisoformat(DAY)-date(1970,1,1)).days*1440
MINUTE=BASE+555
CLOSE=(datetime(2026,11,26,9,15,tzinfo=IST)+timedelta(minutes=1)).isoformat()
END=datetime(2026,11,27,15,30,tzinfo=IST)


def archive_fixture(premiums=("15","8","4")):
    calendar={"status":"open","evidence_digest":"a"*64}
    def sample(rows):
        return dict(rows=rows,expected_minutes=375,missing_minutes=375-len(rows),
                    calendar=calendar,excluded_outside_reviewed_grid=[])
    spot=[(MINUTE,"100","100","100","100",100),
          (MINUTE+1,"102","102","102","102",100),
          (MINUTE+3,"101","101","101","101",100)]
    items=[]
    for i,(strike,premium) in enumerate(zip((90,100,110),premiums)):
        sid=str(i+1)*64
        contract=dict(symbol=sid,series_id=sid,metadata_digest=str(i+4)*64,provider_key="fixture:"+str(i),
                      expiry=EXPIRY,strike=str(strike),option_type="CE",identity_certified=False)
        retained=sample([(MINUTE,premium,premium,premium,premium,10,20)])
        retained["source_evidence"]={str(MINUTE):dict(batch_digest="f"*64,observed_at=None,revision_epoch=0)}
        items.append(dict(contract=contract,sample=retained))
    return dict(archive_session=True,underlying="NIFTY",day=DAY,expiry=EXPIRY,
                source="central_upstox_option_archive",contract_source="upstox_option",
                spot_source="fixture_spot",spot=sample(spot),items=items,expiry_end_minute=930,
                expiry_calendar=calendar,batch_digests=["f"*64],read_at="2026-11-30T12:00:00Z",
                source_note="Synthetic test only")


class OptionDensityTests(unittest.TestCase):
    def test_actual_historical_entry_convex_density_and_empirical_gaps(self):
        bundle=archive_fixture();before=deepcopy(bundle)
        report=historical_research(bundle,dict(iv_pct="20",rate_pct="0"))
        p=report["probability_distribution_evidence"];self.assertEqual(bundle,before)
        self.assertEqual(p["state"],"finite_strike_diagnostic")
        self.assertEqual(p["empirical"]["samples"],1)
        self.assertEqual(p["empirical"]["gap_pairs_skipped"],1)
        side,=p["sides"];point,=side["points"]
        self.assertEqual((point["strike"],point["implied_local_density_per_inr"],
                          point["triangular_weighted_mass_diagnostic"]),("100","0.03000000","0.30000000"))
        self.assertEqual(side["close_time"],CLOSE)
        self.assertEqual(len(side["exact_option_rows"]),3)
        self.assertTrue(all(x["source_batch_sha256"]=="f"*64 and x["source_acquired_at"] is None for x in side["exact_option_rows"]))
        missing=deepcopy(bundle);missing["items"][0]["sample"].pop("source_evidence")
        self.assertEqual(historical_research(missing,dict(iv_pct="20",rate_pct="0"))["probability_distribution_evidence"]["sides"][0]["reason"],"exact_retained_row_provenance_unavailable")
        self.assertFalse(side["terminal_mass_normalized"])
        self.assertFalse(p["terminal_distribution_complete"]);self.assertIsNone(p["tail_probability"])
        self.assertFalse(p["simultaneous_executable_quotes"]);self.assertFalse(p["execution_eligible"])
        self.assertEqual(report["evidence_sha256"],canonical({k:v for k,v in report.items() if k!="evidence_sha256"})[1])

    def test_bounds_nonconvex_and_monotonicity_fail_closed(self):
        cases=[(("15","9","1"),"strike_price_convexity_failed"),
               (("15","8","9"),"strike_price_monotonicity_or_vertical_spread_bound_failed"),
               (("5","4","2"),"premium_outside_european_price_bounds")]
        for prices,reason in cases:
            with self.subTest(prices=prices):
                p=historical_research(archive_fixture(prices),dict(iv_pct="20",rate_pct="0"))["probability_distribution_evidence"]
                self.assertEqual(p["state"],"unavailable")
                self.assertEqual(p["sides"][0]["reason"],reason)
                self.assertEqual(p["sides"][0]["points"],[])

    def test_missing_selected_strike_calendar_provenance_and_exact_clock(self):
        bundle=archive_fixture()
        missing=deepcopy(bundle);missing["items"][2]["sample"]["rows"]=[]
        missing["items"][2]["sample"]["missing_minutes"]=375
        p=historical_research(missing,dict(iv_pct="20",rate_pct="0"))["probability_distribution_evidence"]
        self.assertEqual(p["sides"][0]["reason"],"no_exact_common_option_and_spot_minute")
        missing=deepcopy(bundle);missing["expiry_calendar"]=None
        p=historical_research(missing,dict(iv_pct="20",rate_pct="0"))["probability_distribution_evidence"]
        self.assertEqual(p["reason"],"reviewed_expiry_or_spot_calendar_unavailable")
        original=historical_research(bundle,dict(iv_pct="20",rate_pct="0"))
        series=deepcopy(original["series"])
        for row in series:row["points"][0]["close_time"]=datetime(2026,11,26,9,17,tzinfo=IST).isoformat()
        spot={row[0]:row for row in bundle["spot"]["rows"]}
        p=retained_probability_evidence(bundle,series,spot,D("0"),END)
        self.assertEqual(p["sides"][0]["reason"],"completed_close_timestamp_not_exact_minute")
        series[0]["contract"]["metadata_digest"]="unverified"
        p=retained_probability_evidence(bundle,series,spot,D("0"),END)
        self.assertEqual(p["reason"],"exact_archived_contract_provenance_unavailable")
        with self.assertRaises(ValueError):
            retained_probability_evidence(dict(bundle,archive_session=False),series,spot,D("0"),END)

    def test_actual_historical_ui_displays_both_measures_without_probability_claim(self):
        report=historical_research(archive_fixture(),dict(iv_pct="20",rate_pct="0"))
        response={"report":report,"archive_source":True,"central_read_at":"fixture"}
        start=JS.index("function dockHistoricalResult(")
        stop=JS.index("function historicalCatalogMatches(",start)
        code=r"""
const assert=require('node:assert/strict');const texts=[],tables=[];
const node=(tag,text)=>({tag,textContent:text,append(){}}),out={append(...x){texts.push(...x.map(v=>v.textContent));}};
const labTable=(host,head,rows)=>tables.push({head,rows}),engineDetails=()=>{},dockNumericChart=()=>{},dockResearchExport=()=>{};
"""+JS[start:stop]+r"""
dockHistoricalResult(out,JSON.parse(process.argv[1]),'historical_options');
assert(texts.some(t=>t.includes('Empirical returns versus observed finite-strike')));
assert(tables.some(t=>t.head[0]==='Empirical return lower %'));
assert(tables.some(t=>t.head.includes('Density / INR')&&t.rows[0].includes('0.03000000')));
assert(texts.some(t=>t.includes('unobserved tails unavailable')));
"""
        subprocess.run(["node","-e",code,json.dumps(response)],check=True,timeout=15)

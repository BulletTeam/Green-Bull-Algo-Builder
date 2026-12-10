from datetime import date,timedelta
from decimal import Decimal
from unittest import TestCase
from gb_backend.ai.research_evidence import evidence,relationships,financial_ratios,canonical

def rows(n):
    out=[]
    for i in range(n):
        close=Decimal(100+i)
        day=(date(2025,1,1)+timedelta(days=i)).isoformat()
        out.append(dict(day=day,open=str(close-2),high=str(close+1),low=str(close-3),close=str(close),
                        volume=str(i+10),fetched_at=day+"T18:00:00+05:30"))
    return out

class ResearchEvidenceTests(TestCase):
    def test_matched_fit_and_contiguous_trailing_windows(self):
        from gb_backend.ai.research_evidence import paired_return_statistics
        right=[Decimal(i) for i in range(-10,10)]
        left=[2*x+Decimal("0.5") for x in right]
        r=paired_return_statistics(left,right)
        self.assertEqual(r["slope_left_on_right"],"2.0000")
        self.assertEqual(r["intercept_pp"],"0.5000")
        self.assertEqual(r["correlation"],"1.0000")
        self.assertEqual(r["r_squared"],"1.0000")
        self.assertEqual(r["residual_std_pp"],"0.0000")
        self.assertEqual(r["pairs"],20)
        self.assertEqual(paired_return_statistics(left,[Decimal(0)]*20)["state"],"constant_reference")
        self.assertIsNone(paired_return_statistics(left[:9],right[:9])["slope_left_on_right"])
        sample=rows(90)
        full=relationships(sample,sample)
        self.assertEqual([x["pairs"] for x in full["trailing_fits"]],[20,60])
        self.assertEqual(full["matched_fit"]["slope_left_on_right"],"1.0000")
        partial=relationships(sample,[r for i,r in enumerate(sample) if i!=65])
        self.assertEqual([x["pairs"] for x in partial["trailing_fits"]],[20,0])
        self.assertEqual(partial["trailing_fits"][0]["available_contiguous_pairs"],23)
        self.assertIsNone(partial["trailing_fits"][1]["correlation"])

    def test_paired_fit_refuses_unbounded_or_invalid_return_input(self):
        from gb_backend.ai.research_evidence import paired_return_statistics
        for a,b in (([Decimal("NaN")],[Decimal(0)]),([Decimal(-100)],[Decimal(0)]),
                    ([Decimal("1e22")],[Decimal(0)]),(["12"],[Decimal(0)]),
                    ([Decimal(1)],[]),((x for x in ()),[])):
            with self.subTest(a=a,b=b),self.assertRaises(ValueError):
                paired_return_statistics(a,b)

    def test_movement_and_residual(self):
        r=evidence(rows(20),[])
        m=r["movement"]
        contributions=sum(Decimal(c["contribution_pp"]) for c in m["components"])
        self.assertEqual(contributions+Decimal(m["rounding_residual_pp"]),Decimal(m["total_pct"]))
        self.assertLess(Decimal(m["components"][0]["contribution_pp"]),0)
        self.assertGreater(Decimal(m["components"][1]["contribution_pp"]),0)
        self.assertEqual(r["microscope"]["day"],rows(20)[-1]["day"])
        self.assertEqual(r["telescope"][0]["return_pct"],m["total_pct"])
        self.assertIsNone(r["telescope"][-1]["return_pct"])
        self.assertEqual(sum(x["count"] for x in r["distribution"]["bins"]),19)
        self.assertFalse(r["distribution"]["calibrated"])
        self.assertEqual(len(r["timeline"]),20)
    def test_chart_xray_exact_prefix_and_unknown_volume(self):
        from gb_backend.ai.research_evidence import chart_xray
        source=rows(25);source[3]["volume"]=None
        x=chart_xray(source)
        self.assertEqual(len(x),25)
        self.assertIsNone(x[0]["movement"])
        self.assertIsNone(x[20]["relative_volume20"])
        self.assertIsNotNone(x[24]["relative_volume20"])
        for i,entry in enumerate(x):
            self.assertEqual(entry,chart_xray(source[:i+1])[-1])
            self.assertEqual(entry["anatomy"]["day"],source[i]["day"])
            self.assertEqual(entry["anatomy"]["fetched_at"],source[i]["fetched_at"])
        self.assertEqual(chart_xray([]),[])
    def test_dna_nonoverlap_and_canonical(self):
        source=rows(120)
        r=evidence(source,[])
        matches=r["dna"]["matches"]
        self.assertEqual(len(matches),5)
        self.assertTrue(all(m["end"]<source[-6]["day"] for m in matches))
        distances=[Decimal(m["distance_pp"]) for m in matches]
        self.assertEqual(distances,sorted(distances))
        self.assertEqual(canonical(r),canonical(dict(reversed(list(r.items())))))
        self.assertNotEqual(canonical(r)[1],canonical(evidence(source[:-1],[]))[1])
        self.assertIsNone(evidence([],[])["movement"])
    def test_exact_interval_matching(self):
        a=rows(30);b=[r.copy() for i,r in enumerate(a) if i!=15]
        r=relationships(a,b)
        self.assertEqual(r["pairs"],27)
        self.assertEqual(r["correlation"],"1.0000")
        self.assertFalse(r["execution_eligible"])
        self.assertIsNone(relationships(a[:3],a[:3])["correlation"])
        flat=[dict(r,close="100") for r in a]
        self.assertIsNone(relationships(a,flat)["correlation"])
    def test_financial_period_and_unit_guard(self):
        a=dict(dataset="income_stmt",metric="Net Income",value="25",unit="INR",period="2025-03-31",source="yahoo")
        b=dict(a,metric="Total Revenue",value="100")
        self.assertEqual(financial_ratios([a,b])[0]["value"],"25.0000")
        for changed in (dict(b,unit=None),dict(b,unit="USD"),dict(b,period="2024-03-31"),dict(b,value="0")):
            self.assertIsNone(financial_ratios([a,changed])[0]["value"])

    def test_relative_strength_lags_and_chronological_holdouts(self):
        sample=rows(120)
        r=relationships(sample,sample)
        self.assertEqual(r["lags"][3]["correlation"],"1.0000")
        self.assertEqual(r["relative_strength"][-1]["relative_pct"],"0.0000")
        g=relationships(sample,[x for i,x in enumerate(sample) if i!=115])
        self.assertIsNone(g["relative_strength"][1]["relative_pct"])
        self.assertLess(g["lags"][-1]["pairs"],g["pairs"])
        validation=evidence(sample,[])["dna"]["validation"]
        self.assertGreater(validation["samples"],0)
        for fold in validation["folds"]:
            self.assertLessEqual(fold["training_outcome_cutoff"],fold["target_start"])
            self.assertLess(fold["target_end"],fold["outcome_end"])
        self.assertEqual(evidence(sample[:10],[])["dna"]["validation"]["samples"],0)

    def test_distribution_uncertainty_and_prior_only_calibration(self):
        from gb_backend.ai.research_evidence import distribution,distribution_validation
        values=[Decimal("0")]*30
        empty=distribution([])
        self.assertIsNone(empty["bins"][0]["wilson_low_pct"])
        self.assertIsNone(empty["calibration"]["brier"])
        a=distribution_validation(values+[Decimal("0")],[Decimal("0")])
        b=distribution_validation(values+[Decimal("-1")],[Decimal("0")])
        self.assertEqual(a["samples"],1)
        self.assertLess(Decimal(a["brier"]),Decimal(b["brier"]))
        self.assertEqual([x["mean_probability_pct"] for x in a["reliability"]],[x["mean_probability_pct"] for x in b["reliability"]])
        d=distribution(rows(120))
        self.assertEqual(d["calibration"]["samples"],89)
        self.assertEqual(sum(x["count"] for x in d["calibration"]["reliability"]),89*8)
        for item in d["bins"]:
            self.assertLessEqual(Decimal(item["wilson_low_pct"]),Decimal(item["frequency_pct"]))
            self.assertGreaterEqual(Decimal(item["wilson_high_pct"]),Decimal(item["frequency_pct"]))
        self.assertFalse(d["calibrated"])

    def test_reverse_relative_strength_not_inverted_from_rounded_value(self):
        a=rows(2);b=rows(2);a[-1]["close"]="0.000001"
        out=relationships(a,b)["relative_strength"][0]
        self.assertEqual(out["relative_pct"],"-100.0000")
        self.assertGreater(Decimal(out["reverse_relative_pct"]),0)

    def test_xray_and_relationships_reject_ambiguous_observations(self):
        from gb_backend.ai.research_evidence import chart_xray
        sample=rows(20)
        for invalid in (sample[::-1],sample+[sample[-1]],
                        [dict(sample[0],day="20250101")],[dict(sample[0],close="0")],
                        [dict(sample[0],close="NaN")],rows(121)):
            with self.subTest(invalid=invalid[:1]),self.assertRaises(ValueError):
                relationships(invalid,sample)
            with self.assertRaises(ValueError):chart_xray(invalid)
        with self.assertRaises(ValueError):chart_xray([dict(sample[0],volume="-1")])
        with self.assertRaises(ValueError):evidence([dict(sample[0],low="200")],[])
        close_only=[dict(day=r["day"],close=r["close"]) for r in sample]
        self.assertEqual(relationships(close_only,sample)["correlation"],"1.0000")

    def test_evidence_limitations_are_independent(self):
        before=evidence(rows(2),[])
        before["limitations"].append("tampered")
        self.assertNotIn("tampered",evidence(rows(2),[])["limitations"])

    def test_replay_never_counts_duplicate_or_backdated_returns_as_calibration(self):
        from gb_backend.ai.research_evidence import distribution,dna_validation

        source=rows(61)
        prefix=source[:51]
        first=dna_validation(prefix)
        extended=dna_validation(source)
        self.assertGreater(first["samples"],0)
        self.assertEqual(extended["folds"][:first["samples"]],first["folds"])
        self.assertEqual(distribution(prefix)["samples"],len(prefix)-1)
        self.assertFalse(distribution(source)["calibrated"])
        for label,malformed in (
                ("repeated revision",prefix[:25]+[dict(prefix[24],close="999")]+prefix[25:]),
                ("out of order",prefix[:25]+prefix[25:27][::-1]+prefix[27:]),
                ("invalid day label",prefix[:-1]+[dict(prefix[-1],day="2025-02-30")])):
            for method in (distribution,dna_validation):
                with self.subTest(label=label,method=method.__name__),self.assertRaises(ValueError):
                    method(malformed)

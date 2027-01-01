"""Exact archive evidence and missing windows; no real market event claims."""
import unittest
from datetime import date
from gb_backend.reliability.historical_stress import _report
from gb_backend.database.pg_index_minutes import EPOCH


class HistoricalStress(unittest.TestCase):
    scope = dict(instrument="N50",source="legacy_gb_spot",day="2024-03-18")
    base = (date(2024,3,18)-EPOCH).days*1440
    calendar = dict(status="open",spans=[[555,930]],source_review={"fixture":True},evidence_digest="a"*64)

    def report(self,rows,calendar=None,scope=None):
        return _report(scope or self.scope,rows,calendar or self.calendar,warning="0.75",critical="1.50")

    def bar(self,minute,o=100,c=100):
        return dict(minute=self.base+minute,open=o,high=max(o,c),low=min(o,c),close=c)

    def test_complete_flat_grid_no_false_alert_claim(self):
        rows=[self.bar(m) for m in range(555,930)]
        report=self.report(rows)
        self.assertEqual(report["state"],"stored_complete_grid")
        self.assertEqual(report["window_counts"]["1"],dict(normal=375,warning=0,critical=0,unavailable=0))
        self.assertEqual(report["window_counts"]["5"]["unavailable"],4)
        matrix=report["window_agreement"]["matrix"]
        self.assertEqual(matrix["normal"]["normal"],371)
        self.assertEqual(matrix["normal"]["unavailable"],4)
        self.assertEqual(sum(sum(row.values()) for row in matrix.values()),375)
        timeline=report["intraday_timeline"];self.assertEqual(len(timeline["blocks"]),25)
        self.assertEqual(timeline["blocks"][0]["available_window_buckets"],{"1":15,"5":11})
        self.assertEqual(timeline["blocks"][1]["available_window_buckets"],{"1":15,"5":15})
        self.assertTrue(all(b["primary_counts"]["normal"]==15 for b in timeline["blocks"]))
        self.assertEqual(report["event_count"],0)
        self.assertEqual(report["threshold_episodes"]["state"],"observed_complete_grid")
        self.assertEqual(report["threshold_episodes"]["episode_count"],0)
        self.assertEqual(report["threshold_episodes"]["threshold_bucket_count"],0)
        self.assertTrue(report["coverage_verified"])
        self.assertFalse(report["provider_verified"])
        self.assertFalse(report["execution_eligible"])
        self.assertFalse(report["live_orders_enabled"])
        self.assertIn("false-positive rate are not measured",report["measurement_limits"])
        self.assertEqual(report["evidence_sha256"],self.report(rows)["evidence_sha256"])
        self.assertNotEqual(report["evidence_sha256"],self.report(rows,scope=dict(self.scope,source="upstox_spot"))["evidence_sha256"])

    def test_gap_and_crash_bucket_retains_direction(self):
        rows=[self.bar(m) for m in range(555,560)]+[self.bar(562,100,96)]
        report=self.report(rows)
        self.assertEqual(report["state"],"stored_with_gaps")
        self.assertEqual(report["missing_minutes"],369)
        self.assertEqual(report["window_counts"]["1"]["unavailable"],369)
        self.assertEqual(report["window_counts"]["5"]["unavailable"],374)
        self.assertEqual(report["events"][0]["direction"],"down")
        self.assertEqual(report["events"][0]["return_pct"],"-4.0000")
        self.assertEqual(report["events"][0]["minutes"],1)
        self.assertFalse(report["coverage_verified"])

    def test_unknown_closed_and_unexpected_calendar_not_market_event(self):
        unknown=self.report([self.bar(555,100,90)],dict(status="unknown",source_review=None))
        self.assertEqual(unknown["state"],"calendar_unreviewed")
        self.assertIsNone(unknown["expected_minutes"])
        self.assertEqual(unknown["events"],[])
        closed=dict(status="closed",spans=[],source_review={"fixture":True})
        self.assertEqual(self.report([],closed)["state"],"reviewed_closed")
        self.assertEqual(self.report([self.bar(555)],closed)["state"],"unexpected_observations")
        off=self.report([self.bar(200,100,90)])
        self.assertEqual(off["state"],"unexpected_observations")
        self.assertEqual(off["event_count"],0)
        self.assertEqual(self.report([],dict(self.calendar,spans=[[600,700]]))["state"],"unsupported_reviewed_session")
        self.assertEqual(self.report([],scope=dict(self.scope,day="2024-03-17"))["state"],"unsupported_reviewed_session")

    def test_unknown_data_not_filled_and_invalid_observation_not_healthy(self):
        report=self.report([])
        self.assertEqual(report["state"],"no_history")
        self.assertEqual(report["primary_counts"]["unavailable"],375)
        self.assertEqual(report["window_counts"]["5"]["unavailable"],375)
        self.assertEqual(self.report([self.bar(555,0,0)])["state"],"invalid_observations")
        with self.assertRaises(ValueError): self.report([self.bar(555),self.bar(555)])


    def episode_report(self):
        return self.report([self.bar(555,100,99),self.bar(556,100,97),self.bar(557,100,104),
                            self.bar(558),self.bar(560,100,98),self.bar(561,100,98.5),
                            self.bar(929,100,102)])

    def test_threshold_episode_partition_escalation_direction_gap_and_session_end(self):
        report=self.episode_report()
        summary=report["threshold_episodes"]
        self.assertEqual(report["event_count"],6)
        self.assertEqual(summary["state"],"observed_partial_grid")
        self.assertEqual(summary["threshold_bucket_count"],report["event_count"])
        self.assertEqual(summary["episode_count"],4)
        self.assertFalse(summary["truncated"])
        episodes=summary["episodes"]
        self.assertEqual([e["observed_bucket_count"] for e in episodes],[2,1,2,1])
        self.assertEqual([e["direction"] for e in episodes],["down","up","down","up"])
        self.assertEqual([e["closed_by"] for e in episodes],["direction_changed","below_threshold","missing_bucket","session_end"])
        self.assertEqual((episodes[0]["warning_buckets"],episodes[0]["critical_buckets"]),(1,1))
        self.assertEqual(episodes[0]["peak_state"],"critical")
        self.assertEqual(episodes[0]["peak_return_pct"],"-3.0000")
        self.assertEqual(episodes[0]["peak_bucket_ms"],episodes[0]["end_ms"])
        for episode in episodes:
            self.assertEqual(episode["end_ms"]-episode["start_ms"],60000*(episode["observed_bucket_count"]-1))
        self.assertFalse(summary["independently_labelled_market_events"] or summary["actual_detection_latency_measured"]
                         or summary["execution_eligible"] or summary["live"])
        self.assertEqual(summary,self.episode_report()["threshold_episodes"])

    def test_episode_summary_remains_full_when_latest_display_is_bounded(self):
        rows=[self.bar(555+2*i,100,97) for i in range(60)]
        report=self.report(rows);e=report["threshold_episodes"]
        self.assertEqual(report["event_count"],60)
        self.assertEqual(e["episode_count"],60)
        self.assertEqual(e["threshold_bucket_count"],60)
        self.assertTrue(e["truncated"])
        self.assertEqual(len(e["episodes"]),50)
        self.assertEqual(e["episodes"][0]["start_ms"],(self.base+575)*60000-19800000)
        self.assertTrue(all(x["observed_bucket_count"]==1 and x["closed_by"]=="missing_bucket" for x in e["episodes"]))

    def test_invalid_or_unreviewed_scope_withholds_episodes_not_market_event_absence(self):
        for report in (self.report([]),self.report([self.bar(555,100,97),self.bar(556,0,0)]),
                       self.report([self.bar(555,100,97)],dict(status="unknown",source_review=None)),
                       self.report([],dict(status="closed",spans=[],source_review={"fixture":True})),
                       self.report([self.bar(200,100,97)]),
                       self.report([],dict(self.calendar,spans=[[600,700]]))):
            summary=report["threshold_episodes"]
            self.assertEqual(summary["state"],"unavailable")
            self.assertIsNone(summary["episode_count"])
            self.assertIsNone(summary["threshold_bucket_count"])
            self.assertEqual(summary["episodes"],[])
            self.assertFalse(summary["execution_eligible"])
        invalid=self.report([self.bar(555,100,97),self.bar(556,0,0)])
        self.assertEqual(invalid["event_count"],1) # legacy counts unchanged, invalid scope does not qualify grouping

    def test_actual_renderer_accepts_exact_episode_receipt_and_rejects_changed_identity(self):
        import json,shutil,subprocess
        from gb_backend.web.desk.historical_stress_view import JS
        executable=shutil.which("node")
        if not executable:self.skipTest("Node required for historical episode renderer")
        helper=JS[JS.index("function historicalThresholdEpisodes("):JS.index("function historicalStressForm(")]
        long=self.report([self.bar(555+2*i,100,97) for i in range(60)])
        data="const receipt="+json.dumps(self.episode_report(),allow_nan=False)+";\n"+\
             "const longReceipt="+json.dumps(long,allow_nan=False)+";\n"
        script=r"""
const a=require('node:assert/strict');
const shown=historicalThresholdEpisodes(receipt);
a.equal(shown.state,'observed_partial_grid');a.equal(shown.rows.length,4);
a.match(shown.summary,/4 observed threshold-bucket runs from 6 primary classified buckets/);
a.match(shown.summary,/not independently labelled market events/);
a.equal(shown.rows[0][3],2);a.equal(shown.rows[0][5],1);a.equal(shown.rows[0][8],'direction changed');
const long=historicalThresholdEpisodes(longReceipt);
a.equal(long.episode_count,60);a.equal(long.rows.length,50);
a.match(long.summary,/60 observed threshold-bucket runs from 60 primary classified buckets/);
for(const [index,change] of [
 r=>r.threshold_episodes.episode_count++,
 r=>r.threshold_episodes.threshold_bucket_count++,
 r=>r.threshold_episodes.episodes[0].end_ms+=60000,
 r=>r.threshold_episodes.episodes[0].critical_buckets=0,
 r=>{r.threshold_episodes.episodes[0].critical_buckets=2;r.threshold_episodes.episodes[0].warning_buckets=0;},
 r=>r.threshold_episodes.episodes[1].start_ms=r.threshold_episodes.episodes[0].end_ms,
 r=>r.threshold_episodes.episodes[0].peak_return_pct='99.0000',
 r=>r.threshold_episodes.episodes[0].peak_bucket_ms-=60000,
 r=>r.threshold_episodes.episodes[0].closed_by='raw-private-text',
 r=>r.threshold_episodes.independently_labelled_market_events=true,
 r=>r.threshold_episodes.execution_eligible=true
].entries()){
 const bad=structuredClone(receipt);change(bad);
 const result=historicalThresholdEpisodes(bad);a.equal(result.state,'unavailable','changed receipt '+index);a.equal(result.rows.length,0);
 a.doesNotMatch(result.summary,/raw-private-text/);
}
"""
        completed=subprocess.run([executable],input=data+helper+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertIn("const episodes=historicalThresholdEpisodes(r)",JS)


    def agreement_report(self):
        # First 5m opens at 100; its -10% excursion dominates a +3% 1m move.
        # A gap then admits only 1m, not a falsely qualified 5m window.
        return self.report([self.bar(555,100,90),self.bar(556),self.bar(557),
                            self.bar(558),self.bar(559,100,103),self.bar(560),
                            self.bar(565,100,98)])

    def test_window_agreement_partition_preserves_opposition_and_missing(self):
        r=self.agreement_report();a=r["window_agreement"];matrix=a["matrix"]
        self.assertEqual(a["state"],"observed_partial_grid")
        self.assertEqual(a["classified_grid_buckets"],375)
        self.assertEqual(matrix["critical_up"]["critical_down"],1)
        self.assertEqual(matrix["critical_down"]["unavailable"],2)
        self.assertEqual(matrix["normal"]["critical_up"],1)
        self.assertEqual(matrix["normal"]["unavailable"],3)
        self.assertEqual(matrix["unavailable"]["unavailable"],368)
        self.assertEqual(r["event_count"],4)
        self.assertEqual(sum(sum(row.values()) for row in matrix.values()),375)
        for key,axis in (("1",0),("5",1)):
            for state,total in r["window_counts"][key].items():
                self.assertEqual(sum(matrix[a][b] for a in matrix for b in matrix[a]
                                     if (a,b)[axis].split("_")[0]==state),total)

    def test_joint_matrix_unavailable_when_scope_invalid(self):
        for r in (self.report([]),self.report([self.bar(555,0,0)]),
                  self.report([self.bar(200)]),self.report([],dict(status="unknown",source_review=None))):
            self.assertEqual(r["window_agreement"]["state"],"unavailable")
            self.assertIsNone(r["window_agreement"]["matrix"])
            self.assertIsNone(r["window_agreement"]["classified_grid_buckets"])
            self.assertFalse(r["window_agreement"]["execution_eligible"])

    def test_actual_window_matrix_renderer_reconciles_exact_counts(self):
        import json,shutil,subprocess
        from gb_backend.web.desk.historical_stress_view import JS
        executable=shutil.which("node")
        if not executable:self.skipTest("Node required for historical matrix renderer")
        helper=JS[JS.index("function historicalWindowAgreement("):JS.index("function historicalStressForm(")]
        data="const receipt="+json.dumps(self.agreement_report(),allow_nan=False)+";\n"
        script=r"""
const a=require('node:assert/strict'),ok=historicalWindowAgreement(receipt);
a.equal(ok.state,'observed_partial_grid');a.equal(ok.rows.length,6);
a.match(ok.summary,/1 opposing directions/);a.match(ok.summary,/4 distinct threshold buckets/);
a.match(ok.summary,/not independent market event evidence/);
for(const alter of [
 r=>r.window_agreement.matrix.critical_up.critical_down++,
 r=>r.window_agreement.matrix.critical_up.critical_down='1',
 r=>r.window_agreement.matrix.unavailable.normal=1,
 r=>r.window_agreement.matrix.unavailable.unavailable--,
 r=>r.window_agreement.independent_market_events=true,
 r=>r.window_agreement.classified_grid_buckets=374,
 r=>r.event_count++,
 r=>r.window_counts['5'].critical++,
 r=>r.coverage_verified=true,
 r=>r.missing_minutes--,
 r=>r.window_agreement.matrix.private_text={}
]){
 const bad=structuredClone(receipt);alter(bad);const x=historicalWindowAgreement(bad);
 a.equal(x.state,'unavailable');a.equal(x.rows.length,0);
}
"""
        completed=subprocess.run([executable],input=data+helper+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertIn("const agreement=historicalWindowAgreement(r)",JS)


    def timeline_report(self):
        return self.report([self.bar(555+2*i,100,97) for i in range(60)]+[self.bar(929,100,103)])

    def test_whole_session_timeline_includes_older_thresholds_and_empty_blocks(self):
        r=self.timeline_report();t=r["intraday_timeline"];blocks=t["blocks"]
        self.assertEqual(t["state"],"observed_partial_grid")
        self.assertEqual(len(blocks),25);self.assertEqual(t["grid_buckets"],375)
        start=(self.base+555)*60000-19800000
        self.assertEqual([(b["start_ms"],b["end_exclusive_ms"]) for b in blocks],
                         [(start+i*900000,start+(i+1)*900000) for i in range(25)])
        self.assertEqual(r["event_count"],61);self.assertEqual(len(r["events"]),50)
        self.assertEqual(blocks[0]["threshold_directions"],{"up":0,"down":8})
        self.assertTrue(all(e["last_ms"]>=blocks[0]["end_exclusive_ms"] for e in r["events"]))
        self.assertEqual(blocks[0]["observed_buckets"],8)
        self.assertEqual(blocks[0]["missing_buckets"],7)
        self.assertEqual(blocks[0]["available_window_buckets"],{"1":8,"5":0})
        self.assertEqual(blocks[12]["primary_counts"],dict(normal=0,warning=0,critical=0,unavailable=15))
        self.assertEqual(blocks[-1]["threshold_directions"],{"up":1,"down":0})
        self.assertEqual(sum(b["observed_buckets"] for b in blocks),61)
        self.assertEqual(sum(b["missing_buckets"] for b in blocks),314)
        for k,n in r["primary_counts"].items():
            self.assertEqual(sum(b["primary_counts"][k] for b in blocks),n)
        self.assertFalse(any(t[k] for k in ("live","execution_eligible","uptime_measured","detection_latency_measured","independent_market_events")))

    def test_timeline_abstains_for_invalid_or_unavailable_scope(self):
        for r in (self.report([]),self.report([self.bar(555,0,0)]),self.report([self.bar(200)]),
                  self.report([self.bar(555)],dict(status="unknown",source_review=None)),
                  self.report([],dict(status="closed",spans=[],source_review={"fixture":True}))):
            t=r["intraday_timeline"];self.assertEqual(t["state"],"unavailable")
            self.assertEqual(t["blocks"],[]);self.assertIsNone(t["grid_buckets"])

    def test_actual_timeline_renderer_checks_full_grid_and_visible_tail(self):
        import json,shutil,subprocess
        from gb_backend.web.desk.historical_stress_view import JS
        executable=shutil.which("node")
        if not executable:self.skipTest("Node required for historical timeline renderer")
        helper=JS[JS.index("function historicalIntradayTimeline("):JS.index("function historicalStressForm(")]
        data="const receipt="+json.dumps(self.timeline_report(),allow_nan=False)+";\n"
        script=r"""
const a=require('node:assert/strict'),t=historicalIntradayTimeline(receipt);
a.equal(t.state,'observed_partial_grid');a.equal(t.rows.length,25);
a.match(t.summary,/61 stored \/ 314 missing minutes/);
a.match(t.summary,/not uptime, market events or detection latency/);
a.equal(t.rows[0][8],8);a.equal(t.rows[0][1],'Partial stored block');
a.equal(t.rows[12][1],'No stored minutes');a.equal(t.rows[24][7],1);
for(const change of [
 r=>r.intraday_timeline.blocks.pop(),
 r=>r.intraday_timeline.blocks[1].start_ms-=60000,
 r=>r.intraday_timeline.blocks[0].end_exclusive_ms+=60000,
 r=>r.intraday_timeline.blocks[0].primary_counts.critical--,
 r=>r.intraday_timeline.blocks[12].available_window_buckets['5']=1,
 r=>r.intraday_timeline.blocks[24].threshold_directions={up:0,down:1},
 r=>r.intraday_timeline.uptime_measured=true,
 r=>r.intraday_timeline.detection_latency_measured=true,
 r=>r.window_counts['1'].unavailable--,
 r=>r.calendar_source_reviewed=false,
 r=>r.events[0].last_ms=r.events[1].last_ms,
 r=>r.event_count++
]){
 const bad=structuredClone(receipt);change(bad);
 const result=historicalIntradayTimeline(bad);a.equal(result.state,'unavailable');a.equal(result.rows.length,0);
}
"""
        completed=subprocess.run([executable],input=data+helper+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertIn("const timeline=historicalIntradayTimeline(r)",JS)


if __name__=="__main__":unittest.main()

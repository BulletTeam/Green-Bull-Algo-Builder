import unittest
from observation_gaps import ObservationGaps, classify_reviewed_gap

T = 1796200000000


class Tests(unittest.TestCase):
    def test_no_gap_for_adjacent_buckets(self):
        g = ObservationGaps(1000)
        for t in (T, T+1, T+1000):
            g.observe(1,t)
        self.assertEqual(g.snapshot()['count'],0)
        self.assertFalse(g.snapshot()['continuity_verified'])

    def test_missing_buckets_not_missing_trades(self):
        g = ObservationGaps(1000)
        g.observe(1,T+900);g.observe(1,T+4000)
        row = g.snapshot()['items'][0]
        self.assertEqual(row['unobserved_buckets'],3)
        self.assertEqual(row['reason'],'unobserved_buckets')
        self.assertFalse(g.snapshot()['backfill_applied'])

    def test_reconnect_same_bucket_and_clock_regression(self):
        g = ObservationGaps(1000)
        g.observe(1,T+500);g.observe(2,T+600);g.observe(3,T+400)
        rows = g.snapshot()['items']
        self.assertEqual(rows[0]['reason'],'reconnect')
        self.assertEqual(rows[0]['unobserved_buckets'],0)
        self.assertTrue(rows[1]['clock_regression'])
        self.assertIsNone(rows[1]['unobserved_buckets'])

    def test_unrecoverable_reconnect_never_exposes_reversed_window(self):
        for next_stamp in (T-1,T,T+1000):
            with self.subTest(stamp=next_stamp):
                gap=ObservationGaps(1000)
                gap.observe(1,T)
                row=gap.observe(2,next_stamp)
                self.assertIsNone(row["start_ms"])
                self.assertIsNone(row["end_ms"])

    def test_contradictory_reviewed_session_cannot_claim_coverage(self):
        for calendar in ({"status":"closed","spans":[[555,560]]},
                         {"status":"open","spans":[]}):
            for unit in ("minute","session"):
                with self.subTest(calendar=calendar,unit=unit),self.assertRaisesRegex(ValueError,"invalid reviewed session spans"):
                    classify_reviewed_gap(calendar,[],unit=unit)

    def test_session_rollup_requires_valid_minute_spans(self):
        valid={"status":"open","spans":[[555,600],[610,650]]}
        result=classify_reviewed_gap(valid,[0],unit="session")
        self.assertEqual((result["kind"],result["expected"],result["covered"]),("observed",1,1))
        # A daily aggregate must not bypass the same exchange window validation
        # used when reporting missing individual minutes.
        for spans in ([[555,620],[610,650]],[[600,555]],[[555,1441]]):
            with self.subTest(spans=spans),self.assertRaises(ValueError):
                classify_reviewed_gap({"status":"open","spans":spans},[0],unit="session")

    def test_bounded_copy(self):
        g = ObservationGaps(1000,limit=2)
        for gen in range(1,5):g.observe(gen,T)
        report=g.snapshot()
        self.assertEqual(report['count'],3)
        self.assertTrue(report['truncated'])
        report['items'][0]['reason']='changed'
        self.assertEqual(g.snapshot()['items'][0]['reason'],'reconnect')

    def test_order_and_type(self):
        g = ObservationGaps(1000);g.observe(2,T)
        for gen,t in ((1,T),(2,T-1),(True,T),(2,True)):
            with self.assertRaises(ValueError):g.observe(gen,t)
        self.assertEqual(g.snapshot()['count'],0)

    def test_exact_reconnect_evidence(self):
        g=ObservationGaps(1000)
        g.observe(1,T)
        gap=g.observe(2,T+3000)
        def bar(t):
            return dict(start_ms=t,interval_ms=1000,segment='nse_cm',token='2885',
                        source='authorized_history_fixture',evidence_id=str(t),open='100',
                        high='103',low='99',close='102')
        rows=g.recover(gap,[bar(T+2000),bar(T+1000)],'nse_cm','2885',
                       max_buckets=2,max_span_ms=2000)
        self.assertEqual([r['start_ms'] for r in rows],[T+1000,T+2000])
        self.assertTrue(all(r['backfilled'] and not r['execution_eligible'] for r in rows))
        report=g.snapshot()
        self.assertTrue(report['backfill_applied'])
        self.assertFalse(report['continuity_verified'])
        item=report['items'][0]
        self.assertEqual(item['backfill_status'],'filled')
        self.assertEqual([e['evidence_id'] for e in item['backfill_evidence']],
                         [str(T+1000),str(T+2000)])
        item['backfill_evidence'][0]['evidence_id']='mutated'
        self.assertEqual(g.snapshot()['items'][0]['backfill_evidence'][0]['evidence_id'],str(T+1000))

    def test_unfilled_recovery_is_atomic_and_bounded(self):
        def bar(t,**changes):
            return dict(dict(start_ms=t,interval_ms=1000,segment='nse_cm',token='2885',
                        source='authorized_history_fixture',evidence_id=str(t),open='100',
                        high='103',low='99',close='102'),**changes)
        valid=[bar(T+1000),bar(T+2000)]
        for rows,count,span,reason in [
            (valid,1,2000,'limit_exceeded'),(valid,2,1000,'limit_exceeded'),
            ([],2,2000,'provider_empty'),(valid[:1],2,2000,'partial_coverage'),
            (valid+[bar(T+3000)],2,2000,'limit_exceeded'),
            ([valid[0],valid[0]],2,2000,'invalid_evidence'),
            ([valid[0],bar(T+2000,token='other')],2,2000,'invalid_evidence'),
            ([valid[0],bar(T+3000)],2,2000,'invalid_evidence'),
            ([valid[0],bar(T+2000,high='90')],2,2000,'invalid_evidence'),
            ([valid[0],bar(T+2000,evidence_id='')],2,2000,'invalid_evidence')]:
            with self.subTest(reason=reason,rows=rows,count=count,span=span):
                g=ObservationGaps(1000);g.observe(1,T);gap=g.observe(2,T+3000)
                self.assertEqual(g.recover(gap,rows,'nse_cm','2885',
                                           max_buckets=count,max_span_ms=span),[])
                report=g.snapshot()
                self.assertFalse(report['backfill_applied'])
                self.assertEqual(report['items'][0]['backfill_status'],'unfilled')
                self.assertEqual(report['items'][0]['backfill_reason'],reason)
                self.assertEqual(report['items'][0]['backfill_evidence'],[])

    def test_same_generation_and_clock_regression_not_recoverable(self):
        for generation,stamp in ((1,T+3000),(2,T-1),(2,T)):
            g=ObservationGaps(1000);g.observe(1,T);gap=g.observe(generation,stamp)
            self.assertEqual(g.recover(gap,[],'nse_cm','2885',max_buckets=3,max_span_ms=3000),[])
            self.assertEqual(g.snapshot()['items'][0]['backfill_reason'],'no_recoverable_buckets')


if __name__=='__main__':unittest.main()

from dataclasses import FrozenInstanceError, replace
from datetime import date,timedelta
from unittest import TestCase

from gb_backend.database import continuous_history_plan as p

FIRST=date(2021,1,4)
LAST=date(2026,1,3)
TODAY=date(2026,2,1)
SNAP="a"*64
SESSION_PROOF="b"*64
CONTRACT="c"*64
CANDLES=p.MinuteProof(p.REGULAR_MINUTES,"d"*64)


def calendar():
    for i in range((LAST-FIRST).days+1):
        day=FIRST+timedelta(days=i)
        opened=day.weekday()<5
        series=(p.ExactSeries(CONTRACT,day+timedelta(days=5),"CE"),) if opened else ()
        spans=((555,930),) if opened else ()
        yield p.Session(day,SESSION_PROOF,SESSION_PROOF,opened,series,spans,spans)


def page(snapshot,requested):
    return p.EvidencePage(snapshot,tuple(p.SessionEvidence(row.day,row.equity_digest,
        row.derivative_digest,CANDLES,tuple((k,CANDLES) for k in row.required_series)) for row in requested))


class FiveYearEvidence(TestCase):
    def test_five_year_snapshot_paginates_without_restarting_strategy(self):
        lengths=[]
        def read(snapshot,requested):
            lengths.append(len(requested))
            self.assertEqual(snapshot,SNAP)
            return page(snapshot,requested)
        plan=p.seal_continuous_history(FIRST,LAST,TODAY,SNAP,calendar(),read)
        self.assertEqual(len(plan.sessions),1826)
        self.assertEqual(plan.reviewed_open_count,1305)
        self.assertEqual(sum(lengths),1305)
        self.assertLessEqual(max(lengths),p.HISTORY_PAGE_DAYS)
        self.assertEqual(plan.verified_pages,len(lengths))
        self.assertEqual(plan.evidence_digest,p.seal_continuous_history(FIRST,LAST,TODAY,SNAP,calendar(),page).evidence_digest)
        with self.assertRaises(FrozenInstanceError):plan.sessions[0].is_open=False

    def test_old_mid_and_last_gaps_fail_closed(self):
        for broken in (FIRST,FIRST+timedelta(days=910),LAST-timedelta(days=1)):
            def read(snapshot,requested):
                result=page(snapshot,requested)
                return replace(result,sessions=tuple(
                    replace(r,spot=replace(CANDLES,minutes=p.REGULAR_MINUTES[:-1]))
                    if r.day==broken else r for r in result.sessions))
            with self.subTest(broken=broken), self.assertRaises(p.HistoryGap) as err:
                p.seal_continuous_history(FIRST,LAST,TODAY,SNAP,calendar(),read)
            self.assertEqual(err.exception.day,broken.isoformat())

    def test_snapshot_expiry_and_review_drift_block_replay(self):
        mutate=(
            lambda pg:replace(pg,snapshot_digest="0"*64),
            lambda pg:replace(pg,sessions=(replace(pg.sessions[0],equity_digest="0"*64),)+pg.sessions[1:]),
            lambda pg:replace(pg,sessions=(replace(pg.sessions[0],options=((replace(
                pg.sessions[0].options[0][0],expiry=FIRST+timedelta(days=7)),CANDLES),)),)+pg.sessions[1:]),
        )
        for f in mutate:
            with self.assertRaises(p.HistoryGap):
                p.seal_continuous_history(FIRST,LAST,TODAY,SNAP,calendar(),lambda *args:f(page(*args)))
        with self.assertRaises(p.HistoryGap):
            p.seal_continuous_history(FIRST,LAST,TODAY,SNAP,iter(list(calendar())[1:]),page)

    def test_non_nominal_session_and_unexpired_contract_fail_before_read(self):
        first=next(calendar())
        cases=(replace(first,derivative_spans=((555,940),)),
               replace(first,required_series=(replace(first.required_series[0],expiry=FIRST+timedelta(days=7)),)))
        for row in cases:
            with self.assertRaises(p.HistoryGap):
                p.seal_continuous_history(FIRST,FIRST,FIRST+timedelta(days=7),SNAP,(row,),self.fail)

    def test_reject_same_day_and_extended_ranges_before_read(self):
        for end in (TODAY,LAST+timedelta(days=1)):
            with self.assertRaises(ValueError):
                p.seal_continuous_history(FIRST,end,TODAY,SNAP,(),self.fail)

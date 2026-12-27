"""A single-leg replay must not invent a stale exit or compound an open mark."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from builder.tests.test_premium_contract_scope import fixture, settings, model, gb


class SingleLegExitEvidenceTests(unittest.TestCase):
    def raw(self, second=False):
        raw = settings()
        raw['general'].update(sqoff='09:24', win_to='09:23', max_trades=2 if second else 1)
        raw['cases'][0].update(entry_end='09:23', time_stop=2)
        if second:
            pe = copy.deepcopy(raw['cases'][0])
            pe.update(opt='PE', entry_time='09:23', entry_end='09:23', time_stop=1)
            raw['cases'].append(pe)
        return raw

    def short_ce(self, D):
        for key, ct in list(D.opt.items()):
            if key[1]=='CE':
                keep = ct[0]%1440 <= 561
                D.opt[key] = tuple(a[keep] for a in ct)

    def test_historical_stale_mark_is_not_realized_day_end(self):
        D = fixture()
        self.short_ce(D)
        out = model(D,self.raw())
        self.assertEqual(out['trades'], [])
        self.assertEqual(out['meta']['skipped']['Scheduled single-leg exit bar unavailable'],3)

    def test_paper_past_deadline_has_open_mark_and_explicit_missing_exit(self):
        D = fixture()
        self.short_ce(D)
        D._strict_paper = True
        day = gb.day_int('2026-12-07')
        with patch.object(gb, 'BASE_TF', 1):
            trade, = gb.paper_eval(D,self.raw(),day*1440+565)
        self.assertTrue(trade['open'])
        self.assertEqual(trade['reason'],'OPEN')
        self.assertEqual(trade['exit_evidence_state'],'scheduled_exit_unavailable')
        self.assertEqual([r['kind'] for r in trade['exit_details']],['mark'])

    def test_unresolved_single_leg_cannot_advance_to_next_case(self):
        D = fixture()
        self.short_ce(D)
        out = model(D,self.raw(second=True))
        self.assertEqual(out['trades'], [])
        self.assertEqual(out['meta']['skipped']['Scheduled single-leg exit bar unavailable'],3)
        day = gb.day_int('2026-12-07')
        D._strict_paper = True
        with patch.object(gb, 'BASE_TF', 1):
            paper = gb.paper_eval(D,self.raw(second=True),day*1440+565)
        self.assertEqual(len(paper),1)
        self.assertTrue(paper[0]['open'])
        self.assertEqual(paper[0]['option_type'],'CE')

    def test_missing_exact_deadline_is_not_later_available_open(self):
        D = fixture()
        for key,ct in list(D.opt.items()):
            if key[1]=='CE':
                keep=ct[0]%1440 != 562
                D.opt[key]=tuple(a[keep] for a in ct)
        result=model(D,self.raw())
        self.assertEqual(result['trades'],[])
        self.assertEqual(result['meta']['skipped']['Scheduled single-leg exit bar unavailable'],3)

    def test_valid_observed_early_stop_releases_serial_lane(self):
        D = fixture()
        for key,ct in list(D.opt.items()):
            if key[1]=='CE':
                t,o,h,l,c=ct
                low=l.copy()
                low[t%1440==560]=o[t%1440==560]-2
                keep=t%1440 != 562
                D.opt[key]=tuple(a[keep] for a in (t,o,h,low,c))
        raw=self.raw(second=True)
        raw['cases'][0]['sl']=dict(mode='pts',val=1)
        out=model(D,raw)
        self.assertEqual(len(out['trades']),6)
        self.assertEqual([(r['option_type'],r['reason']) for r in out['trades'][:2]], [('CE','SL'),('PE','Square-off')])
        self.assertNotIn('Scheduled single-leg exit bar unavailable',out['meta']['skipped'])

    def test_open_mark_is_excluded_from_compound_realized_sizing(self):
        D=fixture()
        first=gb.day_int('2026-12-07')
        for key,ct in list(D.opt.items()):
            if key[1]=='CE':
                t,o,h,l,c=ct
                # A large observed mark, but no actual scheduled exit.
                at=(t//1440==first) & (t%1440==561)
                arrays=[a.copy() for a in (o,h,l,c)]
                for a in arrays:
                    a[at]+=110
                keep=(t//1440!=first) | (t%1440<=561)
                D.opt[key]=tuple(a[keep] for a in (t,*arrays))
        raw=self.raw()
        raw['general'].update(size_mode='compound',capital=1000,lots=2,max_lots=10)
        with patch.object(gb,'BASE_TF',1):
            out=gb.backtest(D,raw,light='trades',now=(first+2)*1440+565)['trades']
        self.assertTrue(out[0]['open'])
        self.assertGreater(out[0]['net'],1000.)
        self.assertEqual(out[1]['date'],'2026-12-08')
        self.assertEqual(out[1]['lots'],2)
        self.assertFalse(out[1]['open'])

    def test_open_before_due_has_no_missing_exit_diagnostic(self):
        D=fixture()
        self.short_ce(D)
        day=gb.day_int('2026-12-07')
        with patch.object(gb,'BASE_TF',1):
            trade,=gb.paper_eval(D,self.raw(),day*1440+561)
        self.assertTrue(trade['open'])
        self.assertNotIn('exit_evidence_state',trade)

    def test_complete_exit_still_allows_next_case_and_identical_paper(self):
        D = fixture()
        out = model(D,self.raw(second=True))['trades']
        self.assertEqual(len(out),6)
        self.assertEqual([(t['option_type'],t['reason'],t['out']) for t in out[:2]],
                         [('CE','Time Stop','09:22'),('PE','Square-off','09:24')])
        D._strict_paper = True
        with patch.object(gb,'BASE_TF',1):
            paper = gb.paper_eval(D,self.raw(second=True),gb.day_int(out[0]['date'])*1440+565)
        self.assertEqual(paper, out[:2])


if __name__=='__main__':
    unittest.main()

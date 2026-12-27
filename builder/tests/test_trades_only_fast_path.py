"""Advisor's trades-only shared model must avoid work it never returns."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_advisor_apply_parity as parity
from builder.tests import test_premium_contract_scope as premium
gb=parity.gb


def fixture(basket=False):
    D,raw,_=parity.AdvisorApplyParityTests().fixture()
    if basket:
        ex=D.expiries[0];key=(ex,'PE',100.)
        D.opt[key]=tuple(a.copy() for a in D.opt[(ex,'CE',100.)])
        D.opt_contract_lot[key]=5
        D.strikes[(ex,'PE')]=D.strikes[(ex,'CE')].copy()
        legs=[gb.default_leg('BUY','CE'),gb.default_leg('BUY','PE')]
        for leg in legs:leg.update(sl=dict(mode='pct',val=80),tp=dict(mode='none',val=20))
        raw['cases'][0]['legs']=legs
    return D,raw


def run(D,raw,light='trades'):
    with patch.object(gb,'BASE_TF',1):
        return gb.backtest(D,raw,light=light)


class TradesOnlyFastPathTests(unittest.TestCase):
    def test_timed_single_trades_only_skips_unused_sources_and_statistics(self):
        D,raw=fixture()
        with patch.object(gb,'compute_sources',wraps=gb.compute_sources) as src,patch.object(gb,'calc_stats',wraps=gb.calc_stats) as st:
            out=run(D,raw)
        self.assertEqual(len(out['trades']),60)
        self.assertEqual((src.call_count,st.call_count),(0,0))
        with patch.object(gb,'compute_sources',wraps=gb.compute_sources) as src,patch.object(gb,'calc_stats',wraps=gb.calc_stats) as st:
            stats=run(D,raw,light=True)
        self.assertEqual((src.call_count,st.call_count),(1,3))
        self.assertEqual(stats['stats']['all']['n'],60)
        full=run(D,raw,light=False)
        self.assertEqual(out,dict(trades=full['trades'],meta=full['meta']))

    def test_timed_multi_leg_avoids_nested_reports_and_preserves_trade_receipt(self):
        D,raw=fixture(basket=True)
        with patch.object(gb,'compute_sources',wraps=gb.compute_sources) as src,patch.object(gb,'calc_stats',wraps=gb.calc_stats) as st:
            out=run(D,raw)
        self.assertEqual(len(out['trades']),60)
        self.assertTrue(all(t['basket'] for t in out['trades']))
        self.assertEqual((src.call_count,st.call_count),(0,0))
        full=run(D,raw,light=False)
        self.assertEqual(out,dict(trades=full['trades'],meta=full['meta']))

    def test_standalone_selling_report_remains_complete_and_lean_receipt_exact(self):
        D,raw=fixture(basket=True)
        with patch.object(gb,'BASE_TF',1):
            normalized=gb.norm_settings(raw)
            cfg=gb.unified_to_sell_cfg(normalized,normalized['cases'][0])
            etimes={d:d*1440+560 for d in D.du.tolist()}
            full=gb.sell_backtest(D,cfg,etimes=etimes,time_stop=3)
            with patch.object(gb,'calc_stats',wraps=gb.calc_stats) as st:
                lean=gb.sell_backtest(D,cfg,etimes=etimes,time_stop=3,trades_only=True)
        self.assertEqual(st.call_count,0)
        self.assertEqual(full['stats']['all']['n'],60)
        self.assertIn('margin',full)
        self.assertEqual(lean,dict(trades=full['trades'],meta=full['meta']))

    def test_premium_timed_pool_no_indicator_work_but_condition_remains_observed(self):
        D=premium.fixture();raw=premium.settings()
        raw['cases'][0].update(entry=[],exit=[])
        with patch.object(gb,'compute_sources',wraps=gb.compute_sources) as src,patch.object(gb,'calc_stats',wraps=gb.calc_stats) as st:
            out=run(D,raw)
        self.assertEqual(len(out['trades']),3)
        self.assertEqual((src.call_count,st.call_count),(0,0))
        full=run(D,raw,light=False)
        self.assertEqual(out,dict(trades=full['trades'],meta=full['meta']))
        D=premium.fixture();raw=premium.settings()
        raw['cases'][0].update(trigger='cond',entry_start='09:20',entry=[gb.slot('volume','above','number',100)],exit=[])
        raw['general']['fresh']=False
        D.opt_liq={key:(np.full(len(ct[0]),200.),None,1) for key,ct in D.opt.items()}
        with patch.object(gb,'compute_sources',wraps=gb.compute_sources) as src,patch.object(gb,'calc_stats',wraps=gb.calc_stats) as st:
            actual=run(D,raw)
        self.assertEqual(len(actual['trades']),3)
        self.assertEqual((src.call_count,st.call_count),(3,0))

    def test_active_spot_exit_condition_does_not_reuse_empty_source_cache(self):
        D,raw=fixture()
        run(D,raw)
        raw['cases'][0]['exit']=[gb.slot('close','above','number',99)]
        with patch.object(gb,'compute_sources',wraps=gb.compute_sources) as src:
            out=run(D,raw)
        self.assertEqual(src.call_count,1)
        self.assertEqual(len(out['trades']),60)
        self.assertTrue(all(t['reason']=='Signal Exit' for t in out['trades']))

    def test_nonfinite_pnl_still_rejected_in_trades_only(self):
        D,raw=fixture()
        key=next(iter(D.opt));ct=list(D.opt[key]);ct[1]=ct[1].copy();ct[1][ct[0]%1440==563]=np.nan
        D.opt[key]=tuple(ct)
        with self.assertRaisesRegex(ValueError,'Nonfinite trade P&L'):
            run(D,raw)


if __name__=='__main__':
    unittest.main()

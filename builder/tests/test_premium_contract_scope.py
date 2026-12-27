"""Premium replay computes only contracts reachable by the exact case pool."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import copy
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


def fixture(nstrikes=16, bars=45):
    D = gb.Data()
    D._bars, D._cache = {}, {}
    days = np.arange(gb.day_int('2026-12-07'), gb.day_int('2026-12-10'))
    t = np.concatenate([np.arange(d*1440+555, d*1440+555+bars) for d in days])
    D.t = t
    D.o = D.c = np.repeat([95., 100., 105.], bars)
    D.h, D.l, D.v = D.o+1, D.o-1, np.full(len(t), 100.)
    gb._spot_finish(D, lambda *_: None, view=True)
    D.base = 1
    ex = int(days[-1])+7
    D.expiries, D.exp_range, D.exp_lot = [ex], {ex: (int(t[0]), int(t[-1]))}, {ex: 5}
    strikes = np.arange(92., 92.+nstrikes)
    D.opt, D.opt_contract_lot = {}, {}
    D.strikes = {(ex, typ): strikes for typ in ('CE', 'PE')}
    for typ in ('CE', 'PE'):
        for stk in strikes:
            p = 50 + (stk-92)/2 + np.arange(len(t))*.02
            key = (ex, typ, float(stk))
            D.opt[key] = (t, p, p+1, p-1, p)
            D.opt_contract_lot[key] = 5
    return D


def settings():
    return dict(general=dict(chart='prem', tf=1, win_from='09:15', win_to='09:28', sqoff='09:29',
                     delay=0, slip=0, brokerage=0, charges_pct=0, max_trades=1),
                cases=[dict(trigger='time', entry_time='09:20', entry_end='09:25', time_stop=1,
                            opt='CE', strike=dict(mode='offset', off=0),
                            sl=dict(mode='none'), tp=dict(mode='none'))])


def model(D, raw):
    with patch.object(gb, 'BASE_TF', 1):
        return gb.backtest(D, raw, light='trades')


class PremiumContractScopeTests(unittest.TestCase):
    def test_offset_selected_daily_strikes_only_and_identical_exhaustive_result(self):
        D = fixture()
        raw = settings()
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            out = model(D, raw)
        self.assertEqual(len(out['trades']), 3)
        self.assertEqual([t['option_strike'] for t in out['trades']], [95., 100., 105.])
        self.assertEqual(spy.call_count, 3)
        original = gb.prem_signals
        with patch.object(gb, 'prem_signals', side_effect=lambda D,st,exset,**kw: original(D,st,exset,delay=kw['delay'])):
            exhaustive = model(fixture(), raw)
        self.assertEqual(out, exhaustive)

    def test_changed_strike_pool_expands_cache_then_reuses_exact_signals(self):
        D = fixture()
        raw = settings()
        model(D, raw)
        raw['cases'][0]['strike']['off'] = 1
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            changed = model(D, raw)
        self.assertEqual(spy.call_count, 3)
        self.assertEqual([t['option_strike'] for t in changed['trades']], [96., 101., 106.])
        raw['cases'][0]['strike']['off'] = 0
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            restored = model(D, raw)
        self.assertEqual(spy.call_count, 0)
        self.assertEqual([t['option_strike'] for t in restored['trades']], [95.,100.,105.])

    def test_date_expansion_computes_only_newly_reachable_contracts(self):
        D = fixture()
        raw = settings()
        raw['general'].update({'from':'2026-12-07', 'to':'2026-12-07'})
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            initial = model(D, raw)
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(len(initial['trades']), 1)
        raw['general']['to'] = '2026-12-09'
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            expanded = model(D, raw)
        self.assertEqual(spy.call_count, 2)
        self.assertEqual(expanded, model(fixture(), raw))

    def test_mixed_ce_pe_exact_offset_direction_and_output_parity(self):
        D = fixture()
        raw = settings()
        raw['general']['max_trades'] = 2
        peer = copy.deepcopy(raw['cases'][0])
        peer.update(opt='PE', entry_time='09:23')
        peer['strike']['off'] = 1
        raw['cases'].append(peer)
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            out = model(D, raw)
        self.assertEqual(spy.call_count, 6)
        self.assertEqual([t['option_strike'] for t in out['trades'] if t['option_type']=='PE'], [94.,99.,104.])
        original = gb.prem_signals
        with patch.object(gb, 'prem_signals', side_effect=lambda D,st,exset,**kw: original(D,st,exset,delay=kw['delay'])):
            self.assertEqual(out, model(fixture(), raw))

    def test_premium_target_pool_keeps_all_matching_option_type_strikes(self):
        D = fixture()
        raw = settings()
        raw['cases'][0]['strike'] = dict(mode='prem', prem=55, band=100)
        with patch.object(gb, 'contract_view', wraps=gb.contract_view) as spy:
            out = model(D, raw)
        self.assertEqual(spy.call_count, 16)
        self.assertEqual(len(out['trades']), 3)


if __name__ == '__main__':
    unittest.main()

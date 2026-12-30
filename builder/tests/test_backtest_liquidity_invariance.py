"""GB-09-06: recorded option liquidity is evidence, not a fill filter.

The strategy below uses time only, not volume-dependent conditions. Vary
only its historical option-liquidity observations and ensure modeled
economic outcomes stay identical for single-leg and mixed-side baskets.
"""
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import algo_builder as gb
import test_option_liquidity as fixture


def model_only(value):
    """Exclude evidence-only fields; retain all modeled prices/qty/events/P&L."""
    if isinstance(value, dict):
        return {k:model_only(v) for k,v in value.items()
                if k not in {"liquidity", "exit_liquidity"}}
    if isinstance(value, list):
        return [model_only(v) for v in value]
    return value


class BacktestLiquidityInvariance(unittest.TestCase):
    def check(self, basket):
        baseline = None
        for evidence_state, expected in (("positive", "volume_observed_depth_unknown"),
                                         ("zero", "zero_volume"),
                                         ("missing", "unknown")):
            with self.subTest(basket=basket, evidence=evidence_state), tempfile.TemporaryDirectory() as directory:
                data, key, start = fixture.Tests().fixture(directory)
                day = gb.day_str(start // 1440)
                if not basket:
                    # Single-leg evaluator's canonical archive requires one
                    # consistent lot per expiry. Make the fixture consistent;
                    # basket fixture separately retains its exact per-leg lots.
                    data.exp_lot[key[0]] = 65
                    data.opt_contract_lot[(key[0],"PE",key[2])] = 65
                for option, close in (("CE",102), ("PE",98)):
                    name = (key[0], option, key[2])
                    for column in data.opt[name][1:]:
                        column[2] = close
                    if evidence_state == "missing":
                        del data.opt_liq[name]
                    else:
                        volume, oi, interval = data.opt_liq[name]
                        value = 100 if evidence_state == "positive" else 0
                        data.opt_liq[name] = (np.full_like(volume, value), oi, interval)
                case = dict(on=True, trigger="time", entry_time="09:16",
                            entry=[], exit=[], action="BUY", opt="CE",
                            sl={"mode":"none","val":0}, tp={"mode":"none","val":0})
                if basket:
                    case["legs"]=[dict(action="BUY",opt="CE"),dict(action="SELL",opt="PE")]
                settings = dict(general=dict(tf=1, win_from="09:15", sqoff="09:17", max_trades=1,
                                             slip=0, brokerage=0, charges_pct=0,
                                             **{"from":day,"to":day}), ind={}, cases=[case])
                with patch.object(gb, "make_feed", side_effect=AssertionError("Historical fixture must not contact broker")):
                    result = gb.backtest(data, settings, light="trades")
                trade, = result["trades"]
                self.assertEqual(trade["net"], 230 if basket else 130)
                legs = trade["legs"] if basket else [trade]
                self.assertEqual([leg["qty"] for leg in legs], [65,50] if basket else [65])
                for leg in legs:
                    self.assertEqual(leg["liquidity"]["state"], expected)
                    self.assertFalse(leg["liquidity"]["execution_eligible"])
                    if basket:
                        exit_evidence = leg["exit_liquidity"]
                    else:
                        event, = leg["exit_details"]
                        exit_evidence = event["liquidity"]
                    self.assertEqual(exit_evidence["state"], expected)
                    self.assertFalse(exit_evidence["execution_eligible"])
                economic = model_only(result["trades"])
                if baseline is None:
                    baseline = economic
                else:
                    self.assertEqual(economic, baseline)

    def test_single_leg_time_trigger_does_not_use_liquidity_as_fill_filter(self):
        self.check(basket=False)

    def test_mixed_side_basket_does_not_use_liquidity_as_fill_filter(self):
        self.check(basket=True)

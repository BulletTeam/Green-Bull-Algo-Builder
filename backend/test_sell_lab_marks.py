"""Recorded-entry payoff must preserve recorded premiums without inventing volatility."""
from pathlib import Path
import subprocess
import unittest


class SellLabMarksTests(unittest.TestCase):
    def test_replay_has_no_iv_until_a_sourced_input_is_present(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "builder/ui/js/50_sell_lab.js").read_text()
        replay = (root / "builder/ui/js/34_tradechart.js").read_text()
        checks = """
const assert = require('node:assert/strict');
const entry = recordedEntryPayoff({date:'2026-12-03',in:'09:30',spot:100,expiry:'2026-12-10',
  side:'BUY CE 100',qty:10,lots:1,entry:4,option_type:'CE',option_strike:100});
const scenario = {spot:0, iv:0, day:0};
const unpriced = payoffCalc(entry, scenario);
assert.equal(unpriced.now, null);
assert.equal(unpriced.nd, null);
assert.equal(unpriced.pop, null);
assert.equal(unpriced.t0.every(v => v === null), true);
assert.equal(unpriced.mn, -40);
const withLegIV = {...entry, legs:entry.legs.map(leg => ({...leg, iv:18}))};
assert.ok(Number.isFinite(payoffCalc(withLegIV, scenario).now));
assert.equal(payoffCalc(withLegIV, scenario).pop, null);
"""
        subprocess.run(["node", "-"], input=source + "\n" + replay + "\n" + checks, text=True, check=True)

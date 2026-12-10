"""GB-04-11 wiring: schedule-based charges in the paper ledger, execution-quality rows, builder/backend math parity."""
import json
import unittest
from decimal import Decimal as D
import test_paper_integrity as base
from gb_backend.execution import transaction_cost as bk

SCHED = {'source': 'test-fixture', 'effective_from': '2026-01-01', 'gst_pct': 18,
         'rules': {'brokerage': {'flat': 10, 'gst': True}, 'stt': {'pct': '1', 'sides': ['SELL']}}}


class Wiring(unittest.TestCase):
    # Reuse the fixture without importing its tests into this suite or
    # deleting the integrity suite from unittest discovery as a side effect.
    setUp=base.Tests.setUp
    tearDown=base.Tests.tearDown
    quote=base.Tests.quote
    call=base.Tests.call
    order=base.Tests.order

    def test_schedule_charges_and_ledger_reconcile(self):
        self.assertTrue(self.call('costsched', {'schedule': SCHED})['ok'])
        self.assertTrue(self.order(qty=5)['ok'])            # BUY 5 @100: 10 + 18% gst = 11.8
        self.price = 110
        self.assertTrue(self.order(side='SELL', qty=5)['ok'])  # SELL 5 @110: 11.8 + stt 5.5 = 17.3
        s = self.call('status')
        self.assertAlmostEqual(s['trades'][0]['charges'], 11.8 + 17.3, places=6)  # entry fee allocated + exit
        self.assertTrue(s['accounting']['complete'])
        self.assertAlmostEqual(s['accounting']['difference'], 0, places=6)
        self.assertAlmostEqual(s['account']['cash'], 1000 + 50 - 11.8 - 17.3, places=6)

    def test_invalid_schedule_rejected_and_clear(self):
        self.assertFalse(self.call('costsched', {'schedule': {'source': 'x'}})['ok'])
        self.call('costsched', {'schedule': SCHED})
        r = self.call('costsched', {'schedule': {}})
        self.assertIsNone(r['schedule'])
        self.assertTrue(self.order(qty=1)['ok'])             # legacy flat fee again
        self.assertEqual(self.call('status')['positions'][0]['entry_fee'], 1)

    def test_execq_rows_and_isolation(self):
        self.assertTrue(self.order(qty=2)['ok'])
        e = self.call('execq')
        self.assertEqual(e['orders'], 1)
        r = e['rows'][0]
        self.assertEqual((r['ref_price'], r['fill_price'], r['slippage_bps']), (100, 100, 0))
        self.assertEqual(r['explicit_cost'], 1)              # legacy flat brokerage, no schedule
        self.assertIsNone(r['cost_json'])
        self.assertEqual(self.call('execq', uid='other')['orders'], 0)

    def test_execq_with_schedule_has_breakdown(self):
        self.call('costsched', {'schedule': SCHED})
        self.assertTrue(self.order(qty=2)['ok'])
        r = self.call('execq')['rows'][0]
        self.assertIn('"brokerage"', r['cost_json'])
        self.assertIn('"unknown"', r['cost_json'])
        self.assertAlmostEqual(r['explicit_cost'], 11.8, places=6)

    def test_split_close_allocates_entry_fees_and_keeps_other_owner_separate(self):
        self.assertTrue(self.call('costsched',{'schedule':SCHED})['ok'])
        self.assertTrue(self.order(qty=4)['ok'])
        self.price=110
        self.assertTrue(self.order(side='SELL',qty=1)['ok'])
        opened=self.call('status')
        self.assertAlmostEqual(opened['account']['open_entry_fees'],8.85)
        self.price=90
        self.assertTrue(self.order(side='SELL',qty=3)['ok'])
        settled=self.call('status')
        rows=self.call('execq')
        self.assertEqual(rows['orders'],3)
        self.assertAlmostEqual(rows['total_explicit_cost'],39.2)
        self.assertAlmostEqual(sum(t['charges'] for t in settled['trades']),39.2)
        self.assertAlmostEqual(settled['account']['cash'],940.8)
        self.assertAlmostEqual(settled['accounting']['difference'],0)
        self.assertEqual(settled['positions'],[])
        self.assertTrue(all(json.loads(row['cost_json'])['unknown'] for row in rows['rows']))
        self.assertIsNone(self.call('costsched',uid='other')['schedule'])
        self.assertEqual(self.call('execq',uid='other')['orders'],0)

    def test_builder_backend_parity(self):
        ns = self.ns
        for side, q, p in (('BUY', 7, '123.45'), ('SELL', 250, '9.5')):
            a, b = ns['tc_fill_cost'](SCHED, side, q, p), bk.fill_cost(SCHED, side, q, p)
            self.assertEqual((a['components'], a['total'], a['unknown']), (b['components'], b['total'], b['unknown']))
        self.assertEqual(ns['tc_slippage_bps']('SELL', 100, '99.9'), bk.slippage_bps('SELL', 100, '99.9'))


if __name__ == '__main__':
    unittest.main()

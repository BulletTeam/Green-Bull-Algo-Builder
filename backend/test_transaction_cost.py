import unittest
from decimal import Decimal as D
from gb_backend.execution.transaction_cost import (execution_quality, fill_cost, round_trip_drag,
                                                    slippage_bps, validate_schedule)

S = {'source': 'test-fixture', 'effective_from': '2026-01-01', 'gst_pct': 18,
     'rules': {'brokerage': {'pct': '0.03', 'cap': 20, 'gst': True},
               'stt': {'pct': '0.1', 'sides': ['SELL']},
               'exchange': {'pct': '0.00297', 'gst': True}}}


class T(unittest.TestCase):
    def test_buy_and_sell_components(self):
        b = fill_cost(S, 'BUY', 100, 1000)           # turnover 100000
        self.assertEqual(b['components']['brokerage'], D(20))   # 30 capped to 20
        self.assertEqual(b['components']['stt'], 0)
        self.assertEqual(b['components']['exchange'], D('2.97'))
        self.assertEqual(b['components']['gst'], (D(20) + D('2.97')) * D('0.18'))
        s = fill_cost(S, 'SELL', 100, 1000)
        self.assertEqual(s['components']['stt'], D(100))
        self.assertEqual(s['unknown'], ['sebi', 'stamp', 'other'])  # never zero-filled

    def test_validation(self):
        for bad in ({}, {'source': 'x', 'effective_from': 'y', 'rules': {'nope': {'pct': 1}}},
                    {'source': 'x', 'effective_from': 'y', 'rules': {'stt': {'pct': -1}}},
                    {'source': 'x', 'effective_from': 'y', 'rules': {'stt': {'pct': 1, 'gst': True}}},
                    {'source': 'x', 'effective_from': 'y', 'rules': {'stt': {'pct': float('nan')}}}):
            with self.assertRaises(ValueError):
                validate_schedule(bad)
        for a in (('HOLD', 1, 1), ('BUY', 0, 1), ('BUY', 1, 0), ('BUY', True, 1)):
            with self.assertRaises(ValueError):
                fill_cost(S, *a)

    def test_slippage_sign(self):
        self.assertEqual(slippage_bps('BUY', 100, '100.10'), D(10))
        self.assertEqual(slippage_bps('SELL', 100, '99.90'), D(10))
        self.assertEqual(slippage_bps('SELL', 100, '100.10'), D(-10))

    def test_execution_quality(self):
        q = execution_quality(S, 'BUY', 100, 1000, [(60, 1001), (40, 1002)])
        self.assertEqual(q['status'], 'complete')
        self.assertEqual(q['vwap'], D('1001.4'))
        self.assertEqual(q['slippage_amount'], D(140))
        self.assertEqual(q['implementation_shortfall'], D(140) + q['explicit_cost'])
        p = execution_quality(S, 'BUY', 100, 1000, [(30, 1000)])
        self.assertEqual((p['status'], p['unfilled_qty']), ('partial', 70))
        self.assertEqual(execution_quality(S, 'BUY', 5, 10, [])['status'], 'no_fills')
        with self.assertRaises(ValueError):
            execution_quality(S, 'BUY', 10, 100, [(11, 100)])

    def test_trade_date_and_stress_keep_model_cost_separate(self):
        from gb_backend.execution.transaction_cost import cost_stress
        with self.assertRaisesRegex(ValueError,"not effective"):
            fill_cost(S,"BUY",10,100,as_of="2025-12-31")
        known=fill_cost(S,"BUY",10,100,as_of="2026-01-02")
        self.assertEqual(known["cost_coverage"],"partial")
        stress=cost_stress(S,"SELL",10,1000,[50,0],as_of="2026-01-02")
        self.assertFalse(stress["execution_eligible"])
        self.assertIsNone(stress["actual_fees"])
        first,last=stress["scenarios"]
        self.assertEqual(first["shock_bps"],0)
        self.assertEqual(last["modeled_fill"],995)
        self.assertEqual(last["slippage_amount"],50)
        self.assertEqual(last["known_shortfall"],last["known_fees"]+50)
        self.assertEqual(last["unknown_components"],["sebi","stamp","other"])

    def test_drag(self):
        self.assertEqual(round_trip_drag(1000, 50), {'net_pnl': D(950), 'cost_drag_pct': D(5)})
        self.assertIsNone(round_trip_drag(-10, 5)['cost_drag_pct'])


if __name__ == '__main__':
    unittest.main()

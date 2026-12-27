"""An OI chain must not fabricate balances or price/OI quadrants."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class OIChainEvidenceTests(unittest.TestCase):
    def rows(self):
        return [dict(strike=100, ce_oi=10, pe_oi=20, ce_oi_chg=5, pe_oi_chg=3,
                     ce_ltp_chg=-2, pe_ltp_chg=1),
                dict(strike=110, ce_oi=30, pe_oi=40, ce_oi_chg=0, pe_oi_chg=0)]

    def run_chain(self, rows, spot=110):
        return gb.fno_live_oi_layer(dict(spot=spot, rows=rows))

    def test_missing_static_observation_does_not_activate_tier2(self):
        rows = self.rows()
        rows[0].pop('pe_oi')
        out = self.run_chain(rows)
        self.assertFalse(out['tier2_active'])
        self.assertIsNone(out.get('pcr'))
        self.assertIsNone(out.get('max_pain'))

    def test_duplicate_strike_cannot_double_count_pcr_and_overwrite_walls(self):
        rows = self.rows()
        rows.append(dict(rows[0], ce_oi=1000))
        self.assertFalse(self.run_chain(rows)['tier2_active'])

    def test_missing_price_change_preserves_static_chain_not_fabricated_flow(self):
        rows = self.rows()
        rows[0].pop('ce_ltp_chg')
        out = self.run_chain(rows)
        self.assertTrue(out['tier2_active'])
        self.assertEqual(out['pcr'], 1.5)
        self.assertEqual(out['ce_flow'], {})
        self.assertFalse(out['oi_flow_available'])
        self.assertEqual(out['oi_bias'], 0)

    def test_flat_price_with_changing_oi_is_no_quadrant(self):
        rows = self.rows()
        rows[0]['ce_ltp_chg'] = 0
        out = self.run_chain(rows)
        self.assertTrue(out['tier2_active'])
        self.assertIsNone(out['ce_dominant'])
        self.assertFalse(out['oi_flow_available'])

    def test_exact_complete_chain_keeps_pcr_pain_walls_and_flow(self):
        out = self.run_chain(self.rows())
        self.assertTrue(out['tier2_active'])
        self.assertEqual((out['pcr'], out['max_pain']), (1.5, 110.))
        self.assertEqual((out['resistance_wall'], out['support_wall']), (110., 110.))
        self.assertEqual(out['ce_flow'], {'INSTITUTIONAL_WRITING': 5.})
        self.assertEqual(out['pe_flow'], {'FRESH_BUYING': 3.})
        self.assertEqual(out['oi_bias'], -1)
        self.assertTrue(out['pinning'])

    def test_known_zero_change_differs_from_missing_change(self):
        rows = self.rows()
        for row in rows:
            row.update(ce_oi_chg=0, pe_oi_chg=0)
        out = self.run_chain(rows)
        self.assertTrue(out['oi_flow_available'])
        self.assertEqual(out['ce_flow'], {})
        self.assertEqual(out['oi_bias'], 0)
        rows[1].pop('pe_oi_chg')
        out = self.run_chain(rows)
        self.assertFalse(out['oi_flow_available'])
        self.assertTrue(out['tier2_active'])

    def test_empty_oi_and_invalid_strike_are_not_market_evidence(self):
        rows = self.rows()
        for row in rows:
            row.update(ce_oi=0, pe_oi=0)
        self.assertFalse(self.run_chain(rows)['tier2_active'])
        rows = self.rows()
        rows[0]['strike'] = float('nan')
        self.assertFalse(self.run_chain(rows)['tier2_active'])

    def test_dominant_tied_flow_is_not_input_order_dependent(self):
        rows = self.rows()
        rows[1].update(ce_oi_chg=-5, ce_ltp_chg=-1)
        a = self.run_chain(rows)
        b = self.run_chain(list(reversed(rows)))
        self.assertEqual(a, b)
        self.assertIsNone(a['ce_dominant'])
        self.assertEqual(a['oi_bias'], 0)

    def test_invalid_and_zero_static_values_are_not_fake_levels(self):
        rows = self.rows()
        rows[0]['ce_oi'] = -1
        self.assertFalse(self.run_chain(rows)['tier2_active'])
        rows = self.rows()
        for row in rows:
            row['ce_oi'] = 0
        out = self.run_chain(rows, spot='unknown')
        self.assertTrue(out['tier2_active'])
        self.assertIsNone(out['pcr'])
        self.assertIsNone(out['resistance_wall'])
        self.assertIsNone(out['pinning'])


if __name__ == '__main__':
    unittest.main()

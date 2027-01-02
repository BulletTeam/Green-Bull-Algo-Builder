import unittest
from gb_backend.web.pg_identity_api import resolve_quant_mode


class QuantLabModeTests(unittest.TestCase):
    def test_default_is_off(self):
        self.assertEqual(resolve_quant_mode({}),("off",False))

    def test_browser_test_never_live(self):
        self.assertEqual(resolve_quant_mode({"GB_QUANT_LAB_MODE":"browser_test","GB_LIVE_EXECUTION":"off"}),("browser_test",True))
        with self.assertRaises(ValueError):
            resolve_quant_mode({"GB_QUANT_LAB_MODE":"browser_test","GB_LIVE_EXECUTION":"authorized"})

    def test_lab_live_serves_lab_and_does_not_enable_live(self):
        self.assertEqual(resolve_quant_mode({"GB_QUANT_LAB_MODE":"lab_live"}),("lab_live",True))
        self.assertEqual(resolve_quant_mode({"GB_QUANT_LAB_MODE":"lab_live","GB_LIVE_EXECUTION":"authorized"}),("lab_live",True))

    def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            resolve_quant_mode({"GB_QUANT_LAB_MODE":"live"})


if __name__=="__main__":
    unittest.main()

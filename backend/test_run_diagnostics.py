"""Read-only diagnostic projection, without a broker or private feed access."""
import unittest
from gb_backend.workspace.run_diagnostics import _candle,_shared_feed,_public_strategy
from gb_backend.strategy.pg_strategy_library import _validate


class DiagnosticProjectionTests(unittest.TestCase):
    stamp=1796260500000

    def bar(self,stamp=None,**kw):
        row=dict(start_ms=self.stamp if stamp is None else stamp,
                 open="100",high="103",low="99",close="101",
                 token="PRIVATE-TOKEN",source="PRIVATE-PROVIDER",volume=900)
        row.update(kw)
        return row

    def test_entitlement_gate_and_fixed_projection(self):
        raw=dict(state="receiving",chart=dict(closed=[self.bar()],
                 current=self.bar(self.stamp+60000),
                 last_observed_second=self.bar(self.stamp+61000)))
        for denied in (False,1,None,"true"):
            result=_shared_feed(raw,denied)
            self.assertEqual(result["state"],"receiving")
            self.assertFalse(result["market_data_authorized"])
            self.assertEqual(result["bars"],[])
            self.assertIsNone(result["current"])
            self.assertIsNone(result["coverage"])
        result=_shared_feed(raw,True)
        self.assertEqual(result["bars"][0]["close"],"101")
        self.assertIsNone(result["bars"][0]["volume"])
        self.assertFalse(result["bars"][0]["continuity_verified"])
        self.assertEqual(result["coverage"]["retained"],1)
        self.assertIsNotNone(result["current"])
        self.assertIsNotNone(result["last_observed_second"])
        self.assertNotIn("PRIVATE",str(result))

    def test_bad_duplicate_out_of_order_and_stale_marks(self):
        raw=dict(state="receiving",chart=dict(closed=[self.bar(),
            self.bar(),self.bar(self.stamp+120000,high="98"),
            self.bar(self.stamp+60000),self.bar()],
            current=self.bar(),last_observed_second=self.bar(self.stamp-1000)))
        result=_shared_feed(raw,True)
        self.assertEqual(len(result["bars"]),2)
        self.assertEqual(result["coverage"]["discarded"],3)
        self.assertIsNone(result["current"])
        self.assertIsNone(result["last_observed_second"])
        for invalid in (self.bar(close="NaN"),self.bar(open=True),
                        self.bar(stamp=self.stamp+1),self.bar(stamp=10**18)):
            self.assertIsNone(_candle(invalid,60000))
        self.assertIsNone(_candle(self.bar(),0))
        self.assertEqual(_shared_feed({"state":{"secret":"x"}},True)["state"],"unavailable")

    def test_bounded_history_coverage(self):
        raw=dict(state="receiving",chart=dict(closed=[self.bar(self.stamp+i*60000) for i in range(405)]))
        result=_shared_feed(raw,True)
        self.assertEqual(result["coverage"],dict(retained=400,discarded=0,truncated=True,continuity_verified=False))
        self.assertEqual(result["bars"][0]["start_ms"],self.stamp+5*60000)

    def test_public_revision_validates_exact_digest_and_rejects_secrets(self):
        settings=dict(general={},ind={},cases=[])
        _,_,digest=_validate("Public","N50",settings)
        row=dict(name="Public",code="123456789012345678901234",instrument="N50",
                 settings=settings,owner_id="PRIVATE-OWNER")
        self.assertEqual(_public_strategy(row,digest),dict(name="Public",code=row["code"],settings=settings))
        self.assertIsNone(_public_strategy(row,"a"*64))
        self.assertIsNone(_public_strategy(None,digest))
        secret=dict(general={"api_key":"private"},ind={},cases=[])
        self.assertIsNone(_public_strategy(dict(row,settings=secret),digest))


if __name__=="__main__":
    unittest.main()

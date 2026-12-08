"""Historical research catalog receipt contract through real workspace methods."""
from datetime import datetime,timezone
from unittest import TestCase
from unittest.mock import patch
from gb_backend.workspace.groww import GrowwMixin,Denied
from gb_backend.ai.research_evidence import canonical


class Fixture(GrowwMixin):
    def __init__(self):
        self.reads=[]
    def _lab_historical_read(self,token,account,read):
        self.reads.append(("groww",token,account))
        return dict(read(None,"fixture",datetime(2025,2,1,tzinfo=timezone.utc)),
                    account_id=account,live=False,execution_eligible=False)
    def _lab_archived_read(self,token,read):
        from gb_backend.ai.market_workbench import seal
        self.reads.append(("archive",token,None))
        return seal(dict(read(None),account_id=None,archive_source=True))


class CatalogScopeTests(TestCase):
    def verify_receipt(self,r):
        data=dict(r);digest=data.pop("evidence_sha256")
        self.assertEqual(digest,canonical(data)[1])
        self.assertFalse(r["execution_eligible"])

    def test_broker_scope_and_digest(self):
        f=Fixture()
        with patch("gb_backend.brokers.groww.groww_historical_research.expiry_list",return_value=["2025-01-30"]),patch(
            "gb_backend.brokers.groww.groww_historical_research.contract_list",return_value=[dict(strike="24000",symbol="fixture")]):
            a=f.lab_historical_expiries("token",dict(account_id="acct",underlying="NIFTY",year=2025,month=1))
            b=f.lab_historical_contracts("token",dict(account_id="acct",underlying="NIFTY",expiry="2025-01-30",prefix="24",after=0))
        self.assertEqual((a["year"],a["month"],a["account_id"]),(2025,1,"acct"))
        self.assertEqual((b["prefix"],b["after"],b["expiry"]),("24",0,"2025-01-30"))
        self.verify_receipt(a);self.verify_receipt(b)
        self.assertEqual(f.reads,[("groww","token","acct")]*2)

    def test_archive_scope_never_substitutes_broker(self):
        f=Fixture()
        with patch("gb_backend.database.derivative_reader.lab_expiries",return_value=dict(underlying="NIFTY",expiries=[])),patch(
            "gb_backend.database.derivative_reader.lab_contracts",return_value=dict(underlying="NIFTY",expiry="2025-01-30",contracts=[],next=None)):
            a=f.lab_historical_expiries("token",dict(account_id=None,underlying="NIFTY",year=2025,month=1))
            b=f.lab_historical_contracts("token",dict(account_id=None,underlying="NIFTY",expiry="2025-01-30",prefix="",after=100))
        self.assertTrue(a["archive_source"] and b["archive_source"])
        self.assertEqual(a["year"],2025)
        self.assertEqual(b["after"],100)
        self.verify_receipt(a);self.verify_receipt(b)
        self.assertEqual(f.reads,[("archive","token",None)]*2)

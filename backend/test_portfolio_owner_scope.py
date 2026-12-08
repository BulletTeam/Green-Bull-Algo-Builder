"""Owner-scoped portfolio queries and lossless legacy selection regressions."""
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from gb_backend.workspace import portfolio as p


class OwnerPortfolio(p.PortfolioMixin):
    def __init__(self):
        self.owner=uuid4()
        self.connection=object()

    @contextmanager
    def workspace(self,token):
        yield self.connection,self.owner


class PortfolioScopeTests(TestCase):
    def test_legacy_amount_bound(self):
        self.assertEqual(p.legacy_amount("12.500"),Decimal("12.500"))
        for raw in (True,"NaN","Infinity","1e1000000","1e-1000000","0","-1"):
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                p.legacy_amount(raw)

    def test_ambiguous_archive_identity_cannot_be_adopted(self):
        payload={"records":{"portfolios":[{"holding_id":"duplicate"},{"holding_id":"duplicate"}],"watchlists":[]}}
        with self.assertRaisesRegex(ValueError,"ambiguous"):
            p.legacy_selection(payload,{"duplicate"},set())

    def test_every_read_and_delete_binds_the_owner(self):
        fixture=OwnerPortfolio()
        captured=[]
        def query(c,sql,**kw):
            captured.append((sql,kw))
            return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:[]),rowcount=1)
        with patch.object(p,"q",side_effect=query):
            self.assertEqual(fixture.holdings("token")["items"],[])
            self.assertEqual(fixture.watchlist("token")["items"],[])
            fixture.remove_holding("token",dict(id=str(uuid4()),revision=1))
            fixture.remove_watch("token",dict(id=str(uuid4())))
        self.assertEqual(len(captured),4)
        for sql,params in captured:
            self.assertIn("owner_id=:u",sql)
            self.assertEqual(params["u"],fixture.owner)

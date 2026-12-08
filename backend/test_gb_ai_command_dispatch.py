"""Offline regression for the authenticated GB AI command dispatch boundary."""
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from unittest import TestCase
from gb_backend.database.pg_market import MarketMixin
from gb_backend.ai.gb_ai import RESEARCH_TASKS


class Fixture(MarketMixin):
    def __init__(self):
        self.identity=SimpleNamespace(transaction=lambda:nullcontext(object()))
        self.calls=[]
        self.auth=[]
        self.deny_release=False

    def principal(self,c,token):
        self.auth.append(token)
        if self.deny_release and len(self.auth)>1:
            raise PermissionError("revoked")

    def instrument_research(self,token,selection,**kw):
        self.calls.append((token,selection,kw))
        return dict(**selection,source="stored_yahoo_daily",live=False,execution_eligible=False,
                    status="no_history",bars=[],metrics={})


class GBCommandDispatchTests(TestCase):
    def test_all_read_only_commands_fetch_authorized_evidence(self):
        selection=dict(exchange="NSE",symbol="TEST")
        for task in RESEARCH_TASKS:
            fixture=Fixture()
            r=fixture.gb_ai_command("owner-token",dict(command="Hey GB "+task,context=selection,through_day="2025-01-02"))
            self.assertEqual(r["task"],task)
            self.assertFalse(r["execution_eligible"])
            self.assertEqual(r["through_day"],"2025-01-02")
            self.assertEqual(len(fixture.calls),1)
            self.assertEqual(fixture.calls[0][:2],("owner-token",selection))
            self.assertEqual(fixture.calls[0][2]["through_day"],date(2025,1,2))
            self.assertEqual(fixture.auth,["owner-token","owner-token"])

    def test_no_selection_and_unsupported_commands_never_read_market(self):
        for command in ("Hey GB","Hey GB buy NSE:TEST","Hey GB levels"):
            fixture=Fixture()
            r=fixture.gb_ai_command("owner-token",dict(command=command,context=None))
            self.assertFalse(r["execution_eligible"])
            self.assertEqual(fixture.calls,[])

    def test_revoke_before_release(self):
        fixture=Fixture()
        fixture.deny_release=True
        with self.assertRaises(PermissionError):
            fixture.gb_ai_command("owner-token",dict(command="Hey GB levels NSE:TEST",context=None))
        self.assertEqual(len(fixture.calls),1)

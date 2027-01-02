"""Offline expiry catalog, exact futures scheduler and budget fence regressions."""
from contextlib import nullcontext
from datetime import date, datetime, timezone
import json
from io import StringIO
from contextlib import redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import private_upstox_auto_futures as auto
from config import INSTR
from gb_backend.database import private_upstox_futures as future

OWNER,ACCOUNT=uuid4(),uuid4()
NOW=datetime(2027,1,2,4,tzinfo=timezone.utc)
TODAY=date(2027,1,2)
FIRST=date(2026,12,27)
EXPIRY="2026-12-28"
PIN=(ACCOUNT,(3,NOW))
REVIEW=("a"*64,[[555,556]])
CODES=("BN","FIN","N50","SEN")


def listing(code):
    token=str(1200+CODES.index(code))
    segment="BSE_FO" if code=="SEN" else "NSE_FO"
    key=segment+"|"+token+"|28-12-2026"
    return dict(instrument_key=key,expiry=EXPIRY,segment=segment,exchange_token=token,
                underlying_key=INSTR[code]["key"],underlying_type="INDEX",
                instrument_type="FUT",lot_size=30,trading_symbol=code+" DEC FUT")


def success(data):
    return 200,dict(status="success",data=data)


class AutoFutureTests(TestCase):
    def setUp(self):
        self.state=Path("/private-future-fixture")
        self.position=None
        self.identity=Mock()
        self.identity.workspaces.workspace.return_value=nullcontext(Mock())
        self.requests=[]
        self.intakes=[]

    def read(self,path):
        if self.position is None:
            raise FileNotFoundError
        return json.dumps(self.position).encode()

    def save(self,state,value):
        self.assertEqual(state,self.state)
        self.position=value

    def request(self,url):
        self.requests.append(url)
        if url.endswith("/user/profile"):
            return success(dict(user_id="FIXTURE",is_active=True))
        if "/expiries?" in url:
            return success([EXPIRY])
        if "/future/contract?" in url:
            under=parse_qs(urlsplit(url).query)["instrument_key"][0]
            code=next(k for k in CODES if INSTR[k]["key"]==under)
            return success([listing(code)])
        if "/historical-candle/" in url:
            return success(dict(candles=[["2026-12-27T09:15:00+05:30",10,11,9,10,1,2]]))
        self.fail("Unexpected URL")

    def factory(self,owner,account,subject,token):
        self.assertEqual((owner,account,subject,token),(OWNER,ACCOUNT,"FIXTURE","fixture"))
        return nullcontext(self.request)

    def intake(self,identity,owner,code,day,expiry,key,**kw):
        self.assertEqual(kw["pin"],PIN)
        self.assertTrue(kw["resume"])
        self.assertEqual(kw["expected_review"],REVIEW)
        self.assertEqual(kw["expected_identity"]["source_key"],key)
        proof,rows=kw["fetch"]("fixture","FIXTURE",code,key,expiry,day)
        self.assertEqual(proof,kw["expected_identity"])
        self.assertTrue(rows)
        self.intakes.append((code,day,expiry,key))
        return dict(state="stored")

    def run_cycle(self,**kw):
        args=dict(today=TODAY,first=FIRST,instruments=CODES,
                  budget_request_factory=self.factory,
                  calendar=lambda *_:REVIEW,review=lambda *_:REVIEW,intake=self.intake)
        args.update(kw)
        with (patch.object(auto,"_role",return_value="owner"),
              patch.object(auto,"_binding",return_value=(ACCOUNT,"FIXTURE",PIN[1],"fixture")),
              patch.object(auto.archive,"selected_account",return_value=PIN[1]),
              patch.object(auto,"read_private",side_effect=self.read),
              patch.object(auto,"save",side_effect=self.save)):
            return auto.run(self.identity,OWNER,self.state,**args)

    def start_last_eligible(self):
        self.position=dict(scope=auto._scope(OWNER,ACCOUNT,FIRST,CODES),
                           cursor=[FIRST.isoformat(),0,"",""])

    def test_missing_shared_budget_never_reads_token_or_provider(self):
        with patch.object(auto,"_binding") as binding:
            report=auto.run(self.identity,OWNER,self.state,today=TODAY)
        binding.assert_not_called()
        self.assertEqual(report["state"],"shared_upstox_budget_unavailable")
        self.assertFalse(report["coverage_verified"])
        self.assertEqual(report["metered_request_attempts"],0)

    def test_cli_without_shared_budget_does_not_open_vault_or_state(self):
        output=StringIO()
        argv=["--owner",str(OWNER),"--directory","/vault","--pg-data-directory","/data",
              "--state-directory","/state/futures","--scheduler-state-directory","/state",
              "--scheduler-home","/home"]
        with (patch.object(auto,"from_vault") as vault,
              patch.object(auto,"secure_directory") as state,
              redirect_stdout(output)):
            self.assertEqual(auto.main(argv),1)
        vault.assert_not_called()
        state.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["state"],"shared_upstox_budget_unavailable")

    def test_bounded_resume_all_four_exact_expired_contracts(self):
        self.start_last_eligible()
        first=self.run_cycle()
        self.assertEqual(first["state"],"cycle_bounded")
        self.assertEqual(first["metered_request_attempts"],auto.MAX_REQUESTS)
        self.assertEqual([x[0] for x in self.intakes],["BN","FIN"])
        self.assertEqual(self.position["cursor"],[FIRST.isoformat(),2,"",""])
        self.requests.clear()
        second=self.run_cycle()
        self.assertEqual(second["state"],"sweep_finished")
        self.assertEqual([x[0] for x in self.intakes],list(CODES))
        self.assertEqual(len(self.requests),second["metered_request_attempts"])
        self.assertEqual(second["wraps"],1)
        self.assertEqual(self.position["cursor"],["2027-01-01",0,"",""])
        self.assertFalse(second["coverage_verified"])
        self.assertNotIn("fixture",str(self.position))

    def test_calendar_unknown_does_not_request_and_wraps(self):
        report=self.run_cycle(first=date(2027,1,1),instruments=["BN"],calendar=lambda *_:None)
        self.assertEqual(report["calendar_unavailable"],1)
        self.assertEqual(report["wraps"],1)
        self.assertEqual(self.requests,[])
        self.assertFalse(report["coverage_verified"])

    def test_candle_request_refused_when_calendar_changes(self):
        self.start_last_eligible()
        original=self.position.copy()
        report=self.run_cycle(review=lambda *_:("b"*64,REVIEW[1]))
        self.assertEqual(report["state"],"calendar_changed")
        self.assertFalse(any("/historical-candle/" in x for x in self.requests))
        self.assertEqual(self.position,original)

    def test_budget_and_provider_rate_fences_do_not_advance(self):
        self.start_last_eligible()
        original=self.position.copy()
        def rate(url):
            self.requests.append(url)
            if "/historical-candle/" in url:
                return 429,{}
            return self.request(url)
        factory=lambda *args:nullcontext(rate)
        report=self.run_cycle(budget_request_factory=factory)
        self.assertEqual(report["state"],"rate_limited")
        self.assertEqual(report["attempted"],1)
        self.assertEqual(self.position,original)
        self.assertFalse(report["coverage_verified"])

    def test_already_stored_never_repeats_candles(self):
        self.start_last_eligible()
        def retained(*args,**kw):
            self.assertTrue(kw["resume"])
            self.assertEqual(kw["pin"],PIN)
            return dict(state="already_stored")
        report=self.run_cycle(intake=retained)
        self.assertGreaterEqual(report["already_stored"],1)
        self.assertEqual(report["attempted"],0)
        self.assertFalse(any("/historical-candle/" in x for x in self.requests))

    def test_incomplete_exact_candles_are_not_published_as_coverage(self):
        self.start_last_eligible()
        def sparse(*args,**kw):
            self.intake(*args,**kw)
            return dict(state="incomplete_candles")
        report=self.run_cycle(intake=sparse)
        self.assertGreaterEqual(report["incomplete_candles"],1)
        self.assertEqual(report["stored"],0)
        self.assertFalse(report["coverage_verified"])

    def test_plus_entitlement_and_explicit_shared_budget_fence(self):
        self.start_last_eligible()
        original=self.position.copy()
        def denied(url):
            if "/expiries?" in url:
                return 403,{"errors":[{"errorCode":"UDAPI1149"}]}
            return self.request(url)
        r=self.run_cycle(budget_request_factory=lambda *args:nullcontext(denied))
        self.assertEqual(r["state"],"upstox_plus_required")
        self.assertEqual(self.position,original)
        def blocked(url):
            raise auto.StopCycle("shared_upstox_budget_unavailable")
        r=self.run_cycle(budget_request_factory=lambda *args:nullcontext(blocked))
        self.assertEqual(r["state"],"shared_upstox_budget_unavailable")
        self.assertEqual(self.position,original)
        self.assertFalse(r["coverage_verified"])

    def test_catalog_wrong_underlying_never_reaches_candle(self):
        self.start_last_eligible()
        def wrong(url):
            if "/future/contract?" in url:
                self.requests.append(url)
                return success([dict(listing("BN"),underlying_key=INSTR["N50"]["key"])])
            return self.request(url)
        report=self.run_cycle(budget_request_factory=lambda *args:nullcontext(wrong))
        self.assertEqual(report["state"],"provider_unavailable")
        self.assertFalse(any("/historical-candle/" in x for x in self.requests))

    def test_expiry_day_exception_and_active_contracts_remain_unavailable(self):
        expiry=date.fromisoformat(EXPIRY)
        report=self.run_cycle(first=expiry,instruments=["BN"],today=date(2026,12,30))
        self.assertGreaterEqual(report["expiry_session_unavailable"],1)
        self.assertGreaterEqual(report["no_expired_catalog"],1)
        self.assertFalse(any("/historical-candle/" in x for x in self.requests))
        self.assertFalse(report["coverage_verified"])

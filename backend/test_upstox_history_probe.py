"""No provider/network/account mutation in these tests."""
from datetime import date
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch

from gb_backend.workspace import upstox_history_probe as probe
from kotak_readonly import NeoError

TOKEN = "fixture-only-not-an-upstox-token"
RECENT = "2026-11-24"
OLD = "2022-12-29"


def contract(day, strike, key, kind="CE"):
    return {"underlying_key": "NSE_INDEX|Nifty Bank", "expiry": day, "instrument_type": kind,
            "strike_price": strike, "instrument_key": key}


def row(day, minute="09:15"):
    return [f"{day}T{minute}:00+05:30", 20, 23, 19, 21, 500, 1200]


def reply(data):
    return {"status": "success", "data": data}


class UpstoxSampleTests(unittest.TestCase):
    def test_recent_and_historical_samples_keep_only_receipts_and_fixed_gets(self):
        with patch.object(probe, "request", side_effect=[
            reply(["2026-10-27", "2026-12-29", RECENT]),
            reply([contract(RECENT, 56500, "NSE_FO|123|24-11-2026")]),
            reply({"candles": [row(RECENT), row(RECENT, "09:16")]}),
            reply([contract(OLD, 43000, "NSE_FO|812|29-12-2022")]),
            reply({"candles": [row(OLD)]}),
        ]) as request:
            data = probe.upstox_expired_samples(TOKEN, today=date(2026, 12, 14))
        self.assertEqual(data, {"recent": {"date": RECENT, "strike": 56500, "count": 2, "state": "verified"},
                                "archive": {"date": OLD, "strike": 43000, "count": 1, "state": "verified"}})
        for call in request.call_args_list:
            session, method, url, headers = call.args
            self.assertFalse(session.trust_env)
            self.assertEqual(method, "GET")
            self.assertTrue(url.startswith("https://api.upstox.com/v2/expired-instruments/"))
            self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)
        self.assertTrue(request.call_args_list[2].args[2].endswith("NSE_FO%7C123%7C24-11-2026/1minute/"+RECENT+"/"+RECENT))
        self.assertEqual(request.call_args_list[3].kwargs["params"]["expiry_date"], OLD)
        self.assertTrue(request.call_args_list[4].args[2].endswith("/1minute/"+OLD+"/"+OLD))

    def test_provider_errors_empty_wrong_dates_and_malformed_prices_are_not_candles(self):
        for payload, expectation in [
            (NeoError("authentication_denied"), "access_rejected"),
            (NeoError("rate_limited"), "rate_limited"),
            (reply({"candles": []}), "no_candles"),
            (reply({"candles": [row(OLD)]}), "candles_unverified"),
            (reply({"candles": [row(RECENT), row(RECENT)]}), "candles_unverified"),
            (reply({"candles": [row(RECENT, "15:30")]}), "candles_unverified"),
            (reply({"candles": [row(RECENT)[:1]+[20, 19, 21, 22, 1, 2]]}), "candles_unverified"),
        ]:
            with self.subTest(expectation=expectation):
                with patch.object(probe, "request", side_effect=[
                    reply([RECENT]), reply([contract(RECENT, 56500, "NSE_FO|123|24-11-2026")]),
                    payload, reply([]),
                ]) as request:
                    data = probe.upstox_expired_samples(TOKEN, today=date(2026, 12, 14))
                self.assertEqual(data["recent"]["state"], expectation)
                if expectation in ("access_rejected", "rate_limited"):
                    self.assertEqual(request.call_count, 3)
                    self.assertEqual(data["archive"]["state"], "not_checked")
                else:
                    self.assertEqual(data["archive"]["state"], "contract_not_returned")

    def test_a_contract_cannot_change_api_host_expiry_index_side_or_strike(self):
        rows = [
            contract(OLD, 43000, "https://other.example/path"),
            contract(OLD, 43000, "NSE_FO|123|24-11-2026"),
            contract(OLD, 43000, "NSE_FO|812|29-12-2022", "PE"),
            contract(OLD, 43000, "NSE_FO|812|29-12-2022") | {"underlying_key": "NSE_INDEX|Nifty 50"},
            contract(OLD, 44000, "NSE_FO|812|29-12-2022"),
        ]
        self.assertIsNone(probe._call_contract(rows, date.fromisoformat(OLD), 43000))

    def test_test_only_same_origin_active_owner_and_no_account_methods(self):
        from desk_auth import Denied
        from desk_identity_api import create_app, QUANT_UPSTOX_SAMPLE
        from pg_identity import PgIdentity
        from starlette.testclient import TestClient

        origin = "https://desk.example.test"
        uid = "b8dd7850-a42e-4384-a6ff-60a1f2618ee3"
        auth = Mock(spec=PgIdentity)
        auth.market_reader = object()
        auth.live_execution_enabled = False

        def me(token):
            if token == "fixture-owner":
                return {"uid": uid, "role": "owner"}
            if token == "fixture-member":
                return {"uid": uid, "role": "trader"}
            raise Denied("invalid_token")

        auth.me.side_effect = me
        headers = {"Origin": origin, "X-GB-Principal": uid}
        body = {"access_token": TOKEN}
        app = create_app(None, origin, auth=auth, quant_test_build=True)
        off = create_app(None, origin, auth=auth)
        fixture = {"recent": {"state": "no_recent_expiry"}, "archive": {"state": "contract_not_returned", "date": OLD}}
        with patch.object(probe, "upstox_expired_samples", return_value=fixture) as sample:
            with TestClient(off, base_url=origin) as client:
                self.assertEqual(client.post(QUANT_UPSTOX_SAMPLE, headers=headers, json=body).status_code, 404)
            with TestClient(app, base_url=origin) as client:
                post = lambda h=headers, b=body: client.post(QUANT_UPSTOX_SAMPLE, headers=h, json=b)
                self.assertEqual(post().status_code, 401)
                client.cookies.set("__Host-gb_session", "fixture-member")
                self.assertEqual(post().status_code, 403)
                client.cookies.set("__Host-gb_session", "fixture-owner")
                self.assertEqual(post({"Origin": "https://other.example", "X-GB-Principal": uid}).status_code, 403)
                self.assertEqual(post({"Origin": origin}).status_code, 409)
                self.assertEqual(post(dict(headers, **{"X-GB-Principal": "stale-owner"})).status_code, 409)
                self.assertEqual(post(b=body | {"host": "https://other.example"}).status_code, 400)
                self.assertEqual(post(b={"access_token": "Bearer " + TOKEN}).status_code, 400)
                sample.assert_not_called()
                result = post()
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.headers["cache-control"], "no-store")
                self.assertEqual(result.json(), {"samples": fixture, "saved": False})
                self.assertNotIn(TOKEN, result.text)
                self.assertEqual(post().status_code, 429)
                sample.assert_called_once_with(TOKEN)
        auth.enroll_my_broker.assert_not_called()
        auth.set_broker_token.assert_not_called()

    def test_rendered_control_runs_only_explicit_data_check_and_clears_the_token(self):
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document

        doc, _ = quant_lab_preview_document()
        self.assertIn('id="quantUpstoxHistorySample" type="button" hidden', doc)
        start = doc.index(" function upstoxSampleLine")
        end = doc.index(" let profileAccounts", start)
        if not shutil.which("node"):
            self.skipTest("Node required")
        fragment = doc[start:end]
        script = r"""
const assert=require('node:assert/strict');
const secret='fixture-secret';
const token={value:secret};
const session={uid:'owner-fixture',role:'owner'};
const enroll={elements:{provider:{value:'upstox'},access_token:token,totp_secret:{},mobile:{},mpin:{}}};
const enrollHost={hidden:false}, enrollFields={disabled:false}, enrollStatus={};
const btn={}, $=()=>btn, profileActive=()=>true, profileRev=1;
let enrollWait=null, calls=0;
const confirm=text=>text.includes('one sample from 2022');
const api=async(path,body,signal)=>{
 calls++;
 assert.equal(path,'/api/workspace/brokers/upstox-history-sample');
 assert.deepEqual(body,{access_token:secret});
 assert.equal(token.value,'');
 assert.equal(enrollFields.disabled,true);
 assert.equal(signal.aborted,false);
 return {samples:{recent:{state:'verified',date:'2026-11-24',strike:56500,count:2},archive:{state:'contract_not_returned',date:'2022-12-29'}},saved:false};
};
""" + fragment + r"""
(async()=>{
 session.role='trader';
 await btn.onclick();assert.equal(calls,0);assert.equal(token.value,secret);
 session.role='owner';
 await btn.onclick();assert.equal(calls,1);
 assert.match(enrollStatus.textContent,/2 verified one-minute candles/);
 assert.match(enrollStatus.textContent,/No matching contract returned/);
 assert.match(enrollStatus.textContent,/No account or candles saved/);
 assert(!enrollStatus.textContent.includes(secret));
 assert(!enrollFields.disabled);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run = subprocess.run(["node"], input=script, text=True, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)

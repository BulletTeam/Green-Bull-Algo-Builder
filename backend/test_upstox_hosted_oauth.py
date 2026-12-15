import json
import unittest
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlsplit
from gb_backend.brokers.upstox.hosted_oauth import CALLBACK, HostedOAuth, OAuthDenied, TOKEN

ORIGIN="https://desk.test"
CONFIG=dict(client_id="test-id",client_secret="fixture-secret",redirect_uri=ORIGIN+CALLBACK)

class HostedOAuthTests(unittest.TestCase):
    def test_owner_session_and_single_use(self):
        o=HostedOAuth(CONFIG,ORIGIN)
        url=o.begin("owner","session-one")
        args=parse_qs(urlsplit(url).query)
        self.assertEqual(args["redirect_uri"],[ORIGIN+CALLBACK])
        self.assertNotIn("fixture-secret",url)
        state=args["state"][0]
        for actor,cookie in (("other","session-one"),("owner","session-two")):
            with self.assertRaisesRegex(OAuthDenied,"state_invalid"):
                o.consume(actor,cookie,state)
        o.consume("owner","session-one",state)
        with self.assertRaisesRegex(OAuthDenied,"state_invalid"):
            o.consume("owner","session-one",state)
    def test_expiry_and_config(self):
        clock=[0]
        o=HostedOAuth(CONFIG,ORIGIN,clock=lambda:clock[0])
        s=parse_qs(urlsplit(o.begin("owner","cookie")).query)["state"][0]
        clock[0]=300
        with self.assertRaisesRegex(OAuthDenied,"state_expired"):
            o.consume("owner","cookie",s)
        with self.assertRaisesRegex(OAuthDenied,"not_configured"):
            HostedOAuth(dict(CONFIG,redirect_uri=ORIGIN+CALLBACK+"/"),ORIGIN)
    def test_only_provider_assertion_and_no_redirect(self):
        o=HostedOAuth(CONFIG,ORIGIN)
        session=MagicMock()
        reply=session.post.return_value.__enter__.return_value
        reply.status_code=200
        payload=dict(broker="UPSTOX",is_active=True,user_id="TEST123",access_token="fixture-token")
        reply.raw.read.return_value=json.dumps(payload).encode()
        self.assertEqual(o.exchange(session,"sample-code"),("TEST123","fixture-token"))
        self.assertEqual(session.post.call_args.args,(TOKEN,))
        self.assertFalse(session.post.call_args.kwargs["allow_redirects"])
        for bad in (dict(payload, is_active=False),dict(payload, broker="OTHER"),dict(payload, user_id="")):
            reply.raw.read.return_value=json.dumps(bad).encode()
            with self.assertRaisesRegex(OAuthDenied,"identity_unverified"):
                o.exchange(session,"sample-code")
        reply.status_code=307
        with self.assertRaisesRegex(OAuthDenied,"exchange_rejected"):
            o.exchange(session,"sample-code")

class HostedOAuthRouteTests(unittest.TestCase):
    def test_fixture_callback_registers_once(self):
        from starlette.applications import Starlette
        from starlette.testclient import TestClient
        from gb_backend.web.upstox_oauth_routes import BEGIN,COMPLETE,COOKIE,routes
        from gb_backend.workspace.shared import Denied
        from unittest.mock import Mock

        class Auth:
            accounts=True
            broker_key=b"f"*32
            _enroll_hosted_upstox=Mock(return_value={"id":"fixture","provider":"upstox","execution_eligible":False})
            def me(self,token):
                if token not in ("first","second","trader"):
                    raise Denied("authentication_required")
                return {"uid":"owner","role":"trader" if token=="trader" else "owner"}

        auth=Auth()
        o=HostedOAuth(CONFIG,ORIGIN)
        session=MagicMock()
        payload=dict(broker="UPSTOX",is_active=True,user_id="TEST123",access_token="fixture-token")
        response=session.post.return_value.__enter__.return_value
        response.status_code=200
        response.raw.read.return_value=json.dumps(payload).encode()
        transport=MagicMock()
        transport.return_value.__enter__.return_value=session
        app=Starlette(routes=routes(auth,ORIGIN,o,transport))
        with TestClient(app,base_url=ORIGIN) as c:
            h={"origin":ORIGIN,"sec-fetch-site":"same-origin"}
            self.assertEqual(c.post(BEGIN,headers=h,json={}).status_code,401)
            c.cookies.set(COOKIE,"trader")
            self.assertEqual(c.post(BEGIN,headers=h,json={}).status_code,403)
            c.cookies.set(COOKIE,"first")
            self.assertEqual(c.post(BEGIN,json={}).status_code,403)
            url=c.post(BEGIN,headers=h,json={}).json()["authorize_url"]
            state=parse_qs(urlsplit(url).query)["state"][0]
            c.cookies.clear()
            callback=c.get(CALLBACK,params={"code":"SECRET-NOT-ECHOED","state":state},
                           headers={"sec-fetch-site":"cross-site"})
            self.assertEqual(callback.status_code,200)
            self.assertNotIn("SECRET-NOT-ECHOED",callback.text)
            self.assertNotIn(state,callback.text)
            self.assertEqual(callback.headers["referrer-policy"],"no-referrer")
            self.assertEqual(callback.headers["cache-control"],"no-store")
            self.assertIn("history.replaceState",callback.text)
            data={"state":state,"code":"fixture-code"}
            self.assertEqual(c.post(COMPLETE,headers=h,json=data).status_code,401)
            c.cookies.set(COOKIE,"second")
            self.assertEqual(c.post(COMPLETE,headers=h,json=data).status_code,400)
            transport.assert_not_called()
            c.cookies.set(COOKIE,"first")
            self.assertEqual(c.post(COMPLETE,headers=h,json=data).status_code,201)
            self.assertEqual(c.post(COMPLETE,headers=h,json=data).status_code,400)
            auth._enroll_hosted_upstox.assert_called_once_with("first","owner","TEST123","fixture-token")
        app=Starlette(routes=routes(auth,ORIGIN,None,transport))
        with TestClient(app,base_url=ORIGIN) as c:
            c.cookies.set(COOKIE,"first")
            self.assertEqual(c.get(CALLBACK).status_code,404)
            self.assertEqual(c.post(BEGIN,headers=h,json={}).status_code,503)

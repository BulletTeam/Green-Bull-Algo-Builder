import ast
import datetime as dt
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import subprocess
import sys
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import broker_profile_probe as probe

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'97e_broker_settings.py'
HANDLER=ROOT/'98de_broker_handler.py'
DC=ROOT/'84g_data_center.py'
if not SOURCE.exists():
    SOURCE=ROOT.parent/'builder/src_py/97e_broker_settings.py'
    HANDLER=ROOT.parent/'builder/src_py/98de_broker_handler.py'
    DC=ROOT.parent/'builder/src_py/84g_data_center.py'

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.home=Path(self.tmp.name)
        self.profiles={'upstox':{'access_token':'old','analytics_token':'new-secret'},'dhan':{'access_token':'dhan-secret'}}
        self.ns=dict(SECRET_FIELDS={'api_key','api_secret','access_token','token'},threading=threading,dc_home=lambda:self.home,STORE=SimpleNamespace(get_profile_secret=lambda uid:{'brokers':self.profiles},get_user=lambda uid:{'id':uid},get_profile=lambda uid:{},info=lambda uid:{},list_users=lambda:[]),DATA={'backend':str(ROOT)},_dc_sub=subprocess,_dc_sys=sys)
        # Execute the actual canonical defaults, without loading the full application.
        defaults=SOURCE.with_name('97a_store_core.py')
        module=ast.parse(defaults.read_text(encoding='utf-8'))
        fn=next(n for n in module.body if isinstance(n,ast.FunctionDef) and n.name=='default_profile_parts')
        exec(compile(ast.Module(body=[fn],type_ignores=[]),str(defaults),'exec'),self.ns)
        exec(compile(SOURCE.read_text(),str(SOURCE),'exec'),self.ns)
    def tearDown(self): self.tmp.cleanup()
    def test_fields(self):
        d=self.ns['default_profile_parts']()['brokers']; self.assertIn('analytics_token',d['upstox']); self.assertTrue({'fyers','breeze','shoonya'}<=d.keys()); self.assertTrue({'analytics_token','session_token','refresh_token','feed_token','session_id'}<=self.ns['SECRET_FIELDS'])
    def test_upstox_analytics_priority(self):
        self.assertTrue(self.ns['bc_activate']('u','upstox')['ok']); p=self.home/'upstox_token.txt'; self.assertEqual(p.read_text(),'new-secret'); self.assertEqual(p.stat().st_mode&0o777,0o600)
    def test_upstox_fallback(self):
        self.profiles['upstox']['analytics_token']=''; self.ns['bc_activate']('u','upstox'); self.assertEqual((self.home/'upstox_token.txt').read_text(),'old')
    def test_dhan(self):
        r=self.ns['profile_api']('data-broker-activate',{'broker':'dhan'},'u'); self.assertEqual(r,{'ok':True,'status':'saved_for_data_engine'}); self.assertEqual((self.home/'dhan_access_token.txt').read_text(),'dhan-secret')
    def test_remove(self):
        self.ns['bc_activate']('u','dhan'); self.ns['profile_api']('data-broker-disable',{'broker':'dhan'},'u'); self.assertFalse((self.home/'dhan_access_token.txt').exists())
    def test_legacy_secure_write(self):
        self.ns['sync_token_file']('old'); p=self.home/'upstox_token.txt'; self.assertEqual(p.stat().st_mode&0o777,0o600); self.ns['sync_token_file'](''); self.assertFalse(p.exists())
    def test_reject_invalid_token(self):
        with self.assertRaises(ValueError): self.ns['bc_token_write'](self.home,'upstox','abc\nheader')
        self.assertEqual(list(self.home.iterdir()),[])
    def test_unsupported_and_missing(self):
        self.assertEqual(self.ns['bc_activate']('u','fyers')['status'],'adapter_pending'); self.profiles['dhan']={}; self.assertEqual(self.ns['bc_activate']('u','dhan')['status'],'token_missing')
    def test_probe_status_only(self):
        with patch.object(subprocess,'run',return_value=SimpleNamespace(stdout='ok:4')) as run:
            self.assertEqual(self.ns['bc_test']('u','upstox'),{'ok':True,'status':'ok:4'}); self.assertEqual(run.call_args.kwargs['input'],'new-secret'); self.assertNotIn('new-secret',str(run.call_args.args))
        with patch.object(subprocess,'run',return_value=SimpleNamespace(stdout='new-secret')):
            self.assertEqual(self.ns['bc_test']('u','upstox')['status'],'probe_failed')
    def test_legacy_route(self): self.assertEqual(self.ns['profile_api']('get',{},'u'),{'user':{'id':'u'},'profile':{},'db':{},'users':[],'active':'u'})
    def test_probe_mock(self):
        r=Mock(); r.get.return_value.status_code=401; self.assertEqual(probe.probe('upstox','fake',r,dt.date(2026,12,1)),'http_401'); r.get.side_effect=RuntimeError('fake-secret'); self.assertEqual(probe.probe('upstox','fake',r,dt.date(2026,12,1)),'probe_failed')
    def test_http(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('dc_broker',DC); dc=importlib.util.module_from_spec(spec); spec.loader.exec_module(dc)
        class Base(BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def _json(self,obj,code=200):
                raw=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def do_GET(self): self._json({'legacy':True})
            def do_POST(self): self._json({'legacy':True})
        self.ns.update(DataCenterRequestHandler=Base,dc_local_request=dc.dc_local_request,_dc_urlsplit=dc._dc_urlsplit,_dc_json=json,get_current_user=lambda req:'u')
        exec(compile(HANDLER.read_text(),str(HANDLER),'exec'),self.ns)
        s=ThreadingHTTPServer(('127.0.0.1',0),self.ns['BrokerRequestHandler']); t=threading.Thread(target=s.serve_forever,daemon=True); t.start(); host='127.0.0.1:'+str(s.server_port)
        def req(method,path,body=None,headers=None):
            c=http.client.HTTPConnection(host); c.request(method,path,body,headers or {}); r=c.getresponse(); out=r.status,json.loads(r.read()); c.close(); return out
        try:
            self.assertEqual(req('GET','/api/profile/data-broker-activate')[0],405)
            self.assertEqual(req('GET','/api/profile/get',headers={'Host':'evil.com'})[0],403)
            self.assertEqual(req('GET','/api/profile/get')[0],200)
            p='/api/profile/data-broker-activate'; b='{"broker":"dhan"}'
            self.assertEqual(req('POST',p,b,{'Origin':'http://evil.com','Content-Type':'application/json'})[0],403)
            self.assertFalse((self.home/'dhan_access_token.txt').exists())
            self.assertEqual(req('POST',p,b,{'Origin':'http://'+host,'Content-Type':'application/json'})[1]['status'],'saved_for_data_engine')
        finally: s.shutdown(); s.server_close(); t.join()

    def test_probe_rejects_header_injection_and_untrusted_status(self):
        request=Mock()
        for value in (None,False,"abc\nheader","a b",""):
            self.assertEqual(probe.probe("dhan",value,request,dt.date(2026,12,1)),"probe_failed")
        self.assertEqual(request.mock_calls,[])
        with patch.object(probe,"dhan_probe",return_value="private-token"):
            self.assertEqual(probe.probe("dhan","fixture",request,dt.date(2026,12,1)),"probe_failed")

    def test_account_probe_is_separate_from_data_probe(self):
        from gb_backend.brokers.common import native_execution
        with patch.object(native_execution,"NativeExecution") as adapter:
            adapter.return_value.verify.return_value=True
            self.assertEqual(probe.account_probe("dhan","fixture","TEST",Mock()),"account_verified_read_only")
            adapter.return_value.verify.side_effect=RuntimeError("private-token")
            self.assertEqual(probe.account_probe("upstox","fixture","TEST",Mock()),"account_verification_failed")
            self.assertEqual(probe.account_probe("groww","fixture","TEST",Mock()),"probe_failed")
            adapter.return_value.submit.assert_not_called()
            adapter.return_value.cancel.assert_not_called()


    def test_broker_vault_scope_and_authenticated_invalid_payload(self):
        from uuid import uuid4
        from broker_vault import encrypt_token,decrypt_profile,scope
        from credential_vault import seal
        owner,account=uuid4(),uuid4()
        key=b"x"*32
        blob=encrypt_token(key,owner,account,"dhan","fixture")
        self.assertEqual(decrypt_profile(key,owner,account,"dhan",blob),{"access_token":"fixture"})
        for u,a,p in ((uuid4(),account,"dhan"),(owner,uuid4(),"dhan"),(owner,account,"upstox"),
                       (owner,account,"reserved"),("bad:owner",account,"dhan")):
            with self.assertRaises(ValueError):decrypt_profile(key,u,a,p,blob)
        forged=seal(key,scope(owner,account,"groww"),{"access_token":"bad\nheader"})
        with self.assertRaises(ValueError):decrypt_profile(key,owner,account,"groww",forged)

class ChartProfileIsolationTests(unittest.TestCase):
    def test_chart_reader_is_scoped_to_owner_account_and_revision(self):
        from uuid import uuid4
        from dedicated_feed_worker import FeedKey, FeedError
        from market_data_engine import MarketDataEngine
        registry=Mock()
        registry.status.return_value={'state':'receiving'}
        engine=MarketDataEngine(registry=registry)
        owner_a,owner_b,account=uuid4(),uuid4(),uuid4()
        a,b=FeedKey(owner_a,account,'groww'),FeedKey(owner_b,account,'groww')
        rev_a,rev_b='a'*64,'b'*64
        stamp=1796200000123
        quotes={a:'101',b:'201'}
        registry.latest.side_effect=lambda key,*args,**kwargs: {
            'feed_generation':1,'broker_time_ms':stamp,'ltp':quotes[key]}
        for key,rev in ((a,rev_a),(b,rev_b)):
            history=Mock()
            history.keys=frozenset({('nse_cm','2885')})
            history.snapshot.return_value={'generation':1,'closed':[],
                'last_observed_second':{'start_ms':stamp//1000*1000,'close':quotes[key]},
                'execution_eligible':False}
            engine.histories[key]=(rev,history)
        for key,rev in ((a,rev_a),(b,rev_b)):
            result=engine.chart_snapshot(key,rev,'nse_cm','2885')
            self.assertEqual(result['state'],'available')
            self.assertEqual(result['chart']['last_observed_second']['close'],quotes[key])
            self.assertFalse(result['execution_eligible'])
        with self.assertRaises(FeedError):
            engine.chart_snapshot(a,rev_b,'nse_cm','2885')
        self.assertEqual(engine.chart_snapshot(a,rev_a,'nse_cm','999')['state'],'missing')
        registry.latest.side_effect=None
        registry.latest.return_value=None
        self.assertEqual(engine.chart_snapshot(a,rev_a,'nse_cm','2885')['state'],'stale_or_missing')
        self.assertIsNone(engine.candles(a,rev_a,'nse_cm','2885'))
        registry.status.return_value={'state':'failed'}
        self.assertEqual(engine.chart_snapshot(a,rev_a,'nse_cm','2885')['state'],'failed')

if __name__=='__main__': unittest.main()


class BrokerSelfEnrollmentTests(unittest.TestCase):
    def test_each_provider_only_supplies_canonical_identity_proof(self):
        from gb_backend.workspace import accounts
        base={"access_token":"fixture-token","totp_secret":"","mobile":"","mpin":""}
        with patch("requests.Session") as session_factory, patch(
                "gb_backend.brokers.common.native_execution.NativeExecution") as adapter, patch(
                "gb_backend.brokers.groww.groww_readonly._matched_profile") as groww, patch.object(
                accounts.shared,"groww_exchange",return_value="exchanged-fixture-token") as exchange, patch.object(
                accounts.shared,"authenticate",return_value=("https://unused.example",{},False)) as kotak, patch.object(
                accounts.shared,"totp_code",return_value="111111"):
            session=session_factory.return_value.__enter__.return_value
            adapter.return_value.verify.return_value=True
            for p in ("upstox","dhan"):
                self.assertTrue(accounts._prove_broker_owner(p,"MATCH01",base))
                adapter.assert_called_with(p,session,"MATCH01",token=base["access_token"])
            self.assertIs(session.trust_env,False)
            adapter.return_value.submit.assert_not_called()
            self.assertTrue(accounts._prove_broker_owner("groww","MATCH01",base))
            self.assertIn("Bearer fixture-token",groww.call_args.args[1].values())
            self.assertTrue(accounts._prove_broker_owner("groww","MATCH01",{**base,"totp_secret":"fixture-seed"}))
            self.assertIn("Bearer exchanged-fixture-token",groww.call_args.args[1].values())
            exchange.assert_called_once()
            profile={**base,"totp_secret":"fixture-seed","mobile":"9999999999","mpin":"1234"}
            self.assertFalse(accounts._prove_broker_owner("kotak","MATCH01",profile))
            kotak.assert_called_with(session,"fixture-token","9999999999","MATCH01","111111","1234",with_account_proof=True)
            kotak.return_value=("https://unused.example",{},True)
            self.assertTrue(accounts._prove_broker_owner("kotak","MATCH01",profile))
            self.assertFalse(accounts._prove_broker_owner("unavailable","MATCH01",base))

    def test_no_provider_proof_no_enrollment(self):
        from contextlib import nullcontext
        from uuid import uuid4
        from gb_backend.workspace import accounts
        workspace=accounts.AccountsMixin()
        workspace.accounts=Mock()
        workspace.identity=Mock(transaction=lambda:nullcontext(object()))
        workspace.broker_key=b"x"*32
        workspace.principal=Mock(return_value={"uid":uuid4()})
        payload={"provider":"upstox","subject":"OWNER01","access_token":"fixture-token",
                 "totp_secret":"","mobile":"","mpin":""}
        with patch.object(accounts,"_prove_broker_owner",return_value=False) as proof:
            with self.assertRaises(accounts.Denied):workspace.enroll_my_broker("local",payload)
            proof.assert_called_once()
        workspace.accounts.transaction.assert_not_called()
        workspace.principal.side_effect=[{"uid":uuid4()},{"uid":uuid4()}]
        with patch.object(accounts,"_prove_broker_owner",return_value=True):
            with self.assertRaises(accounts.Denied):workspace.enroll_my_broker("local",payload)
        workspace.accounts.transaction.assert_not_called()


    def test_upstox_enrollment_classifies_profile_failure_without_saving(self):
        from contextlib import nullcontext
        from uuid import uuid4
        from gb_backend.workspace import accounts

        payload={"provider":"upstox","subject":"OWNER01","access_token":"fixture-secret",
                 "totp_secret":"","mobile":"","mpin":""}
        fixtures=(
            (429,{}, "rate_limited"),
            (502,{}, "upstox_verification_provider_unavailable"),
            (200,{"status":"failure","message":"never echo fixture-secret"}, "upstox_verification_provider_unavailable"),
            (200,{"status":"success","data":{"user_id":"OTHER01","is_active":True,
                                           "broker":"UPSTOX"}}, "upstox_verification_identity_unmatched"),
            (200,{"status":"success","data":{"user_id":"OWNER01","is_active":False,
                                           "broker":"UPSTOX"}}, "upstox_verification_identity_unmatched"),
        )
        for status,data,expected in fixtures:
            with self.subTest(status=status,expected=expected):
                workspace=accounts.AccountsMixin()
                workspace.accounts=Mock()
                workspace.identity=Mock(transaction=lambda:nullcontext(object()))
                workspace.broker_key=b"x"*32
                workspace.principal=Mock(return_value={"uid":uuid4()})
                with patch("requests.Session") as session_factory:
                    session=session_factory.return_value.__enter__.return_value
                    response=session.request.return_value.__enter__.return_value
                    response.status_code=status
                    response.iter_content.return_value=[json.dumps(data).encode()]
                    with self.assertRaises(accounts.Denied) as ex:
                        workspace.enroll_my_broker("local",payload)
                    self.assertEqual(ex.exception.code,expected)
                    self.assertNotIn("fixture-secret",str(ex.exception))
                    session.request.assert_called_once()
                    self.assertEqual(session.request.call_args.args[:2],
                                     ("GET","https://api.upstox.com/v2/user/profile"))
                    self.assertFalse(session.request.call_args.kwargs["allow_redirects"])
                workspace.accounts.transaction.assert_not_called()

    def test_upstox_enrollment_rejects_bad_token_locally_without_saving(self):
        from contextlib import nullcontext
        from uuid import uuid4
        from gb_backend.workspace import accounts

        workspace=accounts.AccountsMixin()
        workspace.accounts=Mock()
        workspace.identity=Mock(transaction=lambda:nullcontext(object()))
        workspace.broker_key=b"x"*32
        workspace.principal=Mock(return_value={"uid":uuid4()})
        payload={"provider":"upstox","subject":"OWNER01","access_token":"Bearer fixture-secret",
                 "totp_secret":"","mobile":"","mpin":""}
        with patch("requests.Session") as session_factory, self.assertRaises(accounts.Denied) as ex:
            workspace.enroll_my_broker("local",payload)
        self.assertEqual(ex.exception.code,"upstox_verification_token_format_invalid")
        session_factory.assert_not_called()
        workspace.accounts.transaction.assert_not_called()


    def test_upstox_profile_denial_tests_separate_expiry_access_without_enrollment(self):
        from contextlib import nullcontext
        from uuid import uuid4
        from gb_backend.workspace import accounts

        payload={"provider":"upstox","subject":"OWNER01","access_token":"fixture-secret",
                 "totp_secret":"","mobile":"","mpin":""}
        cases=(
            (401,403,{}, "upstox_profile_and_expiry_access_rejected"),
            (403,401,{}, "upstox_profile_and_expiry_access_rejected"),
            (403,429,{}, "upstox_profile_rejected_expiry_check_rate_limited"),
            (401,503,{}, "upstox_profile_rejected_expiry_access_unverified"),
            (403,200,{"status":"success","data":[]}, "upstox_profile_rejected_expiry_access_unverified"),
            (403,200,{"status":"success","data":["2026-02-30"]}, "upstox_profile_rejected_expiry_access_unverified"),
            (403,200,{"status":"success","data":["2026-11-24"]}, "upstox_profile_rejected_expiry_list_available"),
        )

        def reply(status,data):
            obj=Mock(status_code=status)
            obj.iter_content.return_value=[json.dumps(data).encode()]
            return nullcontext(obj)

        for profile_status,expiry_status,data,expected in cases:
            with self.subTest(expected=expected,expiry_status=expiry_status,data=data):
                workspace=accounts.AccountsMixin()
                workspace.accounts=Mock()
                workspace.identity=Mock(transaction=lambda:nullcontext(object()))
                workspace.broker_key=b"x"*32
                workspace.principal=Mock(return_value={"uid":uuid4()})
                with patch("requests.Session") as sf:
                    session=sf.return_value.__enter__.return_value
                    session.request.side_effect=[reply(profile_status,{}),reply(expiry_status,data)]
                    with self.assertRaises(accounts.Denied) as ex:
                        workspace.enroll_my_broker("local",payload)
                    self.assertEqual(ex.exception.code,expected)
                    self.assertNotIn("fixture-secret",str(ex.exception))
                    self.assertEqual(len(session.request.call_args_list),2)
                    self.assertEqual(session.request.call_args_list[0].args[:2],
                                     ("GET","https://api.upstox.com/v2/user/profile"))
                    expiry_call=session.request.call_args_list[1]
                    self.assertEqual(expiry_call.args[:2],
                                     ("GET","https://api.upstox.com/v2/expired-instruments/expiries"))
                    self.assertEqual(expiry_call.kwargs["params"],{"instrument_key":"NSE_INDEX|Nifty Bank"})
                    self.assertFalse(expiry_call.kwargs["allow_redirects"])
                    self.assertFalse(session.trust_env)
                workspace.accounts.transaction.assert_not_called()

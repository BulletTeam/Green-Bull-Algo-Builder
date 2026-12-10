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

import fcntl
import http.client
import importlib.util
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / '84g_data_center.py'
HANDLER = ROOT / '98dd_data_center_handler.py'
if not SOURCE.exists():
    SOURCE = ROOT.parent / 'builder/src_py/84g_data_center.py'
    HANDLER = ROOT.parent / 'builder/src_py/98dd_data_center_handler.py'
spec = importlib.util.spec_from_file_location('dc', SOURCE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        m._DC_CHILD = None
    def tearDown(self): self.tmp.cleanup()
    def test_missing_database_is_unknown(self):
        r=m.dc_summary(self.home)
        self.assertIsNone(r['metrics']['active_stocks'])
        self.assertFalse(r['running'])
        self.assertEqual(r['files'],[])
        self.assertFalse((self.home/'gb_equity.db').exists())
    def test_real_sqlite_counts(self):
        with sqlite3.connect(self.home/'gb_equity.db') as c:
            c.executescript("create table universe(isin,active); create table daily_bars(isin,source); create table snapshots(x); create table sync_state(status); insert into universe values('A',1),('B',1),('C',0); insert into daily_bars values('A','yahoo'),('A','yahoo'),('C','yahoo'); insert into sync_state values('error'),('ok');")
        c.close()
        r=m.dc_summary(self.home)
        self.assertEqual(r['metrics']['active_stocks'],2)
        self.assertEqual(r['metrics']['stocks_with_prices'],1)
        self.assertEqual(r['metrics']['equity_candles'],3)
        self.assertEqual(r['groups']['equity_tasks'],{'error':1,'ok':1})
        self.assertEqual(r['errors'],[])
    def test_corrupt_db_not_zero(self):
        (self.home/'gb_equity.db').write_text('not sqlite')
        r=m.dc_summary(self.home)
        self.assertIsNone(r['metrics']['active_stocks']); self.assertTrue(r['errors'])
    def test_no_secret_exposure(self):
        (self.home/'dhan_access_token.txt').write_text('secret-token')
        (self.home/'central_sync_state.json').write_text(json.dumps({'dhan':{'at':123,'status':'failed','secret':'secret-token'}}))
        r=m.dc_summary(self.home)
        self.assertTrue(r['tokens']['dhan']); self.assertNotIn('secret-token',json.dumps(r))
        self.assertEqual(r['stages']['dhan'],{'at':123,'status':'failed'})
    def test_lock(self):
        path=self.home/'.central_sync.lock'
        with path.open('w') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertTrue(m.dc_locked(path))
        self.assertFalse(m.dc_locked(path))
    def test_security(self):
        self.assertTrue(m.dc_local_request('127.0.0.1','localhost:8000','http://localhost:8000',True))
        for peer,host,origin in [('192.168.1.1','localhost:8000','http://localhost:8000'),('127.0.0.1','evil.com','http://evil.com'),('127.0.0.1','localhost:8000','http://evil.com'),('127.0.0.1','localhost:8000',None),('127.0.0.1','evil@localhost:8000','http://evil@localhost:8000')]:
            self.assertFalse(m.dc_local_request(peer,host,origin,True))
    def test_pause_resume(self):
        (self.home/'central_sync.py').touch()
        self.assertEqual(m.dc_control(self.home,self.home,'pause')['state'],'pause_requested')
        self.assertTrue((self.home/'.central_sync.pause').exists())
        with patch.object(m._dc_shutil,'disk_usage') as du, patch.object(m,'dc_locked',side_effect=[False,True]), patch.object(m._dc_sub,'Popen') as popen:
            du.return_value.free=10**10
            self.assertEqual(m.dc_control(self.home,self.home,'resume')['state'],'resume_requested')
            popen.assert_not_called()
        self.assertFalse((self.home/'.central_sync.pause').exists())
    def test_start_and_duplicate(self):
        (self.home/'central_sync.py').touch()
        with patch.object(m._dc_shutil,'disk_usage') as du, patch.object(m._dc_sub,'Popen') as popen:
            du.return_value.free=10**10; popen.return_value.poll.return_value=None
            self.assertEqual(m.dc_control(self.home,self.home,'start')['state'],'start_requested')
            self.assertEqual(m.dc_control(self.home,self.home,'start')['state'],'resume_requested')
            self.assertEqual(popen.call_count,1)
    def test_low_storage(self):
        (self.home/'central_sync.py').touch()
        with patch.object(m._dc_shutil,'disk_usage') as du:
            du.return_value.free=1
            with self.assertRaisesRegex(ValueError,'5 GB'): m.dc_control(self.home,self.home,'start')
    def test_http_integration(self):
        class Base(BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def _json(self,obj,code=200):
                data=json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
            def do_GET(self): self._json({'legacy':True})
            def do_POST(self): self._json({'legacy':True})
        ns=dict(vars(m),BuilderRequestHandler=Base,DATA={'src':{'db_dir':str(self.home)},'backend':str(self.home)})
        m.DATA=ns['DATA']; (self.home/'central_sync.py').touch()
        exec(compile(HANDLER.read_text(),str(HANDLER),'exec'),ns)
        server=ThreadingHTTPServer(('127.0.0.1',0),ns['DataCenterRequestHandler']); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        host='127.0.0.1:'+str(server.server_port)
        def request(method,path,body=None,headers=None):
            conn=http.client.HTTPConnection(host); conn.request(method,path,body,headers or {}); r=conn.getresponse(); result=r.status,json.loads(r.read()); conn.close(); return result
        try:
            self.assertEqual(request('GET','/other'),(200,{'legacy':True}))
            self.assertEqual(request('GET','/api/data-center/status'),(403,m.dc_legacy_denial()))
            self.assertEqual(request('GET','/api/data-center/status',headers={'Host':'evil.com'})[0],403)
            self.assertEqual(request('POST','/api/data-center/control','{"action":"pause"}',{'Content-Type':'application/json','Origin':'http://evil.com'})[0],403)
            self.assertFalse((self.home/'.central_sync.pause').exists())
            self.assertEqual(request('POST','/api/data-center/control','{"action":"pause"}',{'Content-Type':'application/json','Origin':'http://'+host}),(403,m.dc_legacy_denial()))
            self.assertFalse((self.home/'.central_sync.pause').exists())
            for path in ('/api/data-center/status?owner=true','/api/data-center/','/api/data-center'):
                self.assertEqual(request('GET',path,headers={'X-Role':'owner','Authorization':'Bearer fixture'}),(403,m.dc_legacy_denial()))
            with patch.dict(ns, {'dc_summary': lambda *_: self.fail('unauthorized summary'), 'dc_control': lambda *_: self.fail('unauthorized scheduler mutation')}):
                self.assertEqual(request('GET','/api/data-center/status')[0],403)
                self.assertEqual(request('POST','/api/data-center/control','{"action":"start"}',{'Content-Type':'application/json','Origin':'http://'+host})[0],403)
            self.assertFalse((self.home/'.central_sync.pause').exists())
        finally: server.shutdown(); server.server_close(); thread.join()

if __name__=='__main__': unittest.main()

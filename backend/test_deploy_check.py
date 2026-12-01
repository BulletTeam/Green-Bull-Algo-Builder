import datetime as dt
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import deploy_check as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.home=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_missing_no_creation(self):
        self.assertEqual(set(m.integrity(self.home).values()),{'not_initialized'})
        self.assertEqual(list(self.home.iterdir()),[])
    def test_integrity(self):
        p=self.home/'gb.db'
        with sqlite3.connect(p) as c: c.execute('create table t(x)')
        c.close()
        self.assertEqual(m.integrity(self.home)['gb.db'],'ok')
        p.write_text('bad')
        self.assertEqual(m.integrity(self.home)['gb.db'],'unavailable')
    def test_token_permissions(self):
        p=self.home/'token'; p.write_text('fake'); p.chmod(0o644)
        with self.assertRaises(ValueError): m.private_token(self.home,'token')
        p.chmod(0o600); self.assertEqual(m.private_token(self.home,'token'),'fake')
    def test_token_env(self):
        with patch.dict(os.environ,{'DHAN_ACCESS_TOKEN':'fake'}):
            self.assertEqual(m.private_token(self.home,'missing','DHAN_ACCESS_TOKEN'),'fake')
    def test_dhan_probe(self):
        r=Mock(); r.post.return_value.status_code=200
        stamp=int(dt.datetime(2026,11,30,0,0,tzinfo=m.ZoneInfo('Asia/Kolkata')).timestamp())
        r.post.return_value.json.return_value=dict(timestamp=[stamp],open=[10],high=[12],low=[9],close=[11],volume=[0])
        self.assertEqual(m.dhan_probe(r,'fake','2026-11-24','2026-12-01'),'ok:1')
        self.assertFalse(r.post.call_args.kwargs['allow_redirects'])
    def test_upstox_probe(self):
        r=Mock(); r.get.return_value.status_code=200
        r.get.return_value.json.return_value={'data':{'candles':[['2026-11-30T00:00:00+05:30',10,12,9,11,0]]}}
        self.assertEqual(m.upstox_probe(r,'fake','2026-11-24','2026-12-01'),'ok:1')
        r.get.return_value.json.return_value={'data':{'candles':[['2026-11-30',10,8,9,11,0]]}}
        self.assertEqual(m.upstox_probe(r,'fake','2026-11-24','2026-12-01'),'invalid_response')
    def test_auth_failure(self):
        r=Mock(); r.post.return_value.status_code=401
        self.assertEqual(m.dhan_probe(r,'fake','2026-11-24','2026-12-01'),'http_401')
    def test_secrets_not_in_errors(self):
        for file in ('dhan_access_token.txt','upstox_token.txt'):
            p=self.home/file; p.write_text('fake-secret'); p.chmod(0o600)
        r=Mock(); r.post.side_effect=RuntimeError('fake-secret'); r.get.side_effect=RuntimeError('fake-secret')
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(m.live(self.home,r,dt.date(2026,12,1)),{'dhan':'error:RuntimeError','upstox':'error:RuntimeError'})

if __name__=='__main__': unittest.main()

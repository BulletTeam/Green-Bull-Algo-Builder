import concurrent.futures
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient
from desk_auth import DeskAuth, Denied, SESSION_TTL, INVITE_TTL
from desk_identity_api import create_app, COOKIE

PW = 'test-only-password-123'
ORIGIN = 'https://desk.example'


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/'identity.db'
        self.now = 1800000000
        self.auth = DeskAuth(self.path, lambda: self.now)
        self.owner = self.auth.bootstrap_owner('Owner',PW)
        self.session = self.auth.login('owner',PW,'owner-source')

    def tearDown(self):
        self.tmp.cleanup()

    def trader(self, name='trader_a'):
        invite = self.auth.invite(self.session,name)
        self.auth.signup(name,PW,invite)
        return self.auth.login(name,PW,name)

    def test_owner_bootstrap_and_permissions(self):
        with self.assertRaises(Denied): self.auth.bootstrap_owner('second',PW)
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        with closing(sqlite3.connect(self.path)) as c, c:
            salt,stored=c.execute('SELECT salt,password_hash FROM identities').fetchone()
            self.assertEqual(len(salt),32); self.assertEqual(len(stored),32)
            self.assertNotEqual(stored,PW.encode())
            self.assertNotIn(self.session,[x[0] for x in c.execute('SELECT hash FROM sessions')])

    def test_insecure_file_rejected(self):
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError): DeskAuth(self.path)

    def test_invite_bound_to_name_and_role(self):
        invite=self.auth.invite(self.session,'Trader_A','researcher')
        with self.assertRaises(Denied): self.auth.signup('trader_b',PW,invite)
        user=self.auth.signup('trader_a',PW,invite)
        self.assertEqual(user['role'],'researcher')
        with self.assertRaises(Denied): self.auth.signup('trader_a',PW,invite)
        with self.assertRaises(Denied): self.auth.invite(self.session,'evil','owner')

    def test_concurrent_invite_consumption(self):
        invite=self.auth.invite(self.session,'trader_a')
        def register(_):
            try: return self.auth.signup('trader_a',PW,invite)['uid']
            except Denied: return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(register,range(2)))
        self.assertEqual(sum(x is not None for x in results),1)

    def test_expired_invite(self):
        invite=self.auth.invite(self.session,'trader_a')
        self.now+=INVITE_TTL
        with self.assertRaises(Denied): self.auth.signup('trader_a',PW,invite)

    def test_isolated_principals_and_admin_role(self):
        a=self.trader('trader_a'); b=self.trader('trader_b')
        self.assertNotEqual(self.auth.me(a)['uid'],self.auth.me(b)['uid'])
        with self.assertRaises(Denied): self.auth.invite(a,'third')
        self.auth.logout(a,True)
        with self.assertRaises(Denied): self.auth.me(a)
        self.assertEqual(self.auth.me(b)['username'],'trader_b')
        self.assertEqual(self.auth.me(self.session)['role'],'owner')

    def test_expiry_and_persistence(self):
        other=DeskAuth(self.path,lambda:self.now)
        self.assertEqual(other.me(self.session),self.owner)
        self.now+=SESSION_TTL
        with self.assertRaises(Denied): other.me(self.session)

    def test_login_rate_limit_and_no_enumeration(self):
        for name in ('owner','missing'):
            with self.assertRaisesRegex(Denied,'invalid_credentials'): self.auth.login(name,'wrong','test')
        for _ in range(7):
            with self.assertRaisesRegex(Denied,'invalid_credentials'): self.auth.login('owner','wrong','test')
        with self.assertRaisesRegex(Denied,'rate_limited'): self.auth.login('owner',PW,'different')
        self.now+=300
        self.assertEqual(self.auth.me(self.auth.login('owner',PW,'test')),self.owner)

    def test_deactivated_user_session(self):
        a=self.trader(); uid=self.auth.me(a)['uid']
        with closing(sqlite3.connect(self.path)) as c, c: c.execute('UPDATE identities SET active=0 WHERE uid=?',(uid,))
        with self.assertRaises(Denied): self.auth.me(a)

    def client(self):
        return TestClient(create_app(self.path,ORIGIN,lambda:self.now),base_url=ORIGIN,headers={'Origin':ORIGIN})

    def test_http_login_cookie_and_logout(self):
        with self.client() as c:
            self.assertEqual(c.get('/api/auth/me').status_code,401)
            r=c.post('/api/auth/login',json={'username':'owner','password':PW})
            self.assertEqual(r.status_code,200); self.assertEqual(r.json(),self.owner)
            cookie=r.headers['set-cookie'].lower()
            for flag in ('httponly','secure','samesite=strict','path=/'): self.assertIn(flag,cookie)
            self.assertEqual(r.headers['cache-control'],'no-store')
            self.assertNotIn(c.cookies[COOKIE],r.text)
            self.assertEqual(c.get('/api/auth/me').json(),self.owner)
            self.assertEqual(c.post('/api/auth/logout',json={}).status_code,200)
            self.assertEqual(c.get('/api/auth/me').status_code,401)

    def test_http_roles_csrf_and_legacy_closed(self):
        with self.client() as a, self.client() as b:
            a.post('/api/auth/login',json={'username':'owner','password':PW})
            self.assertEqual(a.post('/api/admin/invites',json={'username':'trader','role':'trader'},headers={'Origin':'https://evil.example'}).status_code,403)
            r=a.post('/api/admin/invites',json={'username':'trader','role':'trader'})
            invite=r.json()['invite']
            self.assertEqual(b.post('/api/auth/signup',json={'username':'trader','password':PW,'invite':invite,'role':'owner'}).status_code,400)
            self.assertEqual(b.post('/api/auth/signup',json={'username':'trader','password':PW,'invite':invite}).status_code,201)
            b.post('/api/auth/login',json={'username':'trader','password':PW})
            self.assertEqual(b.get('/api/auth/me').json()['role'],'trader')
            self.assertEqual(b.post('/api/admin/invites',json={'username':'third','role':'trader'}).status_code,403)
            for p in ('/api/profile/get','/api/data-center/status','/api/paper/status','/api/meta'):
                self.assertEqual(b.get(p).status_code,404)
            self.assertEqual(a.get('/api/auth/me').json()['role'],'owner')

    def test_http_transport_and_body(self):
        with self.client() as c:
            self.assertEqual(c.post('/api/auth/login',json={'username':'owner','password':PW},headers={'Host':'evil.example'}).status_code,403)
            self.assertEqual(c.post('/api/auth/login',content='x'*8193,headers={'Content-Type':'application/json'}).status_code,413)
        with TestClient(create_app(self.path,ORIGIN),base_url='http://desk.example') as c:
            self.assertEqual(c.get('/api/auth/me').status_code,403)


    def test_http_ambiguous_json_rejected(self):
        with self.client() as c:
            for payload in ('{"username":"owner","username":"other","password":"wrong"}',
                            '{"username":"owner","password":NaN}',
                            '{"username":"owner","password":Infinity}',
                            '{"username":"owner","password": {"x":1,"x":2}}',
                            '[' * 2000 + '0' + ']' * 2000):
                r = c.post('/api/auth/login', content=payload,
                           headers={'Content-Type':'application/json'})
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.json(), {'error':'invalid_request'})
                self.assertNotIn(COOKIE, c.cookies)
            self.assertEqual(c.post('/api/auth/login',json={'username':'owner','password':PW}).status_code,200)


if __name__=='__main__': unittest.main()

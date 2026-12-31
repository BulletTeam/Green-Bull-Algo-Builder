"""Exercise real private Builder processes with synthetic, disjoint market databases."""
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlencode

from desk_auth import DeskAuth

SCRIPT = Path(__file__).with_name("private_builder.py")


class PrivateBuilderTests(unittest.TestCase):
    def test_tls_sessions_and_workspace_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            key, cert = self.root / "key.pem", self.root / "cert.pem"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                            "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
            self.tls = ssl.create_default_context(cafile=str(cert))
            self.password = secrets.token_urlsafe(24)
            alice = self.start("alice", 3, key, cert)
            bob = self.start("bob", 7, key, cert)
            for host in (alice, bob):
                self.assertEqual(self.call(host, "/")[0], 303)
                self.assertEqual(self.call(host, "/api/app/status")[0], 401)
                self.assertEqual(self.call(host, "/api/paper/stop", body=b"{}")[0], 401)
            form = urlencode(dict(username="alice", password=self.password)).encode()
            self.assertEqual(self.call(bob, "/_session/login", body=form)[0], 401)
            self.assertEqual(self.call(alice, "/_session/login", body=form, origin="https://" + bob)[0], 403)
            cookie_a = self.login(alice, "alice")
            cookie_b = self.login(bob, "bob")
            self.assertEqual(self.call(bob, "/api/app/status", cookie=cookie_a)[0], 401)
            self.assertEqual(self.call(alice, "/api/app/status", cookie=cookie_b)[0], 401)
            self.assertIn(b'/_session', self.call(alice, "/", cookie=cookie_a)[2])
            self.assertIn(b'data-private-builder="true"', self.call(alice, "/", cookie=cookie_a)[2])
            chart_route="/api/chart/stream?symbol=N50&feed=db&tf=1&days=1&signals=0"
            for host,cookie,foreign in ((alice,cookie_a,cookie_b),(bob,cookie_b,cookie_a)):
                self.assertEqual(self.call(host,chart_route)[0],401)
                self.assertEqual(self.call(host,chart_route,cookie=foreign)[0],401)
            route = "/api/strategy/mapped-session"
            draft = json.dumps(dict(instrument="FUTSTK", segment="NSE_FNO", security_id="13",
                                    interval=1, day="2025-01-02", settings={"cases":[{}]})).encode()
            self.assertEqual(self.call(alice, route, body=draft)[0], 401)
            self.assertEqual(self.call(alice, route, body=draft, cookie=cookie_b)[0], 401)
            with sqlite3.connect(self.root/"alice"/"market"/"gb_dhan.db") as db:
                db.execute("CREATE TABLE series(id TEXT PRIMARY KEY, endpoint TEXT, spec TEXT)")
            for host, cookie, state in ((alice,cookie_a,"unmapped"),(bob,cookie_b,"archive_unavailable")):
                code, _, data = self.call(host, route, body=draft, cookie=cookie)
                self.assertEqual(code, 200, data)
                self.assertEqual(json.loads(data)["state"],state)

            # Same authenticated model entry point, exact historical fixture.
            from gb_backend.brokers.dhan.dhan_ingest import connect
            spec = json.dumps(dict(securityId="13", exchangeSegment="NSE_FNO",
                                  instrument="FUTSTK", interval="1"), sort_keys=True, separators=(",", ":"))
            series = hashlib.sha256(("intraday"+spec).encode()).hexdigest()
            start = int(dt.datetime.fromisoformat("2025-01-02T09:15:00+05:30").timestamp())
            db = connect(self.root/"alice"/"market"/"gb_dhan.db")
            try:
                db.execute("INSERT INTO series VALUES (?,?,?)", (series,"intraday",spec))
                db.executemany("INSERT INTO bars(series_id,ts,o,h,l,c,volume,fetched_at) VALUES (?,?,?,?,?,?,?,?)",
                    [(series,start+i*60,110 if i==15 else 100,111 if i==15 else 101,
                      109 if i==15 else 99,110 if i==15 else 100,2,start+86400) for i in range(375)])
                db.commit()
            finally:
                db.close()
            scenario = json.loads(draft)
            scenario.update(model_units=65, settings={"general":{"tf":5,"sqoff":"09:30",
                "brokerage":0,"charges_pct":0,"slip":0},
                "cases":[{"trigger":"time","entry_time":"09:20","exit":[]}]})
            body=json.dumps(scenario).encode()
            code, _, data=self.call(alice,route,body=body,cookie=cookie_a)
            self.assertEqual(code,200,data)
            model=json.loads(data)["model"]
            self.assertEqual(model["net"],650)
            self.assertFalse(model["execution_eligible"])
            self.assertEqual(len(model["source_snapshot"]["rows"]),375)
            self.assertEqual(len(model["chart"]["candles"]),375)
            self.assertEqual(model["chart"]["payoffs"][0]["break_even_gross"],100)
            self.assertEqual(len(model["receipt_sha256"]),64)
            self.assertEqual(self.call(alice,route,body=body,cookie=cookie_b)[0],401)
            code, _, data=self.call(bob,route,body=body,cookie=cookie_b)
            self.assertEqual(code,200,data)
            self.assertEqual(json.loads(data)["state"],"archive_unavailable")

            # Exact option security mapped privately, never inferred expiry
            # payoff/lot or substituted from the future series above.
            optspec=json.dumps(dict(securityId="13",exchangeSegment="NSE_FNO",instrument="OPTIDX",interval="1"),sort_keys=True,separators=(",",":"))
            option_series=hashlib.sha256(("intraday"+optspec).encode()).hexdigest()
            db=connect(self.root/"alice"/"market"/"gb_dhan.db")
            try:
                db.execute("INSERT INTO series VALUES (?,?,?)",(option_series,"intraday",optspec))
                db.executemany("INSERT INTO bars(series_id,ts,o,h,l,c,volume,fetched_at) VALUES (?,?,?,?,?,?,?,?)",
                    [(option_series,start+i*60,120 if i==15 else 100,121 if i==15 else 101,
                      119 if i==15 else 99,120 if i==15 else 100,2,start+86400) for i in range(375)])
                db.execute("UPDATE bars SET volume=0 WHERE series_id=? AND ts=?",(option_series,start+4*60))
                db.execute("UPDATE bars SET volume=999999 WHERE series_id=? AND ts=?",(option_series,start+5*60))
                db.commit()
            finally:
                db.close()
            option_request=dict(scenario,instrument="OPTIDX",model_units=50)
            option_body=json.dumps(option_request).encode()
            code,_,data=self.call(alice,route,body=option_body,cookie=cookie_a)
            self.assertEqual(code,200,data)
            result=json.loads(data);model=result["model"]
            self.assertEqual(model["net"],1000.)
            self.assertEqual(model["price_basis"],"exact_mapped_option_premium")
            self.assertEqual(model["source_snapshot"]["binding"]["series_id"],option_series)
            trade,=model["trades"]
            self.assertEqual(trade["entry_liquidity"],"observed_zero")
            self.assertEqual(trade["entry_liquidity_evidence"]["source_minute"],trade["entry_minute"]-1)
            self.assertEqual(trade["entry_liquidity_evidence"]["volume_exact"],"0")
            self.assertEqual(model["source_snapshot"]["rows"][5][5],999999)
            self.assertFalse(model["expiry_payoff_available"] or model["broker_contract_metadata_verified"] or model["execution_eligible"])
            self.assertEqual(json.loads(result["model_export"]),model)
            self.assertEqual(self.call(alice,route,body=option_body,cookie=cookie_b)[0],401)
            code,_,data=self.call(bob,route,body=option_body,cookie=cookie_b)
            self.assertEqual(code,200,data)
            self.assertEqual(json.loads(data)["state"],"archive_unavailable")

            # Selected complete dates use the same owner mapping and independent
            # daily model; a foreign session must not obtain either day's rows.
            second="2025-01-03"
            start2=int(dt.datetime.fromisoformat(second+"T09:15:00+05:30").timestamp())
            db=connect(self.root/"alice"/"market"/"gb_dhan.db")
            try:
                db.executemany("INSERT INTO bars(series_id,ts,o,h,l,c,volume,fetched_at) VALUES (?,?,?,?,?,?,?,?)",
                    [(option_series,start2+i*60,95 if i==15 else 100,96 if i==15 else 101,
                      94 if i==15 else 99,95 if i==15 else 100,2,start2+86400) for i in range(375)])
                db.commit()
            finally:
                db.close()
            batch=dict(option_request);batch.pop("day");batch["days"]=[second,"2025-01-02"]
            batch_body=json.dumps(batch).encode()
            code,_,data=self.call(alice,route,body=batch_body,cookie=cookie_a)
            self.assertEqual(code,200,data)
            result=json.loads(data);model=result["model"]
            self.assertEqual(result["state"],"reviewed_session_set")
            self.assertEqual(model["dates"],["2025-01-02",second])
            self.assertEqual([r["net"] for r in model["sessions"]],[1000.,-250.])
            self.assertEqual(model["net"],750.)
            self.assertEqual(model["chart"]["drawdown"],250.)
            self.assertFalse(model["execution_eligible"])
            self.assertEqual(json.loads(result["model_export"]),model)
            self.assertEqual(self.call(alice,route,body=batch_body,cookie=cookie_b)[0],401)
            code,_,data=self.call(bob,route,body=batch_body,cookie=cookie_b)
            self.assertEqual(code,200,data)
            self.assertEqual(json.loads(data)["state"],"archive_unavailable")

            for host, cookie in ((alice, cookie_a), (bob, cookie_b)):
                code, _, data = self.call(host, "/api/app/status", cookie=cookie)
                self.assertEqual(code, 200, data)
                self.assertIs(json.loads(data)["live_orders_enabled"], False)
            code, _, _ = self.call(alice, "/api/watchlist/save", body=b'{"name":"alice-only","symbols":["TEST"]}', cookie=cookie_a)
            self.assertEqual(code, 200)
            for host, cookie, expected in ((alice, cookie_a, True), (bob, cookie_b, False)):
                code, _, data = self.call(host, "/api/watchlist/list", body=b"{}", cookie=cookie)
                self.assertEqual(code, 200, data)
                self.assertEqual(b"alice-only" in data, expected)
            self.assertEqual(self.call(alice, "/_session/logout", body=b"", cookie=cookie_a)[0], 303)
            self.assertEqual(self.call(alice, "/api/app/status", cookie=cookie_a)[0], 401)
            self.assertEqual(self.call(bob, "/api/app/status", cookie=cookie_b)[0], 200)
            again = self.login(alice, "alice")
            code, _, data = self.call(alice, "/api/pm/status", body=b"{}", cookie=again)
            self.assertEqual(code, 200, data)
            self.assertTrue(json.loads(data)["worker"]["running"])
            self.assertIn(b"alice-only", self.call(alice, "/api/watchlist/list", body=b"{}", cookie=again)[2])

    def start(self, name, count, key, cert):
        workspace = self.root / name
        market = workspace / "market"
        workspace.mkdir(mode=0o700)
        market.mkdir()
        auth = DeskAuth(workspace / "auth" / "identity.db")
        auth.bootstrap_owner(name, self.password)
        with sqlite3.connect(market / "gb.db") as db:
            db.execute("CREATE TABLE bars(instr,t,o,h,l,c,v,PRIMARY KEY(instr,t)) WITHOUT ROWID")
            db.executemany("INSERT INTO bars VALUES('N50',?,100,105,99,101,500)",
                           [((20787 * 1440 + 555) + i,) for i in range(count)])
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        host = f"{name}.localhost:{port}"
        env = os.environ.copy()
        env.pop("GB_MONGO_URI", None)
        proc = subprocess.Popen([sys.executable, str(SCRIPT), "--workspace", str(workspace), "--market-only",
                                 "--cert", str(cert), "--key", str(key), "--port", str(port)],
                                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        def stop():
            proc.terminate()
            proc.communicate(timeout=10)
        self.addCleanup(stop)
        for _ in range(150):
            if proc.poll() is not None:
                self.fail(proc.stderr.read().decode())
            try:
                if self.call(host, "/_session")[0] == 200:
                    return host
            except OSError:
                pass
            time.sleep(0.1)
        self.fail("Private Builder did not start")

    def login(self, host, username):
        status, headers, _ = self.call(host, "/_session/login", body=urlencode(
            dict(username=username, password=self.password)).encode())
        self.assertEqual(status, 303)
        cookie = headers["Set-Cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, cookie)
        return cookie.split(";", 1)[0]

    def call(self, host, path, *, body=None, cookie=None, origin=None):
        conn = http.client.HTTPSConnection("127.0.0.1", int(host.split(":")[1]), context=self.tls, timeout=5)
        try:
            headers = {"Host": host}
            if cookie:
                headers["Cookie"] = cookie
            if body is not None:
                headers.update({"Origin": origin or "https://" + host,
                                "Content-Type": "application/x-www-form-urlencoded" if path.startswith("/_session") else "application/json"})
            conn.request("GET" if body is None else "POST", path, body, headers)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

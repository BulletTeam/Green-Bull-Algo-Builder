"""HTTP regressions for versioned public Desk assets; no authenticated data cached."""
from hashlib import sha256
from unittest import TestCase
from starlette.applications import Starlette
from starlette.testclient import TestClient
from gb_backend.web.desk.routes import panel_routes


class DeskStaticAssetTests(TestCase):
    def test_exact_build_revalidation_and_security_headers(self):
        app=Starlette(routes=panel_routes("https://desk.test"))
        with TestClient(app,base_url="https://desk.test") as client:
            for path in ("/desk.js","/desk.css"):
                first=client.get(path)
                self.assertEqual(first.status_code,200)
                etag='"'+sha256(first.content).hexdigest()+'"'
                self.assertEqual(first.headers["etag"],etag)
                self.assertIn("private",first.headers["cache-control"])
                self.assertIn("no-cache",first.headers["cache-control"])
                self.assertIn("frame-ancestors 'none'",first.headers["content-security-policy"])
                cached=client.get(path,headers={"If-None-Match":'W/'+etag})
                self.assertEqual(cached.status_code,304)
                self.assertEqual(cached.content,b"")
                self.assertEqual(cached.headers["etag"],etag)
                self.assertEqual(client.get(path,headers={"If-None-Match":'"other"'}).content,first.content)
            self.assertEqual(client.get("/").headers["cache-control"],"no-store")
            self.assertEqual(client.get("/",headers={"If-None-Match":"*"}).status_code,200)
            self.assertEqual(client.get("/desk.js",headers={"Host":"foreign.test"}).status_code,403)

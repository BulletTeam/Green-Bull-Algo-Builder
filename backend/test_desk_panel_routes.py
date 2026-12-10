from unittest import TestCase
from starlette.applications import Starlette
from starlette.testclient import TestClient
from gb_backend.web.desk.routes import panel_routes

class DeskPanelRouteTests(TestCase):
    def test_single_shell_and_same_origin_assets(self):
        origin="https://desk.example"
        routes=panel_routes(origin)
        self.assertEqual([r.path for r in routes],["/","/desk.js","/desk.css"])
        with TestClient(Starlette(routes=routes),base_url=origin) as client:
            for path in ("/","/desk.js","/desk.css"):
                result=client.get(path)
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.headers["cache-control"],"no-store")
                self.assertEqual(result.headers["cross-origin-resource-policy"],"same-origin")
                self.assertEqual(result.headers["x-frame-options"],"DENY")
                self.assertIn("frame-ancestors 'none'",result.headers["content-security-policy"])
                self.assertEqual(client.get(path,headers={"Host":"other.example"}).status_code,403)
            self.assertIn("Sign in",client.get("/").text)
            self.assertEqual(client.get("/",headers={"Sec-Fetch-Site":"cross-site"}).status_code,200)
            for path in ("/desk.js","/desk.css"):
                self.assertEqual(client.get(path,headers={"Sec-Fetch-Site":"cross-site"}).status_code,403)
                self.assertEqual(client.get(path,headers={"Origin":"https://other.example"}).status_code,403)
            self.assertEqual(client.get("/api/admin/data-center").status_code,404)
        with TestClient(Starlette(routes=routes),base_url="http://desk.example") as client:
            self.assertEqual(client.get("/").status_code,403)

    def test_invalid_deployment_origins_rejected(self):
        for origin in ("http://desk.example","https://desk.example/","https://u@desk.example","https://desk.example:99999","https://desk.example?q=x"):
            with self.subTest(origin=origin),self.assertRaises(ValueError):panel_routes(origin)

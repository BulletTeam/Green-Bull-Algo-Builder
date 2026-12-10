from contextlib import contextmanager
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from starlette.applications import Starlette
from starlette.testclient import TestClient
from gb_backend.web.desk.routes import panel_routes
from gb_backend.workspace.trading import TradingMixin
from desk_auth import Denied

class DeskPanelRouteTests(TestCase):
    def test_single_shell_and_same_origin_assets(self):
        origin="https://desk.example"
        routes=panel_routes(origin)
        public = ("/","/strategy-builder")
        assets = ("/desk.js","/desk.css","/strategy-builder.js","/strategy-builder.css")
        self.assertEqual({r.path for r in routes},set(public+assets))
        with TestClient(Starlette(routes=routes),base_url=origin) as client:
            for path in public+assets:
                result=client.get(path)
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.headers["cache-control"],"no-store")
                self.assertEqual(result.headers["cross-origin-resource-policy"],"same-origin")
                self.assertEqual(result.headers["x-frame-options"],"DENY")
                self.assertIn("frame-ancestors 'none'",result.headers["content-security-policy"])
                self.assertEqual(client.get(path,headers={"Host":"other.example"}).status_code,403)
            desk=client.get("/").text
            self.assertIn("Sign in",desk)
            self.assertIn('href="/strategy-builder"',desk)
            shell=client.get("/strategy-builder").text
            self.assertIn('id="builderEditor" hidden',shell)
            self.assertIn('src="/strategy-builder.js"',shell)
            js=client.get("/strategy-builder.js").text
            self.assertIn("function caseCard",js)
            self.assertIn("function conditionGroupSummary",js)
            self.assertIn("const localStorage=null,sessionStorage=null",js)
            self.assertNotIn("/api/vault/save",js)
            self.assertEqual(client.get("/",headers={"Sec-Fetch-Site":"cross-site"}).status_code,200)
            for path in assets:
                self.assertEqual(client.get(path,headers={"Sec-Fetch-Site":"cross-site"}).status_code,403)
                self.assertEqual(client.get(path,headers={"Origin":"https://other.example"}).status_code,403)
            self.assertEqual(client.get("/api/admin/data-center").status_code,404)
        with TestClient(Starlette(routes=routes),base_url="http://desk.example") as client:
            self.assertEqual(client.get("/").status_code,403)

    def test_invalid_deployment_origins_rejected(self):
        for origin in ("http://desk.example","https://desk.example/","https://u@desk.example","https://desk.example:99999","https://desk.example?q=x"):
            with self.subTest(origin=origin),self.assertRaises(ValueError):panel_routes(origin)

    def test_builder_draft_cannot_save_to_a_different_active_principal(self):
        owner, other = uuid4(), uuid4()
        store = object()

        class Auth(TradingMixin):
            @contextmanager
            def workspace(self, token):
                yield store, owner

        draft = dict(name="Call",instrument="N50",settings={})
        target = "gb_backend.strategy.pg_strategy_library.save"
        with patch(target, return_value={"strategy_id":"saved"}) as save:
            with self.assertRaises(Denied):
                Auth().save_library_strategy("token",dict(draft,principal_uid=str(other)))
            save.assert_not_called()
            self.assertEqual(Auth().save_library_strategy("token",dict(draft,principal_uid=str(owner))),
                             {"strategy_id":"saved"})
            save.assert_called_once_with(store,owner,"Call","N50",{})

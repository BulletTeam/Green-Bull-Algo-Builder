"""Stale browser principals must not reach settings/journal read or write handlers."""
from unittest import TestCase
from unittest.mock import Mock

from pg_identity import PgIdentity
from starlette.testclient import TestClient
from gb_backend.web.desk_identity_api import COOKIE, create_app


class DeskSettingsPrincipalTests(TestCase):
    def test_changed_browser_principal_cannot_access_saved_settings_or_journal(self):
        auth=Mock(spec=PgIdentity)
        owner="00000000-0000-0000-0000-000000000001"
        stale="00000000-0000-0000-0000-000000000002"
        auth.market_reader=object()
        auth.live_execution_enabled=False
        auth.me.return_value={"uid":owner,"role":"owner","username":"fixture"}
        auth.safety_policies.return_value={"items":[],"live_orders_enabled":False}
        auth.save_safety_policy.return_value={"max_quantity":1,"max_gross":"100","emergency_latched":False,"live_orders_enabled":False}
        auth.gb_analysis_journal.return_value={"items":[],"execution_eligible":False,"truncated":False}
        auth.record_gb_analysis.return_value={"execution_eligible":False}
        auth.evaluate_gb_analysis.return_value={"execution_eligible":False}
        auth.latch_emergency.return_value={"live_orders_enabled":False}
        auth.live_start_readiness.return_value={"state":"blocked","live_orders_enabled":False,"execution_eligible":False}
        origin="https://desk.example"
        endpoints=[
            ("POST","/api/workspace/trading/live-preflight",{"source_id":owner,"strategy_id":owner,"snapshot_hash":"a"*64,"route":{"id":owner,"routing_revision":1}},auth.live_start_readiness),
            ("GET","/api/workspace/safety",None,auth.safety_policies),
            ("POST","/api/workspace/safety/limits",{"id":owner,"max_quantity":1,"max_gross":"100"},auth.save_safety_policy),
            ("GET","/api/workspace/gb-ai/journal",None,auth.gb_analysis_journal),
            ("POST","/api/workspace/gb-ai/journal",{"symbol":"TCS","exchange":"NSE"},auth.record_gb_analysis),
            ("POST","/api/workspace/gb-ai/journal/evaluate",{"entry_id":owner},auth.evaluate_gb_analysis),
            ("POST","/api/workspace/safety/latch",{"id":owner},auth.latch_emergency),
        ]
        with TestClient(create_app(None,origin,auth=auth,quant_test_build=True),base_url=origin) as client:
            client.cookies.set(COOKIE,"fixture")
            for method,path,body,handler in endpoints:
                with self.subTest(path=path,method=method):
                    kwargs={"headers":{"Origin":origin,"X-GB-Principal":stale}}
                    if body is not None:kwargs["json"]=body
                    result=client.request(method,path,**kwargs)
                    self.assertEqual(result.status_code,409,result.text)
                    self.assertEqual(result.json(),{"error":"profile_session_changed"})
                    handler.assert_not_called()
            # Existing legitimate read/save and legacy clients without an optional
            # principal header continue to use their current authenticated token.
            for method,path,body,handler in endpoints[:4]:
                kwargs={"headers":{"Origin":origin,"X-GB-Principal":owner}}
                if body is not None:kwargs["json"]=body
                result=client.request(method,path,**kwargs)
                self.assertEqual(result.status_code,200,result.text)
                handler.assert_called_once()
            result=client.get("/api/workspace/safety",headers={"Origin":origin})
            self.assertEqual(result.status_code,200)

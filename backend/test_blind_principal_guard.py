"""Actual Desk HTTP router: blind operations never cross a stale tab principal."""
from unittest import TestCase
from unittest.mock import Mock,patch
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from gb_backend.web.desk_identity_api import COOKIE,create_app


class BlindPrincipalGuardTests(TestCase):
    def test_stale_tab_never_reaches_any_blind_handler(self):
        auth=Mock(spec=PgIdentity)
        owner='00000000-0000-0000-0000-000000000001'
        stale='00000000-0000-0000-0000-000000000002'
        auth.market_reader=object();auth.live_execution_enabled=False
        auth.me.return_value={'uid':owner,'role':'owner','username':'fixture'}
        origin='https://desk.example';base='/api/workspace/gb-ai/'
        cases=[(base+'blind-lock','blind-lock',{'context':{'exchange':'NSE','symbol':'FIXTURE'},'through_day':'2025-01-02'}),
               (base+'blind-reveal','blind-reveal',{'receipt_id':owner,'through_day':'2025-01-03'}),
               (base+'blind-forget','blind-forget',{}),
               ('/api/admin/gb-ai/blind-research','blind-audit',{'before':None})]
        handler=Mock(return_value={'state':'fixture','execution_eligible':False})
        with patch('gb_backend.web.desk_gb_ai.desk_ai_request',handler):
            with TestClient(create_app(None,origin,auth=auth,quant_test_build=True),base_url=origin) as client:
                client.cookies.set(COOKIE,'fixture')
                for path,operation,body in cases:
                    with self.subTest(operation=operation):
                        result=client.post(path,json=body,headers={'Origin':origin,'X-GB-Principal':stale})
                        self.assertEqual(result.status_code,409,result.text)
                        self.assertEqual(result.json(),{'error':'profile_session_changed'})
                        handler.assert_not_called()
                for path,operation,body in cases:
                    result=client.post(path,json=body,headers={'Origin':origin,'X-GB-Principal':owner})
                    self.assertEqual(result.status_code,200,result.text)
                    handler.assert_called_with(auth,'fixture',operation,body)
                result=client.post(cases[0][0],json=cases[0][2],headers={'Origin':origin})
                self.assertEqual(result.status_code,200,result.text)

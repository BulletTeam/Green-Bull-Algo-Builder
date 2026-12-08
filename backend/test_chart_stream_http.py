"""HTTPS route integration using the real chart reader authorization boundary."""
from contextlib import contextmanager
from json import loads
from unittest import TestCase
from starlette.testclient import TestClient
from gb_backend.web.desk_identity_api import create_app,COOKIE
from gb_backend.workspace.charts import Denied
from test_chart_stream_authorization import Fixture

ORIGIN="https://desk.test"
PATH="/api/workspace/charts/groww/updates"


class Auth(Fixture):
    # Capability markers for the existing operational route registration.
    # No unrelated account or execution operation is invoked by this test.
    notes=add_note=delete_note=deactivate=admin_users=reactivate=imports=import_snapshot=holdings=lambda *a:None

    @contextmanager
    def workspace(self,token):
        if token!="authorized" or not self.enabled:raise Denied("authentication_required")
        yield object(),self.owner

    def pin(self,key,revision):
        def read():
            self.reads+=1
            self.enabled=False  # revoke immediately after the first authorized snapshot
            return dict(state="receiving",execution_eligible=False,chart=dict(
                generation=1,execution_eligible=False,closed=[],current={"close":"100"}))
        return read


class ChartStreamHTTPTests(TestCase):
    def test_revocation_is_terminal_and_releases_http_slot(self):
        auth=Auth()
        app=create_app(None,ORIGIN,auth=auth)
        with TestClient(app,base_url=ORIGIN) as client:
            headers={"Origin":ORIGIN}
            body={"id":str(auth.account)}
            self.assertEqual(client.post(PATH,json=body,headers=headers).status_code,401)
            client.cookies.set(COOKIE,"authorized")
            self.assertEqual(client.post(PATH,json={**body,"owner_id":"forged"},headers=headers).status_code,400)
            self.assertEqual(client.post(PATH,json=body,headers={"Origin":"https://foreign.test"}).status_code,403)
            # More than the eight stream slots sequentially: all error paths
            # must release their lease and permit a new authorized request.
            for i in range(9):
                auth.enabled=True
                response=client.post(PATH,json=body,headers=headers)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.headers["cache-control"],"no-store")
                frames=[loads(line) for line in response.text.splitlines()]
                self.assertEqual([f["kind"] for f in frames],["snapshot","error"])
                self.assertEqual(frames[0]["result"]["chart"]["current"]["close"],"100")
                self.assertEqual(auth.reads,i+1)
            self.assertEqual(client.post(PATH,json=body,headers=headers).status_code,401)

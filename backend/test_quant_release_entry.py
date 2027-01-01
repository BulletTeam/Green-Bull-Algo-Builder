"""Release admission remains distinct from the old browser-test flag."""
import os
import unittest
from unittest.mock import Mock, patch
from starlette.testclient import TestClient
from desk_identity_api import create_app
from pg_identity import PgIdentity
from gb_backend.web import pg_identity_api

ORIGIN='https://desk.example.test'

class QuantReleaseEntry(unittest.TestCase):
    def auth(self):
        auth=Mock(spec=PgIdentity)
        auth.market_reader=object()
        auth.live_execution_enabled=False
        auth.kotak_live_execution_enabled=False
        return auth

    def test_separate_release_document_and_same_origin(self):
        auth=self.auth()
        app=create_app(None,ORIGIN,auth=auth,quant_release=True)
        with TestClient(app,base_url=ORIGIN) as c:
            result=c.get('/quant-lab')
            self.assertEqual(result.status_code,200)
            self.assertIn('AUTHENTICATED QUANT LAB',result.text)
            self.assertNotIn('BROWSER TEST BUILD',result.text)
            self.assertIn('Live order placement is disabled.',result.text)
            self.assertIn('frame-ancestors \'none\'',result.headers['content-security-policy'])
            self.assertEqual(result.headers['x-robots-tag'],'noindex, nofollow')
            self.assertNotIn('set-cookie',result.headers)
            self.assertEqual(c.get('/quant-lab',headers={'Host':'wrong.example.test'}).status_code,403)
            self.assertNotIn('/api/workspace/brokers/enroll',[r.path for r in app.routes])
        with TestClient(app,base_url='http://desk.example.test') as c:
            self.assertEqual(c.get('/quant-lab').status_code,403)

    def test_release_refuses_live_and_missing_canonical_reader(self):
        for field,value in [('live_execution_enabled',True),('kotak_live_execution_enabled',True),('market_reader',None)]:
            auth=self.auth();setattr(auth,field,value)
            with self.assertRaises(ValueError):create_app(None,ORIGIN,auth=auth,quant_release=True)
        with self.assertRaises(ValueError):create_app(None,ORIGIN,auth=self.auth(),quant_release=True,quant_test_build=True)
        with TestClient(create_app(None,ORIGIN,auth=self.auth()),base_url=ORIGIN) as c:
            self.assertEqual(c.get('/quant-lab').status_code,404)

    def test_default_runtime_refuses_authorized_live_before_credentials(self):
        with patch.dict(os.environ,{'GB_AUTH_ORIGIN':ORIGIN,'GB_LIVE_EXECUTION':'authorized'},clear=True):
            with patch.object(pg_identity_api,'from_vault') as vault:
                with self.assertRaises(ValueError):pg_identity_api.app_factory()
                vault.assert_not_called()

if __name__=='__main__': unittest.main()

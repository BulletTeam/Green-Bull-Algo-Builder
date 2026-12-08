"""Owner and credential revocation tests at the bounded chart reader boundary."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import TestCase
from uuid import uuid4
from hashlib import sha256
from gb_backend.workspace.charts import ChartsMixin,Denied


class Fixture(ChartsMixin):
    def __init__(self):
        self.owner=uuid4()
        self.account=uuid4()
        self.envelope=b"fixture"
        self.enabled=True
        self.reads=0
        self.groww_sessions=SimpleNamespace(revision=lambda x:sha256(x).hexdigest())
        self.chart_sessions=SimpleNamespace(stream_reader=self.pin)

    @contextmanager
    def workspace(self,token):
        if not self.enabled:raise Denied("invalid_token")
        yield object(),self.owner

    def _chart_account(self,c,owner,account):
        return dict(envelope=self.envelope,groww_session=None) if self.envelope is not None else None

    def pin(self,key,revision):
        def read():
            self.reads+=1
            return dict(state="receiving",execution_eligible=False)
        return read


class ChartStreamAuthorizationTests(TestCase):
    def test_credential_change_invalidates_existing_reader(self):
        fixture=Fixture()
        read=fixture.groww_chart_stream_reader("fixture",{"id":str(fixture.account)})
        self.assertEqual(read()["state"],"receiving")
        fixture.envelope=b"rotated"
        with self.assertRaises(Denied):read()
        self.assertEqual(fixture.reads,1)

    def test_revoked_session_and_deleted_account_never_release_frames(self):
        for change in (dict(enabled=False),dict(envelope=None),dict(owner=uuid4())):
            fixture=Fixture()
            read=fixture.groww_chart_stream_reader("fixture",{"id":str(fixture.account)})
            for k,v in change.items():setattr(fixture,k,v)
            with self.assertRaises(Denied):read()
            self.assertEqual(fixture.reads,0)

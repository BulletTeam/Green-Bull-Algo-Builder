"""Actual NDJSON encoder contract, including mutable transport objects and revocation."""
from json import loads
from time import monotonic
from unittest import IsolatedAsyncioTestCase
from gb_backend.web.desk_identity_api import chart_updates


def snapshot(generation=1,price="100"):
    return dict(state="receiving",instrument=["NSE","CASH","1"],interval_seconds=60,
                execution_eligible=False,chart=dict(generation=generation,closed=[],
                current=dict(close=price),execution_eligible=False))


class ChartStreamFrameTests(IsolatedAsyncioTestCase):
    async def frames(self,reader,first,seconds=.8):
        return [loads(frame) async for frame in chart_updates(reader,first,monotonic()+seconds)]

    async def test_mutation_and_generation_change(self):
        state=snapshot()
        calls=0
        def reader():
            nonlocal calls
            calls+=1
            if calls==1:state["chart"]["current"]["close"]="101"
            elif calls==2:state["chart"]["generation"]=2
            else:state.update(state="inactive",chart=None)
            return state
        frames=await self.frames(reader,state)
        self.assertEqual([r["kind"] for r in frames],["snapshot","current","snapshot","snapshot","end"])
        self.assertEqual(frames[0]["result"]["chart"]["current"]["close"],"100")
        self.assertEqual(frames[1]["chart"]["current"]["close"],"101")
        self.assertNotIn("closed",frames[1]["chart"])
        self.assertEqual(frames[2]["result"]["chart"]["generation"],2)

    async def test_invalid_snapshot_or_revoked_reader_is_terminal(self):
        for bad in (dict(snapshot(),execution_eligible=True),dict(snapshot(),chart={"closed":[]}),
                    snapshot(price=float("nan"))):
            self.assertEqual(await self.frames(lambda:bad,bad),[{"kind":"error"}])
        def revoked():raise PermissionError("private token")
        result=await self.frames(revoked,snapshot())
        self.assertEqual([r["kind"] for r in result],["snapshot","error"])
        self.assertNotIn("private token",str(result))

    async def test_expired_window_releases_no_snapshot(self):
        def forbidden():self.fail("expired reader invoked")
        self.assertEqual(await self.frames(forbidden,snapshot(),seconds=-1),[{"kind":"end"}])

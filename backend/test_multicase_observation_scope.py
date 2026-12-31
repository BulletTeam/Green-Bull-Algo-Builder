"""Unit guards complement the actual disposable PostgreSQL fixture."""
import json
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
from uuid import uuid4, uuid5

from desk_auth import Denied
from groww_paper_candles import IST
from gb_backend.execution import pg_order_lifecycle as ledger, live_dispatch as dispatch


class MulticaseObservationScope(TestCase):
    def setUp(self):
        self.owner,self.run,self.account,self.strategy=(uuid4() for _ in range(4))
        self.revision="a"*64
        self.now=datetime(2026,12,9,10,0,tzinfo=IST)
        self.day=self.now.date().isoformat()
        from datetime import date
        self.signal=(self.now.date()-date(1970,1,1)).days*1440+599
        self.groups=[]
        for i in (0,2):
            symbol="NSE-SAME"
            key=json.dumps([self.signal,i,"BUY",symbol,"2026-12-15"],separators=(",",":"))
            lid=str(uuid5(self.run,key+":0"))
            self.groups.append(dict(version=1,owner_id=str(self.owner),run_id=str(self.run),
                account_id=str(self.account),strategy_id=str(self.strategy),strategy_revision=self.revision,
                case_index=i,legs={lid:dict(trade_key=key,side="buy",quantity=10,
                  contract=dict(groww_symbol=symbol,expiry="2026-12-15"),signal_minute=self.signal)}))
        self.snap=dict(source="live_observation_only",session_day=self.day,
            _multicase_observation_only=True,_confirmed_case_groups=self.groups)

    def pins(self,snapshot=None):
        return ledger._multicase_pins(self.snap if snapshot is None else snapshot,
            self.owner,self.run,self.account,self.strategy,self.revision)

    def test_same_token_never_merges_cases_and_wrong_scope_rejects(self):
        pins=self.pins()
        self.assertEqual(len(pins),2)
        self.assertEqual({p["contract"]["groww_symbol"] for p in pins.values()},{"NSE-SAME"})
        self.assertEqual({json.loads(p["trade_key"])[1] for p in pins.values()},{0,2})
        bad=dict(self.snap,_confirmed_case_groups=[self.groups[0],dict(self.groups[1],owner_id=str(uuid4()))])
        with self.assertRaises(ValueError):self.pins(bad)
        bad=dict(self.snap,_confirmed_case_groups=[self.groups[0],dict(self.groups[1],strategy_revision="b"*64)])
        with self.assertRaises(ValueError):self.pins(bad)
        bad=dict(self.snap,_confirmed_case_groups=[self.groups[0],self.groups[0]])
        with self.assertRaises(ValueError):self.pins(bad)

    def test_unmarked_or_active_scope_never_interpreted_as_multicase(self):
        for bad in (dict(self.snap,_multicase_observation_only=False),
                    dict(self.snap,source="live_supervisor"),
                    dict(self.snap,_confirmed_case_binding=self.groups[0]),
                    {k:v for k,v in self.snap.items() if k!="_multicase_observation_only"}):
            with self.subTest(snapshot=bad),self.assertRaises(ValueError):self.pins(bad)
        self.assertIsNone(self.pins(dict(source="live_observation_only",session_day=self.day)))

    def test_submit_cancel_claims_deny_before_effect(self):
        attempt=uuid4()
        row=dict(run_id=self.run,account_id=self.account,terms=dict(session_day=self.day),event_index=0)
        with patch.object(dispatch,"read_live_attempt",return_value=row), \
             patch.object(ledger,"_live_run",return_value=dict(snapshot=self.snap)), \
             patch.object(dispatch,"q",return_value=SimpleNamespace(scalar=lambda:None)) as query:
            with self.assertRaisesRegex(Denied,"multicase_observation_only"):
                dispatch.claim_dispatch(None,self.owner,attempt,uuid4(),self.now)
            self.assertTrue(all("SELECT" in c.args[1] for c in query.call_args_list))
            with self.assertRaisesRegex(Denied,"multicase_observation_only"):
                dispatch.claim_cancel(None,self.owner,attempt,uuid4(),self.now)
            self.assertTrue(all("SELECT" in c.args[1] for c in query.call_args_list))

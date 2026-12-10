import json
from datetime import datetime,timezone
import unittest
from unittest.mock import Mock
from groww_readonly import fetch_reports,redact,orders,ORDER_PAGES,ORDER_PAGE_SIZE,read_order_execution,EXACT_TRADE_PAGES,TRADE_PAGE_SIZE
from kotak_readonly import NeoError

class Response:
    status_code=200
    def __init__(self,body,code=200):self.body=body;self.status_code=code
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def iter_content(self,size):yield json.dumps(self.body).encode()

def ok(**body):return Response({"status":"SUCCESS","payload":body})
def profile(ucc="TEST"):return ok(ucc=ucc,active_segments=["CASH"])
def order(oid="ORDER1"):return dict(groww_order_id=oid,trading_symbol="TEST",segment="CASH",order_status="COMPLETE",quantity=2,filled_quantity=2)

class Tests(unittest.TestCase):
    def test_account_mismatch_stops_before_portfolio(self):
        s=Mock();s.request.return_value=profile("OTHER")
        with self.assertRaisesRegex(NeoError,"account_mismatch"):fetch_reports(s,"token-fixture","TEST")
        self.assertEqual(s.request.call_count,1)
    def test_sdk_reuses_account_gate_and_preserves_error_contract(self):
        from groww_sdk_probe import verify_account
        s=Mock();s.request.return_value=profile()
        self.assertEqual(verify_account(s,"token-fixture","TEST"),"token-fixture")
        s.reset_mock();s.request.return_value=profile("OTHER")
        with self.assertRaisesRegex(ValueError,"account mismatch"):
            verify_account(s,"token-fixture","TEST")
        self.assertEqual(s.request.call_count,1)
        s.reset_mock()
        with self.assertRaisesRegex(NeoError,"invalid_ucc_format"):
            verify_account(s,"token-fixture","invalid ucc")
        self.assertEqual(s.request.call_count,0)

    def test_shared_profile_gate_rejects_inactive_execution_segment(self):
        from groww_readonly import _matched_profile
        s=Mock();s.request.return_value=profile()
        with self.assertRaisesRegex(NeoError,"execution_segment_not_active"):
            _matched_profile(s,{},"TEST",segment="FNO")
        self.assertEqual(s.request.call_count,1)

    def test_success_read_only_and_redacted(self):
        s=Mock();s.request.side_effect=[profile(),ok(holdings=[dict(isin="INEFIXTURE",trading_symbol="TEST",quantity=2,average_price=10)]),
            ok(clear_cash=100),ok(positions=[]),ok(order_list=[order()]),
            ok(trade_list=[dict(groww_order_id="ORDER1",groww_trade_id="FILL1",segment="CASH",trading_symbol="TEST",quantity=2,price=10)])]
        r=redact(fetch_reports(s,"token-fixture","TEST"))
        self.assertTrue(r["complete"])
        self.assertTrue(r["account_ucc_matched"])
        self.assertEqual(r["reports"]["trades_cash"]["count"],1)
        self.assertFalse(r["reports"]["orders_fno"]["applicable"])
        self.assertNotIn("token-fixture",str(r))
        self.assertNotIn("ORDER1",str(r))
        self.assertTrue(all(c.args[0]=="GET" and not c.kwargs["allow_redirects"] for c in s.request.call_args_list))
        self.assertEqual(s.request.call_args_list[0].kwargs["headers"]["X-API-VERSION"],"1.0")
    def test_rate_limit_never_empty(self):
        s=Mock();s.request.side_effect=[profile(),Response({},429)]
        r=fetch_reports(s,"token-fixture","TEST")
        self.assertFalse(r["complete"])
        self.assertEqual(r["reports"]["holdings"]["error"],"rate_limited")
        self.assertEqual(s.request.call_count,2)
    def test_page_cap_is_partial(self):
        s=Mock();s.request.side_effect=[ok(order_list=[order("O"+str(p*ORDER_PAGE_SIZE+n)) for n in range(ORDER_PAGE_SIZE)]) for p in range(ORDER_PAGES)]
        data,complete=orders(s,{},"CASH")
        self.assertEqual(len(data),ORDER_PAGES*ORDER_PAGE_SIZE)
        self.assertFalse(complete)
    def test_wrong_segment_and_duplicate_order(self):
        for rows in ([{**order(),"segment":"FNO"}],[order(),order()]):
            s=Mock();s.request.return_value=ok(order_list=rows)
            with self.assertRaises(NeoError):orders(s,{},"CASH")


class ExactExecutionTests(unittest.TestCase):
    def setUp(self):
        self.expected=dict(reference="GBFIXTURE001",order_id="ORDER1",symbol="TEST",
                           exchange="NSE",segment="CASH",product="MIS",side="buy",
                           quantity=4,limit_price="100",session_day="2026-12-03")
        self.now=datetime(2026,12,3,4,30,tzinfo=timezone.utc)

    def status(self,status="OPEN",filled=2,**changes):
        return dict(groww_order_id="ORDER1",order_reference_id="GBFIXTURE001",
                    order_status=status,filled_quantity=filled)|changes

    def detail(self,status="OPEN",filled=2,**changes):
        return self.status(status,filled)|dict(trading_symbol="TEST",exchange="NSE",
                    segment="CASH",product="MIS",transaction_type="BUY",
                    quantity=4,price=100,order_type="LIMIT",validity="DAY")|changes

    def fill(self,index=1,qty=1,price=99,**changes):
        return dict(groww_order_id="ORDER1",groww_trade_id="FILL"+str(index),
                    exchange_trade_id="EXFILL"+str(index),exchange_order_id="EXORDER",
                    trading_symbol="TEST",exchange="NSE",segment="CASH",product="MIS",
                    transaction_type="BUY",trade_status="COMPLETED",
                    quantity=qty,price=price,trade_date_time="2026-12-03T04:15:00Z")|changes

    def read(self,s):
        return read_order_execution(s,"token-fixture","TEST",self.expected,clock=lambda:self.now)

    def fixture(self,rows,status="OPEN",filled=2,after=None,detail=None,last_profile=None):
        s=Mock()
        s.request.side_effect=[profile(),ok(**self.status(status,filled)),
            ok(**(detail or self.detail(status,filled))),ok(trade_list=rows),
            ok(**self.detail(status,filled)),ok(**(after or self.status(status,filled))),
            last_profile or profile()]
        return s

    def test_exact_partial_fills_not_acknowledgement(self):
        s=self.fixture([self.fill(2,price=98),self.fill(1)])
        result=self.read(s)
        self.assertEqual(result["state"],"partially_filled")
        self.assertEqual((result["filled_quantity"],result["remaining_quantity"],
                          result["filled_notional"]),(2,2,"197"))
        self.assertEqual([x["fill_id"] for x in result["fills"]],["FILL1","FILL2"])
        self.assertTrue(all(c.args[0]=="GET" and not c.kwargs["allow_redirects"] for c in s.request.call_args_list))
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertNotIn("token-fixture",str(result))

    def test_terminal_and_pending_states(self):
        for status,n,state in [("COMPLETED",4,"filled"),("CANCELLED",2,"cancelled"),
                               ("REJECTED",0,"rejected"),("NEW",0,"unknown"),
                               ("MODIFICATION_REQUESTED",2,"unknown")]:
            rows=[self.fill(qty=n)] if n else []
            result=self.read(self.fixture(rows,status,n))
            self.assertEqual(result["state"],state)
            self.assertEqual(result["filled_quantity"],n)

    def test_fail_closed_mismatch_and_no_automatic_retry(self):
        cases=[
            (self.fixture([self.fill(qty=2)],detail=self.detail(transaction_type="SELL")),
             "execution_order_identity_mismatch"),
            (self.fixture([self.fill(qty=2,price=101)]),"execution_fill_terms_mismatch"),
            (self.fixture([self.fill(),self.fill()]),"duplicate_execution_fill"),
            (self.fixture([self.fill()]),"execution_fill_quantity_mismatch"),
            (self.fixture([self.fill(qty=2)],after=self.status(filled=3)),"execution_order_changed"),
            (self.fixture([self.fill(qty=2)],last_profile=profile("OTHER")),"account_mismatch"),
            (self.fixture([self.fill(qty=2,trade_date_time="2026-12-03T04:15:00")]),
             "invalid_execution_timestamp"),
            (self.fixture([self.fill(qty=2)],status="COMPLETED"),"execution_terminal_quantity_mismatch"),
        ]
        for s,error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(NeoError,error):
                self.read(s)
            self.assertTrue(all(c.args[0]=="GET" for c in s.request.call_args_list))

    def test_full_pages_require_proof_of_end(self):
        self.expected["quantity"]=EXACT_TRADE_PAGES*TRADE_PAGE_SIZE+1
        n=self.expected["quantity"]-1
        s=Mock()
        s.request.side_effect=[profile(),ok(**self.status(filled=n)),
            ok(**self.detail(filled=n,quantity=self.expected["quantity"]))]+[
            ok(trade_list=[self.fill(p*TRADE_PAGE_SIZE+i+1) for i in range(TRADE_PAGE_SIZE)])
            for p in range(EXACT_TRADE_PAGES)]
        with self.assertRaisesRegex(NeoError,"execution_trade_page_limit"):self.read(s)

    def test_initial_account_mismatch_stops_before_order_read(self):
        s=Mock();s.request.return_value=profile("OTHER")
        with self.assertRaisesRegex(NeoError,"account_mismatch"):self.read(s)
        self.assertEqual(s.request.call_count,1)

    def test_bound_host_rechecks_owner_account_and_issued_session(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from unittest.mock import patch
        from uuid import uuid4
        from gb_backend.workspace.groww import GrowwMixin
        from desk_auth import Denied
        owner,account=uuid4(),uuid4()
        c=Mock()
        scopes=[]
        @contextmanager
        def workspace(u):
            scopes.append(u)
            yield c
        host=SimpleNamespace(broker_key=b"fixture",paper_worker_workspace=workspace,
                             groww_sessions=Mock())
        host.groww_sessions.read.return_value=SimpleNamespace(access="token-fixture")
        row=dict(canonical_account_id="TEST",envelope=b"fixture-envelope",groww_session=b"fixture-issued")
        def query(*args,**kw):
            self.assertEqual((kw["u"],kw["i"]),(owner,account))
            return c
        for changed in (False,True):
            c.mappings.return_value.first.side_effect=[row,dict(row,groww_session=b"changed") if changed else row]
            with patch("gb_backend.workspace.groww.q",side_effect=query), \
                 patch("groww_readonly.read_order_execution",return_value={"live_orders_enabled":False}) as reader, \
                 patch("requests.Session") as transport:
                transport.return_value.__enter__.return_value=Mock()
                if changed:
                    with self.assertRaises(Denied):
                        GrowwMixin.read_bound_groww_order_execution(host,owner,account,self.expected)
                else:
                    result=GrowwMixin.read_bound_groww_order_execution(host,owner,account,self.expected)
                    self.assertEqual(result["account_id"],str(account))
                    self.assertFalse(result["live_orders_enabled"])
                reader.assert_called_once()
                self.assertEqual(reader.call_args.args[1:],("token-fixture","TEST",self.expected))
        self.assertEqual(scopes,[owner]*4)


    def test_cumulative_actual_fills_are_monotonic_and_terminal(self):
        from datetime import timedelta
        from uuid import uuid4
        from gb_backend.execution.order_intents import reconcile_order_observation
        account=uuid4()
        def observe(rows,status="OPEN",filled=2):
            return {**self.read(self.fixture(rows,status,filled)),"account_id":str(account)}
        first=observe([self.fill(1),self.fill(2,price=98)])
        terms=first["order_binding"]
        def check(current,previous=None):
            return reconcile_order_observation(terms,account,current,previous)
        self.assertEqual(check(first),first)
        self.assertEqual(check(first,first),first)
        self.now+=timedelta(minutes=1)
        second=observe([self.fill(1),self.fill(2,price=98),self.fill(3,price=97)],filled=3)
        self.assertEqual(check(second,first)["filled_quantity"],3)
        self.assertEqual(second["filled_notional"],"294")
        revised=observe([self.fill(1,price=98),self.fill(2,price=99),self.fill(3,price=97)],filled=3)
        with self.assertRaisesRegex(ValueError,"previous broker fill missing or revised"):
            check(revised,first)
        missing=observe([self.fill(1),self.fill(3,price=97)],filled=2)
        with self.assertRaisesRegex(ValueError,"previous broker fill missing or revised"):
            check(missing,first)
        with self.assertRaisesRegex(ValueError,"stale broker observation"):
            check(first,second)
        self.now+=timedelta(minutes=1)
        cancelled=observe([self.fill(1),self.fill(2,price=98),self.fill(3,price=97)],
                          status="CANCELLED",filled=3)
        self.assertEqual(check(cancelled,second)["remaining_quantity"],1)
        self.now+=timedelta(minutes=1)
        completed=observe([self.fill(1),self.fill(2,price=98),self.fill(3,price=97),
                            self.fill(4,price=99)],status="COMPLETED",filled=4)
        with self.assertRaisesRegex(ValueError,"terminal broker state changed"):
            check(completed,cancelled)
        with self.assertRaisesRegex(ValueError,"scope or provenance"):
            check(dict(second,account_id=str(uuid4())),first)
        with self.assertRaisesRegex(ValueError,"quantity or notional"):
            check(dict(second,filled_notional="1"),first)
        with self.assertRaisesRegex(ValueError,"observation state mismatch"):
            check(dict(second,state="filled"),first)
        with self.assertRaisesRegex(ValueError,"scope or provenance"):
            check(dict(second,source="paper_model_ledger"),first)

    def test_normalized_binding_uses_exact_terms(self):
        from groww_readonly import execution_binding
        self.expected["limit_price"]="100.000000"
        normalized=execution_binding(self.expected)
        self.assertEqual(normalized["limit_price"],"100")
        self.assertEqual(execution_binding(normalized),normalized)
        self.assertEqual(self.read(self.fixture([self.fill(qty=2)]))["order_binding"],normalized)


    def test_actual_leg_projection_partial_entry_exit_and_pending(self):
        from datetime import timedelta
        from uuid import uuid4
        from gb_backend.execution.order_intents import project_observed_leg
        account=uuid4()
        entry_id,exit_id=uuid4(),uuid4()
        entry_observation={**self.read(self.fixture([self.fill(qty=2)],"CANCELLED",2)),
                           "account_id":str(account)}
        terms=entry_observation["order_binding"]
        entry=dict(binding_id=entry_id,account_id=account,terms=terms,
                   version=1,observation=entry_observation)
        exit_terms=dict(terms,reference="GBFIXTURE002",order_id="ORDER2",side="sell",quantity=2,limit_price="105")
        close=dict(binding_id=exit_id,account_id=account,terms=exit_terms,version=None,observation=None)
        pending=project_observed_leg(account,entry,[close])
        self.assertEqual(pending["remaining_quantity"],2)
        self.assertEqual(pending["state"],"awaiting_reconciliation")
        self.assertEqual(pending["confirmed_quantity_for_review"],0)
        self.assertEqual(pending["exit_attempts"],[dict(binding_id=str(exit_id),event_index=1,
            state="unobserved",requested_quantity=2,filled_quantity=None,
            unfilled_requested_quantity=None,filled_notional=None,average_fill_price=None,
            observation_version=None,terminal=False)])
        exit_fill=dict(fill_id="FILL2",exchange_trade_id="EXFILL2",exchange_order_id="EXORDER2",
                       quantity=1,price="110",timestamp=self.now.isoformat())
        exit_observation=dict(entry_observation,order_binding=exit_terms,order_id="ORDER2",
                        reference="GBFIXTURE002",quantity=2,filled_quantity=1,remaining_quantity=1,
                        filled_notional="110",fills=[exit_fill],observed_at=(self.now+timedelta(seconds=1)).isoformat())
        close.update(version=1,observation=exit_observation)
        p=project_observed_leg(account,entry,[close])
        self.assertEqual((p["entry_quantity"],p["closed_quantity"],p["remaining_quantity"]),(2,1,1))
        self.assertEqual(p["average_entry_price"],"99")
        self.assertEqual(p["remaining_cost"],"99")
        self.assertEqual(p["realized_gross"],"11")
        self.assertEqual(p["state"],"open")
        self.assertEqual(p["confirmed_quantity_for_review"],1)
        self.assertEqual(p["exit_attempts"],[dict(binding_id=str(exit_id),event_index=1,
            state="cancelled",requested_quantity=2,filled_quantity=1,
            unfilled_requested_quantity=1,filled_notional="110",average_fill_price="110",
            observation_version=1,terminal=True)])
        working=dict(exit_observation,state="partially_filled",broker_status="OPEN")
        partial=project_observed_leg(account,entry,[dict(close,observation=working)])
        self.assertEqual(partial["remaining_quantity"],1)
        self.assertEqual(partial["confirmed_quantity_for_review"],0)
        self.assertFalse(partial["exit_attempts"][0]["terminal"])
        self.assertEqual(partial["exit_attempts"][0]["filled_quantity"],1)
        # A second exit may close only the remaining actual position.
        next_id=uuid4()
        next_terms=dict(exit_terms,reference="GBFIXTURE003",order_id="ORDER3",quantity=1)
        next_fill=dict(exit_fill,fill_id="FILL3",exchange_trade_id="EXFILL3",
                       exchange_order_id="EXORDER3",price="115")
        next_obs=dict(exit_observation,order_binding=next_terms,reference="GBFIXTURE003",
                      order_id="ORDER3",quantity=1,remaining_quantity=0,filled_notional="115",
                      fills=[next_fill],state="filled",broker_status="COMPLETED")
        final=project_observed_leg(account,entry,[close,dict(binding_id=next_id,account_id=account,
                     terms=next_terms,version=1,observation=next_obs)])
        self.assertEqual((final["remaining_quantity"],final["realized_gross"]),(0,"27"))
        self.assertEqual([a["event_index"] for a in final["exit_attempts"]],[1,2])
        self.assertEqual([a["filled_quantity"] for a in final["exit_attempts"]],[1,1])
        self.assertFalse(p["complete_account_position"])
        self.assertFalse(p["execution_eligible"])
        self.assertFalse(p["live_orders_enabled"])
        with self.assertRaisesRegex(ValueError,"duplicate binding"):
            project_observed_leg(account,entry,[close,close])
        with self.assertRaisesRegex(ValueError,"account mismatch"):
            project_observed_leg(account,entry,[dict(close,account_id=uuid4())])
        with self.assertRaisesRegex(ValueError,"contract or side"):
            project_observed_leg(account,entry,[dict(close,terms=dict(exit_terms,product="CNC"))])
        # Same broker fill ID in two distinct bindings must never count twice.
        forged=dict(exit_fill,fill_id="FILL1")
        with self.assertRaisesRegex(ValueError,"duplicate fill across"):
            project_observed_leg(account,entry,[dict(close,observation=dict(exit_observation,fills=[forged]))])
        early=dict(exit_fill,timestamp="2026-12-03T04:14:00+00:00")
        with self.assertRaisesRegex(ValueError,"precedes confirmed entry"):
            project_observed_leg(account,entry,[dict(close,observation=dict(exit_observation,fills=[early]))])
        # Exit quantity greater than the actual entry fill, even if the intended
        # entry order was larger, is not a legal confirmed strategy leg.
        too_much=dict(exit_terms,quantity=3)
        over=dict(exit_observation,order_binding=too_much,quantity=3,filled_quantity=3,
                  remaining_quantity=0,filled_notional="330",state="filled",broker_status="COMPLETED",
                  fills=[dict(exit_fill,quantity=3)])
        with self.assertRaisesRegex(ValueError,"over-exit"):
            project_observed_leg(account,entry,[dict(close,terms=too_much,observation=over)])



    def test_actual_basket_projection_independent_legs_and_markers(self):
        from uuid import uuid4
        from gb_backend.execution.order_intents import project_observed_basket
        account=uuid4()
        first={**self.read(self.fixture([self.fill(qty=2)],"CANCELLED",2)),
               "account_id":str(account)}
        t1=first["order_binding"]
        t2=dict(t1,symbol="SECOND",reference="GBFIXTURE002",order_id="ORDER2")
        f2=dict(first["fills"][0],fill_id="SECOND1",exchange_trade_id="SECONDTRADE",
                exchange_order_id="SECONDORDER")
        second=dict(first,order_binding=t2,reference=t2["reference"],order_id=t2["order_id"],fills=[f2])
        e1=dict(binding_id=uuid4(),account_id=account,terms=t1,version=1,observation=first)
        e2=dict(binding_id=uuid4(),account_id=account,terms=t2,version=1,observation=second)
        legs=[dict(leg_id=uuid4(),entry=e1,exits=[]),dict(leg_id=uuid4(),entry=e2,exits=[])]
        p=project_observed_basket(account,legs)
        self.assertEqual(p["state"],"open")
        self.assertEqual([x["remaining_quantity"] for x in p["legs"]],[2,2])
        self.assertEqual({m["fill_id"] for m in p["markers"]},{first["fills"][0]["fill_id"],"SECOND1"})
        self.assertTrue(all(m["source"]=="groww_order_trade_observation" for m in p["markers"]))
        self.assertFalse(p["execution_eligible"])
        self.assertFalse(p["live_orders_enabled"])
        pending=dict(e2,version=None,observation=None)
        q=project_observed_basket(account,[legs[0],dict(legs[1],entry=pending)])
        self.assertEqual(q["state"],"awaiting_reconciliation")
        self.assertEqual(len(q["markers"]),1)
        self.assertEqual(q["pending_bindings"],[str(e2["binding_id"])])
        with self.assertRaisesRegex(ValueError,"duplicate binding"):
            project_observed_basket(account,[legs[0],dict(legs[1],entry=e1)])
        with self.assertRaisesRegex(ValueError,"duplicate basket leg"):
            project_observed_basket(account,[legs[0],dict(legs[1],leg_id=legs[0]["leg_id"])])
        forged=dict(second,fills=[dict(f2,fill_id=first["fills"][0]["fill_id"])])
        with self.assertRaisesRegex(ValueError,"duplicate fill across basket"):
            project_observed_basket(account,[legs[0],dict(legs[1],entry=dict(e2,observation=forged))])
        with self.assertRaisesRegex(ValueError,"account mismatch"):
            project_observed_basket(account,[legs[0],dict(legs[1],entry=dict(e2,account_id=uuid4()))])


    def test_reference_only_recovery_never_resends(self):
        from groww_readonly import recover_order_execution
        original={k:v for k,v in self.expected.items() if k!="order_id"}
        def recovery(rows):
            s=Mock()
            s.request.side_effect=[profile(),ok(**self.status())]+[
                profile(),ok(**self.status()),ok(**self.detail()),ok(trade_list=rows),
                ok(**self.detail()),ok(**self.status()),profile()]
            return s
        s=recovery([self.fill(qty=2)])
        result=recover_order_execution(s,"token-fixture","TEST",original,clock=lambda:self.now)
        self.assertEqual(result["order_binding"],self.expected)
        self.assertEqual(result["filled_quantity"],2)
        self.assertTrue(all(c.args[0]=="GET" for c in s.request.call_args_list))
        s=Mock();s.request.side_effect=[profile(),ok(**self.status(order_reference_id="WRONGREF"))]
        with self.assertRaisesRegex(NeoError,"identity_mismatch"):
            recover_order_execution(s,"token-fixture","TEST",original,clock=lambda:self.now)
        self.assertEqual(s.request.call_count,2)
        s=Mock();s.request.side_effect=[profile(),Response({},404)]
        with self.assertRaises(NeoError):
            recover_order_execution(s,"token-fixture","TEST",original,clock=lambda:self.now)
        self.assertEqual(s.request.call_count,2)

    def test_mutation_transport_is_closed_and_single_attempt_in_fixtures(self):
        from unittest.mock import patch
        from groww_readonly import submit_limit_order,cancel_limit_order
        original={k:v for k,v in self.expected.items() if k!="order_id"}
        s=Mock()
        for fn,terms in ((submit_limit_order,original),(cancel_limit_order,self.expected)):
            with self.assertRaisesRegex(NeoError,"live_mutations_disabled"):
                fn(s,"token-fixture","TEST",terms,clock=lambda:self.now)
        s.request.assert_not_called()
        with patch("groww_readonly.LIVE_MUTATIONS_CERTIFIED",True):
            s=Mock();s.request.side_effect=[profile(),ok(**self.status())]
            ack=submit_limit_order(s,"token-fixture","TEST",original,clock=lambda:self.now)
            self.assertEqual(ack["state"],"awaiting_reconciliation")
            self.assertFalse(ack["confirmed_fill"])
            self.assertEqual(s.request.call_count,2)
            call=s.request.call_args
            self.assertEqual(call.args[:2],("POST","https://api.groww.in/v1/order/create"))
            self.assertEqual(json.loads(call.kwargs["data"]),dict(
                trading_symbol="TEST",quantity=4,price=100,validity="DAY",exchange="NSE",
                segment="CASH",product="MIS",order_type="LIMIT",transaction_type="BUY",
                order_reference_id="GBFIXTURE001"))
            self.assertFalse(call.kwargs["allow_redirects"])
            for bad in (Response({},429),Response({},500),ok(**self.status(order_reference_id="WRONGREF"))):
                s=Mock();s.request.side_effect=[profile(),bad]
                with self.assertRaisesRegex(NeoError,"submission_outcome_unknown"):
                    submit_limit_order(s,"token-fixture","TEST",original,clock=lambda:self.now)
                self.assertEqual(s.request.call_count,2)
            s=Mock();s.request.return_value=profile("OTHER")
            with self.assertRaisesRegex(NeoError,"account_mismatch"):
                submit_limit_order(s,"token-fixture","TEST",original,clock=lambda:self.now)
            self.assertEqual(s.request.call_count,1)
            s=self.fixture([self.fill(qty=2)])
            calls=list(s.request.side_effect)
            s.request.side_effect=calls+[profile(),ok(groww_order_id="ORDER1",order_status="CANCELLED")]
            ack=cancel_limit_order(s,"token-fixture","TEST",self.expected,clock=lambda:self.now)
            self.assertEqual(ack["state"],"awaiting_reconciliation")
            self.assertFalse(ack["confirmed_fill"])
            self.assertEqual(s.request.call_args.args[:2],("POST","https://api.groww.in/v1/order/cancel"))
            self.assertEqual(json.loads(s.request.call_args.kwargs["data"]),dict(segment="CASH",groww_order_id="ORDER1"))
            s=self.fixture([self.fill(qty=4)],"COMPLETED",4)
            with self.assertRaisesRegex(NeoError,"execution_cancel_not_open"):
                cancel_limit_order(s,"token-fixture","TEST",self.expected,clock=lambda:self.now)
            self.assertTrue(all(c.args[0]=="GET" for c in s.request.call_args_list))


class ExecutionPreflightTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,4,5,tzinfo=timezone.utc)
        self.contract=dict(exchange="NSE",segment="FNO",option_type="CE",trading_symbol="TEST",
            lot_size=50,tick_size="0.05")
        self.book=dict(last_price=100,last_trade_time=int(self.now.timestamp()*1000),
            bid_price=99.95,offer_price=100.05,bid_quantity=100,offer_quantity=100,
            depth=dict(buy=[dict(price=99.95,quantity=100)],sell=[dict(price=100.05,quantity=100)]))
    def test_depth_not_ltp_and_no_book_timestamp_claim(self):
        from groww_quotes import option_execution_quote
        buy=option_execution_quote(self.book,self.contract,"buy",50,self.now)
        sell=option_execution_quote(self.book,self.contract,"sell",50,self.now)
        self.assertEqual((buy["limit_price"],sell["limit_price"]),("100.05","99.95"))
        self.assertFalse(buy["depth_timestamp_verified"])
        self.assertFalse(buy["execution_eligible"])
        for change in (dict(offer_quantity=20),dict(depth={}),dict(last_trade_time=0),
                       dict(bid_price=101),dict(offer_price=100.04)):
            with self.assertRaises(NeoError):
                option_execution_quote(dict(self.book,**change),self.contract,"buy",50,self.now)
        with self.assertRaisesRegex(NeoError,"execution_top_depth_insufficient"):
            option_execution_quote(self.book,self.contract,"buy",150,self.now)
    def test_account_scoped_margin_calculation_not_order_post(self):
        from groww_quotes import read_option_execution_preflight
        session=Mock()
        identity=ok(ucc="TEST",active_segments=["FNO"])
        session.request.side_effect=[identity,ok(**self.book),
            ok(fno_margin_details={"option_buy_balance_available":6000}),
            ok(total_requirement=5003),ok(**self.book),identity]
        result=read_option_execution_preflight(session,"token-fixture","TEST",self.contract,"buy",50,
            clock=lambda:self.now)
        self.assertTrue(result["margin_pass"])
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["atomic_snapshot"])
        posts=[c for c in session.request.call_args_list if c.args[0]=="POST"]
        self.assertEqual(len(posts),1)
        self.assertTrue(posts[0].args[1].endswith("/margins/detail/orders"))
        self.assertEqual(json.loads(posts[0].kwargs["data"])[0]["price"],100.05)
        self.assertFalse(any("/order/create" in c.args[1] for c in session.request.call_args_list))
    def test_insufficient_margin_and_wrong_account(self):
        from groww_quotes import read_option_execution_preflight
        session=Mock()
        session.request.side_effect=[ok(ucc="TEST",active_segments=["FNO"]),ok(**self.book),
            ok(fno_margin_details={"option_buy_balance_available":100}),ok(total_requirement=5003)]
        with self.assertRaisesRegex(NeoError,"execution_margin_insufficient"):
            read_option_execution_preflight(session,"token-fixture","TEST",self.contract,"buy",50,clock=lambda:self.now)
        session.reset_mock()
        session.request.side_effect=[ok(ucc="OTHER",active_segments=["FNO"])]
        with self.assertRaisesRegex(NeoError,"account_mismatch"):
            read_option_execution_preflight(session,"token-fixture","TEST",self.contract,"buy",50,clock=lambda:self.now)
        self.assertEqual(session.request.call_count,1)


class TestExecutionDepth(unittest.TestCase):
    def test_sdk_depth_timestamp_and_exact_limit(self):
        import datetime as dt
        from groww_stream import normalize_execution_depth
        from groww_quotes import attach_execution_depth
        from kotak_readonly import NeoError
        now=dt.datetime(2026,12,4,5,tzinfo=dt.timezone.utc);ms=int(now.timestamp()*1000)
        contract=dict(exchange="NSE",segment="FNO",exchange_token="35241",tick_size="0.05")
        row=dict(tsInMillis=ms-100,buyBook={"1":{"price":100,"qty":50},"2":{"price":99.95,"qty":100}},
            sellBook={"1":{"price":100.05,"qty":50}})
        def snap(row):return {"NSE":{"FNO":{"35241":row}}}
        depth=normalize_execution_depth(snap(row),contract,ms)
        quote=dict(bid="100",ask="100.05",limit_price="100.05",depth_timestamp_verified=False)
        result=attach_execution_depth(quote,depth,contract,"buy",50,now)
        self.assertTrue(result["depth_timestamp_verified"])
        self.assertEqual(result["depth_broker_time_ms"],ms-100)
        for change in (dict(tsInMillis=ms//1000),dict(tsInMillis=ms-5000),
                       dict(tsInMillis=ms+1),dict(buyBook={"1":{"price":101,"qty":50}})):
            with self.assertRaises(ValueError):normalize_execution_depth(snap(dict(row,**change)),contract,ms)
        with self.assertRaises(NeoError):attach_execution_depth(quote,depth,contract,"buy",51,now)
        with self.assertRaises(NeoError):attach_execution_depth(quote,depth,contract,"buy",50,now+dt.timedelta(seconds=3))
        with self.assertRaises(NeoError):attach_execution_depth(dict(quote,ask="100.10"),depth,contract,"buy",50,now)


class PortfolioEvidenceTests(unittest.TestCase):
    def test_duplicate_scope_null_funds_and_overfill_rejected(self):
        from groww_readonly import positions,margin,trades
        pos=dict(exchange="NSE",trading_symbol="TEST",product="MIS",quantity=2)
        with self.assertRaisesRegex(NeoError,"duplicate_position_scope"):positions({"positions":[pos,pos]},"CASH")
        with self.assertRaises(NeoError):margin({"clear_cash":None})
        s=Mock();s.request.return_value=ok(order_list=[dict(order(),filled_quantity=3)])
        with self.assertRaisesRegex(NeoError,"invalid_order_fill_quantity"):orders(s,{},"CASH")
        s.request.return_value=ok(trade_list=[dict(groww_order_id="ORDER1",groww_trade_id="FILL",segment="CASH",
                    trading_symbol="OTHER",quantity=1,price=10)])
        with self.assertRaisesRegex(NeoError,"unexpected_trade_scope"):
            trades(s,{},[dict(order_id="ORDER1",segment="CASH",symbol="TEST")],True)


class TestHistoricalReceiptScope(unittest.TestCase):
    def _check_receipt(self, result, scope):
        from gb_backend.ai.research_evidence import canonical
        self.assertEqual({k:result.get(k) for k in scope},scope)
        payload=dict(result)
        digest=payload.pop("evidence_sha256")
        self.assertEqual(digest,canonical(payload)[1])
        self.assertFalse(payload["live"])
        self.assertFalse(payload["execution_eligible"])

    def test_shared_archive_seals_requested_month_and_contract_page(self):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from gb_backend.database import derivative_reader
        from gb_backend.workspace.groww import GrowwMixin
        host=GrowwMixin();host.market_reader=object()
        host.workspace=Mock(side_effect=lambda _:nullcontext((object(),"owner-fixture")))
        host._lab_historical_read=Mock(side_effect=AssertionError("unexpected broker read"))
        with patch.object(derivative_reader,"lab_expiries",return_value={"expiries":[]}) as expiries, \
                patch.object(derivative_reader,"lab_contracts",return_value={"contracts":[]}) as contracts:
            year=dict(year=2026,month=11)
            self._check_receipt(host.lab_historical_expiries(
                "owner-token",dict(account_id=None,underlying="N50",**year)),year)
            page=dict(prefix="24",after=1)
            result=host.lab_historical_contracts("owner-token",dict(account_id=None,
                       underlying="N50",expiry="2026-11-10",**page))
            self._check_receipt(result,page)
        expiries.assert_called_once_with(host.market_reader,"N50",2026,11)
        contracts.assert_called_once_with(host.market_reader,"N50","2026-11-10","24",1)
        self.assertEqual(host.workspace.call_count,4)
        host._lab_historical_read.assert_not_called()

    def test_private_historical_listing_seals_the_authorized_source_and_page(self):
        import datetime as dt
        from unittest.mock import Mock,patch
        from gb_backend.brokers.groww import groww_historical_research as history
        from gb_backend.workspace.groww import GrowwMixin
        host=GrowwMixin()
        now=dt.datetime(2026,12,2,tzinfo=dt.timezone.utc)
        def private(token,account,read):
            self.assertEqual((token,account),("owner-token","private-account-fixture"))
            return dict(read(None,"mock-access",now),account_id=account,acquired_at=now.isoformat())
        host._lab_historical_read=Mock(side_effect=private)
        host._lab_archived_read=Mock(side_effect=AssertionError("unexpected archive fallback"))
        base=dict(account_id="private-account-fixture",underlying="N50")
        with patch.object(history,"expiry_list",return_value=["2026-11-10"]), \
                patch.object(history,"contract_list",return_value=[{"strike":"24500"},{"strike":"24600"}]):
            year=dict(year=2026,month=11)
            result=host.lab_historical_expiries("owner-token",dict(base,**year))
            self._check_receipt(result,dict(year,account_id=base["account_id"]))
            page=dict(prefix="24",after=1)
            result=host.lab_historical_contracts("owner-token",dict(base,expiry="2026-11-10",**page))
            self._check_receipt(result,dict(page,account_id=base["account_id"]))
            self.assertEqual(result["contracts"],[{"strike":"24600"}])
        self.assertEqual(host._lab_historical_read.call_count,2)
        host._lab_archived_read.assert_not_called()

    def test_empty_archive_receipts_are_not_interchangeable_between_pages(self):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from gb_backend.database import derivative_reader
        from gb_backend.workspace.groww import GrowwMixin
        host=GrowwMixin();host.market_reader=object()
        host.workspace=Mock(side_effect=lambda _:nullcontext((object(),"owner-fixture")))
        host._lab_historical_read=Mock(side_effect=AssertionError("unexpected broker fallback"))
        base=dict(account_id=None,underlying="N50",expiry="2026-11-10",prefix="24")
        with patch.object(derivative_reader,"lab_contracts",return_value={"contracts":[],"next":None}) as listing:
            a=host.lab_historical_contracts("owner-token",dict(base,after=0))
            b=host.lab_historical_contracts("owner-token",dict(base,after=100))
        self.assertNotEqual(a["evidence_sha256"],b["evidence_sha256"])
        for i,receipt in enumerate((a,b)):
            self._check_receipt(receipt,{"prefix":"24","after":100*i})
            self.assertEqual(receipt["contracts"],[])
        self.assertEqual([call.args[-1] for call in listing.call_args_list],[0,100])
        host._lab_historical_read.assert_not_called()

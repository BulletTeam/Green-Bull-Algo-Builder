import datetime as dt
import json
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4
from kotak_readonly import NeoError
from gb_backend.brokers.common.native_execution import NativeExecution,native_contract
from gb_backend.execution.live_dispatch import normalize_ack
from gb_backend.execution.order_intents import reconcile_order_observation,project_observed_leg

MOD="gb_backend.brokers.common.native_execution.request"

class NativeExecutionTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,4,5,tzinfo=dt.timezone.utc)
        self.original=dict(reference="GB0123456789ABCDEF12",symbol="NIFTYTESTCE",exchange="NSE",
            segment="FNO",product="MIS",side="buy",quantity=50,limit_price="100.05",session_day="2026-12-04")
        self.canonical=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",expiry="2026-12-08",
            strike="25000",option_type="CE",lot_size=50,tick_size="0.05")

    def contract(self,p):
        return native_contract(p,self.canonical,dict(self.canonical,provider=p,
            instrument_key="NSE_FO|321" if p=="upstox" else "321",
            trading_symbol="NIFTYTESTCE",freeze_quantity=1000))

    def adapter(self,p,authorize=None):
        kwargs=dict(token="fixture",clock=lambda:self.now,authorize=authorize)
        if p=="kotak":kwargs.update(kotak_base="https://neo.example.kotaksecurities.com",
            kotak_headers=dict(Auth="fixture",Sid="fixture"),kotak_account_proof=lambda *args:True)
        return NativeExecution(p,Mock(),"TEST",**kwargs)

    def profile(self,p):
        return {"dhanClientId":"TEST"} if p=="dhan" else {"status":"success","data":{
            "user_id":"TEST","is_active":True,"broker":"UPSTOX"}}

    def test_native_submit_requires_explicit_durable_authorization(self):
        for p in ("dhan","upstox","kotak"):
            with self.subTest(provider=p),patch(MOD,return_value=self.profile(p)) as req:
                with self.assertRaises(NeoError):self.adapter(p).submit(self.original,self.contract(p))
                self.assertFalse(any(c.args[1]=="POST" for c in req.call_args_list))

    def test_exact_native_order_requests_and_ack_not_fill(self):
        for p,ack in (("dhan",dict(orderId="OID",orderStatus="PENDING")),
                ("upstox",dict(status="success",data=dict(order_ids=["OID"]))),
                ("kotak",dict(stat="Ok",nOrdNo="OID"))):
            with self.subTest(provider=p),patch(MOD,side_effect=([ack] if p=="kotak" else [self.profile(p),ack])) as req:
                permit=Mock(return_value=True);adapter=self.adapter(p,permit)
                result=adapter.submit(self.original,self.contract(p))
                self.assertEqual(normalize_ack(self.original,result),result)
                self.assertFalse(result["confirmed_fill"])
                permit.assert_called_once()
                post=req.call_args;self.assertEqual(post.args[1],"POST")
                if p=="kotak":
                    data=json.loads(post.kwargs["data"]["jData"])
                    self.assertEqual((data["ig"],data["qt"],data["pr"],data["ts"]),
                        (self.original["reference"],"50","100.05","NIFTYTESTCE"))
                else:
                    data=json.loads(post.kwargs["data"])
                    self.assertEqual(data["price"],100.05)
                    self.assertEqual(data["correlationId" if p=="dhan" else "tag"],self.original["reference"])
                    self.assertEqual(data["securityId" if p=="dhan" else "instrument_token"],
                        self.contract(p)["instrument_key"])
                    self.assertFalse(data.get("slice",False))
    def test_account_or_mapping_mismatch_never_sends(self):
        with patch(MOD,return_value={"dhanClientId":"OTHER"}) as req:
            with self.assertRaises(NeoError):self.adapter("dhan",lambda *a:True).submit(self.original,self.contract("dhan"))
            self.assertEqual(req.call_count,1)
        with self.assertRaises(NeoError):
            native_contract("upstox",self.canonical,dict(self.canonical,provider="upstox",
                expiry="2026-12-09",instrument_key="NSE_FO|321",trading_symbol="X",freeze_quantity=1000))
        with patch(MOD,side_effect=AssertionError("unexpected network")):
            with self.assertRaises(NeoError):self.adapter("dhan").submit(dict(self.original,quantity=51),self.contract("dhan"))
    def test_distinct_canonical_and_native_symbols_are_checked(self):
        canonical=dict(self.canonical,trading_symbol=self.original["symbol"])
        mapping=dict(canonical,provider="kotak",instrument_key="321",
                     trading_symbol="NEO-OPTION",freeze_quantity=1000)
        c=native_contract("kotak",canonical,mapping)
        self.assertEqual(c["order_symbol"],self.original["symbol"])
        self.assertEqual(c["trading_symbol"],"NEO-OPTION")
        with patch(MOD) as req:
            with self.assertRaisesRegex(NeoError,"native_order_symbol_mismatch"):
                self.adapter("kotak").submit(dict(self.original,symbol="OTHER"),c)
            req.assert_not_called()
        with self.assertRaisesRegex(NeoError,"native_order_symbol_mismatch"):
            native_contract("kotak",dict(canonical,order_symbol="OTHER"),mapping)

    def test_dhan_recovery_and_same_ledger_projection(self):
        c=self.contract("dhan");ref=self.original["reference"]
        order=dict(dhanClientId="TEST",correlationId=ref,exchangeSegment="NSE_FNO",productType="INTRADAY",
            orderType="LIMIT",validity="DAY",transactionType="BUY",securityId="321",orderId="OID",
            orderStatus="TRADED",quantity=50,filledQty=50,price="100.05",createTime="2026-12-04 10:29:00")
        trade=dict(dhanClientId="TEST",orderId="OID",exchangeSegment="NSE_FNO",productType="INTRADAY",
            orderType="LIMIT",transactionType="BUY",securityId="321",exchangeTradeId="TID",exchangeOrderId="EID",
            tradedQuantity=50,tradedPrice="100.00",exchangeTime="2026-12-04 10:29:01")
        profile=self.profile("dhan")
        with patch(MOD,side_effect=[profile,order,[trade],order,profile]) as req:
            evidence=self.adapter("dhan").recover(self.original,c)
            self.assertTrue(all(call.args[1]=="GET" for call in req.call_args_list))
        account=uuid4();evidence["account_id"]=str(account)
        terms=evidence["order_binding"]
        self.assertEqual(reconcile_order_observation(terms,account,evidence,provider="dhan"),evidence)
        with self.assertRaises(ValueError):reconcile_order_observation(terms,account,evidence,provider="groww")
        row=dict(binding_id=uuid4(),account_id=account,provider="dhan",terms=terms,version=1,observation=evidence)
        self.assertEqual(project_observed_leg(account,row,[])["remaining_quantity"],50)
        with patch(MOD,side_effect=[profile,order,[dict(trade,tradedQuantity=49)],order,profile]):
            with self.assertRaises(NeoError):self.adapter("dhan").recover(self.original,c)
    def test_native_recovery_rejects_fill_before_order_creation(self):
        # Matching reference, account, quantity and price are insufficient:
        # a trade predating its own order cannot certify this execution.
        ref=self.original["reference"]
        dhan_order=dict(dhanClientId="TEST",correlationId=ref,exchangeSegment="NSE_FNO",
            productType="INTRADAY",orderType="LIMIT",validity="DAY",transactionType="BUY",
            securityId="321",orderId="OID",orderStatus="TRADED",quantity=50,filledQty=50,
            price="100.05",createTime="2026-12-04 10:29:00")
        dhan_trade=dict(dhanClientId="TEST",orderId="OID",exchangeSegment="NSE_FNO",
            productType="INTRADAY",orderType="LIMIT",transactionType="BUY",securityId="321",
            exchangeTradeId="TID",exchangeOrderId="EID",tradedQuantity=50,
            tradedPrice="100.00",exchangeTime="2026-12-04 10:28:59")
        upstox_order=dict(tag=ref,exchange="NSE",product="I",order_type="LIMIT",validity="DAY",
            transaction_type="BUY",instrument_token="NSE_FO|321",is_amo=False,order_id="OID",
            status="complete",quantity=50,filled_quantity=50,price="100.05",
            order_timestamp="2026-12-04 10:29:00")
        upstox_trade=dict(order_id="OID",exchange="NSE",product="I",transaction_type="BUY",
            instrument_token="NSE_FO|321",trade_id="TID",exchange_order_id="EID",quantity=50,
            average_price="100.00",exchange_timestamp="2026-12-04 10:28:59")
        kotak_order=dict(GuiOrdId=ref,exSeg="nse_fo",prod="MIS",prcTp="L",vldt="DAY",
            trnsTp="B",tok="321",trdSym="NIFTYTESTCE",nOrdNo="OID",ordSt="complete",
            qty="50",fldQty="50",prc="100.05",ordDtTm="04-Dec-2026 10:29:00")
        kotak_trade=dict(nOrdNo="OID",exSeg="nse_fo",prod="MIS",prcTp="L",trnsTp="B",
            trdSym="NIFTYTESTCE",GuiOrdId=ref,rptTp="fill",flId="TID",exOrdId="EID",
            fldQty="50",avgPrc="100.00",flDt="04-Dec-2026",flTm="10:28:59")
        up=lambda v:dict(status="success",data=v)
        ko=lambda v:dict(stat="Ok",data=v)
        cases={
            "dhan":[self.profile("dhan"),dhan_order,[dhan_trade],dhan_order,self.profile("dhan")],
            "upstox":[self.profile("upstox"),up([upstox_order]),up([upstox_trade]),
                up([upstox_order]),self.profile("upstox")],
            "kotak":[ko([kotak_order]),ko([kotak_trade]),ko([kotak_order])],
        }
        for provider,responses in cases.items():
            with self.subTest(provider=provider),patch(MOD,side_effect=responses) as req:
                with self.assertRaisesRegex(NeoError,"native_fill_before_order"):
                    self.adapter(provider).recover(self.original,self.contract(provider))
                self.assertTrue(all(call.args[1]=="GET" for call in req.call_args_list))

    def test_partial_cancel_requires_consistent_exchange_identity(self):
        c=self.contract("dhan");ref=self.original["reference"]
        profile=self.profile("dhan")
        order=dict(dhanClientId="TEST",correlationId=ref,exchangeSegment="NSE_FNO",
            productType="INTRADAY",orderType="LIMIT",validity="DAY",transactionType="BUY",
            securityId="321",orderId="OID",orderStatus="PART_TRADED",quantity=50,filledQty=20,
            price="100.05",createTime="2026-12-04 10:29:00")
        trade=dict(dhanClientId="TEST",orderId="OID",exchangeSegment="NSE_FNO",
            productType="INTRADAY",orderType="LIMIT",transactionType="BUY",securityId="321",
            exchangeTradeId="T1",exchangeOrderId="EID",tradedQuantity=10,tradedPrice="100.00",
            exchangeTime="2026-12-04 10:29:01")
        ack=dict(orderId="OID",orderStatus="CANCELLED")
        permit=Mock(return_value=True)
        wrong=dict(trade,exchangeTradeId="T2",exchangeOrderId="OTHER")
        with patch(MOD,side_effect=[profile,order,[trade,wrong],order,profile,ack]) as req:
            with self.assertRaisesRegex(NeoError,"native_exchange_order_mismatch"):
                self.adapter("dhan",permit).cancel(self.original,c,"OID")
            permit.assert_not_called()
            self.assertTrue(all(call.args[1]=="GET" for call in req.call_args_list))
        good=dict(trade,exchangeTradeId="T2")
        with patch(MOD,side_effect=[profile,order,[trade,good],order,profile,ack]) as req:
            result=self.adapter("dhan",permit).cancel(self.original,c,"OID")
            self.assertFalse(result["confirmed_fill"])
            self.assertEqual(result["state"],"awaiting_reconciliation")
            self.assertEqual([call.args[1] for call in req.call_args_list],["GET"]*5+["DELETE"])
            permit.assert_called_once()
        cancelled=dict(order,orderStatus="CANCELLED")
        with patch(MOD,side_effect=[profile,cancelled,[trade,good],cancelled,profile]):
            observed=self.adapter("dhan").recover(self.original,c,"OID")
            account=uuid4();observed["account_id"]=str(account)
            self.assertEqual(reconcile_order_observation(observed["order_binding"],account,
                                observed,provider="dhan"),observed)
            self.assertEqual((observed["state"],observed["filled_quantity"],
                              observed["remaining_quantity"]),("cancelled",20,30))

    def test_upstox_lost_ack_recovery_no_new_post(self):
        c=self.contract("upstox")
        order=dict(tag=self.original["reference"],exchange="NSE",product="I",order_type="LIMIT",validity="DAY",
            transaction_type="BUY",instrument_token="NSE_FO|321",is_amo=False,order_id="OID",status="open",
            quantity=50,filled_quantity=0,price="100.05",order_timestamp="2026-12-04 10:29:00")
        data=lambda v:dict(status="success",data=v)
        profile=self.profile("upstox")
        with patch(MOD,side_effect=[profile,data([order]),data([]),data([order]),profile]) as req:
            evidence=self.adapter("upstox").recover(self.original,c)
            self.assertEqual(evidence["state"],"accepted")
            self.assertTrue(all(call.args[1]=="GET" for call in req.call_args_list))
        with patch(MOD,side_effect=[profile,data([order,dict(order,order_id="OTHER")])]):
            with self.assertRaises(NeoError):self.adapter("upstox").recover(self.original,c)
    def test_kotak_no_identity_proof_blocks_all_orders(self):
        adapter=NativeExecution("kotak",Mock(),"TEST",kotak_base="https://neo.example.kotaksecurities.com",
            kotak_headers=dict(Auth="fixture",Sid="fixture"),clock=lambda:self.now,authorize=lambda *a:True)
        with patch(MOD) as req:
            with self.assertRaises(NeoError):adapter.submit(self.original,self.contract("kotak"))
            req.assert_not_called()


    def test_invalid_native_size_tick_expiry_and_session_never_use_transport(self):
        for provider in ("dhan","upstox","kotak"):
            adapter=self.adapter(provider,lambda *args:True)
            contract=self.contract(provider)
            for terms,mapping in (
                (dict(self.original,quantity=1050),contract),
                (dict(self.original,limit_price="100.03"),contract),
                (dict(self.original,quantity=49),contract),
                (self.original,dict(contract,expiry="2026-12-03")),
                (dict(self.original,session_day="2026-12-03"),contract),
            ):
                with self.subTest(provider=provider,terms=terms),patch(MOD) as request:
                    with self.assertRaises(NeoError):adapter.submit(terms,mapping)
                    request.assert_not_called()

    def test_ambiguous_ack_and_timeout_are_not_retried(self):
        for provider,ack in (("dhan",{"orderId":"","orderStatus":"PENDING"}),
            ("upstox",{"status":"success","data":{"order_ids":["ONE","TWO"]}}),
            ("kotak",{"stat":"Not_Ok"})):
            for failure in (ack,NeoError("fixture timeout")):
                with self.subTest(provider=provider,failure=type(failure).__name__):
                    responses=[failure] if provider=="kotak" else [self.profile(provider),failure]
                    permit=Mock(return_value=True)
                    with patch(MOD,side_effect=responses) as request:
                        with self.assertRaises((NeoError,ValueError)):
                            self.adapter(provider,permit).submit(self.original,self.contract(provider))
                        self.assertEqual(sum(c.args[1]=="POST" for c in request.call_args_list),1)
                        permit.assert_called_once()

    def test_provider_is_explicit_not_fallback(self):
        with patch(MOD) as request:
            with self.assertRaises(NeoError):self.adapter("groww")
            with self.assertRaises(NeoError):
                self.adapter("dhan",lambda *a:True).submit(self.original,self.contract("upstox"))
            request.assert_not_called()

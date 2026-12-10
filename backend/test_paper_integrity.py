"""Isolated source-level regression tests; synthetic quotes, never broker calls."""
import datetime as dt
import json
import math
import os
import sqlite3
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
import numpy as np

SRC=Path(__file__).resolve().parent.parent/'builder/src_py'
SOURCE=SRC/'84e_paper_manual.py'
COST=SRC/'84e1_txn_cost.py'

class Store:
    def get_profile_secret(self,uid):
        return {'prefs':{'default_capital':1000,'default_brokerage':1,'default_charges_pct':0,'default_slip':0}}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.price=100
        self.demo=False
        self.quote_day=1796083200
        self.ns=dict(_sq3=sqlite3,os=os,threading=threading,math=math,json=json,dt=dt,uuid=uuid,np=np,
                     STORE=Store(),_now=lambda:'2026-12-02T09:00:00',SECTOR_OF={'ABC':'Test'},
                     mdata_status=lambda:{'pref':'yahoo'},md_daily=self.quote)
        exec(compile(COST.read_text(),str(COST),'exec'),self.ns)
        exec(compile(SOURCE.read_text(),str(SOURCE),'exec'),self.ns)
        self.ns['init_manual_paper'](self.tmp.name)
    def tearDown(self):
        self.ns['PM']['db'].close()
        self.tmp.cleanup()
    def quote(self,s):
        if self.price is None:return [],False,'missing'
        return [(self.quote_day,self.price,self.price,self.price,self.price,100)],self.demo,None
    def call(self,path,b=None,uid='u'):
        return self.ns['pm_api'](path,b or {},uid)
    def order(self,side='BUY',qty=1,**kw):
        return self.call('order',dict(sym='ABC',side=side,qty=qty,product='CNC',otype='MARKET',**kw))
    def test_duplicate_request(self):
        rid='0123456789abcdef'
        a=self.order(request_id=rid)
        b=self.order(request_id=rid)
        self.assertEqual(a,b)
        self.assertTrue(a['ok'])
        self.assertFalse(self.order(qty=2,request_id=rid)['ok'])
        s=self.call('status')
        self.assertEqual(len(s['orders']),1)
        self.assertEqual(s['positions'][0]['qty'],1)
        self.assertEqual(s['account']['cash'],999)
    def test_concurrent_duplicate(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as ex:
            res=list(ex.map(lambda _:self.order(request_id='concurrent-000001'),range(16)))
        self.assertTrue(all(r==res[0] for r in res))
        self.assertEqual(len(self.call('status')['orders']),1)
    def test_reversal_reject_no_partial_close(self):
        self.assertTrue(self.order(qty=2)['ok'])
        self.assertFalse(self.order(side='SELL',qty=3)['ok'])
        s=self.call('status')
        self.assertEqual(s['positions'][0]['qty'],2)
        self.assertEqual(s['trades'],[])
        self.assertEqual(s['account']['cash'],999)
    def test_rollback_after_injected_failure(self):
        original=self.ns['_x']
        def fail(q,a=()):
            if 'INSERT INTO mp_positions' in q:raise RuntimeError('injected')
            return original(q,a)
        self.ns['_x']=fail
        with self.assertRaises(RuntimeError):self.order()
        self.ns['_x']=original
        s=self.call('status')
        self.assertEqual(s['orders'],[])
        self.assertEqual(s['positions'],[])
        self.assertEqual(s['account']['cash'],1000)
    def test_quality_write_failure_rolls_back_fee_trade_and_request_then_retry_once(self):
        schedule=dict(source="fixture",effective_from="2026-01-01",gst_pct=10,
                      rules={"brokerage":{"flat":6,"gst":True}})
        self.assertTrue(self.call("costsched",{"schedule":schedule})["ok"])
        self.assertTrue(self.order(qty=2,request_id="b22-buy-000000001")["ok"])
        self.price=110
        before=self.call("status")
        quality=self.call("execq")
        original=self.ns["_x"]
        def fail(sql,params=()):
            if "INSERT OR REPLACE INTO mp_exec_quality" in sql:
                raise RuntimeError("fixture cost evidence failure")
            return original(sql,params)
        self.ns["_x"]=fail
        rid="b22-sell-00000001"
        try:
            with self.assertRaisesRegex(RuntimeError,"fixture cost evidence failure"):
                self.order(side="SELL",qty=1,request_id=rid)
        finally:
            self.ns["_x"]=original
        after=self.call("status")
        self.assertEqual(after["positions"],before["positions"])
        self.assertEqual(after["trades"],before["trades"])
        self.assertEqual(after["orders"],before["orders"])
        self.assertEqual(after["account"]["cash"],before["account"]["cash"])
        self.assertEqual(self.call("execq"),quality)
        receipt=self.order(side="SELL",qty=1,request_id=rid)
        self.assertTrue(receipt["ok"])
        self.assertEqual(receipt,self.order(side="SELL",qty=1,request_id=rid))
        final=self.call("status")
        self.assertEqual(len(final["trades"]),1)
        self.assertAlmostEqual(final["trades"][0]["charges"],9.9)
        self.assertAlmostEqual(final["account"]["cash"],996.8)
        self.assertAlmostEqual(final["account"]["open_entry_fees"],3.3)
        self.assertTrue(final["accounting"]["complete"])
        self.assertAlmostEqual(self.call("execq")["total_explicit_cost"],13.2)

    def test_margin_includes_fees(self):
        self.assertFalse(self.order(qty=10)['ok'])
        self.assertEqual(self.call('status')['positions'],[])
    def test_missing_valuation(self):
        self.assertTrue(self.order()['ok'])
        self.price=None
        s=self.call('status')
        self.assertFalse(s['valuation_complete'])
        self.assertIsNone(s['account']['equity'])
        self.assertIsNone(s['positions'][0]['ltp'])
        self.assertFalse(self.call('close',{'sym':'ABC','product':'CNC'})['ok'])
    def test_invalid_qty_and_risk(self):
        self.assertFalse(self.order(qty=1.5)['ok'])
        self.assertFalse(self.order(qty=True)['ok'])
        self.assertFalse(self.order(sl=-1)['ok'])
        self.assertFalse(self.call('setrisk',{'sym':'ABC','sl':float('inf')})['ok'])
        self.assertEqual(self.call('status')['orders'],[])
    def test_user_isolation(self):
        self.assertTrue(self.order(request_id='0123456789abcdef')['ok'])
        self.assertEqual(self.call('status',uid='other')['positions'],[])
    def test_realized_cash(self):
        self.assertTrue(self.order(qty=2)['ok'])
        self.price=110
        self.assertTrue(self.order(side='SELL',qty=2)['ok'])
        s=self.call('status')
        self.assertEqual(s['account']['cash'],1018)
        self.assertEqual(s['account']['realized'],18)
        self.assertTrue(s['accounting']['complete'])
        self.assertAlmostEqual(s['accounting']['difference'],0)
        self.assertEqual(s['trades'][0]['charges'],2)
        self.assertEqual(s['positions'],[])

    def test_partial_close_fee_allocation(self):
        self.assertTrue(self.order(qty=4)['ok'])
        self.price=110
        self.assertTrue(self.order(side='SELL',qty=1)['ok'])
        s=self.call('status')
        self.assertAlmostEqual(s['account']['realized'],8.75)
        self.assertAlmostEqual(s['account']['open_entry_fees'],.75)
        self.assertTrue(s['accounting']['complete'])
        self.assertTrue(self.order(side='SELL',qty=3)['ok'])
        s=self.call('status')
        self.assertAlmostEqual(s['account']['realized'],37)
        self.assertAlmostEqual(s['account']['cash'],1037)
        self.assertTrue(s['accounting']['complete'])
    def test_duplicate_after_reopen(self):
        b=self.order(request_id='persistent-000001')
        self.ns['PM']['db'].close()
        self.ns['init_manual_paper'](self.tmp.name)
        self.assertEqual(b,self.order(request_id='persistent-000001'))
        self.assertEqual(len(self.call('status')['orders']),1)
    def test_legacy_basis_not_fabricated(self):
        self.assertTrue(self.order()['ok'])
        c=self.ns['PM']['db']
        c.execute('UPDATE mp_positions SET entry_fee=NULL');c.commit()
        s=self.call('status')
        self.assertTrue(s['accounting']['legacy_fee_basis'])
        self.assertIsNone(s['account']['realized'])
        self.assertTrue(s['perf']['unavailable'])
    def test_old_daily_quote_cannot_trigger(self):
        self.assertTrue(self.call('order',dict(sym='ABC',side='BUY',qty=1,product='CNC',otype='LIMIT',price=200))['ok'])
        s=self.call('status')
        self.assertEqual(s['orders'][0]['status'],'OPEN')
        self.assertEqual(s['positions'],[])
    def test_fee_on_add_to_position(self):
        self.assertTrue(self.order(qty=2)['ok'])
        self.price=110
        self.assertTrue(self.order(qty=2)['ok'])
        self.price=120
        self.assertTrue(self.order(side='SELL',qty=4)['ok'])
        s=self.call('status')
        self.assertAlmostEqual(s['account']['realized'],57)
        self.assertTrue(s['accounting']['complete'])

    def test_cancel_lifecycle_and_owner_scope(self):
        pending=self.call('order',dict(sym='ABC',side='BUY',qty=1,product='CNC',otype='LIMIT',price=100))
        oid=pending['order']['id']
        self.assertFalse(self.call('cancel',{'id':oid},uid='other')['ok'])
        self.assertFalse(self.call('cancel',{'id':'missing'})['ok'])
        self.assertEqual(self.call('cancel',{'id':oid}),{'ok':True,'status':'CANCELLED'})
        self.assertEqual(self.call('cancel',{'id':oid}),{'ok':True,'status':'CANCELLED'})
        self.quote_day+=2*86400
        self.assertEqual(self.call('status')['positions'],[])
        filled=self.order()['order']['id']
        self.assertFalse(self.call('cancel',{'id':filled})['ok'])
        self.assertEqual(self.call('status')['positions'][0]['qty'],1)

    def test_demo_close_provenance(self):
        self.assertTrue(self.order()['ok'])
        self.demo=True
        self.assertFalse(self.call('close',{'sym':'ABC','product':'CNC'})['ok'])
        self.assertTrue(self.call('settings',{'allow_demo':True})['ok'])
        self.assertTrue(self.call('close',{'sym':'ABC','product':'CNC'})['ok'])
        self.assertEqual(self.call('status')['trades'][0]['demo'],1)

    def test_pending_fill_and_stop_demo_provenance(self):
        pending=self.call('order',dict(sym='ABC',side='BUY',qty=1,product='CNC',otype='LIMIT',price=100,sl=90))
        self.assertTrue(pending['ok'])
        self.quote_day+=2*86400
        self.demo=True
        self.assertEqual(self.call('status')['positions'],[])
        self.call('settings',{'allow_demo':True})
        self.ns['_now']=lambda:'2026-12-03T09:00:00'
        s=self.call('status')
        self.assertEqual(s['orders'][0]['status'],'FILLED')
        self.assertEqual(s['orders'][0]['demo'],1)
        self.assertEqual(s['positions'][0]['demo'],1)
        self.quote_day+=86400
        self.price=85
        s=self.call('status')
        self.assertEqual(s['positions'],[])
        self.assertEqual(s['trades'][0]['demo'],1)
        self.assertEqual(s['trades'][0]['reason'],'STOP-LOSS')
        self.assertTrue(s['accounting']['complete'])

    def test_emergency_pause_persists_and_allows_close(self):
        self.assertTrue(self.order()['ok'])
        pending=self.call('order',dict(sym='ABC',side='BUY',qty=1,product='CNC',otype='LIMIT',price=100))
        self.assertTrue(pending['ok'])
        self.assertTrue(self.call('risk',{'paused':True})['risk']['paused'])
        self.assertFalse(self.order()['ok'])
        self.assertFalse(self.call('reset',{'capital':1000})['ok'])
        self.assertTrue(self.call('order',dict(sym='ABC',side='BUY',qty=1,product='CNC'),uid='other')['ok'])
        self.ns['PM']['db'].close()
        self.ns['init_manual_paper'](self.tmp.name)
        s=self.call('status')
        self.assertTrue(s['risk']['paused'])
        self.assertEqual(next(o for o in s['orders'] if o['id']==pending['order']['id'])['status'],'CANCELLED')
        self.assertTrue(self.call('close',{'sym':'ABC','product':'CNC'})['ok'])
        self.assertTrue(self.call('risk',{'paused':False})['ok'])
        self.assertTrue(self.order()['ok'])

    def test_realized_daily_limit_blocks_tickets_and_pending(self):
        self.assertTrue(self.call('risk',{'daily_loss_limit':10})['ok'])
        self.assertTrue(self.order()['ok'])
        pending=self.call('order',dict(sym='ABC',side='BUY',qty=1,product='CNC',otype='LIMIT',price=100))
        self.price=80
        self.assertTrue(self.call('close',{'sym':'ABC','product':'CNC'})['ok'])
        s=self.call('status')
        self.assertEqual(s['risk']['realized_today'],-22)
        self.assertEqual(s['risk']['reason'],'daily_loss_limit')
        self.assertEqual(next(o for o in s['orders'] if o['id']==pending['order']['id'])['status'],'CANCELLED')
        self.assertFalse(self.order()['ok'])
        self.assertFalse(self.call('reset',{'capital':1000})['ok'])
        self.ns['_now']=lambda:'2026-12-03T09:00:00'
        self.assertTrue(self.order()['ok'])

    def test_risk_invalid_and_unknown_fee_basis(self):
        for value in (True,0,-1,float('inf'),float('nan'),'10'):
            self.assertFalse(self.call('risk',{'daily_loss_limit':value})['ok'])
        self.assertFalse(self.call('risk',{'paused':'false'})['ok'])
        self.assertTrue(self.order()['ok'])
        self.assertTrue(self.call('close',{'sym':'ABC','product':'CNC'})['ok'])
        c=self.ns['PM']['db']
        c.execute('UPDATE mp_trades SET entry_fee=NULL');c.commit()
        self.assertTrue(self.call('risk',{'daily_loss_limit':10})['ok'])
        self.assertEqual(self.call('status')['risk']['reason'],'daily_pnl_unknown')
        self.assertFalse(self.order()['ok'])

    def test_worker_ticks_all_owners_without_http_and_commits(self):
        self.assertTrue(self.call("order",dict(sym="ABC",side="BUY",qty=1,product="CNC",otype="LIMIT",price=95),uid="alice")["ok"])
        self.assertTrue(self.call("order",dict(sym="ABC",side="BUY",qty=1,product="CNC",otype="LIMIT",price=95),uid="bob")["ok"])
        self.price=90
        self.quote_day = int(dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc).timestamp())
        result=self.ns["pm_worker_cycle"]()
        self.assertEqual(result,{"owners":2,"failures":0})
        self.assertFalse(self.ns["PM"]["db"].in_transaction)
        self.ns["PM"]["db"].close()
        self.ns["init_manual_paper"](self.tmp.name)
        rows=self.ns["_q"]("SELECT user_id,status FROM mp_orders ORDER BY user_id")
        self.assertEqual(rows,[{"user_id":"alice","status":"FILLED"},{"user_id":"bob","status":"FILLED"}])
        self.assertEqual(self.ns["pm_worker_cycle"]()["failures"],0)
        self.assertEqual(len(self.ns["_q"]("SELECT * FROM mp_positions")),2)

    def test_worker_rolls_back_one_owner_without_blocking_another(self):
        for user in ("alice","bob"):
            self.assertTrue(self.call("order",dict(sym="ABC",side="BUY",qty=1,product="CNC",otype="LIMIT",price=95),uid=user)["ok"])
        self.price=90
        self.quote_day = int(dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc).timestamp())
        tick=self.ns["pm_tick"]
        def fail_one(owner):
            tick(owner)
            if owner=="alice":raise RuntimeError("fixture failure")
        self.ns["pm_tick"]=fail_one
        self.assertEqual(self.ns["pm_worker_cycle"](),{"owners":2,"failures":1})
        self.assertFalse(self.ns["PM"]["db"].in_transaction)
        rows=self.ns["_q"]("SELECT user_id,status FROM mp_orders ORDER BY user_id")
        self.assertEqual(rows,[{"user_id":"alice","status":"OPEN"},{"user_id":"bob","status":"FILLED"}])
        self.ns["pm_tick"]=tick
        self.assertEqual(self.ns["pm_worker_cycle"]()["failures"],0)
        self.assertEqual(len(self.ns["_q"]("SELECT * FROM mp_positions")),2)

    def test_worker_lifecycle_independent_of_client(self):
        ran=threading.Event()
        self.ns["pm_worker_cycle"]=lambda:ran.set()
        self.assertTrue(self.ns["start_paper_worker"](10))
        try:
            self.assertTrue(ran.wait(2))
            self.assertFalse(self.ns["start_paper_worker"](10))
        finally:
            self.assertTrue(self.ns["stop_paper_worker"]())

if __name__=='__main__':unittest.main()

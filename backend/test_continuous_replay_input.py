"""Five-year input and state continuity of the actual Builder replay engine."""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from gb_backend.database import continuous_replay_input as cr

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as gb

SNAPSHOT="e"*64
FIRST=date(2021,12,15)
LAST=date(2026,12,14)
SETTINGS={"general":{"tf":1,"max_dte":7,"capital":2000,"size_mode":"compound","max_lots":10,
                     "win_from":"09:20","win_to":"09:30","sqoff":"09:35","max_trades":1},
          "ind":{},"cases":[{"trigger":"time","entry_time":"09:20","entry":[],"exit":[]}]}


def plan(first,last):
    """Synthetic fixtures, not calendar evidence or production market data."""
    days,contracts=[],{}
    for i in range((last-first).days+1):
        day=first+timedelta(days=i)
        if day.weekday()>=5:
            days.append(cr.Session(day,(),()))
            continue
        expiry=day+timedelta(days=4-day.weekday())
        sid=f"{expiry.toordinal():064x}"
        contracts[sid]=cr.Contract(sid,expiry,"CE",Decimal("24000"),65)
        ends=930 if day==expiry else 945
        days.append(cr.Session(day,((555,930),),((sid,((555,ends),)),)))
    return tuple(days),tuple(contracts.values())


def bars(day,spans,option=False):
    np=gb.np
    base=gb.day_int(day.isoformat())*1440
    ts=np.concatenate([np.arange(base+a,base+b,dtype="int64") for a,b in spans])
    if option:
        o=100.+(ts%1440-555)*4.
    else:
        o=np.full(len(ts),24000.)
    v=np.full(len(ts),1000.)
    v[0]=np.nan
    return (ts,o,o+1,o-1,o,v,np.full(len(ts),10000.)) if option else (ts,o,o+1,o-1,o,v)


def page(pin,days):
    return cr.Page(pin,{s.day:bars(s.day,s.spot_spans) for s in days},
                   {(s.day,sid):bars(s.day,spans,True) for s in days for sid,spans in s.option_spans})


class ContinuousReplayInputTests(unittest.TestCase):
    def test_five_year_strategy_replays_once_and_sizes_across_all_pages(self):
        sessions,contracts=plan(FIRST,LAST)
        calls=[]
        def read(pin,days):
            self.assertLessEqual(len(days),cr.PAGE_DAYS)
            calls.extend(d.day for d in days)
            return page(pin,days)
        with patch.object(gb,"backtest",wraps=gb.backtest) as engine:
            before=(gb.BASE_TF,dict(gb.SRC_CACHE),dict(gb.ADV_CACHE))
            result=cr.replay(gb,SETTINGS,FIRST,LAST,sessions,contracts,SNAPSHOT,read)
            self.assertEqual(engine.call_count,1)
            D,settings=engine.call_args.args
            self.assertEqual(len(D.t),len(calls)*375)
            self.assertFalse(D.t.flags.writeable)
            self.assertEqual(settings["general"]["from"],FIRST.isoformat())
            self.assertEqual(settings["general"]["to"],LAST.isoformat())
            self.assertEqual((gb.BASE_TF,gb.SRC_CACHE,gb.ADV_CACHE),before)
        self.assertEqual(calls,[s.day for s in sessions if s.spot_spans])
        self.assertGreater(len(calls),1250)
        self.assertEqual(result["meta"]["days"],len(calls))
        self.assertEqual(result["meta"]["from"],FIRST.isoformat())
        self.assertEqual(result["meta"]["to"],LAST.isoformat())
        trades=result["trades"]
        self.assertEqual(len(trades),len(calls))
        self.assertEqual(trades[0]["lots"],1)
        self.assertGreater(trades[cr.PAGE_DAYS]["lots"],trades[0]["lots"])
        self.assertGreater(result["equity"][-1],result["equity"][cr.PAGE_DAYS])
        self.assertNotIn("from",SETTINGS["general"])

    def test_spot_and_exact_contract_close_are_independent(self):
        last=FIRST+timedelta(days=2)
        sessions,contracts=plan(FIRST,last)
        data=cr.assemble(gb,FIRST,last,sessions,contracts,SNAPSHOT,page)
        c=contracts[0]
        key=(gb.day_int(c.expiry.isoformat()),"CE",24000.0)
        ts=data.opt[key][0]
        self.assertEqual(len(data.t),3*375)
        self.assertEqual(ts.size,2*390+375)
        self.assertEqual(ts[389]%1440,944)
        self.assertEqual(ts[-1]%1440,929)
        self.assertTrue(gb.np.isnan(data.opt_liq[key][0][0]))
        self.assertEqual(data.opt_contract_lot[key],65)
        self.assertFalse(ts.flags.writeable)

    def test_missing_shifted_and_changed_snapshot_never_run_any_partial_result(self):
        last=FIRST+timedelta(days=35)
        sessions,contracts=plan(FIRST,last)
        for kind in ("last page missing","middle minute shifted","second snapshot"):
            calls=0
            def broken(pin,days):
                nonlocal calls
                calls+=1
                out=page(pin,days)
                if kind=="last page missing" and len(days)<cr.PAGE_DAYS:
                    out.options.pop(next(iter(out.options)))
                if kind=="middle minute shifted" and calls==2:
                    next(iter(out.options.values()))[0][-2]+=1
                if kind=="second snapshot" and calls==2:
                    return cr.Page("f"*64,out.spot,out.options)
                return out
            with self.subTest(kind=kind),patch.object(gb,"backtest") as engine:
                with self.assertRaises(cr.ReplayInputError):
                    cr.replay(gb,SETTINGS,FIRST,last,sessions,contracts,SNAPSHOT,broken)
                self.assertGreaterEqual(calls,2)
                engine.assert_not_called()

    def test_unreviewed_calendar_and_contract_aliases_never_query_input(self):
        last=FIRST+timedelta(days=2)
        sessions,contracts=plan(FIRST,last)
        alias=cr.Contract("a"*64,contracts[0].expiry,"CE",Decimal("24000.000"),65)
        with patch(__name__+".page") as read:
            with self.assertRaisesRegex(cr.ReplayInputError,"whole replay window"):
                cr.assemble(gb,FIRST,last,sessions[1:],contracts,SNAPSHOT,read)
            with self.assertRaisesRegex(cr.ReplayInputError,"ambiguous replay contract"):
                cr.assemble(gb,FIRST,last,sessions,contracts+(alias,),SNAPSHOT,read)
            with patch.object(cr,"MAX_PAGE_OPTION_ROWS",1):
                with self.assertRaisesRegex(cr.ReplayInputError,"page exceeds"):
                    cr.assemble(gb,FIRST,last,sessions,contracts,SNAPSHOT,read)
            read.assert_not_called()

    def test_canonical_iv_and_full_result_match_current_engine_input_on_same_prices(self):
        from gb_backend.database import builder_history as h
        last=FIRST+timedelta(days=20)
        sessions,contracts=plan(FIRST,last)
        raw={"spot":[],"contracts":[],"options":[]}
        names=("open","high","low","close","volume","oi")
        for contract in contracts:
            raw["contracts"].append(dict(series_id=contract.series_id,expiry=contract.expiry.isoformat(),
                option_type=contract.right,strike=str(contract.strike),lot_size=contract.lot))
        for item in sessions:
            if not item.spot_spans:
                continue
            for t,*cols in zip(*bars(item.day,item.spot_spans)):
                raw["spot"].append(dict(minute=int(t),**dict(zip(names,map(float,cols)))))
            for sid,spans in item.option_spans:
                for t,*cols in zip(*bars(item.day,spans,True)):
                    ts=int((h.WALL_EPOCH+timedelta(minutes=int(t))).timestamp())
                    raw["options"].append(dict(series_id=sid,ts=ts,
                        volume_zero_ambiguous=False,oi_zero_ambiguous=False,**dict(zip(names,map(float,cols)))))
        # Test fixture unknown volumes use None on the old API's JSON shape.
        for sample in (*raw["spot"],*raw["options"]):
            if gb.np.isnan(sample["volume"]):
                sample["volume"]=None
        short_settings={**SETTINGS,"general":dict(SETTINGS["general"],ivp_min=1)}
        packed=cr.replay(gb,short_settings,FIRST,last,sessions,contracts,SNAPSHOT,page)
        got={**short_settings,"general":dict(short_settings["general"],**{
            "from":FIRST.isoformat(),"to":last.isoformat()})}
        original=(gb.BASE_TF,dict(gb.SRC_CACHE),dict(gb.ADV_CACHE))
        try:
            gb.BASE_TF=1
            expected=gb.clean(gb.backtest(h.builder_input(raw,gb),got))
        finally:
            gb.BASE_TF=original[0]
            gb.SRC_CACHE.clear();gb.SRC_CACHE.update(original[1])
            gb.ADV_CACHE.clear();gb.ADV_CACHE.update(original[2])
        self.assertEqual(packed,expected)
        self.assertGreater(packed["meta"]["skipped"]["IV ফিল্টার"],0)


if __name__=="__main__":
    unittest.main()

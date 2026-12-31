"""Daily strategy-level modeled limits gate later basket and single entries."""
import copy
import unittest
from unittest.mock import patch

from builder.tests import test_premium_contract_scope as fixture_module
gb=fixture_module.gb


class DailyPortfolioLimits(unittest.TestCase):
    def fixture(self):
        D=fixture_module.fixture()
        first=gb.day_int("2026-12-07")
        for key,ct in list(D.opt.items()):
            t=ct[0];p=gb.np.full(len(t),100. if key[1]=="CE" else 50.)
            if key[1]=="CE":
                p[(t//1440==first)&(t%1440>=562)&(t%1440<566)]=70.
                p[(t//1440==first)&(t%1440>=566)]=150.
            D.opt[key]=(t,p.copy(),p.copy(),p.copy(),p.copy())
        return D,first

    def basket(self,name,entry="09:20",stop=2,side="BUY"):
        return dict(on=True,name=name,trigger="time",entry_time=entry,time_stop=stop,basket={},
             legs=[dict(action=side if opt=="CE" else "BUY",opt=opt,strike=dict(mode="offset",off=0),
                        sl=dict(mode="none"),tp=dict(mode="none")) for opt in ("CE","PE")])

    def single(self,name,entry="09:24",stop=2,side="BUY"):
        return dict(on=True,name=name,trigger="time",entry_time=entry,time_stop=stop,
                    action=side,opt="CE",strike=dict(mode="offset",off=0),sl=dict(mode="none"),tp=dict(mode="none"))

    def settings(self,cases,**general):
        g=dict(chart="spot",tf=1,win_from="09:15",win_to="09:28",sqoff="09:29",
               capital=1000,lots=2,max_lots=10,size_mode="fixed",slip=0,brokerage=0,charges_pct=0,
               day_loss=100)
        g.update(general)
        return dict(general=g,ind={},cases=cases)

    def run_model(self,D,raw,**kwargs):
        with patch.object(gb,"BASE_TF",1),patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
            return gb.backtest(D,raw,**kwargs)

    def test_early_loss_blocks_later_case_in_both_full_model_and_paper(self):
        D,first=self.fixture()
        for later in (self.basket("Later basket","09:24"),self.single("Later single")):
            with self.subTest(later=later["name"]):
                raw=self.settings([self.basket("Early loss"),dict(on=False),later],
                                  **{"from":gb.day_str(first),"to":gb.day_str(first)})
                result=self.run_model(D,raw,light="trades")
                self.assertEqual([(x["case_index"],x["net"]) for x in result["trades"]],[(0,-300)])
                cutoff,=result["meta"]["daily_portfolio_realized_limit"]["cutoffs"]
                self.assertEqual((cutoff["time"],cutoff["reason"],cutoff["closed_model_net"]),("09:22","daily_loss",-300))
                full=self.run_model(D,raw)
                self.assertEqual(full["trades"],result["trades"])
                self.assertEqual(full["stats"]["all"]["net"],-300)
                with patch.object(gb,"BASE_TF",1):
                    self.assertEqual(gb.paper_eval(D,raw,first*1440+569),result["trades"])
        # Mixed inverse: earlier serial single loss blocks a later basket.
        raw=self.settings([self.single("Early single","09:20"),self.basket("Later basket","09:24")],
                          **{"from":gb.day_str(first),"to":gb.day_str(first)})
        self.assertEqual([t["case_index"] for t in self.run_model(D,raw,light="trades")["trades"]],[0])

    def test_profit_cutoff_latches_and_same_minute_or_already_open_are_not_removed(self):
        D,first=self.fixture()
        # A gains at 09:22. B starts at that very minute; no subminute
        # order is inferred. C starts later and is blocked.
        raw=self.settings([self.basket("A",side="SELL"),self.basket("B","09:22"),
                           self.basket("C","09:24")],day_loss=0,day_profit=100,
                           **{"from":gb.day_str(first),"to":gb.day_str(first)})
        r=self.run_model(D,raw,light="trades")
        self.assertEqual([t["case_index"] for t in r["trades"]],[0,1])
        self.assertEqual(r["meta"]["daily_portfolio_realized_limit"]["cutoffs"][0]["reason"],"daily_profit")
        # B is already open when A's loss triggers. Its subsequent gain
        # cannot reopen the latched strategy entry lane that day.
        raw=self.settings([self.basket("A"),self.basket("Open B",stop=4,side="SELL"),
                           self.basket("C","09:25")],
                          **{"from":gb.day_str(first),"to":gb.day_str(first)})
        r=self.run_model(D,raw,light="trades")
        self.assertEqual([t["case_index"] for t in r["trades"]],[0,1])
        self.assertEqual([t["net"] for t in r["trades"]],[-300,300])
        # Simultaneous whole-trade completions are netted, not assigned a
        # guessed ordering; opposite ±300 at 09:22 do not trigger a gate.
        raw=self.settings([self.basket("A"),self.basket("B",side="SELL"),self.basket("C","09:24")],
                          **{"from":gb.day_str(first),"to":gb.day_str(first)})
        r=self.run_model(D,raw,light="trades")
        self.assertEqual([t["case_index"] for t in r["trades"]],[0,1,2])
        self.assertFalse(r["meta"]["daily_portfolio_realized_limit"]["cutoffs"])

    def test_nonfixed_future_sizes_use_only_recomputed_accepted_closed_trades(self):
        D,first=self.fixture()
        for mode in ("compound","risk"):
            with self.subTest(mode=mode):
                raw=self.settings([self.basket("A"),dict(on=False),self.basket("B","09:24")],
                                  size_mode=mode,risk_pct=10)
                if mode=="risk":
                    for case in raw["cases"]:
                        if case.get("on"):case["basket"]={"mtm_sl":50}
                unrestricted=copy.deepcopy(raw);unrestricted["general"]["day_loss"]=0
                old=self.run_model(D,unrestricted,light="trades")["trades"]
                # B would have won +800 on day one; that hypothetical
                # trade may not size its real day-two model position.
                self.assertEqual(next(t["net"] for t in old if t["case_index"]==2),800)
                self.assertGreater(next(t["lots"] for t in old if t["case_index"]==2 and t["date"]==gb.day_str(first+1)),2)
                r=self.run_model(D,raw,light="trades")
                self.assertEqual([t["case_index"] for t in r["trades"] if t["date"]==gb.day_str(first)],[0])
                self.assertEqual([(t["case_index"],t["lots"]) for t in r["trades"] if t["date"]==gb.day_str(first+1)],[(0,1),(2,2)])
                prior=[]
                for day in range(first,first+3):
                    with patch.object(gb,"BASE_TF",1):
                        observed=gb.paper_eval(D,raw,day*1440+569,closed=prior)
                    self.assertEqual(observed,[t for t in r["trades"] if t["date"]==gb.day_str(day)])
                    prior.extend(observed)
                self.assertEqual(prior,r["trades"])
                self.assertEqual(self.run_model(D,raw)["trades"],r["trades"])

    def test_default_and_single_lane_not_routed_through_portfolio_planner(self):
        D,first=self.fixture()
        single=self.settings([self.single("A","09:20"),self.single("B","09:24")],
                             **{"from":gb.day_str(first),"to":gb.day_str(first)})
        self.assertNotIn("daily_portfolio_realized_limit",self.run_model(D,single,light="trades")["meta"])
        basket=self.settings([self.basket("A"),self.basket("B","09:24")],day_loss=0,
                             **{"from":gb.day_str(first),"to":gb.day_str(first)})
        self.assertNotIn("daily_portfolio_realized_limit",self.run_model(D,basket,light="trades")["meta"])

    def test_bounded_plan_refuses_unsupported_capacity_and_fixed_fast_path(self):
        D,first=self.fixture()
        raw=self.settings([self.basket("A"),self.basket("B","09:24")])
        with patch.object(gb,"MAX_DAILY_PORTFOLIO_SESSIONS",1):
            with self.assertRaisesRegex(ValueError,"observed-session capacity"):
                self.run_model(D,raw,light="trades")
        with patch.object(gb,"backtest",wraps=gb.backtest) as evaluator:
            result=self.run_model(D,raw,light="trades")
            self.assertEqual(evaluator.call_count,3) # wrapper, full prepass, full recomputation
            self.assertEqual(result["meta"]["daily_portfolio_realized_limit"]["plan_mode"],"fixed_full_prepass")

    def test_nonfixed_prepass_reuses_full_entry_signals_without_reusing_date_evidence(self):
        D,first=self.fixture()
        raw=self.settings([self.basket("A"),self.basket("B","09:24")],size_mode="compound")
        with patch.object(gb,"case_entry_signals",wraps=gb.case_entry_signals) as signals:
            r=self.run_model(D,raw,light="trades")
            self.assertEqual(signals.call_count,2) # exact active cases, not cases × days
            self.assertEqual(r["meta"]["daily_portfolio_realized_limit"]["plan_mode"],"exact_daily_recomputation")

    def test_cached_signal_plan_does_not_hide_later_day_unknown_formula(self):
        D,first=self.fixture()
        a=self.basket("Formula basket")
        a.update(trigger="both",entry_end="09:20",entry=[dict(gb.slot("close","above","number",0),
                                                              left_formula="close/(high-low)")])
        raw=self.settings([a,self.basket("B","09:24")],size_mode="compound",fresh=False)
        # Completed second-day entry candle has no valid denominator;
        # the first day's signal cache must not hide missing evidence.
        bad=(D.t==(first+1)*1440+559)
        D.h[bad]=D.c[bad];D.l[bad]=D.c[bad]
        D._bars.clear();D._cache.clear();gb._spot_finish(D,lambda *_:None,view=True);D.base=1
        with self.assertRaisesRegex(ValueError,"Custom formula operands unknown.*entry window"):
            self.run_model(D,raw,light="trades")

    def test_local_unbound_multileg_replay_remains_refused(self):
        import tempfile
        from pathlib import Path
        D,first=self.fixture()
        raw=self.settings([self.basket("Early loss"),self.basket("Later basket","09:24")],
                          **{"from":gb.day_str(first),"to":gb.day_str(first)})
        expected=self.run_model(D,raw,light="trades")["trades"]
        self.assertEqual([t["case_index"] for t in expected],[0])
        with tempfile.TemporaryDirectory() as home:
            store=gb.SQLiteStore(str(Path(home)/"app.db"))
            owner=store.active_user()
            with patch.object(gb,"STORE",store),patch.object(gb,"DATA",{"D":D,"src":{"inst":"N50"}}), \
                 patch.object(gb,"BASE_TF",1),patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
                sid=store.save_strategy(owner,"Daily cutoff fixture",raw,inst="N50")
                revision=gb.paper_snapshot_hash(raw)
                gb.start_replay_supervisor(home)
                try:
                    with self.assertRaisesRegex(ValueError,"authenticated PostgreSQL Trading workspace"):
                        gb.paper_start(dict(strategy_id=sid,snapshot_hash=revision,mode="replay",
                             **{"from":gb.day_str(first),"to":gb.day_str(first)},step=1,delay=0))
                    self.assertEqual(store.list_sessions(owner),[])
                finally:
                    gb.stop_replay_supervisor();gb.REPLAY_SLOTS.clear()
            store.db.close()

    def test_existing_basket_reentry_and_roll_are_explicitly_not_global_exposure_stop(self):
        D,first=self.fixture()
        a=self.basket("A")
        b=self.basket("B existing",stop=0);b["basket"]={"reentry":1,"reentry_mode":"asap"}
        b["legs"][0]["sl"]={"mode":"pts","val":10}
        raw=self.settings([a,b,self.basket("C later","09:24")],
                          **{"from":gb.day_str(first),"to":gb.day_str(first)})
        r=self.run_model(D,raw,light="trades")
        gate=r["meta"]["daily_portfolio_realized_limit"]
        self.assertEqual(gate["entry_scope"],"new_case_or_serial_trade_start_only")
        self.assertEqual(gate["existing_basket_actions"],"continue_saved_exit_roll_reentry_rules")
        self.assertFalse(gate["account_exposure_gate"])
        self.assertEqual([t["case_index"] for t in r["trades"]],[0,1])
        self.assertTrue(any(l["entry_minute"]>gate["cutoffs"][0]["minute"] for l in r["trades"][1]["legs"]))
        self.assertTrue(any("রি-এন্ট্রি" in e for e in r["trades"][1]["events"]))
        # Separate exact roll fixture: new case C remains blocked but B's
        # existing saved adjustment closes old PE/replaces with PE 96.
        D,first=self.fixture()
        for key,ct in list(D.opt.items()):
            t=ct[0];p=gb.np.full(len(t),100. if key[1]=="CE" else 50.)
            p[(t//1440==first)&(t%1440>=562)]=102. if key[1]=="CE" else 48.
            if key[1]=="PE" and key[2]==96.:p[(t//1440==first)&(t%1440>=563)]=101.
            D.opt[key]=(t,p.copy(),p.copy(),p.copy(),p.copy())
        a=self.basket("A",side="SELL")
        b=self.basket("B existing",stop=0,side="SELL")
        b["legs"][1]["action"]="SELL"
        for leg in b["legs"]:leg["role"]="main"
        b["basket"]=dict(adjust=True,adj_ratio=2.05,adj_delta=0,adj_max=1,adjust_search_steps=2)
        raw=self.settings([a,b,self.basket("C later","09:24")],day_loss=20,
                          **{"from":gb.day_str(first),"to":gb.day_str(first)})
        r=self.run_model(D,raw,light="trades")
        self.assertEqual([t["case_index"] for t in r["trades"]],[0,1])
        self.assertTrue(any("Roll PE 95 → 96" in e for e in r["trades"][1]["events"]))
        self.assertTrue(any(l["strike"]==96. and l["entry_minute"]>r["meta"]["daily_portfolio_realized_limit"]["cutoffs"][0]["minute"]
                            for l in r["trades"][1]["legs"]))

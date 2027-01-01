"""Bounded offline proof that a shared historical/Paper evaluator agrees.

This accepts only an already-supplied synthetic one-session fixture. It never
reads data, calls a broker, creates a checkpoint or grants execution authority.
"""
import copy
import json
import re
from hashlib import sha256
from uuid import NAMESPACE_URL,uuid5

from gb_backend.execution.strategy_model_orders import model_orders
from .paper_model_trace import validate_paper_model_trace
from .paper_receipt import validate_trade_case_identity


def _json(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)


def _digest(value):
    return sha256(_json(value).encode()).hexdigest()


def fixture_identity(engine,dataset,settings,contracts,exchange):
    """Freeze exact normalized inputs, including derived strike selection scope.

    The canonical existing dataset digest does not encode all Paper-only
    execution context. Bind that separately instead of redefining old hashes.
    """
    if (getattr(dataset,"historical_input",{}).get("source")!="fixture"
            or getattr(dataset,"_strict_paper",False) is not True or dataset.base!=1
            or not 1<=len(dataset.t)<=375 or not 1<=len(dataset.opt)<=256
            or not isinstance(contracts,list) or not 1<=len(contracts)<=256
            or exchange not in ("NSE","BSE")):
        raise ValueError("bounded synthetic one-minute fixture required")
    def strikes(value):
        return [[int(k[0]),str(k[1]),[float(x) for x in a]]
                for k,a in sorted(value.items())]
    context=dict(base=int(dataset.base),strict_paper=True,
                 strikes=strikes(dataset.strikes),
                 basket_catalog_strikes=strikes(getattr(dataset,"_basket_catalog_strikes",{})),
                 expiry_days=[int(x) for x in dataset.expiries],
                 minute_days=[int(x) for x in dataset.day],
                 trading_days=[int(x) for x in dataset.du],
                 historical_input=dataset.historical_input,
                 contracts=contracts,exchange=exchange)
    return dict(dataset_sha256=engine.replay_dataset_digest(dataset),
                engine_settings_sha256=_digest(settings),model_context_sha256=_digest(context))


def _base(state,why=None):
    out=dict(source="shared_evaluator_synthetic_fixture",proof_version=1,state=state,
             execution_eligible=False,live_orders_enabled=False,synthetic_only=True)
    if why is not None:out["reason"]=why
    return out


def _event_case(event):
    key=json.loads(event["trade_key"])
    if not isinstance(key,list) or len(key)<5 or type(key[1]) is not int:
        raise ValueError("invalid emitted model case identity")
    return key[1]


def _case_trades(trades,cases):
    grouped={i:[] for i,c in enumerate(cases) if c.get("on") is True}
    seen=set()
    for t in trades:
        ci,_=validate_trade_case_identity(t,cases)
        key=(ci,t["date"],t["in"],t["side"])
        if key in seen:raise ValueError("duplicate modeled trade")
        seen.add(key);grouped[ci].append(t)
    return grouped


def compare_shared_paper_fixture(engine,dataset,settings,contracts,exchange,*,expected):
    """Compare closed Backtest to minute-by-minute Paper on one synthetic day.

    A caller must pass the exact previously frozen fixture identity. All
    intermediate desired synthetic order events are compared for immutable
    stable IDs, including after partial/roll/re-entry. A mark is not an
    order event. The terminal trade receipt is compared in full by original
    enabled case index, not a display name or aggregate P&L.
    """
    try:
        identity=fixture_identity(engine,dataset,settings,contracts,exchange)
        if (not isinstance(expected,dict) or set(expected)!=set(identity)
                or any(not isinstance(v,str) or not re.fullmatch(r"[0-9a-f]{64}",v) for v in expected.values())
                or expected!=identity):
            return _base("unavailable","fixture_identity_mismatch")
        work=copy.deepcopy(dataset)
        work._bars={};work._cache={}
        pinned=copy.deepcopy(settings);catalog=copy.deepcopy(contracts)
        if fixture_identity(engine,work,pinned,catalog,exchange)!=identity:
            return _base("unavailable","fixture_copy_mismatch")
        cases=pinned["cases"]
        if (not isinstance(cases,list) or not 1<=len(cases)<=32
                or any(not isinstance(c,dict) or type(c.get("on")) is not bool for c in cases)
                or not any(c["on"] for c in cases)):
            return _base("unavailable","invalid_normalized_cases")
        day=int(work.t[0])//1440;general=pinned["general"]
        if general["from"]!=engine.day_str(day) or general["to"]!=engine.day_str(day):
            return _base("unavailable","single_session_scope_required")
        start=day*1440+int(engine.hm(general["win_from"]))
        end=day*1440+int(engine.hm(general["sqoff"]))
        if (not 0<end-start<375 or list(map(int,work.t))!=list(range(int(work.t[0]),end+1))
                or int(work.t[0])//1440!=day or int(work.t[0])>start
                or any(len(v[0])>375 for v in work.opt.values())):
            return _base("unavailable","completed_minute_scope_unavailable")
        # Use the existing historical entrypoint; no duplicate math.
        with engine.RUN_LOCK:
            previous_base=engine.BASE_TF
            try:
                engine.BASE_TF=work.base
                historical=engine.clean(engine.backtest(work,pinned,light="trades")["trades"])
            finally:
                engine.BASE_TF=previous_base
        history=_case_trades(historical,cases)
        mismatches={i:set() for i in history}
        counts={i:dict(entry=0,partial=0,exit=0) for i in history}
        observed={i:set() for i in history}
        prior={};ever_seen=set();prior_now=start
        run=uuid5(NAMESPACE_URL,"greenbull:shared-paper-fixture:"+_json(identity))
        terminal=None
        for now in range(start+1,end+2):
            paper=engine.clean(engine.paper_eval(work,pinned,now))
            current_cases=_case_trades(paper,cases)
            snap=dict(now=now,execution_started_minute=start,settings=pinned,closed=[],today=paper)
            validate_paper_model_trace(snap)
            desired=model_orders(run,snap,catalog,exchange)
            for rid,old in prior.items():
                ci=_event_case(old["event"])
                if rid not in desired or desired[rid]!=old:
                    mismatches[ci].add("prior_model_event_revised")
            for rid,event in desired.items():
                ci=_event_case(event["event"])
                kind=event["event"]["phase"]
                if kind not in ("entry","partial","exit") or ci not in counts:
                    raise ValueError("invalid simulated event scope")
                if rid not in prior:
                    # A newly emitted event cannot rewrite earlier completed
                    # minutes; the first sample starts at the exact session.
                    if event["event"]["minute"]<prior_now:
                        mismatches[ci].add("late_historical_model_event")
                    if rid not in ever_seen:
                        counts[ci][kind]+=1
                        ever_seen.add(rid)
            for ci,trades in current_cases.items():
                for t in trades:
                    if t.get("basket"):
                        observed[ci].add(t["credit_state"])
                        if any(l["why"]=="Adjust (roll)" for l in t["legs"]):
                            observed[ci].add("modeled_roll_close")
                    elif t["open"]:
                        observed[ci].add("modeled_open_mark")
            if now==end+1:terminal=current_cases
            prior=desired;prior_now=now
        if fixture_identity(engine,work,pinned,catalog,exchange)!=identity or fixture_identity(engine,dataset,settings,contracts,exchange)!=identity:
            return _base("unavailable","fixture_inputs_changed")
        output=[]
        for ci,expected_trades in history.items():
            actual=terminal[ci]
            if _json(expected_trades)!=_json(actual):
                mismatches[ci].add("terminal_trade_receipt_mismatch")
            if any(t["open"] for t in actual) or any(t["open"] for t in expected_trades):
                mismatches[ci].add("terminal_open_position")
            state="mismatch" if mismatches[ci] else "matched" if actual else "matched_empty"
            output.append(dict(case_index=ci,case_name=cases[ci]["name"],state=state,
                historical_trade_count=len(expected_trades),paper_trade_count=len(actual),
                observed_model_states=sorted(observed[ci]),synthetic_event_counts=counts[ci],
                historical_receipt_sha256=_digest(expected_trades),paper_receipt_sha256=_digest(actual),
                mismatches=sorted(mismatches[ci])))
        overall="mismatch" if any(x["state"]=="mismatch" for x in output) else (
            "matched" if any(x["state"]=="matched" for x in output) else "matched_empty")
        return dict(_base(overall),**identity,session_day=engine.day_str(day),
                    first_sample_minute=start+1,last_sample_minute=end+1,cases=output,
                    real_market_certified=False)
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,AttributeError,ArithmeticError):
        return _base("unavailable","fixture_or_model_evidence_invalid")



def replay_fixture_identity(engine,dataset,settings):
    """Freeze the existing multi-session replay path's exact synthetic scope."""
    if (getattr(dataset,"historical_input",{}).get("source")!="fixture" or dataset.base!=1
            or not 2<=len(dataset.du)<=5 or not 1<=len(dataset.t)<=1875
            or not 1<=len(dataset.opt)<=256 or any(len(v[0])>1875 for v in dataset.opt.values())):
        raise ValueError("bounded multi-session synthetic fixture required")
    def strikes(value):
        return [[int(k[0]),str(k[1]),[float(x) for x in a]] for k,a in sorted(value.items())]
    context=dict(base=int(dataset.base),strict_paper=getattr(dataset,"_strict_paper",False) is True,
                 strikes=strikes(dataset.strikes),
                 basket_catalog_strikes=strikes(getattr(dataset,"_basket_catalog_strikes",{})),
                 expiry_days=[int(x) for x in dataset.expiries],
                 minute_days=[int(x) for x in dataset.day],
                 trading_days=[int(x) for x in dataset.du],historical_input=dataset.historical_input)
    return dict(dataset_sha256=engine.replay_dataset_digest(dataset),
                engine_settings_sha256=_digest(settings),model_context_sha256=_digest(context))


def _trade_identity(trade):
    return (trade["case_index"],trade["date"],trade["in"],trade["side"])


class _MemoryReplayWitness:
    """Capture the real replay worker's existing checkpoint calls in memory."""
    def __init__(self,engine,cases):
        self.engine=engine;self.cases=cases;self.previous=None
        self.issues={i:set() for i,c in enumerate(cases) if c["on"]}
        self.checkpoints=0;self.discarded=[]

    def save(self,sess,new=False):
        current=self.engine.clean(copy.deepcopy({k:sess[k] for k in
            ("now","days_done","closed","today","open","mtm","status")}))
        self.checkpoints+=1
        closed=current["closed"];today=current["today"]
        _case_trades(closed,self.cases);_case_trades(today,self.cases)
        old=self.previous
        if old is not None:
            if (current["now"]<old["now"] or current["days_done"]<old["days_done"]
                    or current["days_done"]>old["days_done"]+1):
                raise ValueError("invalid replay checkpoint clock")
            if closed[:len(old["closed"])]!=old["closed"]:
                raise ValueError("retained settled history changed")
            if current["days_done"]==old["days_done"]:
                # The witness is independent of replay's acceptance guard:
                # detect intraday disappearance before EOD clears today's
                # ledger. A closed receipt may never revert to an open mark.
                present={_trade_identity(t):t for t in today}
                for trade in old["today"]:
                    key=_trade_identity(trade)
                    ci=trade["case_index"]
                    if key not in present:
                        self.issues[ci].add("intraday_retained_trade_discarded")
                        self.discarded.append(dict(case_index=ci,trade_date=trade["date"],
                            entry_time=trade["in"],side=trade["side"],retained_open=trade["open"]))
                    elif not trade["open"] and present[key]["open"]:
                        self.issues[ci].add("intraday_closed_trade_reopened")
            if current["days_done"]>old["days_done"]:
                # A true EOD settlement may close a previously open trade,
                # but may never silently delete it and advance to a new day.
                settled={_trade_identity(t) for t in closed}
                for trade in old["today"]:
                    if _trade_identity(trade) not in settled:
                        ci=trade["case_index"]
                        self.issues[ci].add("eod_unresolved_trade_discarded" if trade["open"] else "eod_closed_trade_missing")
                        self.discarded.append(dict(case_index=ci,trade_date=trade["date"],
                            entry_time=trade["in"],side=trade["side"],retained_open=trade["open"]))
        self.previous=current


def compare_multisession_replay_fixture(engine,dataset,settings,*,expected):
    """Exercise the existing saved-model replay loop, without any storage.

    Historical replay's sample clock is not a bound live completed-minute
    certification. Detect retained trades disappearing intraday or when
    EOD clears today's state and advances to the next session.
    """
    base=lambda state,why=None:dict(_base(state,why),source="shared_evaluator_synthetic_replay",
                                    replay_clock_basis="existing_historical_replay",real_market_certified=False)
    try:
        identity=replay_fixture_identity(engine,dataset,settings)
        if (not isinstance(expected,dict) or set(expected)!=set(identity)
                or any(not isinstance(v,str) or not re.fullmatch(r"[0-9a-f]{64}",v) for v in expected.values())
                or expected!=identity):
            return base("unavailable","fixture_identity_mismatch")
        work=copy.deepcopy(dataset);work._bars={};work._cache={}
        pinned=copy.deepcopy(settings)
        if replay_fixture_identity(engine,work,pinned)!=identity:
            return base("unavailable","fixture_copy_mismatch")
        cases=pinned["cases"];general=pinned["general"]
        if (not isinstance(cases,list) or not 1<=len(cases)<=32
                or any(not isinstance(c,dict) or type(c.get("on")) is not bool for c in cases)
                or not any(c["on"] for c in cases) or int(float(general["tf"]))!=1):
            return base("unavailable","invalid_normalized_cases")
        days=[int(x) for x in work.du]
        if (days!=sorted(set(days)) or general["from"]!=engine.day_str(days[0])
                or general["to"]!=engine.day_str(days[-1])):
            return base("unavailable","multi_session_scope_mismatch")
        # Spot clocks must be complete in the supplied bounded fixture.
        # Missing exact option exits remain part of the test, not silently
        # backfilled by the runner.
        sq=int(engine.hm(general["sqoff"]))
        for day in days:
            minutes=[int(x)%1440 for x in work.t if int(x)//1440==day]
            if (not minutes or minutes!=list(range(minutes[0],minutes[-1]+1))
                    or minutes[0]!=555 or minutes[-1]<sq):
                return base("unavailable","completed_minute_scope_unavailable")
        with engine.RUN_LOCK:
            old_base=engine.BASE_TF
            try:
                engine.BASE_TF=work.base
                history=engine.clean(engine.backtest(work,pinned,light="trades")["trades"])
            finally:engine.BASE_TF=old_base
        expected_by_case=_case_trades(history,cases)
        witness=_MemoryReplayWitness(engine,cases)
        # Replay, not live. The existing worker uses this private in-memory
        # sink rather than REPLAY_STORE; _slot prevents paper_save, and the
        # worker's existing notification guard sees _checkpoint_store.
        sess=dict(id=str(uuid5(NAMESPACE_URL,"greenbull:multisession-fixture:"+_json(identity))),
            name="Synthetic replay parity",mode="replay",status="running",now=0,days_done=0,
            settings=pinned,closed=[],today=[],open=None,events=[],mtm=[],step=1,delay=0,
            **{"from":general["from"],"to":general["to"]},
            _data=work,_slot={"stop":False},_checkpoint_store=witness)
        engine.paper_replay(sess)
        actual=_case_trades(engine.clean(sess["closed"]),cases)
        if (replay_fixture_identity(engine,work,pinned)!=identity
                or replay_fixture_identity(engine,dataset,settings)!=identity):
            return base("unavailable","fixture_inputs_changed")
        output=[]
        for ci,history_trades in expected_by_case.items():
            replay_trades=actual[ci];issues=witness.issues[ci]
            if _json(history_trades)!=_json(replay_trades):issues.add("terminal_trade_receipt_mismatch")
            if any(t["case_index"]==ci and t["open"] for t in sess["today"]):
                issues.add("terminal_open_position")
            daily=[];historical_cents=0;replay_cents=0
            for day in days:
                ds=engine.day_str(day)
                h=[t for t in history_trades if t["date"]==ds]
                a=[t for t in replay_trades if t["date"]==ds]
                historical_cents+=sum(int(engine.model_realized_amount(t["net"])*100) for t in h)
                replay_cents+=sum(int(engine.model_realized_amount(t["net"])*100) for t in a)
                daily.append(dict(trade_date=ds,historical_lots=[t["lots"] for t in h],
                    replay_lots=[t["lots"] for t in a],historical_settled_cents=historical_cents,
                    replay_settled_cents=replay_cents))
            state="mismatch" if issues else "matched" if replay_trades else "matched_empty"
            output.append(dict(case_index=ci,case_name=cases[ci]["name"],state=state,
                historical_receipt_sha256=_digest(history_trades),replay_receipt_sha256=_digest(replay_trades),
                daily=daily,mismatches=sorted(issues)))
        if any(x["state"]=="mismatch" for x in output):
            overall="mismatch"
        elif sess["days_done"]!=len(days):
            overall="unavailable"
        else:overall="matched" if any(x["state"]=="matched" for x in output) else "matched_empty"
        return dict(base(overall),**identity,cases=output,session_count=len(days),
                    finalized_days=sess["days_done"],checkpoint_count=witness.checkpoints,
                    discarded_transitions=witness.discarded)
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,AttributeError,ArithmeticError):
        return base("unavailable","fixture_or_model_evidence_invalid")

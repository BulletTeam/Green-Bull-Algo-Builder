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

# =====================================================================
#  পেপার ট্রেডিং (রিপ্লে + লাইভ)
#  নীতি: কোনো আলাদা "লাইভ লজিক" নেই। প্রতি টিকে ব্যাকটেস্ট ইঞ্জিনকেই আজকের দিনের জন্য, "এখন পর্যন্ত জানা ডেটা"
#  দিয়ে চালানো হয় (স্পট শুধু সম্পূর্ণ হওয়া চার্ট বার; চলতি মিনিটের শুধু open)। তাই পেপারের ফল ও ব্যাকটেস্ট
#  একই কোড থেকে আসে, আর অবস্থা (state) ফাইলে না রেখে প্রতিবার নতুন হিসাব — রিস্টার্টে কিছু হারায় না।
# =====================================================================
PAPER = {"sess": None, "stop": False, "thread": None}
PLOCK = threading.Lock()

# Version only the model semantics that changed for previously running
# sessions. A fixed-size single-lane legacy receipt remains compatible;
# never pretend an old affected position was created by the new evaluator.
PAPER_MODEL_REVISION = "settled_cents_and_daily_case_cutoff_v1"


def paper_model_revision_required(settings):
    if not isinstance(settings,dict) or not isinstance(settings.get("general"),dict):return True
    G=settings["general"]
    if G.get("size_mode","fixed")!="fixed":return True
    try:
        limits=[float(G.get(k,0)) for k in ("day_loss","day_profit")]
        if not all(math.isfinite(x) for x in limits):return True
    except (TypeError,ValueError,OverflowError):return True
    if not any(x>0 for x in limits):return False
    cases=settings.get("cases",[])
    if not isinstance(cases,list):return True
    for case in cases:
        if not isinstance(case,dict):return True
        if not case.get("on",True):continue
        legs=case.get("legs",[])
        if not isinstance(legs,list) or len(legs)>1:return True
    return False


def paper_model_revision_matches(snapshot):
    return (isinstance(snapshot,dict) and
            (not paper_model_revision_required(snapshot.get("settings"))
             or snapshot.get("paper_model_revision")==PAPER_MODEL_REVISION))


def paper_dir():
    src = DATA.get("src") or {}
    d = os.path.join(src.get("db_dir") or os.getcwd(), "paper")
    os.makedirs(d, exist_ok=True)
    return d


def paper_view(D, now, tf, warm=25):
    """'now' মিনিট পর্যন্ত যা জানা, শুধু সেটুকুর স্পট ডেটা-অবজেক্ট (অপশন ডেটা শেয়ার্ড)।"""
    day = now // 1440
    i0 = int(np.searchsorted(D.day, day - warm, "left"))
    i1 = int(np.searchsorted(D.t, (day + 1) * 1440, "left"))
    t = D.t[i0:i1]
    m = t % 1440
    bs = OPEN_MIN + ((m - OPEN_MIN) // tf) * tf
    keep = (t // 1440 < day) | (bs + tf <= now % 1440)
    V = Data()
    V._bars, V._cache = {}, {}
    V.t = t[keep]
    V.o, V.h, V.l, V.c, V.v = (a[i0:i1][keep] for a in (D.o, D.h, D.l, D.c, D.v))
    _spot_finish(V, lambda *a: None, view=True)
    V.opt, V.strikes, V.exp_lot, V.exp_range, V.expiries = D.opt, D.strikes, D.exp_lot, D.exp_range, D.expiries
    V.opt_liq = getattr(D,"opt_liq",{})
    V._exact_archive_counts=getattr(D,"_exact_archive_counts",False)
    V.opt_contract_lot = getattr(D,"opt_contract_lot",{})
    V._strict_paper=getattr(D,"_strict_paper",False)
    V._basket_catalog_strikes=getattr(D,"_basket_catalog_strikes",{})
    return V


def paper_eval(D, settings, now, *, closed=(), closed_rule_observations=None):
    """আজকের (now-এর দিনের) ট্রেড-তালিকা, এখন পর্যন্ত জানা তথ্যে।"""
    st = copy.deepcopy(settings)
    G = st["general"]
    day = now // 1440
    G["from"] = G["to"] = day_str(day)
    tf = int(float(G["tf"]))
    global BASE_TF
    with RUN_LOCK:
        previous_base = BASE_TF
        try:
            BASE_TF = D.base
            V = paper_view(D, now, tf)
            # Replay supplies its committed prior-day closed baskets only.
            # Today's prefix never feeds its own marks back into sizing.
            prior={}
            single_prior=model_realized_amount(0)
            seen_single=set()
            seen_baskets=set()
            for trade in closed:
                if trade.get("basket"):
                    if G.get("size_mode","fixed")=="fixed" or trade.get("open") is True:continue
                    # The basket engine has one basket per original case/day.
                    # Exact per-case settled cents, never another case's
                    # capital or an open basket mark.
                    try:
                        prior_day=trade["date"]
                        if dt.date.fromisoformat(prior_day).isoformat()!=prior_day:
                            raise ValueError("Invalid prior basket date")
                        if prior_day>=G["from"]:continue
                        ci=trade["case_index"]
                        if (trade.get("open") is not False or type(ci) is not int
                                or not 0<=ci<len(st["cases"]) or (prior_day,ci) in seen_baskets):
                            raise ValueError("Incomplete or duplicate prior basket")
                        seen_baskets.add((prior_day,ci))
                        prior[ci]=prior.get(ci,model_realized_amount(0))+model_realized_amount(trade["net"])
                    except (KeyError,TypeError,ValueError):
                        raise ValueError("Exact prior basket realized evidence unavailable") from None
                    continue
                if G.get("size_mode","fixed")=="fixed" or trade.get("open") is True:continue
                # A mark or unrelated basket is never prior single-lane
                # realized equity. Legacy incomplete/duplicate trade identity
                # cannot substantiate an exact non-fixed sizing continuation.
                try:
                    prior_day=trade["date"]
                    if dt.date.fromisoformat(prior_day).isoformat()!=prior_day:
                        raise ValueError("Invalid prior closed trade date")
                    if prior_day>=G["from"]:continue
                    if (trade.get("open") is not False or type(trade["case_index"]) is not int
                            or not 0<=trade["case_index"]<len(st["cases"])
                            or not isinstance(trade["in"],str) or not isinstance(trade["side"],str)):
                        raise ValueError("Missing prior closed trade identity")
                    key=(prior_day,trade["in"],trade["side"],trade["case_index"])
                    if key in seen_single:raise ValueError("Duplicate prior closed trade")
                    seen_single.add(key)
                    single_prior+=model_realized_amount(trade["net"])
                except (KeyError,ValueError,TypeError):
                    raise ValueError("Exact prior single-leg realized evidence unavailable") from None
            audit=({"closed_rule_observations":closed_rule_observations}
                   if closed_rule_observations is not None else {})
            return backtest(V, st, light="trades", now=now,prior_basket_pnl=prior,
                            prior_single_pnl=single_prior,**audit)["trades"]
        finally:
            BASE_TF = previous_base


def _tkey(t):
    return (t["date"], t["in"], t["side"], t["case"],t.get("case_index",-1))


def paper_progress_count(t):
    legs=t.get("legs") or [None]
    if not t.get("basket"):
        return len(legs)
    return len(legs)+sum(1 for lg in legs for e in lg.get("exit_details",[])
                         if e.get("kind")=="exit" and e.get("why") in ("T1","T2"))


def paper_basket_target_parts(t):
    """Exact modeled target parts, ordered by completed minute and leg index.

    The model retains initial leg order and appends each re-entry/roll leg.
    The ordinal distinguishes identical contracts even in one case. Never
    treat a retained mark/runner exit or a dynamic leg count as a target.
    """
    if not t or not t.get("basket"):return []
    legs=t.get("legs")
    if not isinstance(legs,list):return None
    parts=[];seen=set()
    for i,leg in enumerate(legs):
        if not isinstance(leg,dict):return None
        details=leg.get("exit_details",[])
        if not isinstance(details,list):return None
        for event in details:
            if not isinstance(event,dict):return None
            if event.get("why") not in ("T1","T2"):continue
            # Old checkpoints may contain only a target label and quantity.
            # They cannot establish exact target identity or safe dedup.
            try:
                if (event.get("kind")!="exit" or leg["act"] not in ("BUY","SELL")
                        or leg["opt"] not in ("CE","PE") or type(leg["strike"]) not in (int,float)
                        or not math.isfinite(leg["strike"]) or leg["strike"]<=0
                        or dt.date.fromisoformat(leg["expiry"]).isoformat()!=leg["expiry"]
                        or type(leg["entry_minute"]) is not int or type(event["minute"]) is not int
                        or not 0<leg["entry_minute"]<=event["minute"]
                        or type(event["quantity"]) is not int or event["quantity"]<=0
                        or type(event["lots"]) is not int or event["lots"]<=0
                        or type(event["price"]) not in (int,float) or not math.isfinite(event["price"])
                        or event["price"]<=0 or event["time"]!=hm_str(event["minute"]%1440)):
                    return None
                identity=(i,leg["act"],leg["opt"],leg["strike"],leg["expiry"],leg["entry_minute"],
                          event["why"],event["minute"],event["quantity"],event["price"])
            except (KeyError,TypeError,ValueError,OverflowError):return None
            if identity in seen:continue
            seen.add(identity);parts.append((identity,leg,event))
    return sorted(parts,key=lambda x:(x[0][7],x[0][0],x[0][6]))


def paper_diff(sess, today, now):
    """আগের টিকের সাথে তুলনা করে ঘটনা-লগ (ENTRY / PARTIAL / EXIT) বানায়।"""
    prev = sess.get("_prev", {})
    # The preceding exact receipt survives checkpoint/recovery, unlike an
    # inferred aggregate count which cannot identify distinct target slices.
    prior_trades={_tkey(t):t for t in sess.get("today", [])}
    cur = {}
    for t in today:
        k = _tkey(t)
        nl = paper_progress_count(t)
        cur[k] = (bool(t["open"]), nl)
        new = k not in prev
        ci=t.get("case_index")
        basket_label=("Case %d"%(ci+1) if type(ci) is int and ci>=0 else "Basket case") if t.get("basket") else None
        if new:
            label=("%s · %s"%(basket_label,t["case"])) if basket_label else t["case"]
            paper_event(sess, now, "ENTRY", "%s %s | ইন %s @ %.2f | %d লট" % (label, t["side"], t["in"], t["entry"], t["lots"]))
        if not t.get("basket"):
            # Single-leg model receipts can contain T1/T2 in the same bar,
            # including a terminal runner exit. The last leg is the runner
            # (mark or exit), so the persisted progress count minus one is
            # the number of previously observed target slices.
            po, pl = prev.get(k, (True, 1))
            if po:
                targets = [lg for lg in (t.get("legs") or []) if lg.get("why") in ("T1", "T2")]
                for lg in targets[max(0, pl-1):]:
                    paper_event(sess, now, "PARTIAL", "%s | %s %d lots @ %.2f | %s" %
                                (t["side"], lg["why"], lg["q"], lg["px"], lg["t"]),
                                alert_key=(sess.get("id"), k, lg["why"]))
                if not t["open"]:
                    paper_event(sess, now, "EXIT", "%s | %s @ %.2f | নেট %+.0f" % (t["side"], t["reason"], t["exit"], t["net"]))
            continue
        po, _ = prev.get(k, (True, 0))
        if po:
            previous=prior_trades.get(k)
            prior=paper_basket_target_parts(previous) if previous or new else None
            current=paper_basket_target_parts(t)
            if prior is None or current is None:
                paper_event(sess,now,"EVIDENCE","%s | Incomplete stored target identity; no target booking inferred"%basket_label)
                prior=[];current=[]
            prior_parts={identity for identity,_,_ in prior}
            # On first observation the receipt may already include both
            # targets and terminal exit. On recovery compare exact retained
            # target identities, not the count of newly appended legs.
            for ident,leg,event in current:
                if ident in prior_parts:continue
                paper_event(sess,now,"PARTIAL","%s | %s %s %s %s | %s %d units (%d lots) @ %.2f | %s" %
                    (basket_label,leg["act"],leg["opt"],leg["strike"],leg["expiry"],event["why"],
                     event["quantity"],event["lots"],event["price"],event["time"]),
                    alert_key=(sess.get("id"),k,"basket_target",ident))
            if not t["open"]:
                paper_event(sess, now, "EXIT", "%s · %s | %s @ %.2f | নেট %+.0f" % (basket_label,t["side"], t["reason"], t["exit"], t["net"]))
            elif not new and previous and len(t.get("legs") or [])>len(previous.get("legs") or []):
                # Preserve existing event visibility for leg additions, but
                # do not call a roll/re-entry an observed target booking.
                paper_event(sess,now,"PARTIAL","%s · %s | Basket leg count increased (%d)" %
                            (basket_label,t["side"],len(t.get("legs") or [])))
    sess["_prev"] = cur


def paper_notify(sess, callback, *args):
    # PostgreSQL-bound workers must not use legacy profile notifications.
    if "_checkpoint_store" in sess:
        return
    if "_slot" in sess:
        sess.setdefault("_notifications", []).append((callback, args))
    else:
        callback(*args)


def paper_event(sess, now, kind, msg, *, alert_key=None):
    with PLOCK:
        sess["events"].append({"t": hm_str(now), "day": day_str(now // 1440), "k": kind, "msg": msg})
        del sess["events"][:-400]
    if kind in ("ENTRY", "EXIT", "PARTIAL", "KILL", "FEED_ERROR") and sess.get("mode") == "live":
        ic = {"ENTRY": "🟢", "EXIT": "🔴", "PARTIAL": "🟡", "KILL": "⛔", "FEED_ERROR": "⚠️"}[kind]
        paper_notify(sess, tg_send, sess, "%s %s | %s" % (ic, kind, msg))
        if sess.get("_uid"):
            args=(sess["_uid"], kind, "%s Green Bull %s" % (ic, kind), "%s | %s" % (sess.get("name", ""), msg))
            paper_notify(sess, send_alert, *args, *((alert_key,) if alert_key is not None else ()))


def paper_tick(sess, D, now):
    # Only a PostgreSQL-owned saved Paper worker may carry an observation out
    # of the engine. Legacy/replay sessions are not evidence for a live chart.
    receipt=([] if "_checkpoint_store" in sess and getattr(D,"_strict_paper",False) is True
             and sess["settings"]["general"]["chart"]=="spot" else None)
    audit={"closed_rule_observations":receipt} if receipt is not None else {}
    today = paper_eval(D, sess["settings"], now,closed=sess["closed"],**audit)
    paper_diff(sess, today, now)
    day = now // 1440
    a = int(np.searchsorted(D.t, day * 1440, "left"))
    b = int(np.searchsorted(D.t, now, "left" if getattr(D,"_strict_paper",False) else "right"))
    sp = [[int(D.t[k] % 1440), float(D.c[k])] for k in range(a, b)]
    if len(sp) > 400:
        sp = sp[::len(sp) // 400 + 1] + [sp[-1]]
    dpnl = float(sum(t["net"] for t in today))
    with PLOCK:
        sess["now"] = int(now)
        if receipt is not None:
            sess["_closed_builder_entry_rules"]=receipt
        else:
            sess.pop("_closed_builder_entry_rules",None)
        sess["day"] = day_str(day)
        sess["today"] = [t for t in today]
        sess["open"] = next((t for t in today if t["open"]), None)
        sess["spot"] = sp
        m = sess.setdefault("mtm", [])
        tot = float(sum(t["net"] for t in sess["closed"])) + dpnl
        if not m or m[-1][0] != int(now):
            m.append([int(now), round(tot, 2)])
            del m[:-3000]
        sess["day_pnl"] = dpnl
    kl = float(sess.get("kill_loss") or 0)
    if kl > 0 and dpnl <= -kl and not sess.get("killed"):
        sess["_killnow"] = "আজকের লস ₹%d সীমা (₹%d) ছুঁয়েছে" % (round(-dpnl), round(kl))
    return today


def tg_send(sess_or_cfg, text):
    """Telegram অ্যালার্ট (ঐচ্ছিক)। ব্যর্থ হলে নীরবে বাদ — ট্রেডিং থামে না।"""
    cfg = sess_or_cfg.get("_tg") if "_tg" in sess_or_cfg else sess_or_cfg
    if not cfg or not cfg.get("token") or not cfg.get("chat"):
        return False

    def go():
        try:
            import requests
            requests.post("https://api.telegram.org/bot%s/sendMessage" % cfg["token"], json={"chat_id": cfg["chat"], "text": text}, timeout=8)
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()
    return True


def paper_kill_finish(sess, today, why):
    """Stop model evaluation without inventing fills from a last mark.

    A loss limit or lost feed is a stop request, not exit-price evidence.
    Preserve unresolved paper positions and already observed closed trades.
    """
    with PLOCK:
        unresolved = [t for t in today if t["open"]]
        sess["killed"] = True
        sess["kill_why"] = why
        if unresolved:
            sess.update(status="interrupted", today=list(today), open=unresolved[0],
                        msg="Paper stop requested; open model position retained for review",
                        stop_disposition="unresolved_model_position")
        else:
            sess["stop_disposition"] = "no_open_model_position"
    paper_event(sess, sess.get("now", 0), "KILL",
                "Paper stop: %s — %s" % (why, sess["stop_disposition"]))
    if not unresolved:
        paper_finalize_day(sess, today)
    elif "_slot" not in sess:
        paper_save(sess)
    sess.get("_slot", PAPER)["stop"] = True


def paper_finalize_day(sess, today):
    with PLOCK:
        done = [t for t in today if not t["open"]]
        sess["closed"].extend(done)
        sess["days_done"] = sess.get("days_done", 0) + 1
        sess["_prev"] = {}
        sess["today"], sess["open"] = [], None
    if sess.get("mode") == "live" and sess.get("_uid"):
        net = float(sum(t["net"] for t in done))
        paper_notify(sess, send_alert, sess["_uid"], "EOD", "📊 Green Bull দিনশেষ", "%s | আজ %d ট্রেড, নেট ₹%+.0f | মোট ₹%+.0f" % (sess.get("name", ""), len(done), net, sum(t["net"] for t in sess["closed"])))
    if "_slot" not in sess:
        paper_save(sess)


def paper_save(sess):
    try:
        slim = {k: v for k, v in sess.items() if not k.startswith("_")}
        if STORE is not None:
            STORE.save_session(sess.get("_uid") or get_current_user(), slim)
        else:
            with open(os.path.join(paper_dir(), "%s.json" % sess["id"]), "w", encoding="utf-8") as f:
                json.dump(clean(slim), f, ensure_ascii=False)
    except Exception:
        traceback.print_exc()


def paper_replay_observation(sess, D, now):
    """Accept every replay sample only if all retained trades still exist.

    Incomplete contemporaneous basket evidence may omit an entire receipt.
    Do not overwrite the last coherent day snapshot, events or equity curve
    with that omission. This stages only replay-local observation fields.
    """
    prior={_tkey(t):t for t in sess.get("today",[])}
    candidate=dict(sess,events=list(sess["events"]),mtm=list(sess.get("mtm",[])))
    today=paper_tick(candidate,D,now)
    current={_tkey(t):t for t in today}
    if any(key not in current or (not old["open"] and current[key]["open"])
           for key,old in prior.items()):
        return None
    # Only paper_tick's observation fields are committed, not unrelated
    # session configuration or the caller's worker/cancellation state.
    with PLOCK:
        for key in ("now","day","today","open","spot","mtm","day_pnl","events",
                    "_prev","_closed_builder_entry_rules","_killnow"):
            if key in candidate:sess[key]=candidate[key]
            else:sess.pop(key,None)
    return today


def paper_replay_interrupt_observation(sess, reason, *, eod=False):
    with PLOCK:
        unresolved=any(t["open"] for t in sess.get("today",[]))
        sess.update(status="interrupted",msg=reason,
                    stop_disposition=("unresolved_model_position" if unresolved
                                      else ("eod_observation_incomplete" if eod
                                            else "intraday_observation_incomplete")))
    # Retain today's complete last observation, including closed trades and
    # open marks, for review; no realized carry or reviewed-day advancement.
    checkpoint_replay(sess)


def paper_replay(sess):
    D = sess.get("_data") or DATA["D"]
    slot = sess.get("_slot", PAPER)
    st = sess["settings"]
    G = st["general"]
    tf = int(float(G["tf"]))
    sq = hm(G["sqoff"])
    d0, d1 = day_int(sess["from"]), day_int(sess["to"])
    days = [d for d in D.du.tolist() if d0 <= d <= d1]
    sess["n_days"] = len(days)
    step = max(int(sess.get("step", tf)), 1)
    delay = float(sess.get("delay", 0))
    for d in days[sess.get("days_done", 0):]:
        if slot["stop"]:
            break
        now = d * 1440 + OPEN_MIN + tf
        if sess.get("now") and sess["now"] // 1440 == d:
            now = sess["now"] + step
        end = d * 1440 + sq
        while now < end and not slot["stop"]:
            today = paper_replay_observation(sess, D, now)
            if today is None:
                paper_replay_interrupt_observation(sess,"Intraday observation incomplete; last model state retained for review")
                return
            if sess.get("_killnow"):
                paper_kill_finish(sess, today, sess.pop("_killnow"))
                return
            checkpoint_replay(sess)
            if delay:
                if "_wake" in sess:
                    sess["_wake"].wait(delay)
                else:
                    time.sleep(delay)
            now += step
        if slot["stop"]:
            break
        today = paper_replay_observation(sess, D, end)
        if today is None:
            paper_replay_interrupt_observation(sess,"Square-off observation incomplete; last model state retained for review",eod=True)
            return
        if sess.get("_killnow"):
            paper_kill_finish(sess, today, sess.pop("_killnow"))
            return
        # Strict completed-minute baskets do not see the square-off bar at
        # its opening clock. Allow exactly its completion in this session,
        # not a later price substituted for missing exit evidence.
        if (getattr(D,"_strict_paper",False) and any(t["open"] for t in today)
                and (end+1)//1440==d):
            if slot["stop"]:
                break
            today=paper_replay_observation(sess,D,end+1)
            if today is None:
                paper_replay_interrupt_observation(sess,"Completed square-off observation incomplete; last model state retained for review",eod=True)
                return
            if sess.get("_killnow"):
                paper_kill_finish(sess,today,sess.pop("_killnow"))
                return
        if any(t["open"] for t in today):
            paper_replay_interrupt_observation(sess,"Square-off exit unavailable; open model position retained for review",eod=True)
            return
        paper_finalize_day(sess, today)
        checkpoint_replay(sess)


# ---------------------------------------------------------------------
#  লাইভ ফিড (মাল্টি-ব্রোকার কাঠামো)। ব্রোকার-নির্ভর অংশ শুধু Feed ক্লাসে; পেপার ইঞ্জিন একই থাকে।
#  এখন শুধু Upstox ডেটা-ফিড আছে। অন্য ব্রোকার = নতুন Feed ক্লাস (spot_today / contracts / option_today) + LIVE_FEEDS-এ নাম।
# ---------------------------------------------------------------------

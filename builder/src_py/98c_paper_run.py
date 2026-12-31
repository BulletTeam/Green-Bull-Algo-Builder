PAPER_RECOVERY_MAX_GAP=30


def paper_recovery_receipt_matches(current, stored):
    """Exact model receipt, allowing only absent legacy presentation metadata.

    Chart levels are presentation of the initial modeled plan, not a new
    trading term. A pre-feature receipt may lack the whole field, but any
    previously retained level and every other key must still match exactly.
    A legacy basket leg may lack both explicit lineage fields. Its old receipt
    remains lineage-unavailable; no existing partial or differing lineage is
    ignored.
    """
    actual, expected = clean(current), clean(stored)
    if actual == expected:
        return True
    if not isinstance(actual,list) or not isinstance(expected,list) or len(actual)!=len(expected):
        return False
    for a,b in zip(actual,expected):
        if not isinstance(a,dict) or not isinstance(b,dict) or a.get("basket") is not True or b.get("basket") is not True:
            continue
        x,y=a.get("legs"),b.get("legs")
        if not isinstance(x,list) or not isinstance(y,list) or len(x)!=len(y):
            continue
        for leg,old in zip(x,y):
            if isinstance(leg,dict) and isinstance(old,dict):
                if "chart_levels" not in old:leg.pop("chart_levels",None)
                lineage=("model_leg_parent_index","model_leg_transition")
                if all(k not in old for k in lineage):
                    for k in lineage:leg.pop(k,None)
    return actual == expected


def paper_recovery_minutes(last,now,*,bound,restoring):
    """Only authenticated Paper recovery may replay a bounded missed interval.
    Live broker execution must never reuse this synthetic catch-up rule.
    """
    if last<0:return (now,)
    if last//1440!=now//1440 or now<last:
        raise ValueError("Paper minute boundary changed")
    gap=now-last
    allowed=PAPER_RECOVERY_MAX_GAP if bound and restoring else 1
    if gap>allowed:raise ValueError("Paper recovery time gap")
    return range(last+1,now+1)


def paper_needs_spot_volume(settings):
    volume_sources = {"volume", "volsma", "vwap", "rvol"}
    for case in settings["cases"]:
        if not case["on"]:
            continue
        conditions = case["exit"]
        if case["trigger"] != "time":
            conditions = conditions + case["entry"]
        for slot in conditions:
            if not slot["on"]:continue
            names=set(slot_source_names(slot,"left"))
            if slot["op"] not in ("rising","falling"):
                names.update(slot_source_names(slot,"right"))
            if names & volume_sources:
                return True
    return False


def paper_hold_contracts(today, settings, feed_state, *, bound):
    """Pin open and re-entry series to the same canonical contract as the ledger.
    A display label or another case's re-entry rule is not contract evidence.
    """
    hold=set()
    for trade in today:
        if not trade.get("open"):continue
        if trade.get("basket"):
            index=trade.get("case_index")
            cases=settings["cases"]
            if type(index) is not int or not 0<=index<len(cases) or not cases[index]["on"]:
                if bound:raise ValueError("Paper basket case evidence unavailable")
                continue
            reentry=bool(cases[index]["basket"].get("reentry"))
            legs=trade.get("legs")
            if not isinstance(legs,list) or not legs:
                raise ValueError("Paper basket contract evidence unavailable")
            active=[(lg.get("opt"),lg.get("strike"),lg.get("expiry")) for lg in legs
                    if lg.get("exit_is_mark") or reentry]
        else:
            active=[(trade.get("option_type"),trade.get("option_strike"),trade.get("expiry"))]
            if not bound and (not active[0][0] or active[0][1] is None):
                display=str(trade.get("side","")).split()
                active=[(display[1],display[2],None)] if len(display)==3 else []
        for opt,strike,expiry in active:
            try:
                price=float(strike)
                if opt not in ("CE","PE") or isinstance(strike,bool) or not math.isfinite(price) or price<=0:
                    raise ValueError
                if (bound or expiry is not None) and (not isinstance(expiry,str) or
                        dt.date.fromisoformat(expiry).isoformat()!=expiry):
                    raise ValueError
            except (TypeError,ValueError,OverflowError):
                raise ValueError("Open Paper contract evidence unavailable") from None
            hold.add(feed_state.contract_key(opt,price,expiry))
    return hold


def paper_live(sess):
    """লাইভ পেপার: প্রতি মিনিটে ফিড টেনে আজকের দিন আবার হিসাব। একটি দিনের সেশন (বাজার বন্ধে শেষ)।"""
    D = sess.get("_data") or DATA["D"]
    slot = sess.get("_slot", PAPER)
    G = sess["settings"]["general"]
    inst = sess.get("inst") or (DATA.get("src") or {}).get("inst") or ""
    if inst not in LIVE_KEYS:
        raise ValueError("লাইভের জন্য ইনডেক্স অজানা (%s)" % inst)
    try:
        binding = paper_feed_binding(sess)
        if sess.get("now") and sess.get("feed_binding") != binding:
            raise ValueError("paper source binding missing or changed")
        if "_feed_cache" in sess and sess["_feed_cache"].get("binding") != binding:
            raise ValueError("paper checkpoint source binding missing or changed")
    except (ValueError, KeyError, TypeError, AttributeError):
        if "feed_recovery" in sess:
            sess["feed_recovery"]["result"] = "source_unverified"
        sess.update(status="interrupted", msg="পেপার ফিডের উৎস যাচাই হয়নি। শেষ সংরক্ষিত পজিশন ও হিসাব অপরিবর্তিত।")
        return
    sess["feed_binding"] = binding
    feed = sess["_bound_feed"] if binding.get("authority")=="postgresql" else make_feed(binding["provider"], binding["owner"])
    strict = getattr(feed, "strict_complete", False) is True
    if strict and paper_feed_binding(sess) != binding:
        sess.update(status="interrupted", msg="Groww account changed before feed start")
        return
    LS = LiveState(feed, inst, int(sess.get("band", 3)), int(G["min_dte"]))
    LS.slot = slot
    if binding.get("authority")=="postgresql":
        LS.basket_offsets=bound_basket_offsets(sess["settings"],allow_fixed=True,allow_selected=True)
        LS.selected_expiries=bound_basket_selected(sess["settings"])
        LS.basket_fixed=bound_basket_fixed(sess["settings"])
        LS.basket_dynamic=bound_basket_dynamic(sess["settings"])
        LS.expiry_count=2 if any(exp=="next" for _,_,exp in LS.basket_offsets+LS.basket_dynamic+LS.basket_fixed) else 1
    if "_feed_cache" in sess:
        LS.restore(sess["_feed_cache"])
    sq = hm(G["sqoff"])
    sess["msg"] = "লাইভ ফিডের অপেক্ষা…"
    clock = sess.get("_clock") or ist_now
    def isleep(n):
        end = time.time() + n
        while time.time() < end and not slot["stop"]:
            time.sleep(0.25)
    sleeper = sess.get("_sleep") or (sess["_wake"].wait if "_wake" in sess else isleep)
    def wait_next_sample():
        delay = 63 - sec - (time.monotonic() - sampled_at)
        if delay > 0:
            sleeper(delay)

    last_now = sess.get("now") or -1
    restoring = last_now >= 0
    bound=binding.get("authority")=="postgresql"
    fails = sess.get("feed_failures", 0)
    def bound_stop():
        if binding.get("authority")!="postgresql":return False
        if not replay_store_for(sess).stop_requested():return False
        slot["stop"]=True
        # Do not invent an exit or discard a previously modeled open position.
        has_position=bool(sess.get("open")) or any(t.get("open") for t in sess.get("today",[]))
        sess.update(stop_observed=True,status="interrupted" if has_position else "stopped",
                    msg="Stop observed; saved position retained" if has_position else "Stop observed; paper run stopped")
        return True

    while not slot["stop"]:
        if bound_stop():return
        sampled_at = time.monotonic()
        now, sec = clock()
        mod = now % 1440
        try:
            if now // 1440 != sess.get("feed_day", now // 1440):
                raise ValueError("Paper session day changed")
            minutes=paper_recovery_minutes(last_now,now,bound=bound,restoring=restoring)
            if restoring and bound and now%1440>=sq:
                raise ValueError("Recovery square-off boundary reached")
        except ValueError:
            if restoring:
                sess["feed_recovery"].update(result="time_gap", observed_minute=now)
            sess.update(status="interrupted", msg="ফিডে সময়ের ব্যবধান। শেষ সংরক্ষিত পজিশন ও হিসাব দেখানো হচ্ছে।")
            return
        if mod < OPEN_MIN + 1:
            sess["msg"] = "বাজার খোলার অপেক্ষা (৯:১৫)…"
            sleeper(15)
            continue
        if now == last_now:
            sleeper(max(1, 60 - sec + 3))
            continue
        t_net = time.time()
        try:
            try:
                LS.hold_keys=paper_hold_contracts(sess.get("today",[]),sess["settings"],LS,bound=bound)
            except (ValueError,TypeError,KeyError,AttributeError):
                sess.update(status="interrupted",msg="Open Paper position could not be verified; saved state retained")
                return
            if strict and paper_feed_binding(sess) != binding:
                sess.update(status="interrupted", msg="Groww account changed; saved position retained")
                return
            ok = LS.refresh(now)
            if strict and paper_feed_binding(sess) != binding:
                sess.update(status="interrupted", msg="Groww account changed; saved position retained")
                return
            sess["feed_failures"] = fails = 0
        except ValueError as e:
            if binding.get("authority")=="postgresql" and not feed.has_token():
                sess.update(status="interrupted",msg="Bound broker session unavailable; retained paper state")
                return
            sess["msg"] = "ফিড ত্রুটি: %s" % e
            if "টোকেন" in str(e):
                raise
            fails += 1
            sess["feed_failures"] = fails
            if fails == 3:
                paper_event(sess, sess.get("now", 0), "FEED_ERROR", "ফিড টানা ৩ বার ব্যর্থ: %s" % e)
            lim = int(sess.get("kill_feed") or 0)
            if lim and fails >= lim and sess.get("open"):
                if strict:
                    sess.update(status="interrupted", msg="Groww feed unavailable; saved position retained without simulated exit")
                    return
                paper_kill_finish(sess, list(sess.get("today") or []), "ফিড টানা %d বার ব্যর্থ — খোলা ট্রেড বন্ধ" % fails)
                break
            checkpoint_replay(sess)
            sleeper(20)
            continue
        sess["feed_secs"] = round(time.time() - t_net, 1)
        if slot["stop"] or bound_stop():
            break
        if not ok:
            sess["msg"] = "বর্তমান বা আগের মিনিটের স্পট ক্যান্ডেলের অপেক্ষা"
            if mod > sq + 5:
                if last_now >= 0:
                    sess.update(status="interrupted", msg="শেষ টিকের পর সাম্প্রতিক স্পট ক্যান্ডেল পাওয়া যায়নি।")
                break
            sleeper(30)
            continue
        if strict:
            if clock()[0] != now:
                sess.update(status="interrupted", msg="Groww sample exceeded its minute; saved position retained")
                return
            # Index volume can be absent. Do not run conditions depending on
            # volume or VWAP when no actual volume is available.
            if any(r[5] is None for r in LS.spot) and paper_needs_spot_volume(sess["settings"]):
                sess.update(status="interrupted", msg="Groww index volume unavailable for the selected strategy")
                return
        if restoring:
            # Evaluate the previous checkpoint with only candles that had
            # completed then. Current full-day bars may include missed minutes.
            old_view=LS.build(D,last_now) if bound else LS.build(D,now)
            matched = paper_recovery_receipt_matches(paper_eval(old_view, sess["settings"], last_now,closed=sess["closed"]),sess["today"])
            sess["feed_recovery"].update(result="matched" if matched else "revised", observed_minute=now)
            if not matched:
                sess.update(status="interrupted", msg="আগের টিকের ট্রেড বর্তমান ফিডে বদলেছে। শেষ সংরক্ষিত হিসাব দেখানো হচ্ছে।")
                return
        if bound_stop():return
        if bound:
            # A recovered Paper worker replays missed completed minutes one at
            # a time, never inserting historical events in a single later tick.
            # Each synthetic tick is version-fenced and committed separately.
            recovering=restoring
            catchup=bool(recovering and now>last_now+1)
            for step in minutes:
                if bound_stop():return
                if paper_feed_binding(sess)!=binding:
                    sess.update(status="interrupted",msg="Bound broker session changed; saved position retained")
                    return
                Dl=LS.build(D,step)
                candidate={k:(v if k.startswith("_") else copy.deepcopy(v)) for k,v in sess.items()}
                candidate["_prev"]=copy.deepcopy(sess.get("_prev",{}))
                today=paper_tick(candidate,Dl,step)
                candidate["chart_bars"]=[list(r[:5]) for r in LS.spot if r[0]<step]
                candidate["chart_spot"]=feed.spot_identity()
                candidate["_feed_cache"]={**LS.checkpoint(through=step),"binding":binding}
                if recovering:
                    candidate["feed_recovery"].update(result=("catching_up" if step<now else
                                      "caught_up" if catchup else "matched"),replayed_through=step,
                                      synthetic_only=True)
                candidate["msg"]="Running · committed paper model evidence"
                try:
                    replay_store_for(sess).save(candidate,model_contracts=feed.mapping["options"],exchange=feed.exchange)
                except (ValueError,KeyError,TypeError):
                    sess.update(status="interrupted",msg="Model execution validation or risk policy rejected the tick; saved state retained")
                    return
                with PLOCK:sess.update(candidate)
                last_now=step
                if sess.get("_killnow"):
                    sess.pop("_killnow")
                    sess.update(status="interrupted",msg="Paper loss limit reached; committed position retained for review",killed=True)
                    return
            restoring=False
        else:
            restoring=False
            Dl=LS.build(D,now)
            today=paper_tick(sess,Dl,now)
            if sess.get("_killnow"):
                paper_kill_finish(sess,today,sess.pop("_killnow"))
                break
        sess["msg"] = "চলছে | ফিড %.1fs | স্ট্রাইক %d | %s" % (sess["feed_secs"], len(LS.fetched), LS.last_err)
        last_now = now
        if bound and mod==sq and any(t["open"] for t in today):
            # The candle at square-off is not yet complete. Wait one sample.
            wait_next_sample()
            continue
        if mod >= sq:
            if binding.get("authority")=="postgresql" and any(t["open"] for t in today):
                sess.update(status="interrupted",msg="Square-off not confirmed by available paper data; retained position")
                return
            paper_finalize_day(sess, today)
            sess.update(status="done", msg="আজকের সেশন শেষ")
            break
        if "_slot" in sess and not bound:
            sess["_feed_cache"] = {**LS.checkpoint(), "binding": binding}
            checkpoint_replay(sess)
        wait_next_sample()


REPLAY_SLOTS = {}
PAPER_CONTROL = threading.RLock()


def paper_start(payload, *, test_clock=None, test_sleep=None):
    """New local Paper runs accept only an explicitly saved owner-scoped strategy."""
    allowed = {"strategy_id", "snapshot_hash", "mode", "from", "to", "step", "delay", "band",
               "feed", "kill_loss", "kill_feed"}
    if not isinstance(payload, dict) or set(payload)-allowed:
        raise ValueError("Start Paper from a saved Strategy Library item; raw settings are not accepted")
    sid = payload.get("strategy_id")
    if not isinstance(sid, str) or not 1 <= len(sid) <= 128:
        raise ValueError("Select a saved Strategy Library item")
    digest=payload.get("snapshot_hash")
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        raise ValueError("Select an explicit saved strategy revision (snapshot_hash)")
    with PAPER_CONTROL:
        owner = get_current_user()
        resolve=getattr(STORE,"get_paper_revision",None)
        if not callable(resolve):
            raise ValueError("Immutable Strategy Library unavailable")
        saved = resolve(owner,sid,digest)
        if not saved:
            raise ValueError("Saved strategy revision not found; legacy entries must be explicitly saved as a new revision")
        inst = (DATA.get("src") or {}).get("inst", "")
        if not saved.get("inst") or saved["inst"] != inst:
            raise ValueError("Saved strategy instrument differs from the loaded dataset")
        settings = saved.get("settings")
        if (not isinstance(settings, dict) or not isinstance(settings.get("general"), dict)
                or not isinstance(settings.get("cases"), list)):
            raise ValueError("Invalid saved strategy settings")
        if paper_snapshot_hash(settings)!=digest:
            raise ValueError("Saved strategy revision hash mismatch")
        request = dict(payload, settings=copy.deepcopy(settings), name=saved["name"])
        if test_clock is not None:
            request.update(_test_clock=test_clock, _test_sleep=test_sleep or (lambda _:None))
        return _paper_start(request, library_owner=owner)


def start_bound_paper_run(owner, route, feed, store, dataset, instrument, strategy_id, settings,
                          *, name=None, band=3, clock=None, sleeper=None):
    """Trusted server entry only. No client can supply these runtime objects.
    Reuse the existing paper start/evaluation/supervisor; no live execution.
    """
    if (not isinstance(owner,str) or str(uuid.UUID(owner))!=owner
            or not isinstance(strategy_id,str) or str(uuid.UUID(strategy_id))!=strategy_id
            or instrument not in LIVE_KEYS or getattr(dataset,"base",None)!=1
            or getattr(feed,"strict_complete",False) is not True
            or not isinstance(route,dict) or route.get("live_orders_enabled") is not False
            or type(band) is not int or not 0<=band<=5
            or (name is not None and (not isinstance(name,str) or len(name)>100))
            or not isinstance(settings,dict)):
        raise ValueError("Invalid trusted paper start")
    field="backup_account_id" if route.get("source_role")=="backup" else "data_account_id"
    if route.get("providers",{}).get(field)!="groww":
        raise ValueError("Unsupported bound data provider")
    now=(clock or ist_now)()[0]
    # Historical warm-up is an explicitly selected immutable one-minute dataset.
    if (not 1<=len(dataset.t)<=100000 or dataset.t[-1]//1440>=now//1440
            or np.any(np.diff(dataset.t)<=0)
            or any(len(getattr(dataset,k))!=len(dataset.t) for k in ("o","h","l","c","v"))):
        raise ValueError("Invalid historical warm-up dataset")
    trusted={"owner":owner,"route":copy.deepcopy(route),"feed":feed,"store":store,
             "dataset":dataset,"instrument":instrument,"strategy_id":strategy_id}
    payload={"mode":"live","feed":"groww","settings":settings,"band":band,"name":name}
    if clock is not None:
        payload.update(_test_clock=clock,_test_sleep=sleeper or (lambda _:None))
    with PAPER_CONTROL:
        return _paper_start(payload,trusted=trusted)


def recover_bound_paper_run(owner,route,feed,store,dataset,snapshot,version,*,clock=None,sleeper=None):
    """Reclaim the same Paper run only when its original inputs still match.
    Never reconstruct a new run, change mode, skip a minute or invent a fill.
    """
    sess=copy.deepcopy(snapshot)
    if not paper_model_revision_matches(sess):
        raise ValueError("Saved Paper model revision incompatible; checkpoint retained for review")
    if (sess.get("status")!="running" or sess.get("execution_mode")!="paper"
            or sess.get("mode")!="live" or sess.get("live_orders_enabled") is not False
            or type(sess.get("execution_started_minute")) is not int
            or sess.get("inst") not in LIVE_KEYS or getattr(dataset,"base",None)!=1
            or getattr(feed,"strict_complete",False) is not True):
        raise ValueError("Invalid saved Paper run")
    binding={"authority":"postgresql","provider":"groww","owner":owner,
             "instrument":sess["inst"],"route":route}
    if (sess.get("feed_binding")!=binding
            or sess.get("replay_data_sha256")!=replay_dataset_digest(dataset)
            or sess.get("strategy_revision")!=hashlib.sha256(json.dumps(sess["settings"],
                 sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()):
        raise ValueError("Saved strategy, route or historical data changed")
    if not paper_gap_filter_revision_matches(sess):
        raise ValueError("Saved Paper gap filter revision incompatible; checkpoint retained for review")
    if not paper_fresh_entry_revision_matches(sess):
        raise ValueError("Saved Paper fresh condition revision incompatible; checkpoint retained for review")
    now=(clock or ist_now)()[0];last=sess.get("now")
    if (sess.get("feed_day")!=now//1440 or now%1440>=hm(sess["settings"]["general"]["sqoff"])
            or type(last) is not int or last<0):
        raise ValueError("Recovery time gap; retain checkpoint for review")
    if last:
        paper_recovery_minutes(last,now,bound=True,restoring=True)
    if last and (not isinstance(sess.get("_feed_cache"),dict)
                 or sess["_feed_cache"].get("binding")!=binding):
        raise ValueError("Missing saved feed evidence")
    sess.update(_uid=owner,_bound_feed=feed,_checkpoint_store=store,_route_binding=binding)
    if last:
        sess["feed_recovery"]={"checkpoint_minute":last,"result":"unchecked",
                               "had_position":bool(sess.get("open")),"day_pnl":sess.get("day_pnl")}
    sess["_prev"]={_tkey(t):(bool(t["open"]),paper_progress_count(t)) for t in sess["today"]}
    if clock is not None:sess.update(_clock=clock,_sleep=sleeper or (lambda _:None))
    if paper_feed_binding(sess)!=binding:raise ValueError("Saved feed unavailable")
    with PAPER_CONTROL:
        active=[(key,slot) for key,slot in REPLAY_SLOTS.items() if slot["thread"] and slot["thread"].is_alive()]
        own=[slot for key,slot in active if key[0]==owner]
        if len(active)>=16 or len(own)>=4 or any(key==(owner,sess["id"]) for key,_ in active):
            raise ValueError("Paper worker still active or session limit reached")
        # Claim last, after all local checks. The database version fences older processes.
        store.claim_recovery(sess,version)
        launch_replay(sess,dataset,recovering=True)
    return sess["id"]


def bound_basket_offsets(st,*,allow_fixed=False,allow_selected=False):
    """Use the existing basket engine; reject features it cannot model faithfully
    with the currently bound complete-minute feed."""
    offsets=set()
    modes=("offset","prem","delta","fixed") if allow_fixed else ("offset","prem","delta")
    for case in st["cases"]:
        if not case["on"]:continue
        if len(case["legs"])==1:
            leg=case["legs"][0];sk=leg["strike"]
            if sk["mode"] not in modes:
                raise ValueError("Unsupported single-leg strike selection")
            if leg["exp"]!="near" and not allow_selected:
                raise ValueError("Unsupported single-leg expiry selection")
            if sk["mode"]=="offset":
                offsets.add((leg["opt"],int(sk["off"]),expiry_role(leg)))
            elif sk["mode"] in ("prem","delta"):
                basket_search_steps(sk.get("search_steps",45))
                target=sk["prem"] if sk["mode"]=="prem" else sk["delta"]
                if not math.isfinite(target) or target<=0 or (sk["mode"]=="delta" and target>1):
                    raise ValueError("Invalid single-leg dynamic strike target")
            continue
        bk=case["basket"]
        cfg=sell_norm(unified_to_sell_cfg(st,case))
        basket_size_multiplier(cfg)
        for leg in case["legs"]:
            sk=leg["strike"]
            if (leg["exp"] not in ("near","next") and not allow_selected) or sk["mode"] not in modes:
                raise ValueError("Unsupported basket expiry or strike selection")
            if sk["mode"] in ("prem","delta"):
                basket_search_steps(sk.get("search_steps",45))
                target=sk["prem"] if sk["mode"]=="prem" else sk["delta"]
                if not math.isfinite(target) or target<=0 or (sk["mode"]=="delta" and target>1):
                    raise ValueError("Invalid basket dynamic strike target")
            if sk["mode"]=="offset":
                offsets.add((leg["opt"],int(sk["off"]),expiry_role(leg)))
    return sorted(offsets)


def bound_basket_selected(st):
    dates=sorted({lg["expiry_date"] for c in st["cases"] if c["on"] for lg in c["legs"] if lg["exp"]=="selected"})
    if len(dates)>2:raise ValueError("Paper selected expiry limit exceeded")
    return dates


def bound_basket_fixed(st):
    """Exact absolute contracts needed by authenticated Paper (not Live)."""
    return sorted({(leg["opt"],float(leg["strike"]["fixed"]),expiry_role(leg))
                   for case in st["cases"] if case["on"] for leg in case["legs"]
                   if leg["strike"]["mode"]=="fixed"})


def bound_basket_dynamic(st):
    """Only call after bound_basket_offsets has validated the strategy."""
    windows={(leg["opt"],basket_search_steps(leg["strike"].get("search_steps",45)),expiry_role(leg))
                   for case in st["cases"] if case["on"]
                   for leg in case["legs"] if leg["strike"]["mode"] in ("prem","delta")}
    for case in st["cases"]:
        if not case["on"] or len(case["legs"])<2:continue
        bk=case["basket"]
        if bk.get("adjust") or bk.get("auto_hedge"):
            for leg in case["legs"]:
                if leg["action"]=="SELL":
                    windows.add((leg["opt"],basket_search_steps(bk.get("adjust_search_steps",5)),expiry_role(leg)))
    return sorted(windows)


def _paper_start(payload, *, trusted=None, library_owner=None):
    if PAPER["thread"] is not None and PAPER["thread"].is_alive():
        raise ValueError("একটি পেপার সেশন চলছে — আগে থামান")
    uid = trusted["owner"] if trusted is not None else library_owner
    if uid is None:
        raise ValueError("Saved Strategy Library selection required")
    mode = payload.get("mode", "replay")
    if mode not in ("replay", "live"):
        raise ValueError("Unknown paper feed mode")
    active=[(key,slot) for key,slot in REPLAY_SLOTS.items() if slot["thread"] and slot["thread"].is_alive()]
    own=[slot for key,slot in active if key[0]==uid]
    if len(active)>=16 or len(own)>=4:
        raise ValueError("Paper session limit reached (4 per user, 16 per service)")
    # Bound PostgreSQL runs share complete private-session candles. Legacy
    # live polling still has its original one-run restriction.
    if mode=="live" and trusted is None and any(slot["sess"]["mode"]=="live" for slot in own):
        raise ValueError("Only one legacy live-data paper session per owner is supported")
    provider = paper_provider(payload.get("feed")) if mode == "live" else None
    if trusted is None:
        st=norm_settings(payload["settings"])
    else:
        global BASE_TF
        with RUN_LOCK:
            previous_base=BASE_TF
            try:
                BASE_TF=1
                st=norm_settings(payload["settings"])
            finally:
                BASE_TF=previous_base
    if st["general"].get("secondary_index"):
        raise ValueError("Secondary-index conditions are historical saved setup research only; Paper/Live unavailable")
    if st["general"].get("chart") == "prem":
        raise ValueError("পেপার ট্রেড এখন শুধু স্পট-সিগন্যাল মোডে চলে (প্রিমিয়াম-চার্ট মোডে নয়)")
    if trusted is not None:
        bound_basket_offsets(st,allow_fixed=True,allow_selected=True)
        bound_basket_selected(st)
    elif mode=="live" and (bound_basket_fixed(st) or any(lg["exp"]!="near" for c in st["cases"] if c["on"] for lg in c["legs"])):
        raise ValueError("Fixed strike/explicit expiry market-data Paper requires authenticated PostgreSQL Trading workspace")
    elif any(c["on"] and len(c["legs"]) > 1 for c in st["cases"]):
        raise ValueError("Multi-leg market-data Paper requires the authenticated PostgreSQL Trading workspace")
    D = trusted["dataset"] if trusted is not None else DATA["D"]
    pf = {}
    if trusted is None:
        try:
            pf = STORE.get_profile_secret(uid)["prefs"]
        except Exception:
            pass
    if not payload.get("kill_loss") and pf.get("daily_kill_switch"):
        payload["kill_loss"] = pf["daily_kill_switch"]
    if not payload.get("kill_feed") and pf.get("feed_fail_stop"):
        payload["kill_feed"] = pf["feed_fail_stop"]
    sid = str(uuid.uuid4()) if trusted is not None else dt.datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(4)
    sess = {"id": sid, "name": payload.get("name") or ("Paper " + sid), "mode": mode, "inst": trusted["instrument"] if trusted is not None else (DATA.get("src") or {}).get("inst", ""),
            "started": dt.datetime.now().isoformat(timespec="seconds"), "status": "running", "msg": "",
            "settings": st, "capital": st["general"]["capital"], "closed": [], "events": [], "today": [], "open": None,
            "now": 0, "day": "", "days_done": 0, "n_days": 0,
            "from": payload.get("from") or day_str(int(D.du[-1])), "to": payload.get("to") or day_str(int(D.du[-1])),
            "step": int(payload.get("step") or st["general"]["tf"]), "delay": float(payload.get("delay") or 0),
            "feed": provider, "band": int(payload.get("band") or 3),
            "kill_loss": float(payload.get("kill_loss") or 0), "kill_feed": int(payload.get("kill_feed") or 0),
            "_uid": uid, "_tg": {"token": (payload.get("tg_token") or "").strip(), "chat": (payload.get("tg_chat") or "").strip()}}
    sess["paper_model_revision"]=PAPER_MODEL_REVISION
    if trusted is not None:
        revision=hashlib.sha256(json.dumps(st,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        sess.update(execution_mode="paper",strategy_id=trusted["strategy_id"],strategy_revision=revision,
                    band=payload["band"],live_orders_enabled=False,execution_eligible=False,
                    _bound_feed=trusted["feed"],_checkpoint_store=trusted["store"],
                    _route_binding={"authority":"postgresql","provider":"groww","owner":uid,
                                    "instrument":sess["inst"],"route":trusted["route"]})
    if trusted is None:
        sess.update(execution_mode="paper", strategy_id=payload["strategy_id"],
                    saved_strategy_revision=payload["snapshot_hash"],
                    saved_strategy_snapshot=copy.deepcopy(payload["settings"]),
                    strategy_revision=hashlib.sha256(json.dumps(st, sort_keys=True,
                        separators=(",", ":"), allow_nan=False).encode()).hexdigest(),
                    live_orders_enabled=False, execution_eligible=False)
    if mode == "live":
        sess["feed_binding"] = paper_feed_binding(sess)
    if payload.get("_test_clock"):
        sess["_clock"], sess["_sleep"] = payload["_test_clock"], payload["_test_sleep"]
    if paper_gap_filter_revision_required(st):
        sess["gap_filter_revision"]=PAPER_GAP_FILTER_REVISION
    if paper_fresh_entry_revision_required(st):
        sess["fresh_entry_revision"]=PAPER_FRESH_ENTRY_REVISION
    if trusted is not None or REPLAY_STORE is not None:
        if mode == "live":
            started_minute=(sess.get("_clock") or ist_now)()[0]
            sess["feed_day"] = started_minute // 1440
            if trusted is not None:sess["execution_started_minute"]=int(started_minute)
        sess["replay_data_sha256"] = replay_dataset_digest(D)
        # Completed runs already reside in the durable session archive.
        for key,slot in list(REPLAY_SLOTS.items()):
            if key[0]==uid and (not slot["thread"] or not slot["thread"].is_alive()):
                REPLAY_SLOTS.pop(key)
        launch_replay(sess, D)
        return sid
    PAPER["stop"] = False
    PAPER["sess"] = sess

    def work():
        try:
            if mode == "replay":
                paper_replay(sess)
            else:
                paper_live(sess)
            if sess["status"] == "running":
                sess["status"] = "stopped" if PAPER["stop"] else "done"
        except Exception as e:
            traceback.print_exc()
            sess["status"] = "error"
            sess["msg"] = "%s: %s" % (type(e).__name__, e)
        finally:
            paper_save(sess)
    th = threading.Thread(target=work, daemon=True)
    PAPER["thread"] = th
    th.start()
    return sid


def owner_paper_slots(owner):
    return [(key[1],slot) for key,slot in REPLAY_SLOTS.items() if key[0]==owner]


def paper_status(session_id=None):
    owner = get_current_user()
    with PAPER_CONTROL:
        slots=owner_paper_slots(owner)
        summaries=[{"id":sid,"name":slot["sess"].get("name",sid),"mode":slot["sess"].get("mode"),
                    "status":slot["sess"].get("status"),"running":bool(slot["thread"] and slot["thread"].is_alive())}
                   for sid,slot in slots if slot["sess"]]
        slot=dict(slots).get(session_id) if session_id is not None else (slots[-1][1] if slots else PAPER)
        if slot is None and not slots and PAPER["sess"] and PAPER["sess"].get("id")==session_id:
            slot=PAPER
        if slot is None:return {"sess":None,"sessions":summaries}
        sess=slot["sess"]
        if not sess or sess.get("_uid")!=owner:
            return {"sess":None,**({"sessions":summaries} if summaries else {})}
    with PLOCK:
        out = {k: v for k, v in sess.items() if not k.startswith("_") and k not in ("settings", "closed")}
        closed = list(sess["closed"])
        today = list(sess.get("today", []))
        today_closed = [t for t in today if not t["open"]]
        open_trades = [t for t in today if t["open"]]
        open_coverage = "all_today"
        # Old exports may retain only one open summary rather than today's
        # complete ledger. Show what was saved, never invent other positions.
        if not today and isinstance(sess.get("open"), dict):
            open_trades = [sess["open"]]
            open_coverage = "legacy_single"
    allc = closed + today_closed
    cap = sess.get("capital") or (sess.get("settings") or {}).get("general", {}).get("capital", 0)
    out["stats"] = calc_stats(allc, cap)
    out["trades"] = allc
    out["equity"] = [round(x, 2) for x in np.cumsum([t["net"] for t in allc]).tolist()] if allc else []
    out["open_trades"] = open_trades
    out["open_trade_coverage"] = open_coverage
    # Compatibility only: older consumers still receive the first open row.
    # The complete current total is always derived from all modeled trades.
    out["open"] = open_trades[0] if open_trades else None
    out["closed_trade_pnl"] = float(sum(t["net"] for t in allc))
    out["open_trade_mtm"] = float(sum(t["net"] for t in open_trades))
    out["live_pnl"] = out["closed_trade_pnl"] + out["open_trade_mtm"]
    out["running"] = bool(slot["thread"] is not None and slot["thread"].is_alive())
    return {"sess": out,"sessions":summaries}


def paper_control(action, session_id=None):
    with PAPER_CONTROL:
        owner = get_current_user()
        slots=owner_paper_slots(owner)
        if action=="load" and (slots or globals().get("REPLAY_STORE") is not None):
            loaded=STORE.get_session(owner,session_id)
            if not loaded:return {"error":"সেশন নেই"},404
            key=(owner,session_id)
            if key in REPLAY_SLOTS and REPLAY_SLOTS[key]["thread"] and REPLAY_SLOTS[key]["thread"].is_alive():
                return {"error":"আগে চলমান সেশন থামান"},400
            for other,existing in list(REPLAY_SLOTS.items()):
                if other[0]==owner and (not existing["thread"] or not existing["thread"].is_alive()):
                    REPLAY_SLOTS.pop(other)
            REPLAY_SLOTS[key]={"sess":{"today":[],"open":None,**loaded,"_uid":owner},"thread":None,"stop":False}
            return {"ok":True},200
        if action!="load" and session_id is not None:
            slot=dict(slots).get(session_id)
            if slot is None:
                if slots or not PAPER["sess"] or PAPER["sess"].get("id")!=session_id:
                    return {"error":"সেশন নেই"},404
                slot=PAPER
        elif len(slots)>1:
            return {"error":"Select the exact paper session"},400
        else:
            slot=slots[0][1] if slots else PAPER
        session = slot["sess"]
        running = slot["thread"] is not None and slot["thread"].is_alive()
        if action == "load":
            loaded = STORE.get_session(owner, session_id)
            if not loaded:
                return {"error": "সেশন নেই"}, 404
            if running:
                return {"error": "আগে চলমান সেশন থামান"}, 400
            slot["sess"] = {"today": [], "open": None, **loaded, "_uid": owner}
        elif session and session.get("_uid") != owner:
            return {"error": "সেশন নেই"}, 404
        elif action == "stop":
            if running and session and "_wake" in session:
                # Commit cancellation independently of an in-flight tick.
                replay_store_for(session).cancel(owner,session["id"])
            slot["stop"] = True
            if running and session and "_wake" in session:
                session["_wake"].set()
        elif action == "reset" and not running:
            if session and (owner,session["id"]) in REPLAY_SLOTS:
                REPLAY_SLOTS.pop((owner,session["id"]))
            else:
                slot["sess"] = None
        else:
            return {"error": "আগে থামান"}, 400
        return {"ok": True}, 200


def paper_list():
    if STORE is not None:
        return {"list": STORE.list_sessions(get_current_user())}
    res = []
    for fn in sorted(glob.glob(os.path.join(paper_dir(), "*.json")))[-30:]:
        try:
            with open(fn, encoding="utf-8") as f:
                s = json.load(f)
            res.append({"id": s["id"], "name": s.get("name"), "mode": s.get("mode"), "from": s.get("from"), "to": s.get("to"),
                        "n": len(s.get("closed", [])), "net": float(sum(t["net"] for t in s.get("closed", []))), "status": s.get("status")})
        except Exception:
            pass
    return {"list": res[::-1]}

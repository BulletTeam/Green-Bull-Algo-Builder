# =====================================================================
#  একটি ট্রেডের চার্ট ডেটা (স্পট + প্রিমিয়াম)
# =====================================================================

PRICE_OVERLAY = {"ma1", "ma2", "ma3", "st1", "st2", "vwap", "bbup", "bbmid", "bblow", "donhi", "donlo", "orbh", "orbl",
                 "orbm", "dayo", "dayh", "dayl", "pdh", "pdl", "pdc", "pivp", "r1", "r2", "r3", "s1", "s2", "s3",
                 "cprt", "cprb", "swh", "swl"}
PLAIN_PRICE = {"close", "open", "high", "low", "hl2", "hlc3", "ohlc4"}


def spot_reference_marks(D,B,d,i0,i1,te,tx,G,body,PMC):
    # A modeled premium entry is a different event from the spot signal
    # candle that generated it. Use the actual model index for spot-signal
    # entries; other lanes retain only an exact completed spot context.
    # Never attach a fabricated spot fill or clamp to a neighboring candle.
    spot_marks = []
    spot_reference_evidence = {"entry":"unavailable","exit":"unavailable"}
    def complete(k):
        return i0 <= k < i1 and bool(B.coverage_complete[k]) and B.anchor_t[k] == B.t[k]
    def spot_mark(k,kind,event,reference):
        if not complete(k):
            return
        spot_marks.append(dict(t=int(B.t[k])*60,p=float(B.c[k]),k=kind,
            event_t=int(event)*60,source_end=int(B.anchor_end[k])*60,reference=reference))
        spot_reference_evidence["entry" if kind=="in" else "exit"]=reference
    basket_context = body.get("spot_context_only") is True or body.get("basket_leg") is True or ("act" in body and "opt" in body)
    if not PMC and not basket_context:
        k=body.get("ib")
        recorded=body.get("spot")
        if (type(k) is int and complete(k) and B.e[k]+int(G["delay"])*int(getattr(D,"base",BASE_TF))==te and
                B.anchor_end[k]<=te and isinstance(recorded,(int,float)) and math.isfinite(recorded) and
                round(float(B.c[k]),2)==float(recorded)):
            spot_mark(k,"in",te,"signal_close")
    else:
        # Premium-signal and basket/adjustment entries do not prove a
        # spot-signal decision for this leg. A source close is context only.
        day_open=d*1440+OPEN_MIN
        expected_end=day_open+((te-day_open)//int(G["tf"]))*int(G["tf"])
        candidates=np.flatnonzero(B.anchor_end[i0:i1]==expected_end)
        if len(candidates)==1:
            spot_mark(i0+int(candidates[0]),"in",te,"entry_context_close")
    kx=i0+int(np.searchsorted(B.anchor_t[i0:i1],tx,side="right"))-1
    if complete(kx) and B.anchor_t[kx]<=tx<B.anchor_end[kx]:
        spot_mark(kx,"out",tx,"exit_context_close")
    return spot_marks,spot_reference_evidence


def chart_data(D, raw, body):
    st = norm_settings(raw, source_interval=getattr(D,"base",BASE_TF))
    G = st["general"]
    S, B = compute_sources(D, G["tf"], st["ind"])
    d = day_int(body["date"])
    i0 = int(np.searchsorted(B.day, d, "left"))
    i1 = int(np.searchsorted(B.day, d, "right"))
    if i1 <= i0:
        raise ValueError("এই দিনের স্পট ডেটা নেই")
    labels = {x[0]: x[1] for x in SOURCES}
    cs = None
    requested_index, requested_name = body.get("case_index"), body.get("case")
    matched = ([i for i,c in enumerate(st["cases"]) if c["name"] == requested_name]
               if isinstance(requested_name,str) and requested_name.strip() else [])
    case_evidence = dict(state="unavailable", reason="recorded case identity ambiguous or unmatched")
    # Name is a user-editable label, not unique case identity. An explicitly
    # recorded engine index must match the immutable settings and exact name.
    if requested_index is not None:
        if type(requested_index) is int and requested_index in matched and st["cases"][requested_index]["on"]:
            cs = st["cases"][requested_index]
            case_evidence = dict(state="exact_case_index",case_index=requested_index,case_name=requested_name)
    elif len(matched)==1 and st["cases"][matched[0]]["on"]:
        cs = st["cases"][matched[0]]
        case_evidence = dict(state="unique_legacy_name",case_index=matched[0],case_name=requested_name)
    # Preserve candles and actual recorded trade markers even when case
    # identity cannot be established. Never show another case's indicators.
    cases = [cs] if cs else []
    ids, hl = [], {}
    for c in cases:
        for part in ("entry", "exit"):
            for sl_ in c[part]:
                if not sl_["on"]:
                    continue
                for side in ("left", "right"):
                    for v in slot_source_names(sl_,side):
                        if v in S and v not in PLAIN_PRICE and v not in ids:
                            ids.append(v)
                if (not condition_has_formula(sl_) and sl_["r"] == "number" and
                        sl_["l"] not in PRICE_OVERLAY and sl_["l"] not in PLAIN_PRICE):
                    hl.setdefault(sl_["l"], [])
                    if float(sl_["num"]) not in hl[sl_["l"]]:
                        hl[sl_["l"]].append(float(sl_["num"]))
    PMC = G.get("chart") == "prem"
    pov, ppan = [], []
    if PMC:
        sd_ = body["side"].split()
        ct_ = D.opt.get((day_int(body["expiry"]), sd_[1], float(sd_[2])))
        if ct_ is not None:
            V = contract_view(D, ct_)
            S2, B2 = compute_sources(V, G["tf"], st["ind"])
            j0 = int(np.searchsorted(B2.day, d, "left"))
            j1 = int(np.searchsorted(B2.day, d, "right"))
            T2 = B2.t[j0:j1] * 60

            def series2(arr):
                a = arr[j0:j1]
                return [dict(t=int(T2[k]), v=float(a[k])) for k in range(len(a)) if np.isfinite(a[k])]
            pov = [dict(id=v, name=labels.get(v, v), data=series2(S2[v])) for v in ids if v in PRICE_OVERLAY]
            ppan = [dict(id=v, name=labels.get(v, v), data=series2(S2[v]), hl=hl.get(v, []))
                    for v in ids if v not in PRICE_OVERLAY][:4]
            V._cache.clear()
    T = B.t[i0:i1] * 60
    spot = [dict(t=int(T[k]), o=float(B.o[i0 + k]), h=float(B.h[i0 + k]), l=float(B.l[i0 + k]), c=float(B.c[i0 + k]))
            for k in range(i1 - i0)]

    def series(arr):
        a = arr[i0:i1]
        return [dict(t=int(T[k]), v=float(a[k])) for k in range(len(a)) if np.isfinite(a[k])]
    overlays = [dict(id=v, name=labels.get(v, v), data=series(S[v])) for v in ids if v in PRICE_OVERLAY]
    panes = [dict(id=v, name=labels.get(v, v), data=series(S[v]), hl=hl.get(v, []))
             for v in ids if v not in PRICE_OVERLAY][:4]
    if PMC:
        overlays, panes = [], []
    # প্রিমিয়াম
    side = body["side"].split()
    typ, stk = side[1], float(side[2])
    ex = day_int(body["expiry"])
    ct = D.opt.get((ex, typ, stk))
    prem, lines = [], []
    basket_leg = body.get("basket_leg") is True or ("act" in body and "opt" in body)
    level_evidence = "unavailable" if basket_leg else "single_case_model"
    te = d * 1440 + hm(body["in"])
    tx = d * 1440 + hm(body["out"])
    if ct is not None:
        m = (ct[0] >= d * 1440) & (ct[0] < (d + 1) * 1440)
        idx = np.flatnonzero(m)
        prem = [dict(t=int(ct[0][k]) * 60, o=float(ct[1][k]), h=float(ct[2][k]), l=float(ct[3][k]), c=float(ct[4][k])) for k in idx]
        j = np.flatnonzero(ct[0] == te)
        if len(j) and cs and not basket_leg:
            raw_e = float(ct[1][j[0]])
            sd = 1 if cs["action"] == "BUY" else -1
            sm, sv = cs["sl"]["mode"], float(cs["sl"]["val"])
            tm, tv = cs["tp"]["mode"], float(cs["tp"]["val"])
            slv = tpv = None
            if sm == "pct":
                slv = raw_e * (1 - sd * sv / 100)
            elif sm == "pts":
                slv = raw_e - sd * sv
            if tm == "pct":
                tpv = raw_e * (1 + sd * tv / 100)
            elif tm == "pts":
                tpv = raw_e + sd * tv
            elif tm == "rr" and slv is not None:
                tpv = raw_e + sd * tv * abs(raw_e - slv)
            lines.append(dict(v=raw_e, name="এন্ট্রি", color="#4f9cff"))
            if slv is not None:
                lines.append(dict(v=slv, name="SL", color="#ff6161"))
            tgc = cs.get("tg", {})
            if tgc.get("on") and G["lots"] >= 2:
                u_ = tgc.get("unit", "pct")

                def tgp(v_):
                    if u_ == "pct":
                        return raw_e * (1 + sd * v_ / 100)
                    if u_ == "pts":
                        return raw_e + sd * v_
                    return raw_e + sd * v_ * abs(raw_e - slv) if slv is not None else None
                p1 = tgp(float(tgc["t1"]["val"]))
                if p1 is not None:
                    lines.append(dict(v=p1, name="T1", color="#f5c542"))
                if tgc["t2"].get("on"):
                    p2 = tgp(float(tgc["t2"]["val"]))
                    if p2 is not None:
                        lines.append(dict(v=p2, name="T2", color="#f59e42"))
            if tpv is not None:
                lines.append(dict(v=tpv, name="টার্গেট", color="#2ecc71"))
    if basket_leg and ct is not None:
        # Basket SL/TP/partial levels are the actual immutable modeled leg
        # plan, independent of the parent case direction or current defaults.
        # The previous report schema did not record them: do not guess them.
        receipt = body.get("chart_levels")
        def price(value):
            return (type(value) in (int,float) and math.isfinite(value) and value > 0)
        if isinstance(receipt,dict) and set(receipt) == {"raw_entry","initial_sl","target","partial_targets"}:
            raw_e, slv, tpv = receipt["raw_entry"],receipt["initial_sl"],receipt["target"]
            targets = receipt["partial_targets"]
            valid = (price(raw_e) and len(j) == 1 and raw_e == float(ct[1][j[0]]) and
                     (slv is None or price(slv)) and (tpv is None or price(tpv)) and
                     isinstance(targets,list) and len(targets) <= 2 and
                     all(isinstance(t,dict) and set(t) == {"price","lots","tag"} and price(t["price"]) and
                         type(t["lots"]) is int and t["lots"] > 0 and t["tag"] in ("T1","T2") for t in targets) and
                     len({t["tag"] for t in targets}) == len(targets))
            if valid:
                lines.append(dict(v=raw_e,name="এন্ট্রি",color="#4f9cff"))
                if slv is not None:
                    lines.append(dict(v=slv,name="SL",color="#ff6161"))
                if tpv is not None:
                    lines.append(dict(v=tpv,name="টার্গেট",color="#2ecc71"))
                for target in targets:
                    lines.append(dict(v=target["price"],name=target["tag"],
                        color="#f5c542" if target["tag"]=="T1" else "#f59e42"))
                level_evidence = "recorded_basket_initial_plan"
    # স্পটে মার্কার: যে বারে সিগন্যাল শেষ / যে বারে এক্সিট
    spot_marks,spot_reference_evidence=spot_reference_marks(D,B,d,i0,i1,te,tx,G,body,PMC)
    marks = {"spot": spot_marks,"spot_reference_evidence":spot_reference_evidence,
             "prem": [dict(t=te * 60, p=float(body.get("entry", 0)), k="in"), dict(t=tx * 60, p=float(body.get("exit", 0)), k="out")]}
    for lg in (body.get("legs") or [])[:-1]:       # শেষ লেগ = মূল এক্সিট; বাকিগুলো আংশিক বুকিং
        try:
            marks["prem"].append(dict(t=(d * 1440 + hm(lg["t"])) * 60, p=float(lg["px"]), k="part", q=int(lg["q"]), why=lg["why"]))
        except (KeyError, ValueError, TypeError):
            pass
    marks["slh"] = [dict(t=(d * 1440 + hm(a)) * 60, p=float(b)) for a, b in (body.get("slh") or []) if isinstance(a, str)]
    if body.get("sl0") is not None:
        marks["sl0"] = float(body["sl0"])
    # --- ভলিউম, FVG বক্স, মাল্টি-ডে প্রেক্ষাপট ---
    # Retain zero even on an entirely zero-volume session. An incomplete
    # bucket, unknown count, or count unsafe in a JSON/JS number is not zero.
    vol = []
    for k in range(i1 - i0):
        j = i0 + k
        value = B.v[j]
        observed = (bool(B.coverage_complete[j]) and np.isfinite(value) and
                    0 <= value < 2**53 and value == int(value))
        vol.append(dict(t=int(T[k]), v=int(value) if observed else None,
                        up=bool(B.c[j] >= B.o[j])))
    fvg = []
    for k in range(2, i1 - i0):
        a_, b_, c_ = i0 + k - 2, i0 + k - 1, i0 + k
        if B.l[c_] > B.h[a_]:
            lo_, hi_, kind = B.h[a_], B.l[c_], "bull"
        elif B.h[c_] < B.l[a_]:
            lo_, hi_, kind = B.h[c_], B.l[a_], "bear"
        else:
            continue
        end = i1 - i0 - 1
        for m_ in range(k + 1, i1 - i0):           # গ্যাপ ভরাট হলে বক্স সেখানেই শেষ
            if (kind == "bull" and B.l[i0 + m_] <= lo_) or (kind == "bear" and B.h[i0 + m_] >= hi_):
                end = m_
                break
        if (hi_ - lo_) / max(B.c[c_], 1e-9) * 100 >= 0.05:
            fvg.append(dict(a=int(T[k - 2]), b=int(T[end]), lo=float(lo_), hi=float(hi_), k=kind))
    ctx = []
    days_prev = [x for x in np.unique(B.day[:i0])][-2:] if i0 > 0 else []
    for dd_ in days_prev:
        p0 = int(np.searchsorted(B.day, dd_, "left")); p1 = int(np.searchsorted(B.day, dd_, "right"))
        ctx.append(dict(date=day_str(int(dd_)), bars=[[float(B.o[q]), float(B.h[q]), float(B.l[q]), float(B.c[q])] for q in range(p0, p1)]))
    ctx.append(dict(date=day_str(d), bars=[[float(B.o[q]), float(B.h[q]), float(B.l[q]), float(B.c[q])] for q in range(i0, i1)], today=True))
    pd_ = ctx[-2]["bars"] if len(ctx) >= 2 else None
    pdh = max(b_[1] for b_ in pd_) if pd_ else None
    pdl = min(b_[2] for b_ in pd_) if pd_ else None
    return {"spot": spot, "overlays": overlays, "panes": panes, "prem": prem, "lines": lines, "level_evidence": level_evidence, "marks": marks,
            "vol": vol, "volume_evidence_version": 1, "fvg": fvg[-12:], "ctx": ctx, "pdh": pdh, "pdl": pdl,
            "pov": pov, "ppan": ppan, "pmode": PMC,
            "tf": int(G["tf"]), "base": getattr(D, "base", BASE_TF), "open": OPEN_MIN * 60 + d * 86400, "case_evidence": case_evidence}


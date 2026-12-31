# =====================================================================
#  হাইব্রিড LLM কো-পাইলট (ঐচ্ছিক)। LLM কোনো গণিত করে না — শুধু (ক) আইডিয়া → Case JSON, (খ) ফলাফলের ভাষ্য।
#  সব সংখ্যা ও যাচাই আমাদের ইঞ্জিনেই হয়; কী না থাকলে এই অংশ নিষ্ক্রিয়।
# =====================================================================
LLM_MODEL = "claude-sonnet-5-5"


LLM_OPTS = {"model": None, "json": False}
GEMINI_DEFAULT = "gemini-3.5-flash-lite"


def llm_key(given=None):
    if given:
        return str(given).strip()
    try:
        if STORE is not None:
            L = STORE.get_profile_secret(get_current_user())["llm"]
            pv = L.get("provider", "auto")
            k = (L.get("gemini_key") if pv == "gemini" else L.get("anthropic_key") if pv == "anthropic" else (L.get("gemini_key") or L.get("anthropic_key")))
            if k:
                return k.strip()
    except Exception:
        pass
    for pth in (os.environ.get("GEMINI_API_KEY"), os.environ.get("ANTHROPIC_API_KEY")):
        if pth:
            return pth.strip()
    try:
        d = (DATA.get("src") or {}).get("db_dir")
        if d and os.path.exists(os.path.join(d, "llm_key.txt")):
            return open(os.path.join(d, "llm_key.txt")).read().strip()
    except Exception:
        pass
    return ""


def profile_model(key):
    """প্রোফাইলের মডেল-নাম, শুধু কী-এর প্রোভাইডারের সাথে মিললে"""
    try:
        m = (STORE.get_profile_secret(get_current_user())["llm"].get("model") or "").strip()
    except Exception:
        return None
    k = (key or "")
    if (m.startswith("gemini") and k.startswith("AIza")) or (m.startswith("claude") and k.startswith("sk-ant-")):
        return m
    return None


def llm_provider(key):
    k = (key or "").strip()
    if k.startswith("AIza"):
        return "gemini"
    if k.startswith("sk-ant-"):
        return "anthropic"
    raise ValueError("API Key চেনা যায়নি — Gemini Key 'AIza' দিয়ে, Anthropic Key 'sk-ant-' দিয়ে শুরু হয়")


def _llm_merge(messages):
    """ধারাবাহিক একই-রোলের বার্তা জুড়ে দেয়; শুধু user/assistant, খালি বাদ"""
    out = []
    for m in messages or []:
        role = "assistant" if m.get("role") in ("assistant", "model") else "user"
        txt = str(m.get("content", "")).strip()
        if not txt:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + txt
        else:
            out.append({"role": role, "content": txt})
    if not out or out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": "(কথোপকথন শুরু)"})
    return out


def _llm_request(prov, system, messages, key, max_tokens, json_mode, model):
    """(url, headers, body) — শুধু আর্গুমেন্ট থেকে; কোনো গ্লোবাল স্টেট নয় (থ্রেড-নিরাপদ)"""
    msgs = _llm_merge(messages)
    if prov == "gemini":
        model = model or GEMINI_DEFAULT
        gc = {"maxOutputTokens": int(max_tokens)}
        if json_mode:
            gc["responseMimeType"] = "application/json"
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in msgs],
                "generationConfig": gc}
        return ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                {"x-goog-api-key": key, "content-type": "application/json"}, body)
    body = {"model": model or LLM_MODEL, "max_tokens": int(max_tokens), "system": system, "messages": msgs}
    return ("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, body)


def llm_chat(system, messages, key, max_tokens=1600, json_mode=False, model=None):
    """বহু-বার্তার কথোপকথন (Gemini contents / Anthropic messages)। json_mode ও model আর্গুমেন্টে — গ্লোবাল LLM_OPTS["json"] নয়।"""
    import requests
    prov = llm_provider(key)
    mdl = (model or LLM_OPTS.get("model") or "").strip() or None
    url, hdr, body = _llm_request(prov, system, messages, key, max_tokens, json_mode, mdl)
    r = requests.post(url, headers=hdr, json=body, timeout=60)
    if r.status_code != 200:
        raise ValueError("%s ত্রুটি %d: %s" % ("Gemini" if prov == "gemini" else "Anthropic", r.status_code, r.text[:160]))
    j = r.json()
    if prov == "gemini":
        parts = (((j.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
        txt = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not txt:
            raise ValueError("Gemini খালি উত্তর দিয়েছে")
        return txt
    return "".join(b.get("text", "") for b in j.get("content", []))


def llm_call(system, user, key, max_tokens=1600):
    """একক-বার্তা মোড়ক (পুরোনো কলারদের জন্য)"""
    return llm_chat(system, [{"role": "user", "content": user}], key, max_tokens, json_mode=bool(LLM_OPTS.get("json")))


def _extract_json(txt):
    i = txt.find("{")
    if i < 0:
        raise ValueError("LLM JSON ফেরত দেয়নি")
    depth = 0
    for k in range(i, len(txt)):
        if txt[k] == "{":
            depth += 1
        elif txt[k] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(txt[i:k + 1])
    raise ValueError("LLM-এর JSON অসম্পূর্ণ")


_BK_KEYS = ("mtm_sl", "mtm_tp", "on_leg_sl", "reentry", "lock_at", "lock_to", "trail_step", "trail_lock", "adjust", "adj_ratio", "adj_delta", "adj_max", "auto_hedge", "hedge_prem")


def _json_caller(caller, system, text, key):
    """কাস্টম caller (পরীক্ষা) থাকলে সেটি; নইলে json_mode-সহ llm_chat"""
    if caller is not None:
        return caller(system, text, key)
    return llm_chat(system, [{"role": "user", "content": text}], key, json_mode=True)


def copilot_idea(text, key, caller=None):
    """ট্রেডিং-আইডিয়া → একক বা মাল্টি-লেগ Case। LLM শুধু কাঠামো দেয়; প্রতিটি ক্ষেত্র whitelist ও norm_settings-এ যাচাই।"""
    src = ", ".join(sorted(SRC_IDS - SECONDARY_SOURCE_IDS - {"number"}))
    ops = ", ".join(o[0] for o in OPS)
    system = ("তুমি Green Bull Algo Builder-এর জন্য ট্রেডিং-আইডিয়াকে সেটিংস JSON-এ রূপান্তর করো। শুধু একটি JSON অবজেক্ট ফেরত দাও, অন্য কিছু নয়।\n"
              "একক-লেগ: {\"name\":str,\"action\":\"BUY\"|\"SELL\",\"opt\":\"CE\"|\"PE\",\"strike\":{\"mode\":\"offset\",\"off\":int}, "
              "\"entry\":[{\"l\":src,\"op\":op,\"r\":src|\"number\",\"num\":float,\"join\":\"AND\"|\"OR\"}], \"exit\":[same],"
              "\"sl\":{\"mode\":\"pct\"|\"pts\"|\"none\",\"val\":float},\"tp\":{...},\"trail\":{\"mode\":\"none\"|\"pct\",\"val\":float,\"act\":float},\"time_stop\":int}\n"
              "মাল্টি-লেগ (স্ট্র্যাঙ্গল/কন্ডর/স্প্রেড): ওপরের সাথে যোগ করো \"legs\":[{\"action\":\"BUY\"|\"SELL\",\"opt\":\"CE\"|\"PE\",\"role\":\"main\"|\"hedge\",\"exp\":\"near\"|\"next\",\"lots\":int,"
              "\"strike\":{\"mode\":\"offset\"|\"prem\"|\"delta\",\"off\":int,\"prem\":float,\"delta\":float},\"sl\":{\"mode\":\"pct\"|\"none\",\"val\":float},\"tp\":{...}}], "
              "\"basket\":{\"mtm_sl\":float,\"mtm_tp\":float,\"on_leg_sl\":\"none\"|\"cost\"|\"exit_all\",\"reentry\":int,\"lock_at\":float,\"lock_to\":float,\"adjust\":bool,\"auto_hedge\":bool}, "
              "\"trigger\":\"cond\"|\"time\"|\"both\",\"entry_time\":\"HH:MM\",\"tg\":{\"on\":bool,\"t1\":{\"val\":float,\"qty\":float},\"t2\":{\"on\":bool,\"val\":float,\"qty\":float}}\n"
              "অনুমোদিত src: %s\nঅনুমোদিত op: %s\nঅজানা কিছু বানাবে না; আইডিয়া বোঝা না গেলে {\"error\":\"কারণ\"} দাও। কোনো গাণিতিক ফলাফল দাবি করবে না।" % (src, ops))
    out = _extract_json(_json_caller(caller, system, text, key))
    if out.get("error"):
        raise ValueError("আইডিয়া বোঝা যায়নি: %s" % out["error"])
    c = default_case(1)
    for k in ("name", "action", "opt"):
        if out.get(k):
            c[k] = out[k]
    if isinstance(out.get("strike"), dict) and out["strike"].get("mode") == "offset":
        c["strike"]["off"] = int(float(out["strike"].get("off", 0)))
    for part in ("entry", "exit"):
        if part in out:
            lst = []
            for x in out[part] or []:
                if x.get("l") not in SRC_IDS-SECONDARY_SOURCE_IDS or x.get("l") == "number" or x.get("op") not in {o[0] for o in OPS}:
                    raise ValueError("LLM অবৈধ শর্ত দিয়েছে: %s" % json.dumps(x, ensure_ascii=False)[:100])
                r = x.get("r", "number")
                if r in SECONDARY_SOURCE_IDS:
                    raise ValueError("Secondary-index rules require explicit historical research binding")
                if r not in SRC_IDS:
                    r = "number"
                lst.append(slot(x["l"], x["op"], r, float(x.get("num", 0) or 0), join=("OR" if str(x.get("join", "AND")).upper() == "OR" else "AND")))
            c[part] = lst
    for k in ("sl", "tp", "trail"):
        if isinstance(out.get(k), dict):
            c[k].update({a: b for a, b in out[k].items() if a in c[k]})
    if out.get("time_stop") is not None:
        c["time_stop"] = int(float(out["time_stop"]))
    raw_legs = out.get("legs")
    if isinstance(raw_legs, list) and raw_legs:
        if len(raw_legs) > 6:
            raise ValueError("LLM ৬টির বেশি লেগ দিয়েছে")
        legs = []
        for lg in raw_legs:
            if not isinstance(lg, dict):
                raise ValueError("LLM-এর লেগ অবৈধ")
            allowed = {k: v for k, v in lg.items() if k in ("action", "opt", "role", "exp", "lots", "strike", "sl", "tp", "trail", "be")}
            legs.append(allowed)
        c["legs"] = legs
        if not out.get("name"):
            c["name"] = "AI মাল্টি-লেগ"
    if isinstance(out.get("basket"), dict):
        c["basket"] = {k: v for k, v in out["basket"].items() if k in _BK_KEYS}
    if out.get("trigger") in ("cond", "time", "both"):
        c["trigger"] = out["trigger"]
    if isinstance(out.get("entry_time"), str) and hm(out["entry_time"]) is not None:
        c["entry_time"] = out["entry_time"]
    if isinstance(out.get("tg"), dict):
        tg = out["tg"]
        c["tg"]["on"] = bool(tg.get("on", True))
        for t_ in ("t1", "t2"):
            if isinstance(tg.get(t_), dict):
                c["tg"][t_].update({a: b for a, b in tg[t_].items() if a in c["tg"][t_]})
    chk = norm_settings({"cases": [c]})            # অবৈধ হলে এখানেই ValueError
    return chk["cases"][0]


def copilot_parse_constraints(text, key=None, caller=None):
    """ব্যবহারকারীর ভাষায় শর্ত → কাঠামোবদ্ধ constraints (advise_v4-এর জন্য)। কী না থাকলে/LLM ব্যর্থ হলে নিয়ম-ভিত্তিক parse_request।
    ফেরত: {constraints, source, understood[]}"""
    text = str(text or "")[:1200]
    R = parse_request(text)
    base = {"goal": R["goal"], "dd_cap_pct": R.get("dd_cap_pct"), "dd_cap_abs": R.get("dd_cap_abs"), "freeze": sorted(R["freeze"]), "disable": sorted(R["disable"]),
            "sl_max": R.get("sl_max"), "sl_min": R.get("sl_min"), "keep_trades": R.get("keep_trades")}
    if not key and caller is None:
        return {"constraints": base, "source": "rules", "understood": R["understood"], "ignored": R["ignored"]}
    system = ("তুমি ট্রেডিং-সেটিংস অপটিমাইজারের শর্ত-পার্সার। ব্যবহারকারীর অনুরোধ (বাংলা/English/Banglish) থেকে শুধু একটি JSON অবজেক্ট দাও:\n"
              "{\"goal\":\"balanced\"|\"dd\"|\"profit\"|\"win\"|\"pf\",\"dd_cap_pct\":number|null,\"dd_cap_abs\":number|null,"
              "\"freeze\":[\"sl\"|\"tp\"|\"trail\"|\"be\"|\"strike\"|\"ts\"],\"disable\":[same],\"sl_max\":number|null,\"sl_min\":number|null,\"keep_trades\":number|null}\n"
              "freeze = যেমন আছে তেমন থাকবে; disable = ব্যবহারই হবে না। অনুরোধে যা নেই তা null/খালি রাখো; অনুমান করবে না।")
    try:
        o = _extract_json(_json_caller(caller, system, text, key))
    except Exception as e:
        return {"constraints": base, "source": "rules", "understood": R["understood"], "ignored": R["ignored"], "llm_error": str(e)[:120]}
    ok = ("sl", "tp", "trail", "be", "strike", "ts")
    cons = {"goal": o.get("goal") if o.get("goal") in ("balanced", "dd", "profit", "win", "pf") else base["goal"]}
    for k in ("dd_cap_pct", "dd_cap_abs", "sl_max", "sl_min", "keep_trades"):
        try:
            v = o.get(k)
            cons[k] = float(v) if v is not None and float(v) > 0 else base.get(k)
        except (TypeError, ValueError):
            cons[k] = base.get(k)
    for k in ("freeze", "disable"):
        cons[k] = sorted({x for x in (o.get(k) or []) if x in ok} | set(base[k]))
    lines = list(R["understood"])
    if cons["goal"] != "balanced":
        lines.append("লক্ষ্য: %s" % cons["goal"])
    if cons.get("dd_cap_pct"):
        lines.append("সর্বোচ্চ ড্রডাউন %.4g%% মূলধন" % cons["dd_cap_pct"])
    return {"constraints": cons, "source": "llm", "understood": lines, "ignored": []}


def copilot_explain(payload, key, caller=None):
    caller = caller or llm_call
    system = ("তুমি একজন কোয়ান্ট-রিসার্চ সহকারী। নিচের JSON ফলাফল সহজ বাংলায় ব্যাখ্যা করো: কী ভালো, কী ঝুঁকিপূর্ণ, কোন সাজেশন বিশ্বাসযোগ্য এবং কেন। "
              "শুধু দেওয়া সংখ্যা ব্যবহার করো, নিজে কোনো গণনা বা নতুন সংখ্যা বানাবে না, ভবিষ্যৎ-প্রতিশ্রুতি দেবে না। ৮–১২ লাইনের মধ্যে রাখো।")
    return caller(system, json.dumps(payload, ensure_ascii=False)[:9000], key)




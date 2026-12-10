# =====================================================================
#  GB-QAI v4 · UnifiedGreenBullAI — একীভূত ইন্টেন্ট-রাউটার ও দ্বি-স্তর আউটপুট
#  Layer 1: রায় + বাংলা সারাংশ + এক্সিকিউশন-প্ল্যান | Layer 2: Quant X-Ray (কাঁচা সংখ্যা)
#  নিয়ম: সব সংখ্যা ইঞ্জিন থেকে; LLM (থাকলে) শুধু সারাংশের ভাষা বদলায় এবং নতুন সংখ্যা আনলে বাতিল।
#  ডেমো ডেটায় সব রায় বন্ধ (demo_blocked)। AI নিজে অর্ডার পাঠায় না: ব্যবহারকারী চাইলে শুধু অর্ডার-প্রস্তাব (propose_order) তৈরি হয়; নিশ্চিতকরণের পর বিদ্যমান পেপার-অর্ডার API চলে।
# =====================================================================
AI_LENSES = ("APP_GUIDE", "EQUITY_QUANT", "FNO_QUANT", "STRATEGY_ARCHITECT", "PORTFOLIO_MANAGER", "PSYCHOLOGY_COACH")
AI_VERDICTS = ("BUY_NOW", "SELL_NOW", "BUY_ON_PULLBACK", "HOLD", "TRAIL", "BOOK_PARTIAL", "EXIT", "AVOID", "NO_TRADE", "GUIDE", "AUDIT")

_AI_KW = {
    "APP_GUIDE": "কিভাবে কীভাবে কোথায় কোথা কি করে ম্যানুয়াল গাইড শেখাও বুঝিয়ে দেখাও খুলব খুলবো how where guide manual tutorial help kothay kivabe kibhabe kemon korbo ট্যাব tab বোতাম button",
    "EQUITY_QUANT": "স্টক শেয়ার কিনব কিনবো কিনি বিক্রি swing সুইং longterm লং এন্ট্রি টার্গেট stock share buy sell entry target equity invest বিনিয়োগ kinbo",
    "FNO_QUANT": "অপশন ফিউচার নিফটি ব্যাংকনিফটি expiry এক্সপায়ারি option options fno f&o nifty banknifty sensex straddle strangle ce pe ওপশন",
    "STRATEGY_ARCHITECT": "স্ট্র্যাটেজি কৌশল বানাও বানিয়ে ব্যাকটেস্ট ড্রডাউন অপটিমাইজ উন্নত condor কন্ডর strategy backtest drawdown optimize improve sl stoploss template iron",
    "PORTFOLIO_MANAGER": "পোর্টফোলিও হোল্ডিং রিব্যালান্স ঝুঁকি-অবদান ওভারল্যাপ portfolio holding holdings rebalance allocation overlap exposure",
    "PSYCHOLOGY_COACH": "টিল্ট রিভেঞ্জ মনস্তত্ত্ব মানসিক আবেগ ভয় লোভ হারছি লস-পরে psychology tilt revenge emotion fear greed fomo discipline বারবার",
}
_AI_TAB_LENS = {"scan": "EQUITY_QUANT", "stock": "EQUITY_QUANT", "mchart": "EQUITY_QUANT", "fund": "EQUITY_QUANT", "pf": "PORTFOLIO_MANAGER", "pfa": "PORTFOLIO_MANAGER",
                "build": "STRATEGY_ARCHITECT", "res": "STRATEGY_ARCHITECT", "tune": "STRATEGY_ARCHITECT", "ai": "STRATEGY_ARCHITECT", "paper": "PSYCHOLOGY_COACH"}
_AI_KWSET = None
_AI_VERDICT_MAP = {"BUY_NOW": "BUY_NOW", "SELL_NOW": "SELL_NOW", "BUY_ON_PULLBACK": "BUY_ON_PULLBACK", "BUY_ON_BREAKOUT": "BUY_ON_PULLBACK", "WAIT_BETTER_PRICE": "BUY_ON_PULLBACK",
                   "HOLD": "HOLD", "TRAIL": "TRAIL", "TRAIL_SL": "TRAIL", "MOVE_SL_TO_BE": "TRAIL", "BOOK_PARTIAL": "BOOK_PARTIAL", "EXIT_NOW": "EXIT", "EXIT_SL_BREACHED": "EXIT",
                   "EXIT_THESIS_BROKEN": "EXIT", "TIME_EXIT": "EXIT", "AVOID": "AVOID", "NO_TRADE": "NO_TRADE"}
_AI_VERDICT_BN = {"BUY_NOW": "এখনই এন্ট্রি-যোগ্য", "SELL_NOW": "এখনই বিক্রয়-কাঠামো এন্ট্রি-যোগ্য", "BUY_ON_PULLBACK": "পুলব্যাক/ব্রেকআউটে এন্ট্রি", "HOLD": "হোল্ড", "TRAIL": "ট্রেইল-SL সক্রিয়", "BOOK_PARTIAL": "আংশিক মুনাফা বুক",
                  "EXIT": "প্রস্থান", "AVOID": "এড়িয়ে চলুন", "NO_TRADE": "ট্রেড নয়", "GUIDE": "নির্দেশিকা", "AUDIT": "নিরীক্ষা"}


def _ai_kwset():
    global _AI_KWSET
    if _AI_KWSET is None:
        _AI_KWSET = {k: set(_mem_tokens(v)) for k, v in _AI_KW.items()}
    return _AI_KWSET


_AI_NOT_SYM = frozenset(("SL", "TG", "IV", "OI", "AI", "ATM", "ITM", "OTM", "CE", "PE", "DTE", "DD", "MTM", "FNO", "LLM", "API", "CSV", "RR", "EOD", "IVP", "VIX", "NIFTY", "BANKNIFTY",
                         "SENSEX", "FINNIFTY", "BUY", "SELL", "HOLD", "EXIT", "ETF", "IPO", "PDF", "UI", "SMC", "FVG", "TEST", "TRAIN", "DSR", "CVAR", "NSE", "BSE", "ROE", "PNL"))


def _ai_sym_from(msg):
    """সিম্বল শনাক্তকরণ: ইউনিভার্স (লোকাল ডেটাবেস থেকে লোড হওয়া) আগে; না মিললে বার্তায় বড়-হাতের টিকার-আকৃতির শব্দ।
    ভুল শনাক্ত হলেও বিশ্লেষণ ডেটা-অনুপলব্ধ ত্রুটি দেয়, কোনো রায় তৈরি হয় না।"""
    text = str(msg or "")
    syms = {s for s, _ in UNIVERSE}
    toks = re.findall(r"[A-Za-z&^.\-]{2,20}", text)
    for t in toks:
        if t.upper() in syms:
            return t.upper()
    for t in toks:
        if t.isupper() and 3 <= len(t) <= 15 and t not in _AI_NOT_SYM and t.isalpha():
            return t
    return None


def route_intent(message, ui_context=None):
    """বার্তা + UI-কনটেক্সট → লেন্স-তালিকা (একাধিক হতে পারে), সিম্বল, হরাইজন, স্টাইল।"""
    ctx = ui_context or {}
    msg = str(message or "")
    toks = set(_mem_tokens(msg))
    low = msg.lower()
    ks = _ai_kwset()
    score = {k: len(toks & v) for k, v in ks.items()}
    for k, ws in (("FNO_QUANT", ("f&o", "bank nifty", "bank-nifty")), ("EQUITY_QUANT", ("long term", "long-term", "লং টার্ম", "দীর্ঘমেয়াদ")), ("PSYCHOLOGY_COACH", ("লস হয়ে", "revenge trade"))):
        if any(w in low for w in ws):
            score[k] += 2
    sym = _ai_sym_from(msg) or (str(ctx.get("symbol") or "").upper() or None)
    explicit_sym = _ai_sym_from(msg)
    if explicit_sym:
        score["EQUITY_QUANT"] += 2
    lenses = [k for k, v in sorted(score.items(), key=lambda x: -x[1]) if v > 0]
    if "APP_GUIDE" in lenses and len(lenses) > 1 and score["APP_GUIDE"] < max(score.values()):
        lenses.remove("APP_GUIDE")                          # "কিভাবে" একা থাকলে গাইড; কোয়ান্ট-শব্দ বেশি হলে কোয়ান্ট প্রাধান্য
    if not lenses:
        lenses = [_AI_TAB_LENS.get(ctx.get("active_tab"), "APP_GUIDE")]
    horizon = "longterm" if (("long" in toks and "term" in toks) or "longterm" in toks or "লং" in toks or "দীর্ঘমেয়াদ" in low or "long-term" in low) else ("swing" if ("swing" in toks or "সুইং" in toks) else "both")
    style = "buy" if (toks & {"buy", "কিনব", "কিনবো"} and "FNO_QUANT" in lenses) else ("sell" if (toks & {"sell", "straddle", "strangle", "condor", "কন্ডর"} and "FNO_QUANT" in lenses) else "auto")
    return {"lenses": lenses[:3], "primary": lenses[0], "symbol": sym, "horizon": horizon, "style": style, "scores": {k: v for k, v in score.items() if v}}


_AI_ORDER_BUY = ("কিনে", "কিনো", "কিনুন", "কিনব", "কিনবো", "buy", "long")
_AI_ORDER_SELL = ("বিক্রি", "বেচে", "sell", "short")
_AI_ORDER_ACT = ("দাও", "দিন", "করো", "কর", "place", "order", "অর্ডার", "execute", "লাগাও", "নাও")


def parse_order_intent(message, symbol):
    """"RELIANCE ১০ শেয়ার কিনে দাও / buy 10 TCS limit 3500" → {side, qty?, otype, price?}; অর্ডার-ক্রিয়া ও সিম্বল না থাকলে None।
    শুধু স্পষ্ট নির্দেশ ধরা হয়: "কিনব নাকি?" ধরনের প্রশ্নে অর্ডার-প্রস্তাব হয় না।"""
    if not symbol:
        return None
    low = str(message or "").lower().translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    if "?" in low or "নাকি" in low or re.search(r"\b(?:not|never|cancel|don.t)\b",low) or "করো না" in low or "দিয়ো না" in low:
        return None
    side = "BUY" if any(w in low for w in _AI_ORDER_BUY) else ("SELL" if any(w in low for w in _AI_ORDER_SELL) else None)
    if side is None or not any(w in low for w in _AI_ORDER_ACT):
        return None
    m = re.search(r"(\d{1,8})\s*(?:টা|টি|শেয়ার|share|shares|qty|quantity)", low) or re.search(r"(?:buy|sell|কিনে|বিক্রি)\D{0,25}?(\d{1,8})", low)
    qty = int(m.group(1)) if m else None
    px = re.search(r"(?:limit|লিমিট|@)\s*(?:price|দাম)?\s*[:=]?\s*(\d+(?:\.\d+)?)", low)
    return {"side": side, "qty": qty, "otype": "LIMIT" if px else "MARKET", "price": float(px.group(1)) if px else None}


def _ai_demo_flag():
    src = DATA.get("src") or {}
    return bool(src.get("demo"))


def _ai_pick(d, *ks):
    for k in ks:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return None


def _ai_flat_plan(plan):
    """equity/F&O প্ল্যান → UI-গ্রিডের সমতল এক্সিকিউশন-প্ল্যান (নেই এমন ক্ষেত্র null)"""
    if not isinstance(plan, dict) or not plan.get("ok", True) or plan.get("entry") is None:
        return None
    def lv(x):
        if isinstance(x, dict):
            return x.get("credit_remaining") if x.get("credit_remaining") is not None else x.get("trigger")
        return x
    sl = plan.get("sl")
    if isinstance(sl, dict):
        sl = plan.get("basket_mtm_sl")
    sz = plan.get("sizing") or {}
    be = plan.get("breakeven") or {}
    tr = plan.get("trail") or {}
    ts = plan.get("time_stop_rule") or (("%s ট্রেডিং-দিন" % plan["time_stop_days"]) if plan.get("time_stop_days") else None)
    zone = plan.get("entry_zone")
    return {"entry": plan.get("entry"), "entry_zone": zone, "sl": sl, "t1": lv(plan.get("t1")), "t2": lv(plan.get("t2")), "tg": lv(plan.get("tg")) if plan.get("tg") is not None else plan.get("tg_ref"),
            "tg_rule": plan.get("tg_rule"), "be_trigger": be.get("trigger"), "be_rule": be.get("rule"), "trail_rule": tr.get("rule"), "trail_level": tr.get("trail_sl"),
            "time_stop": ts, "hold_conditions": plan.get("hold_conditions") or [], "exit_triggers": plan.get("exit_triggers") or [],
            "qty": sz.get("qty"), "lots": sz.get("lots"), "risk_amount": sz.get("risk_amount"), "position_value": sz.get("position_value"),
            "rr_t1": plan.get("rr_t1"), "rr_t2": plan.get("rr_t2"), "strategy": plan.get("strategy"), "horizon": plan.get("horizon"), "notes": plan.get("notes") or [],
            "disclaimer": plan.get("disclaimer") or AI_DISCLAIMER}


def _ai_mem_recall(uid, sym, regime, query):
    try:
        rows = STORE.search_ai_memory(uid, symbol=sym or "", regime_tag=regime or "", query=query or "", limit=4)
    except Exception:
        return []
    out = []
    for r in rows or []:
        sj = r.get("summary") if isinstance(r.get("summary"), dict) else None
        if sj is None:
            try:
                sj = json.loads(r.get("summary_json") or "{}")
            except (ValueError, TypeError):
                sj = {}
        out.append({"kind": r.get("kind"), "symbol": r.get("symbol"), "regime_tag": r.get("regime_tag"), "created_at": r.get("created_at"),
                    "text": str(sj.get("text") or sj.get("summary") or sj.get("lesson") or "")[:200], "mem_id": r.get("mem_id")})
    return out


def _ai_behavior(uid, trading):
    """আচরণগত শিল্ড: ফ্ল্যাগ হলে নোট; ক্লিন/অপর্যাপ্ত হলে None। এখানে অ্যালার্ট-লগ হয় না।"""
    try:
        p = analyze_psychology(uid, log_alert=False)
    except Exception:
        return None, None
    if p.get("status") != "ok":
        return None, p
    flagged = [k for k, v in (p.get("detectors") or {}).items() if v.get("status") == "flag"]
    if not flagged and not p.get("cooldown_active"):
        return None, p
    names = {"disposition": "ডিসপোজিশন ইফেক্ট", "revenge": "রিভেঞ্জ-ট্রেডিং", "ruin": "ঝুঁকি-সীমা লঙ্ঘন", "hero_zero": "হিরো-জিরো আচরণ", "hopping": "স্ট্র্যাটেজি-হপিং"}
    note = "আচরণগত সতর্কতা (স্কোর %s/১০০): %s শনাক্ত।" % (int(p["behavioral_score"]), ", ".join(names.get(k, k) for k in flagged))
    if p.get("cooldown_active"):
        note += " কুলডাউন সক্রিয়: নতুন এন্ট্রির আগে বিরতি নিন।"
    if p.get("coaching"):
        note += " " + str(p["coaching"][0])
    return note, p


def _ai_reg(A):
    r = A.get("regime")
    return (r.get("regime") or r.get("label")) if isinstance(r, dict) else r


def _ai_summary_equity(sym, A, dsel):
    v = A.get("verdict")
    p = (A.get("plans") or {}).get(A.get("best_horizon") or dsel) or {}
    if not p:
        return "%s: বিশ্লেষণযোগ্য প্ল্যান তৈরি হয়নি।" % sym
    lab = "সুইং" if p.get("horizon") == "swing" else "দীর্ঘমেয়াদ"
    s = "%s (%s): রায় %s। এন্ট্রি ₹%s, SL ₹%s, T1 ₹%s, T2 ₹%s" % (sym, lab, _AI_VERDICT_BN.get(_AI_VERDICT_MAP.get(p.get("verdict"), "AVOID"), p.get("verdict")), p.get("entry"), p.get("sl"), p.get("t1"), p.get("t2"))
    sz = (p.get("sizing") or {}).get("qty")
    if sz is not None:
        s += "; প্রস্তাবিত পরিমাণ %s শেয়ার" % sz
    s += "। রেজিম: %s।" % _ai_reg(A)
    return s


def _ai_summary_fno(inst, P):
    v = P.get("verdict")
    if v in ("NO_TRADE", "AVOID") or P.get("entry") is None:
        return "%s: %s। রেজিম %s।" % (inst, P.get("reason") or "বর্তমানে প্রান্তিক সুবিধা নেই", P.get("regime"))
    sz = P.get("sizing") or {}
    return "%s (%s): %s। নেট এন্ট্রি ₹%s, T1/T2 ও SL নিচের প্ল্যানে; প্রস্তাবিত %s লট। রেজিম %s, DTE %s।" % (
        inst, P.get("strategy"), "বিক্রয়-কাঠামো" if P.get("style") == "sell" else "ক্রয়-কাঠামো", P.get("entry"), sz.get("lots", "—"), P.get("regime"), P.get("dte"))


def _ai_numbers(s):
    return set(re.findall(r"\d+(?:\.\d+)?", str(s)))


def _ai_polish(summary, facts, key, caller, model=None):
    """LLM শুধু ভাষা মার্জিত করে; তথ্যে নেই এমন কোনো সংখ্যা এলে বাতিল। ফেরত: (text, used)"""
    if not key and caller is None:
        return summary, False
    system = ("তুমি পেশাদার পরিমাণগত বিশ্লেষক। নিচের সারাংশটি সংক্ষিপ্ত, নিরপেক্ষ, আর্থিক পরিভাষায় বাংলায় পুনর্লিখন করো। "
              "কোনো ইমোজি বা সম্বোধন নয়। শুধু প্রদত্ত তথ্যের সংখ্যাই ব্যবহার করো; নতুন সংখ্যা, ভবিষ্যদ্বাণী বা নিশ্চয়তা যোগ করবে না। ২–৪ বাক্য।")
    user = "সারাংশ:\n%s\n\nতথ্য:\n%s" % (summary, json.dumps(clean(facts), ensure_ascii=False)[:3500])
    try:
        txt = caller(system, user, key) if caller is not None else llm_chat(system, [{"role": "user", "content": user}], key, max_tokens=500, model=model)
    except Exception:
        return summary, False
    txt = str(txt or "").strip()
    # A presentation change cannot rearrange facts or drop warnings about unverified inputs.
    raw_numbers=lambda value:re.findall(r"[-−]?\d+(?:\.\d+)?",str(value))
    if (not txt or len(txt)>900 or raw_numbers(txt)!=raw_numbers(summary)
            or re.search(r"(?:guarantee|risk.free|place order|নিশ্চিত লাভ|ঝুঁকিমুক্ত)",txt,re.I)):
        return summary, False
    return txt, True


def _ai_blank(lens, lenses):
    return {"ok":True,"assistant_name":"GB AI","execution_eligible":False,"lens":lens,"lenses":lenses,"verdict":None,"demo_blocked":False, "summary_bn": "", "execution_plan": None, "quant_xray": {},
            "behavioral_note": None, "memory_recall": [], "ui_actions": [], "llm_used": False, "disclaimer": AI_DISCLAIMER}


def _ai_chart_input(image):
    """Validate a bounded raw PNG container without sending/storing bytes."""
    import base64,binascii,struct,zlib
    max_bytes=1536*1024
    if not isinstance(image,dict) or set(image)!={"mime","data"} or image["mime"]!="image/png":
        raise ValueError("চার্টের জন্য PNG ছবি দিন")
    encoded=image["data"]
    if not isinstance(encoded,str) or not 0<len(encoded)<=((max_bytes+2)//3)*4:
        raise ValueError("চার্ট ছবির আকার অবৈধ")
    try:
        raw=base64.b64decode(encoded,validate=True)
    except (binascii.Error,ValueError):
        raise ValueError("চার্ট ছবির ফরম্যাট অবৈধ") from None
    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or len(raw)>max_bytes:
        raise ValueError("চার্ট ছবির ফরম্যাট অবৈধ")
    p=8;dimensions=None;pixels=False;chunks=0
    while p+12<=len(raw) and chunks<512:
        n=struct.unpack_from(">I",raw,p)[0]
        kind=raw[p+4:p+8];end=p+12+n
        if end>len(raw):
            break
        payload=raw[p+8:end-4]
        if zlib.crc32(kind+payload)!=struct.unpack_from(">I",raw,end-4)[0]:
            break
        if chunks==0:
            if kind!=b"IHDR" or n!=13:break
            w,h,depth,colour,compression,filter_,interlace=struct.unpack(">IIBBBBB",payload)
            modes={0:(1,2,4,8,16),2:(8,16),3:(1,2,4,8),4:(8,16),6:(8,16)}
            if (not 32<=w<=4096 or not 32<=h<=4096 or w*h>8_000_000
                    or depth not in modes.get(colour,()) or compression!=0
                    or filter_!=0 or interlace not in (0,1)):
                raise ValueError("চার্ট ছবির মাত্রা বা ফরম্যাট অবৈধ")
            dimensions=(w,h)
        elif kind==b"IHDR":
            break
        elif kind==b"IDAT" and n:
            pixels=True
        elif kind==b"IEND":
            if n==0 and dimensions and pixels and end==len(raw):
                return {"status":"image_received_unmatched","mime":"image/png",
                        "width":dimensions[0],"height":dimensions[1],"data_verified":False,
                        "indicators":None,"annotations":[],"execution_eligible":False}
            break
        p=end;chunks+=1
    raise ValueError("চার্ট PNG অসম্পূর্ণ বা ক্ষতিগ্রস্ত")


def _ai_owner_provider(uid,body):
    """Explicit per-request opt-in; never use another profile or ambient key."""
    if body.get("allow_llm") is not True or not uid:
        return None,None
    try:
        private=STORE.get_profile_secret(uid)
        llm=private.get("llm") if isinstance(private,dict) else None
        if not isinstance(llm,dict):return None,None
        preference=llm.get("provider")
        candidates={"gemini":("gemini_key",),"anthropic":("anthropic_key",)}.get(
            preference,("gemini_key","anthropic_key"))
        key=next((llm[k].strip() for k in candidates if isinstance(llm.get(k),str) and llm[k].strip()),None)
        if not key:return None,None
        provider=llm_provider(key)
        model=llm.get("model")
        prefix="gemini" if provider=="gemini" else "claude"
        if not isinstance(model,str) or len(model)>80 or not re.fullmatch(prefix+r"[a-zA-Z0-9._-]*",model):
            model=GEMINI_DEFAULT if provider=="gemini" else LLM_MODEL
        return key,model
    except Exception:
        return None,None


class UnifiedGreenBullAI:
    """একক প্রবেশদ্বার: run(message, ui_context) → মান্ডেটরি দ্বি-স্তর JSON"""

    def __init__(self, uid=None):
        self.uid = uid or get_current_user()

    def route_intent(self, message, ui_context=None):
        return route_intent(message, ui_context)

    def _capital(self, ctx):
        try:
            c = float(ctx.get("capital") or 0)
        except (TypeError, ValueError):
            c = 0.0
        if c > 0:
            return c
        try:
            return float(((STORE.get_profile(self.uid).get("prefs") or {}).get("default_capital")) or 0) or 500000.0
        except Exception:
            return 500000.0

    def run(self,message,ui_context=None,key=None,caller=None,data_override=None,remember=True,
            model=None,chart_image=None):
        ctx=dict(ui_context) if isinstance(ui_context,dict) else {}
        if chart_image is not None:
            receipt=_ai_chart_input(chart_image)
            out=_ai_blank("CHART_VISION",["CHART_VISION"])
            out.update(verdict="GUIDE",summary_bn="চার্ট ছবি গ্রহণ করেছি। মেলা বাজার ডেটা যাচাই হয়নি, তাই ইন্ডিকেটর বা অর্ডারের রায় দিচ্ছি না।",
                       quant_xray={"chart_vision":receipt})
            return out
        message = str(message or "")[:2000]
        R = route_intent(message, ctx)
        lenses = R["lenses"]
        out = _ai_blank(R["primary"], lenses)
        tab = ctx.get("active_tab") if (ctx.get("active_tab") in AI_TABS or ctx.get("active_tab") == "ai") else None
        capital = self._capital(ctx)
        facts = {}
        summary = []
        verdicts = []
        xr = {}
        actions = []
        regime = None
        sym = R["symbol"]
        demo = False

        for lens in lenses:
            try:
                if lens == "APP_GUIDE":
                    hits = search_manual(message, tab, 3)
                    xr["manual_hits"] = [{"id": h["id"], "title": h["title_bn"], "score": h["score"]} for h in hits]
                    if hits:
                        h = hits[0]
                        summary.append("%s (%s): %s প্রধান নিয়ন্ত্রণ: %s। ধাপ: %s" % (h["title_bn"], h["title_en"], h["purpose"], "; ".join(h["key_controls"][:4]), " ".join(h["step_by_step_workflows"][:3])))
                        if h.get("common_errors_and_fixes"):
                            xr["common_errors_and_fixes"] = h["common_errors_and_fixes"]
                        actions += build_ui_actions("navigate:" + h["id"], tab)
                        verdicts.append("GUIDE")
                    else:
                        summary.append("প্রশ্নটির সাথে মেলে এমন পাতা পাওয়া যায়নি। বিষয়/পাতার নাম দিয়ে আবার জিজ্ঞাসা করুন।")
                        verdicts.append("GUIDE")
                elif lens == "EQUITY_QUANT":
                    if not sym:
                        summary.append("ইকুইটি-বিশ্লেষণের জন্য সিম্বল প্রয়োজন (যেমন RELIANCE)। স্ক্যানার বা Stock Analysis থেকে সিম্বল বাছুন।")
                        verdicts.append("GUIDE")
                        actions += build_ui_actions("navigate:scan", tab)
                        continue
                    hold = ctx.get("holding") if isinstance(ctx.get("holding"), dict) else None
                    A = analyze_equity_full(sym, R["horizon"], capital, float(ctx.get("risk_pct") or 1.0), hold, data_override)
                    if A.get("demo_blocked"):
                        demo = True
                        continue
                    if not A.get("ok"):
                        summary.append("%s: %s" % (sym, A.get("error") or "বিশ্লেষণ ব্যর্থ"))
                        continue
                    best = A.get("best_horizon") or ("swing" if R["horizon"] == "both" else R["horizon"])
                    p = (A.get("plans") or {}).get(best) or {}
                    regime = _ai_reg(A)
                    pv = (p.get("position") or {}).get("verdict") if hold else None
                    verdicts.append(_AI_VERDICT_MAP.get(pv or p.get("verdict") or A.get("verdict"), "AVOID"))
                    out["execution_plan"] = out["execution_plan"] or _ai_flat_plan(p)
                    out["execution_plans"] = {h_: _ai_flat_plan(pl) for h_, pl in (A.get("plans") or {}).items()}
                    xr["equity"] = {k: A.get(k) for k in ("scorecard", "regime", "ou", "vcp", "residual_momentum", "smc", "fundamentals", "bars", "ltp") if A.get(k) is not None}
                    summary.append(_ai_summary_equity(sym, A, best))
                    facts["equity"] = {"verdict": A.get("verdict"), "plan": out["execution_plan"], "scorecard": (A.get("scorecard") or {})}
                    actions += build_ui_actions("open_stock:" + sym, tab)
                    oi = parse_order_intent(message, sym)
                    if oi:
                        ep_ = out.get("execution_plan") or {}
                        qty_ = oi["qty"]
                        warns = []
                        if (_AI_VERDICT_MAP.get(p.get("verdict") or A.get("verdict")) or "AVOID") in ("AVOID", "NO_TRADE"):
                            warns.append("মডেল-রায় এই মুহূর্তে অনুকূল নয়; প্রস্তাবটি শুধু আপনার স্পষ্ট নির্দেশে তৈরি।")
                        if oi["side"] == "BUY" and not ep_.get("sl"):
                            warns.append("স্টপ-লস নির্ধারিত নেই।")
                        if not qty_:
                            summary.append("অর্ডার-প্রস্তাবের জন্য পরিমাণ জানান (যেমন: %s ১০ শেয়ার কিনে দাও)।" % sym)
                        else:
                            prop = {"sym": sym, "side": oi["side"], "qty": qty_, "otype": oi["otype"], "product": "MIS", "price": oi["price"],
                                    "sl": ep_.get("sl") if oi["side"] == "BUY" else None, "target": (ep_.get("t2") or ep_.get("tg") or ep_.get("t1")) if oi["side"] == "BUY" else None,
                                    "warnings": warns, "reference_ltp": A.get("ltp") or ep_.get("entry")}
                            pa = build_ui_actions("propose_order", tab, prop)
                            if pa:
                                actions = pa + actions
                                out["order_proposal"] = pa[0]["order"]
                                summary.append("অর্ডার-প্রস্তাব প্রস্তুত: %s %s × %d (%s, পেপার)। নিশ্চিত না করা পর্যন্ত কোনো অর্ডার যায় না।" % (oi["side"], sym, qty_, oi["otype"]))
                            else:
                                summary.append("অর্ডার-প্রস্তাব তৈরি হয়নি: প্যারামিটার অবৈধ।")
                elif lens == "FNO_QUANT":
                    D = DATA.get("D")
                    if _ai_demo_flag():
                        demo = True
                        continue
                    if D is None:
                        summary.append("F&O বিশ্লেষণের জন্য ডেটাসেট লোড নেই। Data Manager থেকে ডেটাসেট লোড করুন।")
                        actions += build_ui_actions("navigate:data", tab)
                        verdicts.append("NO_TRADE")
                        continue
                    st = analyze_fno_state(D, int(ctx.get("timeframe") or 5), ctx.get("date"), ctx.get("time"), ctx.get("oi_chain"), capital, ctx.get("bt_diag"), ctx.get("open_pos"), R["style"])
                    inst = (DATA.get("src") or {}).get("inst") or ctx.get("instrument") or "INDEX"
                    P = build_fno_plan(inst, st, capital, float(ctx.get("risk_pct") or 1.0), R["style"], ctx.get("bt_diag"), ctx.get("open_pos"))
                    regime = P.get("regime") or st.get("regime")
                    pv = (P.get("position") or {}).get("verdict") if ctx.get("open_pos") else None
                    verdicts.append(_AI_VERDICT_MAP.get(pv or P.get("verdict"), "NO_TRADE"))
                    out["execution_plan"] = out["execution_plan"] or _ai_flat_plan(P)
                    xr["fno"] = {"state": {k: st.get(k) for k in ("regime", "direction", "spot", "dte", "vol_surface", "features", "data_tier") if st.get(k) is not None}, "plan_meta": {k: P.get(k) for k in ("strategy", "legs", "leg", "breakevens", "max_loss_per_lot", "price_basis", "position") if P.get(k) is not None}}
                    summary.append(_ai_summary_fno(inst, P))
                    facts["fno"] = {"verdict": P.get("verdict"), "plan": out["execution_plan"], "regime": regime}
                elif lens == "STRATEGY_ARCHITECT":
                    cp = copilot_parse_constraints(message, None)
                    xr["constraints"] = cp.get("constraints")
                    tpl = None
                    low = message.lower()
                    for k, nm in (("iron_condor", "condor"), ("iron_condor", "কন্ডর"), ("iron_fly", "iron fly"), ("short_strangle", "strangle"), ("short_straddle", "straddle"), ("bull_put", "bull put"), ("bear_call", "bear call")):
                        if nm in low:
                            tpl = k
                            break
                    if tpl:
                        c = default_case(1)
                        c.update(case_templates()[tpl])
                        a = build_ui_actions("load_case", tab, {"case": c, "label": "%s Case Algo Builder-এ লোড করুন" % c.get("name", tpl)})
                        actions += a
                        actions += build_ui_actions("navigate:build", tab)
                        summary.append("%s টেমপ্লেট প্রস্তুত। লোড করে এন্ট্রি/এক্সিট শর্ত ও SL নির্ধারণ করুন; এরপর AI Advisor দিয়ে TRAIN/TEST যাচাই চালান।" % c.get("name", tpl))
                    else:
                        und = cp.get("understood") or []
                        summary.append("শর্ত শনাক্ত: %s। GB AI Advisor TRAIN-ডেটায় নির্বাচন ও TEST-ডেটায় যাচাই করে Promotion Gate রায় দেয়।" % ("; ".join(und) if und else "নির্দিষ্ট শর্ত নেই (Balanced)"))
                    adv = ctx.get("advisor")
                    if isinstance(adv, dict) and adv.get("status"):
                        fl = [str(x.get("rule")) + " (" + str(x.get("value")) + ")" for x in (adv.get("failed") or []) if isinstance(x, dict)]
                        summary.append("Advisor রায়: %s। %s %s" % (adv["status"], ("ব্যর্থ গেট: " + "; ".join(fl) + "।") if fl else "সব গেট পাস।", ("পরবর্তী ধাপ: " + "; ".join(str(x) for x in (adv.get("steps") or [])[:3]) + "।") if adv.get("steps") else ""))
                        xr["advisor"] = {"status": adv["status"], "dsr": adv.get("dsr"), "failed": adv.get("failed")}
                    actions += build_ui_actions("run_job:advise_v4", tab)
                    actions += build_ui_actions("navigate:sai:advisor", tab)
                    lr = ctx.get("last_backtest")
                    if isinstance(lr, dict) and lr:
                        xr["last_backtest"] = {k: lr.get(k) for k in ("n", "net", "dd", "dd_pct", "pf", "win") if lr.get(k) is not None}
                    verdicts.append("AUDIT")
                elif lens == "PORTFOLIO_MANAGER":
                    PQ = analyze_equity_portfolio_quant(self.uid, capital, data_override)
                    if PQ.get("demo_blocked"):
                        demo = True
                        continue
                    if PQ.get("empty") or not PQ.get("ok"):
                        summary.append(PQ.get("message") or PQ.get("error") or "পোর্টফোলিও বিশ্লেষণ অনুপলব্ধ।")
                        actions += build_ui_actions("navigate:pf", tab)
                        verdicts.append("GUIDE")
                        continue
                    xr["portfolio"] = {k: PQ.get(k) for k in PQ if k not in ("disclaimer", "ok", "demo_blocked")}
                    ha = (PQ.get("holdings_action") or {})
                    rows_ = [x for x in (ha.get("rows") or []) if x.get("action")]
                    nx = sum(1 for x in rows_ if _AI_VERDICT_MAP.get(x.get("action")) == "EXIT")
                    ml, dc = len(ha.get("missing_levels") or []), len(ha.get("dead_capital") or [])
                    summary.append("পোর্টফোলিও: %d হোল্ডিং পরীক্ষিত; প্রস্থান-সংকেত %d, SL/টার্গেট অনুপস্থিত %d, নিষ্ক্রিয় মূলধন %d। ঝুঁকি-অবদান ও টেইল-কোরিলেশন Quant X-Ray-তে।" % (len(rows_), nx, ml, dc))
                    ha = rows_
                    facts["portfolio"] = {"n": len(ha), "exit": nx, "missing_levels": ml, "dead_capital": dc}
                    verdicts.append("AUDIT")
                    actions += build_ui_actions("navigate:pfa", tab)
                elif lens == "PSYCHOLOGY_COACH":
                    P = analyze_psychology(self.uid, log_alert=False)
                    xr["psychology"] = {k: P.get(k) for k in ("status", "behavioral_score", "detectors", "confidence", "coverage_pct", "cooldown_active", "n_trades")}
                    if P.get("status") == "ok":
                        summary.append("আচরণগত স্কোর %s/১০০ (নির্ভরযোগ্যতা: %s)। %s" % (int(P["behavioral_score"]), P.get("confidence"), " ".join(P.get("coaching") or [])))
                    else:
                        summary.append(" ".join(P.get("coaching") or ["পর্যাপ্ত ট্রেড-ডেটা নেই।"]))
                    verdicts.append("AUDIT")
                    actions += build_ui_actions("navigate:paper", tab)
            except Exception as e:
                xr.setdefault("errors", []).append({"lens":lens,"error":"analysis_failed"})
                summary.append("%s লেন্সে বিশ্লেষণ সম্পূর্ণ হয়নি।"%lens)

        if demo:                                            # কঠোর ডেমো-ব্লক: কোনো রায়/প্ল্যান নয়
            out.pop("order_proposal",None)
            out.update({"demo_blocked": True, "verdict": None, "execution_plan": None, "execution_plans": None, "summary_bn": AI_DEMO_MSG, "ui_actions": build_ui_actions("navigate:data", tab, {"label": "Data Manager খুলুন"}),
                        "quant_xray": {"guide": xr.get("manual_hits")} if xr.get("manual_hits") else {}})
            if remember:
                self._save_chat(ctx, message, out)
            return out

        trading = {"EQUITY_QUANT", "FNO_QUANT"} & set(lenses)
        note, psy = _ai_behavior(self.uid, trading) if trading else (None, None)
        pri = [v for v in verdicts if v not in ("GUIDE", "AUDIT")]
        verdict = pri[0] if pri else (verdicts[0] if verdicts else "GUIDE")
        if note and out.get("order_proposal") is not None and psy and psy.get("cooldown_active"):
            out.pop("order_proposal",None)
            actions=[a for a in actions if a.get("type")!="propose_order"]
        if note and verdict in ("BUY_NOW", "SELL_NOW", "BUY_ON_PULLBACK") and psy and psy.get("cooldown_active"):
            verdict = "NO_TRADE"
            note += " এন্ট্রি-রায় কুলডাউনের কারণে স্থগিত।"
        base_sum = " ".join(summary) or "উত্তর তৈরি করা যায়নি।"
        public_only=(lenses==["EQUITY_QUANT"] and "equity" in facts and not ctx.get("holding")
                     and "order_proposal" not in out and note is None and (key or caller is not None)
                     and sym in {ticker for ticker,_ in UNIVERSE})
        text,used=base_sum,False
        if public_only:
            # Only a neutral public-data note leaves the device. Generated plans can
            # include the account's sizing and remain entirely on the local side.
            public_note="%s: পর্যালোচনা সংরক্ষিত বাজার ডেটায় সীমাবদ্ধ।"%sym
            polished,used=_ai_polish(public_note,{"symbol":sym,"source":"stored_market_data"},
                                     key,caller,model)
            if used:text=base_sum+" "+polished
        out.update({"verdict": verdict, "summary_bn": text, "quant_xray": clean(xr), "behavioral_note": note, "ui_actions": actions[:8], "llm_used": used,
                    "memory_recall": _ai_mem_recall(self.uid, sym, regime, message) if remember and (trading or "STRATEGY_ARCHITECT" in lenses) else []})
        if out.get("execution_plan") is not None:
            out["execution_plan"] = clean(out["execution_plan"])
        if remember:
            self._save_chat(ctx, message, out)
        return out

    def _save_chat(self, ctx, message, out):
        try:
            tk = "global"
            tab = ctx.get("active_tab") or ""
            STORE.append_ai_chat(self.uid, tk, tab, "user", message)
            STORE.append_ai_chat(self.uid, tk, tab, "assistant", out.get("summary_bn") or "", {"lens": out.get("lens"), "verdict": out.get("verdict"), "demo_blocked": out.get("demo_blocked")})
        except Exception:
            pass


def ai_analyze(body, uid=None, key=None, model=None):
    """/api/ai/analyze: kind ∈ equity | scan | fno | portfolio"""
    kind = str(body.get("kind") or "equity")
    uid = uid or get_current_user()
    cap = float(body.get("capital") or 0) or None
    if kind == "scan":
        syms = [str(s).upper() for s in (body.get("symbols") or [])][:60] or None
        return score_universe_quant(syms, include_fundamentals=bool(body.get("fundamentals", False)))
    if kind == "portfolio":
        return analyze_equity_portfolio_quant(uid, cap)
    if kind == "fno":
        ctx = {"instrument_type": "FNO", "capital": cap, "style": body.get("style")}
        return UnifiedGreenBullAI(uid).run(body.get("message") or "nifty option plan", ctx, key=key, model=model, remember=False)
    sym = str(body.get("symbol") or "").upper()
    return analyze_equity_full(sym, body.get("horizon") or "both", cap or 500000.0, float(body.get("risk_pct") or 1.0), body.get("holding") if isinstance(body.get("holding"), dict) else None)


def ai_api(path, body, uid):
    """/api/ai/{chat,analyze,psychology,manual} — ফেরত (json, http_code); ব্যর্থতায় ({error}, 400/500)"""
    if not uid:
        return {"error":"authentication_required"},401
    if not isinstance(body,dict):
        return {"error":"invalid_ai_request"},400
    try:
        if path=="/api/ai/chat":
            chart=body.get("chart_image")
            key,model=(None,None) if chart is not None else _ai_owner_provider(uid,body)
            return UnifiedGreenBullAI(uid).run(body.get("message",""),body.get("ui_context"),
                key=key,model=model,remember=body.get("remember",True) is True,chart_image=chart),200
        if path=="/api/ai/analyze":
            key,model=_ai_owner_provider(uid,body)
            return clean(ai_analyze(body,uid,key,model)),200
        if path == "/api/ai/psychology":
            return clean(analyze_psychology(uid, log_alert=bool(body.get("log_alert", False)))), 200
        if path == "/api/ai/manual":
            return {"results": search_manual(body.get("query", ""), body.get("active_tab"), int(body.get("top_k") or 3)),
                    "tabs": [{"id": e["id"], "title_bn": e["title_bn"], "title_en": e["title_en"], "group": e["group"]} for e in AI_MANUAL]}, 200
        return {"error": "অজানা AI রুট"}, 404
    except (ValueError,TypeError):
        return {"error":"invalid_ai_request"},400
    except Exception:
        return {"error":"analysis_failed"},500

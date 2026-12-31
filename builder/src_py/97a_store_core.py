# =====================================================================
#  AppStore — কেন্দ্রীয়, আপডেট-নিরাপদ, মাল্টি-ইউজার-প্রস্তুত ইউজার-ডেটা স্তর
#   * ডিফল্ট: SQLite (WAL) — শুধু stdlib; অবস্থান: $GB_DATA_DIR → <db_dir>/app_data → ~/.greenbull_data
#   * মার্কেট-ডেটা (gb.db, gb_opt.db) এখানে ছোঁয়া হয় না
#   * প্রতিটি টেবিলে user_id; প্রতিটি কোয়েরি user_id দিয়ে স্কোপ করা
#   * সিক্রেট (ব্রোকার/অ্যালার্ট/LLM) SecretBox-এ এনক্রিপ্ট করা (stdlib; PBKDF2 + SHA256-CTR + HMAC)
#   * MongoDB: পরের ধাপ (GB_MONGO_URI দিলে স্পষ্ট বার্তা দিয়ে SQLite-এ ফিরে আসে)
# =====================================================================
import sqlite3, hashlib, hmac, base64, secrets, re
STORE_SCHEMA = 1
STORE_GENERAL = "সাধারণ"
STORE_LEGACY = "পুরনো প্রিসেট"
STORE_DEFAULT_FOLDERS = [STORE_GENERAL, "Option Buying", "Option Selling", "Live Ready"]
SECRET_FIELDS = {"api_key", "api_secret", "access_token", "token", "totp_secret", "consumer_key", "apikey", "gemini_key", "anthropic_key"}
MASK = "••••"


def _now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


def _now_us():
    """মাইক্রোসেকেন্ড-নির্ভুল UTC সময় (একই সেকেন্ডের বার্তার ক্রম ঠিক রাখতে)"""
    return dt.datetime.utcnow().isoformat(timespec="microseconds")


def mask_secret(v):
    v = str(v or "")
    if not v:
        return ""
    return (v[:4] + MASK + v[-3:]) if len(v) > 10 else MASK


class SecretBox:
    """stdlib-only authenticated encryption (encrypt-then-MAC): PBKDF2 → (enc,mac) কী; প্রতি-রেকর্ড ১৬-বাইট nonce;
    SHA-256 CTR কীস্ট্রিম; HMAC-SHA256 ট্যাগ। (ডেটা-ফাইল চুরি হলেও কী আলাদা ফাইলে — কিন্তু কী-ফাইলও একই ফোনে থাকলে সীমিত সুরক্ষা)"""

    def __init__(self, master):
        if isinstance(master, str):
            master = master.encode("utf-8")
        dk = hashlib.pbkdf2_hmac("sha256", master, b"greenbull-secretbox-v1", 20000, 64)
        self.ek, self.mk = dk[:32], dk[32:]

    def _ks(self, nonce, n):
        out, c = b"", 0
        while len(out) < n:
            out += hashlib.sha256(self.ek + nonce + c.to_bytes(8, "big")).digest()
            c += 1
        return out[:n]

    def encrypt(self, text):
        raw = (text or "").encode("utf-8")
        nonce = secrets.token_bytes(16)
        ct = bytes(a ^ b for a, b in zip(raw, self._ks(nonce, len(raw))))
        tag = hmac.new(self.mk, nonce + ct, hashlib.sha256).digest()
        return "v1:" + base64.b64encode(nonce + ct + tag).decode("ascii")

    def decrypt(self, blob):
        if not blob:
            return ""
        if not str(blob).startswith("v1:"):
            raise ValueError("অচেনা এনক্রিপশন-ফরম্যাট")
        d = base64.b64decode(str(blob)[3:])
        nonce, ct, tag = d[:16], d[16:-32], d[-32:]
        if not hmac.compare_digest(tag, hmac.new(self.mk, nonce + ct, hashlib.sha256).digest()):
            raise ValueError("এনক্রিপ্টেড ডেটা যাচাই ব্যর্থ (ভুল মাস্টার-কী বা নষ্ট ডেটা)")
        return bytes(a ^ b for a, b in zip(ct, self._ks(nonce, len(ct)))).decode("utf-8")


def _walk_secrets(obj, fn):
    """নেস্টেড ডিক্টে সিক্রেট-ফিল্ডগুলোতে fn(key, value) প্রয়োগ (ইন-প্লেস নয়; নতুন ডিক্ট ফেরত)"""
    if isinstance(obj, dict):
        return {k: (fn(k, v) if (k in SECRET_FIELDS and not isinstance(v, (dict, list))) else _walk_secrets(v, fn)) for k, v in obj.items()}
    return obj


def default_profile_parts():
    p = {
        "prefs": {"default_capital": 100000, "default_lots": 1, "daily_kill_switch": 0, "feed_fail_stop": 5,
                  "default_brokerage": 20, "default_slip": 0.5, "default_charges_pct": 0.15},
        "brokers": {"active": "upstox",
                    "upstox": {"client_id": "", "api_key": "", "api_secret": "", "access_token": "", "updated_at": ""},
                    "groww": {"ucc": "", "access_token": "", "updated_at": ""},
                    "flattrade": {"user_id": "", "api_key": "", "api_secret": "", "token": "", "updated_at": ""},
                    "kotak": {"consumer_key": "", "mobile": "", "ucc": "", "token": "", "updated_at": ""},
                    "dhan": {"client_id": "", "access_token": "", "updated_at": ""},
                    "zerodha": {"api_key": "", "api_secret": "", "access_token": "", "updated_at": ""},
                    "angel": {"client_id": "", "api_key": "", "totp_secret": "", "token": "", "updated_at": ""}},
        "alerts": {"telegram": {"on": False, "token": "", "chat_id": ""}, "whatsapp": {"on": False, "phone": "", "apikey": ""},
                   "events": {"entry_exit": True, "partial": True, "kill_switch": True, "feed_error": True, "eod_summary": True, "alert_rule": True}},
        "llm": {"provider": "auto", "gemini_key": "", "anthropic_key": "", "model": "gemini-3.5-flash-lite"},
    }
    b = p['brokers']
    b['upstox']['analytics_token'] = ''
    b['angel'].update(refresh_token='',feed_token='')
    b['kotak']['session_id'] = ''
    b['fyers'] = dict(app_id='',api_secret='',access_token='',refresh_token='',updated_at='')
    b['breeze'] = dict(api_key='',api_secret='',session_token='',updated_at='')
    b['shoonya'] = dict(user_id='',vendor_code='',api_key='',token='',updated_at='')
    return p


def paper_archive_trades(session):
    # A stopped intraday session can contain completed trades in today's book.
    return list(session.get("closed") or []) + [t for t in session.get("today") or [] if not t["open"]]


def paper_snapshot_json(settings):
    return json.dumps(settings,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


def paper_snapshot_hash(settings):
    return hashlib.sha256(paper_snapshot_json(settings).encode("utf-8")).hexdigest()


def paper_archive_state(session):
    keys = ("today", "open", "now", "day", "day_pnl", "days_done", "n_days", "msg", "killed", "kill_why", "feed_recovery", "feed",
            "strategy_id", "strategy_revision", "saved_strategy_revision", "saved_strategy_snapshot",
            "paper_model_revision", "recovery_disposition",
            "execution_mode", "live_orders_enabled", "execution_eligible")
    state = {key: clean(session[key]) for key in keys if key in session}
    state.update({key:clean(session[key]) for key in ("gap_filter_revision","gap_filter_recovery","fresh_entry_revision","fresh_entry_recovery") if key in session})
    if "today" in state:
        state["today"] = [t for t in state["today"] if t["open"]]
    return state


class AppStore:
    """সব ব্যাকএন্ডের জন্য অভিন্ন ইন্টারফেস (কোনো রুট/ইঞ্জিন সরাসরি sqlite3 ছোঁয় না)"""
    ENGINE = "abstract"
    METHODS = ("info", "counts", "run_migrations", "active_user", "set_active_user", "list_users", "get_user", "create_user", "update_user",
               "get_profile", "get_profile_secret", "save_profile", "list_folders", "create_folder", "rename_folder", "delete_folder",
               "save_strategy", "import_strategy_raw", "get_strategy", "list_strategies", "update_strategy", "dup_strategy", "delete_strategy", "restore_strategy",
               "list_holdings", "save_holding", "delete_holding", "list_watchlists", "save_watchlist", "delete_watchlist",
               "save_session", "get_session", "list_sessions", "export_user_bundle", "import_user_bundle",
               "save_ai_memory", "search_ai_memory", "append_ai_chat", "list_ai_chat", "clear_ai_chat")


_MEM_TOK = re.compile(r"[A-Za-z0-9_\u0980-\u09FF]+")


def _mem_tokens(text):
    """বাংলা/English টোকেন (ছোট হরফ, দৈর্ঘ্য ≥ 2)"""
    return [t.lower() for t in _MEM_TOK.findall(str(text or "")) if len(t) >= 2]


_AI_CONTEXT_KEYS={k.replace("_","").casefold() for k in SECRET_FIELDS} | {
    "password","passphrase","authorization","apikey","credential","credentials",
    "ownerid","userid","chathistory","imagebytes","chartimage",
}
_AI_INLINE_KEY=re.compile(r"(?<![A-Za-z0-9_-])(?:AIza[A-Za-z0-9_-]{25,}|sk-ant-[A-Za-z0-9_-]{15,})")


def _ai_store_id(value):
    if (not isinstance(value,str) or not 0<len(value)<=128
            or any(c.isspace() or not c.isprintable() for c in value)):
        raise ValueError("AI data requires an explicit owner/thread")
    return value


def _ai_store_limit(limit,maximum):
    if type(limit) is not int or not 1<=limit<=maximum:
        raise ValueError("AI data limit is outside bounds")
    return limit


def _ai_store_context(value,limit):
    """Private lightweight context only; broker credentials stay in the vault."""
    def safe(x,depth=0):
        if depth>8:raise ValueError("AI context nesting is too deep")
        if isinstance(x,dict):
            return {k:safe(v,depth+1) for k,v in x.items() if isinstance(k,str)
                    and re.sub(r"[^a-z0-9]","",k.casefold()) not in _AI_CONTEXT_KEYS}
        if isinstance(x,(tuple,list)):
            return [safe(v,depth+1) for v in x]
        return _AI_INLINE_KEY.sub("[redacted]",x) if isinstance(x,str) else x
    if value is None:value={}
    if not isinstance(value,dict):raise ValueError("AI context must be a mapping")
    encoded=json.dumps(clean(safe(value)),ensure_ascii=False,allow_nan=False)
    if len(encoded)>limit:raise ValueError("AI context exceeds storage bounds")
    return encoded


def _ai_read_context(encoded,limit):
    try:
        decoded=json.loads(encoded or "{}")
        return json.loads(_ai_store_context(decoded,limit))
    except (ValueError,TypeError):
        return {}


class StoreCommon:
    """AppStore-এর সব ব্যাকএন্ডের সাধারণ লজিক — শুধু ছোট primitive (_profile_row/_profile_write/_wipe_user_data…) ব্যাকএন্ড দেয়"""
    # ---- AI এপিসোডিক মেমরি: primitive _mem_insert/_mem_fetch (ব্যাকএন্ড) + এখানে রেঙ্কিং ----
    MEM_KINDS = ("postmortem", "advisor", "lesson", "note", "trade", "portfolio")

    def save_ai_memory(self, uid, kind, symbol, regime_tag, summary_dict, keywords=""):
        """স্মৃতি সংরক্ষণ। summary_dict JSON-যোগ্য হতে হবে। ফেরত: mem_id"""
        uid=_ai_store_id(uid)
        kind = str(kind or "note")
        if kind not in self.MEM_KINDS:
            raise ValueError("অজানা মেমরি-ধরন: %s" % kind)
        row = {"mem_id": "m" + secrets.token_hex(8), "user_id": uid, "kind": kind, "symbol": str(symbol or "").upper(),
               "regime_tag": str(regime_tag or ""), "summary_json":_ai_store_context(summary_dict,60000),
               "keywords": str(keywords or "")[:400], "created_at": _now_us()}
        self._mem_insert(row)
        return row["mem_id"]

    def search_ai_memory(self, uid, symbol="", regime_tag="", query="", limit=6):
        """রেঙ্কিং = সিম্বল-মিল(3) + রেজিম-মিল(2) + TF-IDF কোসাইন(4) + সাম্প্রতিকতা(১ → ৩০-দিনে অর্ধেক)। কোনো ফিল্টার না দিলে সাম্প্রতিকতমগুলো"""
        uid=_ai_store_id(uid)
        limit=_ai_store_limit(limit,50)
        rows=[r for r in self._mem_fetch(uid,400) if isinstance(r,dict) and r.get("user_id")==uid]
        if not rows:
            return []
        symbol = str(symbol or "").upper()
        qt = _mem_tokens(str(query or "")[:2000])
        docs = [_mem_tokens(r["keywords"] + " " + r["summary_json"] + " " + r["kind"] + " " + r["symbol"]) for r in rows]
        df = {}
        for d in docs:
            for t in set(d):
                df[t] = df.get(t, 0) + 1
        N = len(rows)
        idf = lambda t: math.log((N + 1.0) / (df.get(t, 0) + 1.0)) + 1.0
        qv = {}
        for t in qt:
            qv[t] = qv.get(t, 0) + 1
        qn = math.sqrt(sum((c * idf(t)) ** 2 for t, c in qv.items())) or 1.0
        now = dt.datetime.utcnow()
        res = []
        for r, d in zip(rows, docs):
            sc = 0.0
            if symbol and r["symbol"] == symbol:
                sc += 3.0
            if regime_tag and r["regime_tag"] == regime_tag:
                sc += 2.0
            cos = 0.0
            if qv and d:
                dv = {}
                for t in d:
                    dv[t] = dv.get(t, 0) + 1
                dn = math.sqrt(sum((c * idf(t)) ** 2 for t, c in dv.items())) or 1.0
                cos = sum(c * idf(t) * dv.get(t, 0) * idf(t) for t, c in qv.items()) / (qn * dn)
            sc += 4.0 * cos
            try:
                age = max(0.0, (now - dt.datetime.fromisoformat(r["created_at"].replace("Z", ""))).total_seconds() / 86400.0)
            except ValueError:
                age = 365.0
            rec = 0.5 ** (age / 30.0)
            filt = bool(symbol or regime_tag or qv)
            if filt and sc <= 0:
                continue
            res.append((sc + rec, r))
        res.sort(key=lambda x: -x[0])
        out = []
        for sc,r in res[:limit]:
            sm=_ai_read_context(r["summary_json"],60000)
            out.append({"mem_id": r["mem_id"], "kind": r["kind"], "symbol": r["symbol"], "regime_tag": r["regime_tag"], "summary": sm,
                        "keywords": r["keywords"], "created_at": r["created_at"], "score": round(sc, 3)})
        return out

    def append_ai_chat(self,uid,thread_key,tab,role,content,meta=None):
        uid=_ai_store_id(uid)
        thread=_ai_store_id("global" if thread_key is None else thread_key)
        if role not in ("user","assistant","system"):
            raise ValueError("অবৈধ রোল")
        row={"msg_id":"c"+secrets.token_hex(8),"user_id":uid,"thread_key":thread,
             "tab":str(tab or "")[:48],"role":role,
             "content":_AI_INLINE_KEY.sub("[redacted]",str(content or "")[:12000]),
             "meta_json":_ai_store_context(meta,60000),"created_at":_now_us()}
        self._chat_insert(row)
        return row["msg_id"]

    def list_ai_chat(self,uid,thread_key="global",limit=24):
        uid=_ai_store_id(uid)
        thread=_ai_store_id("global" if thread_key is None else thread_key)
        limit=_ai_store_limit(limit,100)
        rows=[r for r in self._chat_fetch(uid,thread,limit) if isinstance(r,dict)
              and r.get("user_id")==uid and r.get("thread_key")==thread]
        return [{"msg_id":r["msg_id"],"thread_key":thread,"tab":r["tab"],"role":r["role"],
                 "content":_AI_INLINE_KEY.sub("[redacted]",r["content"]),
                 "meta":_ai_read_context(r["meta_json"],60000),"created_at":r["created_at"]} for r in rows[-limit:]]


    def get_profile_secret(self, uid):
        r = self._profile_row(uid)
        if not r:
            raise ValueError("প্রোফাইল পাওয়া যায়নি")
        base = default_profile_parts()

        def dec(x, k):
            try:
                v = json.loads(self.box.decrypt(x) or "{}")
            except Exception as exc:
                raise ValueError("Credential vault cannot be decrypted; verify master key and restore from backup before saving") from exc
            if not isinstance(v, dict):
                raise ValueError("Invalid credential vault profile")
            return deep_merge(base[k], v)
        try:
            prefs = deep_merge(base["prefs"], json.loads(r["prefs_json"] or "{}"))
        except Exception:
            prefs = base["prefs"]
        return {"prefs": prefs, "brokers": dec(r["brokers_enc"], "brokers"), "alerts": dec(r["alerts_enc"], "alerts"), "llm": dec(r["llm_enc"], "llm"), "updated_at": r["updated_at"]}

    def get_profile(self, uid):
        """মাস্ক করা প্রোফাইল (প্লেইন কী কখনো ফেরত যায় না)"""
        p = self.get_profile_secret(uid)

        def mk(k, v):
            return mask_secret(v)

        def flags(o):
            if isinstance(o, dict):
                out = {}
                for k, v in o.items():
                    if k in SECRET_FIELDS and not isinstance(v, (dict, list)):
                        out[k] = mask_secret(v)
                        out["has_" + k] = bool(v)
                    else:
                        out[k] = flags(v)
                return out
            return o
        out = {"prefs": p["prefs"], "brokers": flags(p["brokers"]), "alerts": flags(p["alerts"]), "llm": flags(p["llm"]), "updated_at": p["updated_at"]}
        out["upstox_token_status"] = self.token_status(p["brokers"].get("upstox", {}).get("updated_at", ""), bool(p["brokers"].get("upstox", {}).get("access_token")))
        return out

    @staticmethod
    def token_status(updated_at, has):
        if not has:
            return "missing"
        return "today" if (updated_at or "")[:10] == dt.date.today().isoformat() else "old"

    def save_profile(self, uid, patch):
        """patch: {prefs?, brokers?, alerts?, llm?, user?}। মাস্ক করা ('••••') বা অনুপস্থিত সিক্রেট = আগেরটাই থাকে; clear_<field>:true = মুছে ফেলা"""
        cur = self.get_profile_secret(uid)
        changed_upstox = False

        def merge(old, new):
            res = copy.deepcopy(old)
            for k, v in (new or {}).items():
                if k.startswith("clear_") or k.startswith("has_"):
                    continue
                if isinstance(v, dict) and isinstance(res.get(k), dict):
                    res[k] = merge(res[k], v)
                    continue
                if k in SECRET_FIELDS:
                    if (new or {}).get("clear_" + k):
                        res[k] = ""
                        continue
                    if v is None or MASK in str(v):
                        continue
                    res[k] = str(v).strip()
                    continue
                if k in res or isinstance(v, (str, int, float, bool)):
                    res[k] = v
            for k in list((new or {}).keys()):
                if k.startswith("clear_") and k[6:] in SECRET_FIELDS and (new or {}).get(k):
                    res[k[6:]] = ""
            return res
        old_tok = cur["brokers"].get("upstox", {}).get("access_token", "")
        now = _now_iso()
        newp = {k: merge(cur[k], patch.get(k)) if patch.get(k) else cur[k] for k in ("prefs", "brokers", "alerts", "llm")}
        # প্রতিটি ব্রোকারের টোকেন-ফিল্ড বদলালে updated_at আপডেট
        for b, d in newp["brokers"].items():
            if isinstance(d, dict):
                o = cur["brokers"].get(b, {})
                if any(d.get(f) != o.get(f) for f in ("access_token", "token") if f in d):
                    d["updated_at"] = now
        new_tok = newp["brokers"].get("upstox", {}).get("access_token", "")
        self._profile_write(uid, self.box.encrypt(json.dumps(newp["brokers"])), self.box.encrypt(json.dumps(newp["alerts"])), self.box.encrypt(json.dumps(newp["llm"])),
                            json.dumps(newp["prefs"]), now)
        if patch.get("user"):
            self.update_user(uid, patch["user"])
        return {"upstox_token_changed": new_tok != old_tok, "upstox_token": new_tok}

    def dup_strategy(self, uid, sid):
        s = self.get_strategy(uid, sid)
        if not s:
            raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
        return self.save_strategy(uid, s["name"] + " (কপি)", s["settings"], s.get("folder"), s["note"], s["stats"], s["inst"], tags=s["tags"])

    def export_user_bundle(self, uid, include_secrets=False):
        uid=_ai_store_id(uid)
        prof = self.get_profile_secret(uid)
        if not include_secrets:
            prof = {k: (_walk_secrets(v, lambda kk, vv: "") if isinstance(v, dict) else v) for k, v in prof.items()}
        strats = []
        for tr in (False, True):
            for r in self.list_strategies(uid, "ALL", tr):
                full = self.get_strategy(uid, r["id"])
                strats.append(full)
        return {"kind": "greenbull_user_bundle", "schema_ver": STORE_SCHEMA, "exported_at": _now_iso(), "secrets_included": bool(include_secrets),
                "user": self.get_user(uid), "profile": prof, "folders": self.list_folders(uid), "strategies": strats, "portfolios": self.list_holdings(uid),
                "watchlists": self.list_watchlists(uid), "sessions": [self.get_session(uid, s["id"]) for s in self.list_sessions(uid, 50)],
                "ai_memory":[dict(r,summary_json=_ai_store_context(_ai_read_context(r.get("summary_json"),60000),60000))
                             for r in self._mem_fetch(uid,5000) if isinstance(r,dict) and r.get("user_id")==uid]}

    def import_user_bundle(self, uid, bundle, mode="merge"):
        if not isinstance(bundle, dict) or bundle.get("kind") != "greenbull_user_bundle":
            raise ValueError("এটা Green Bull ব্যাকআপ ফাইল নয়")
        uid=_ai_store_id(uid)
        n = {"strategies":0,"holdings":0,"watchlists":0,"sessions":0,"ai_memory":0}
        if mode == "replace":
            self._wipe_user_data(uid)
        prof = bundle.get("profile") or {}
        patch = {k: prof[k] for k in ("prefs", "brokers", "alerts", "llm") if prof.get(k)}
        if bundle.get("secrets_included") is False:      # সিক্রেট ফাঁকা থাকলে বিদ্যমান সিক্রেট অক্ষত রাখতে মাস্ক বসাই
            patch = {k: _walk_secrets(v, lambda kk, vv: MASK) if isinstance(v, dict) else v for k, v in patch.items()}
        self.save_profile(uid, patch)
        fmap = {}
        for f in bundle.get("folders") or []:
            try:
                fmap[f["folder_id"]] = self._folder_by_name(uid, f["name"], f.get("kind", "strategy"), create=True)
            except Exception:
                pass
        have = {(s["name"], json.dumps(s.get("settings"), sort_keys=True)) for s in (self.get_strategy(uid, r["id"]) for r in self.list_strategies(uid, "ALL", False))}
        for s in bundle.get("strategies") or []:
            key = (s["name"], json.dumps(s.get("settings"), sort_keys=True))
            if key in have and not s.get("deleted_at"):
                continue
            sid = self.save_strategy(uid, s["name"], s.get("settings") or {}, s.get("folder") or STORE_GENERAL, s.get("note", ""), s.get("stats"), s.get("inst", ""), tags=s.get("tags"))
            if s.get("pinned"):
                self.update_strategy(uid, sid, pinned=True)
            if s.get("deleted_at"):
                self.delete_strategy(uid, sid)
            n["strategies"] += 1
        for h in bundle.get("portfolios") or []:
            h = dict(h)
            h.pop("user_id", None)
            old = h.get("holding_id")
            if old and any(x["holding_id"] == old for x in self.list_holdings(uid)):
                pass
            else:
                h["holding_id"] = None
            self.save_holding(uid, h)
            n["holdings"] += 1
        for w in bundle.get("watchlists") or []:
            w = dict(w)
            if not any(x["name"] == w.get("name") and x["symbols"] == w.get("symbols") for x in self.list_watchlists(uid)):
                w["list_id"] = None
                self.save_watchlist(uid, w)
                n["watchlists"] += 1
        have_m={r["mem_id"] for r in self._mem_fetch(uid,100000) if r.get("user_id")==uid}
        source=bundle.get("user")
        source_uid=source.get("user_id") if isinstance(source,dict) else None
        for m in bundle.get("ai_memory") or []:
            if (isinstance(m,dict) and isinstance(source_uid,str) and m.get("user_id")==source_uid
                    and m.get("mem_id") and m["mem_id"] not in have_m and m.get("kind") in self.MEM_KINDS):
                self._mem_insert({"mem_id": m["mem_id"], "user_id": uid, "kind": m["kind"], "symbol": m.get("symbol", ""), "regime_tag": m.get("regime_tag", ""),
                                  "summary_json":_ai_store_context(_ai_read_context(m.get("summary_json"),60000),60000),
                                  "keywords":m.get("keywords",""),"created_at":m.get("created_at") or _now_iso()})
                n["ai_memory"] += 1
        for s in bundle.get("sessions") or []:
            if s and not self.get_session(uid, s["id"]):
                self.save_session(uid, dict(s, started=s.get("started")))
                n["sessions"] += 1
        return n

    def run_migrations(self, db_dir=None, cwd=None, vault_root=None):
        uid = self.active_user()
        out = {}
        cwd = cwd or os.getcwd()
        # ০) পুরনো ফাইল-ভল্ট (strategies/ + trash/) → DB (আইডিসহ; ফাইল মোছা হয় না)
        if vault_root and self._meta("mig_vault") != "1" and os.path.isdir(vault_root):
            n = 0
            try:
                for sub, deleted in (("strategies", False), ("trash", True)):
                    d = os.path.join(vault_root, sub)
                    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                        if not fn.endswith(".json"):
                            continue
                        try:
                            with open(os.path.join(d, fn), encoding="utf-8") as f:
                                rec = json.load(f)
                            if deleted and not rec.get("deleted"):
                                rec["deleted"] = _now_iso()
                            if rec.get("id") and self.import_strategy_raw(uid, rec):
                                n += 1
                        except Exception:
                            pass
                if os.path.exists(os.path.join(vault_root, ".presets_migrated")):
                    self._set_meta("mig_presets", "1")
                self._set_meta("mig_vault", "1")
                out["vault"] = n
            except Exception as e:
                out["vault_err"] = str(e)
        # ১) presets.json → "পুরনো প্রিসেট"
        pf = os.path.join(cwd, "presets.json")
        if self._meta("mig_presets") != "1" and os.path.exists(pf):
            try:
                with open(pf, encoding="utf-8") as f:
                    pr = json.load(f)
                n = 0
                have = {x["name"] for x in self.list_strategies(uid, STORE_LEGACY)}
                for name, st in (pr or {}).items():
                    if name in have:
                        continue
                    meta = (st or {}).get("_meta") or {}
                    self.save_strategy(uid, name, st, STORE_LEGACY, meta.get("note", ""), meta.get("stats"))
                    n += 1
                out["presets"] = n
                self._set_meta("mig_presets", "1")
            except Exception as e:
                out["presets_err"] = str(e)
        # ২) upstox_token.txt → প্রোফাইল (শুধু প্রোফাইলে টোকেন না থাকলে)
        if db_dir:
            tf = os.path.join(db_dir, "upstox_token.txt")
            try:
                if os.path.exists(tf):
                    tok = open(tf, encoding="utf-8").read().strip()
                    cur = self.get_profile_secret(uid)["brokers"].get("upstox", {})
                    if tok and not cur.get("access_token"):
                        self.save_profile(uid, {"brokers": {"upstox": {"access_token": tok}}})
                        # updated_at = ফাইলের পরিবর্তনের সময়
                        pr = self.get_profile_secret(uid)
                        pr["brokers"]["upstox"]["updated_at"] = dt.datetime.fromtimestamp(os.path.getmtime(tf)).isoformat(timespec="seconds")
                        self._profile_write_brokers(uid, self.box.encrypt(json.dumps(pr["brokers"])))
                        out["token"] = True
            except Exception as e:
                out["token_err"] = str(e)
            # ৩) paper/*.json → trade_sessions
            pd = os.path.join(db_dir, "paper")
            if self._meta("mig_paper") != "1" and os.path.isdir(pd):
                n = 0
                for fn in glob.glob(os.path.join(pd, "*.json")):
                    try:
                        with open(fn, encoding="utf-8") as f:
                            s = json.load(f)
                        if s.get("id") and not self.get_session(uid, s["id"]):
                            self.save_session(uid, s)
                            n += 1
                    except Exception:
                        pass
                out["paper"] = n
                self._set_meta("mig_paper", "1")
        return out




# Authentication primitives; HTTP integration is a separate step.
AUTH_ITERATIONS = 600000

def auth_hash_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        raise ValueError("Password must contain 12 to 1024 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, AUTH_ITERATIONS)
    return "pbkdf2_sha256$%d$%s$%s" % (AUTH_ITERATIONS, salt.hex(), digest.hex())

def auth_verify_password(password, encoded):
    try:
        if not isinstance(password, str) or len(password) > 1024:
            return False
        scheme, rounds, salt, digest = encoded.split("$")
        if scheme != "pbkdf2_sha256" or int(rounds) != AUTH_ITERATIONS:
            return False
        salt, digest = bytes.fromhex(salt), bytes.fromhex(digest)
        if len(salt) != 16 or len(digest) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, AUTH_ITERATIONS)
        return hmac.compare_digest(actual, digest)
    except (ValueError, TypeError, AttributeError):
        return False

def auth_new_session_token():
    return secrets.token_urlsafe(32)

def auth_session_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


from contextlib import closing as _auth_closing

class AuthSessionStore:
    """Local SQLite session storage; not yet connected to HTTP routes."""
    def __init__(self, path):
        self.path = path
        with _auth_closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS auth_sessions (digest TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires INTEGER NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS auth_sessions_expiry ON auth_sessions(expires)")

    def issue(self, user_id, ttl=3600):
        import time
        user_id=_ai_store_id(user_id)
        if type(ttl) is not int or not 1<=ttl<=86400:
            raise ValueError("Invalid session parameters")
        token = auth_new_session_token()
        now = int(time.time())
        with _auth_closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM auth_sessions WHERE expires <= ?", (now,))
            db.execute("INSERT INTO auth_sessions VALUES (?, ?, ?)", (auth_session_digest(token), user_id, now + ttl))
        return token

    def resolve(self, token):
        import time
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        with _auth_closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute("SELECT user_id FROM auth_sessions WHERE digest = ? AND expires > ?", (auth_session_digest(token), int(time.time()))).fetchone()
        try:
            return _ai_store_id(row[0]) if row else None
        except ValueError:
            return None

    def revoke(self, token):
        if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            with _auth_closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DELETE FROM auth_sessions WHERE digest = ?", (auth_session_digest(token),))

    def revoke_user(self, user_id):
        user_id=_ai_store_id(user_id)
        with _auth_closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))


class AuthAccountStore:
    """Credential storage for explicitly provisioned accounts; no public registration."""
    def __init__(self, path):
        self.path = path
        self.sessions = AuthSessionStore(path)
        self._dummy = auth_hash_password(secrets.token_urlsafe(32))
        with _auth_closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS auth_accounts (user_id TEXT PRIMARY KEY, password_hash TEXT NOT NULL)")

    def provision(self, user_id, password):
        user_id=_ai_store_id(user_id)
        encoded = auth_hash_password(password)
        with _auth_closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO auth_accounts(user_id, password_hash) VALUES (?, ?)", (user_id, encoded))

    def authenticate(self, user_id, password):
        try:
            user_id=_ai_store_id(user_id)
        except ValueError:
            return None
        with _auth_closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute("SELECT password_hash FROM auth_accounts WHERE user_id = ?", (user_id,)).fetchone()
        valid = auth_verify_password(password, row[0] if row else self._dummy)
        return user_id if row and valid else None

    def login(self, user_id, password):
        uid = self.authenticate(user_id, password)
        return self.sessions.issue(uid) if uid is not None else None

    def logout(self, token):
        self.sessions.revoke(token)

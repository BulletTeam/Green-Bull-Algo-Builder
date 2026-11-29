# =====================================================================
#  AppStore — কেন্দ্রীয়, আপডেট-নিরাপদ, মাল্টি-ইউজার-প্রস্তুত ইউজার-ডেটা স্তর
#   * ডিফল্ট: SQLite (WAL) — শুধু stdlib; অবস্থান: $GB_DATA_DIR → <db_dir>/app_data → ~/.greenbull_data
#   * মার্কেট-ডেটা (gb.db, gb_opt.db) এখানে ছোঁয়া হয় না
#   * প্রতিটি টেবিলে user_id; প্রতিটি কোয়েরি user_id দিয়ে স্কোপ করা
#   * সিক্রেট (ব্রোকার/অ্যালার্ট/LLM) SecretBox-এ এনক্রিপ্ট করা (stdlib; PBKDF2 + SHA256-CTR + HMAC)
#   * MongoDB: পরের ধাপ (GB_MONGO_URI দিলে স্পষ্ট বার্তা দিয়ে SQLite-এ ফিরে আসে)
# =====================================================================
import sqlite3, hashlib, hmac, base64, secrets
STORE_SCHEMA = 1
STORE_GENERAL = "সাধারণ"
STORE_LEGACY = "পুরনো প্রিসেট"
STORE_DEFAULT_FOLDERS = [STORE_GENERAL, "Option Buying", "Option Selling", "Live Ready"]
SECRET_FIELDS = {"api_key", "api_secret", "access_token", "token", "totp_secret", "consumer_key", "apikey", "gemini_key", "anthropic_key"}
MASK = "••••"


def _now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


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
    return {
        "prefs": {"default_capital": 100000, "default_lots": 1, "daily_kill_switch": 0, "feed_fail_stop": 5,
                  "default_brokerage": 20, "default_slip": 0.5, "default_charges_pct": 0.15},
        "brokers": {"active": "upstox",
                    "upstox": {"client_id": "", "api_key": "", "api_secret": "", "access_token": "", "updated_at": ""},
                    "flattrade": {"user_id": "", "api_key": "", "api_secret": "", "token": "", "updated_at": ""},
                    "kotak": {"consumer_key": "", "mobile": "", "ucc": "", "token": "", "updated_at": ""},
                    "dhan": {"client_id": "", "access_token": "", "updated_at": ""},
                    "zerodha": {"api_key": "", "api_secret": "", "access_token": "", "updated_at": ""},
                    "angel": {"client_id": "", "api_key": "", "totp_secret": "", "token": "", "updated_at": ""}},
        "alerts": {"telegram": {"on": False, "token": "", "chat_id": ""}, "whatsapp": {"on": False, "phone": "", "apikey": ""},
                   "events": {"entry_exit": True, "partial": True, "kill_switch": True, "feed_error": True, "eod_summary": True}},
        "llm": {"provider": "auto", "gemini_key": "", "anthropic_key": "", "model": "gemini-3.5-flash-lite"},
    }


class AppStore:
    """সব ব্যাকএন্ডের জন্য অভিন্ন ইন্টারফেস (কোনো রুট/ইঞ্জিন সরাসরি sqlite3 ছোঁয় না)"""
    ENGINE = "abstract"
    METHODS = ("info", "counts", "run_migrations", "active_user", "set_active_user", "list_users", "get_user", "create_user", "update_user",
               "get_profile", "get_profile_secret", "save_profile", "list_folders", "create_folder", "rename_folder", "delete_folder",
               "save_strategy", "import_strategy_raw", "get_strategy", "list_strategies", "update_strategy", "dup_strategy", "delete_strategy", "restore_strategy",
               "list_holdings", "save_holding", "delete_holding", "list_watchlists", "save_watchlist", "delete_watchlist",
               "save_session", "get_session", "list_sessions", "export_user_bundle", "import_user_bundle")


class StoreCommon:
    """AppStore-এর সব ব্যাকএন্ডের সাধারণ লজিক — শুধু ছোট primitive (_profile_row/_profile_write/_wipe_user_data…) ব্যাকএন্ড দেয়"""

    def get_profile_secret(self, uid):
        r = self._profile_row(uid)
        if not r:
            raise ValueError("প্রোফাইল পাওয়া যায়নি")
        base = default_profile_parts()

        def dec(x, k):
            try:
                v = json.loads(self.box.decrypt(x) or "{}")
            except Exception:
                v = {}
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
                "watchlists": self.list_watchlists(uid), "sessions": [self.get_session(uid, s["id"]) for s in self.list_sessions(uid, 50)]}

    def import_user_bundle(self, uid, bundle, mode="merge"):
        if not isinstance(bundle, dict) or bundle.get("kind") != "greenbull_user_bundle":
            raise ValueError("এটা Green Bull ব্যাকআপ ফাইল নয়")
        n = {"strategies": 0, "holdings": 0, "watchlists": 0, "sessions": 0}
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


class SQLiteStore(StoreCommon, AppStore):
    ENGINE = "SQLite WAL"

    def __init__(self, path, master_key=None):
        self.path = path
        self.dir = os.path.dirname(os.path.abspath(path))
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.RLock()
        self.box = SecretBox(master_key or self._load_master())
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=15)
        self.db.row_factory = sqlite3.Row
        for p in ("PRAGMA journal_mode=WAL", "PRAGMA foreign_keys=ON", "PRAGMA busy_timeout=15000", "PRAGMA synchronous=NORMAL"):
            try:
                self.db.execute(p)
            except Exception:
                pass
        self._schema()
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
        self._ensure_default_user()

    # ---- কী ----
    def _load_master(self):
        env = os.environ.get("GB_MASTER_KEY")
        if env:
            return env
        kp = os.path.join(self.dir, ".master.key")
        try:
            with open(kp, "r", encoding="utf-8") as f:
                k = f.read().strip()
            if k:
                return k
        except Exception:
            pass
        k = secrets.token_hex(32)
        fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(k)
        try:
            os.chmod(kp, 0o600)
        except Exception:
            pass
        return k

    # ---- স্কিমা ----
    def _schema(self):
        with self.lock:
            c = self.db
            c.executescript("""
            CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, val TEXT);
            CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, name TEXT, phone TEXT, email TEXT, pass_hash TEXT, role TEXT DEFAULT 'user',
                is_active INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS profiles (user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE, brokers_enc TEXT, alerts_enc TEXT,
                llm_enc TEXT, prefs_json TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS folders (folder_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, name TEXT,
                kind TEXT DEFAULT 'strategy', sort_order INTEGER DEFAULT 0, created_at TEXT);
            CREATE TABLE IF NOT EXISTS strategies (strategy_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, folder_id TEXT,
                schema_ver INTEGER, name TEXT, note TEXT, inst TEXT, tags_json TEXT, pinned INTEGER DEFAULT 0, settings_json TEXT, stats_json TEXT,
                created_at TEXT, updated_at TEXT, deleted_at TEXT);
            CREATE TABLE IF NOT EXISTS portfolios (holding_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                portfolio_name TEXT DEFAULT 'Main Portfolio', symbol TEXT, exchange TEXT DEFAULT 'NSE', asset_type TEXT DEFAULT 'EQ', qty REAL, avg_price REAL,
                target REAL, sl REAL, buy_date TEXT, thesis TEXT, tags_json TEXT, status TEXT DEFAULT 'OPEN', updated_at TEXT);
            CREATE TABLE IF NOT EXISTS watchlists (list_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, folder_id TEXT,
                name TEXT, symbols_json TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS trade_sessions (session_id TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                strategy_id TEXT, name TEXT, mode TEXT, inst TEXT, status TEXT, capital REAL, pnl REAL, from_date TEXT, to_date TEXT, trades_json TEXT,
                events_json TEXT, settings_json TEXT, started_at TEXT, ended_at TEXT, PRIMARY KEY (user_id, session_id));
            CREATE INDEX IF NOT EXISTS ix_folders_u ON folders(user_id);
            CREATE INDEX IF NOT EXISTS ix_strat_u ON strategies(user_id, deleted_at);
            CREATE INDEX IF NOT EXISTS ix_port_u ON portfolios(user_id);
            CREATE INDEX IF NOT EXISTS ix_wl_u ON watchlists(user_id);
            CREATE INDEX IF NOT EXISTS ix_sess_u ON trade_sessions(user_id, started_at);
            """)
            c.execute("INSERT OR IGNORE INTO schema_meta(key,val) VALUES('schema_ver',?)", (str(STORE_SCHEMA),))
            c.commit()

    def _meta(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT val FROM schema_meta WHERE key=?", (k,)).fetchone()
            return r["val"] if r else default

    def _set_meta(self, k, v):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO schema_meta(key,val) VALUES(?,?)", (k, str(v)))
            self.db.commit()

    # ---- ইউজার ----
    def _ensure_default_user(self):
        with self.lock:
            if self.db.execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0:
                self.create_user("Local Trader", user_id="local_admin", role="admin")
            if not self._meta("active_user"):
                self._set_meta("active_user", self.db.execute("SELECT user_id FROM users ORDER BY created_at LIMIT 1").fetchone()["user_id"])

    def active_user(self):
        u = self._meta("active_user")
        with self.lock:
            if u and self.db.execute("SELECT 1 FROM users WHERE user_id=? AND is_active=1", (u,)).fetchone():
                return u
            r = self.db.execute("SELECT user_id FROM users WHERE is_active=1 ORDER BY created_at LIMIT 1").fetchone()
        return r["user_id"] if r else "local_admin"

    def set_active_user(self, uid):
        with self.lock:
            if not self.db.execute("SELECT 1 FROM users WHERE user_id=? AND is_active=1", (uid,)).fetchone():
                raise ValueError("প্রোফাইল পাওয়া যায়নি")
        self._set_meta("active_user", uid)

    def list_users(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT user_id,name,phone,email,role,is_active,created_at FROM users WHERE is_active=1 ORDER BY created_at")]

    def get_user(self, uid):
        with self.lock:
            r = self.db.execute("SELECT user_id,name,phone,email,role,is_active,created_at,updated_at FROM users WHERE user_id=?", (uid,)).fetchone()
        return dict(r) if r else None

    def create_user(self, name, phone="", email="", user_id=None, role="user", password=None):
        uid = user_id or ("usr_" + secrets.token_hex(4))
        ph = ""
        if password:
            salt = secrets.token_bytes(16)
            ph = "pbkdf2$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100000)).decode()
        now = _now_iso()
        with self.lock:
            if self.db.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone():
                raise ValueError("এই user_id আগেই আছে")
            self.db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)", (uid, name or "ইউজার", phone, email, ph, role, 1, now, now))
            parts = default_profile_parts()
            self.db.execute("INSERT INTO profiles VALUES(?,?,?,?,?,?)", (uid, self.box.encrypt(json.dumps(parts["brokers"])), self.box.encrypt(json.dumps(parts["alerts"])),
                                                                          self.box.encrypt(json.dumps(parts["llm"])), json.dumps(parts["prefs"]), now))
            for i, fn in enumerate(STORE_DEFAULT_FOLDERS):
                self.db.execute("INSERT INTO folders VALUES(?,?,?,?,?,?)", ("fl_" + secrets.token_hex(4), uid, fn, "strategy", i, now))
            self.db.commit()
        return uid

    def update_user(self, uid, fields):
        ok = {k: str(fields[k]) for k in ("name", "phone", "email") if k in fields}
        if not ok:
            return
        with self.lock:
            sets = ", ".join("%s=?" % k for k in ok)
            cur = self.db.execute("UPDATE users SET %s, updated_at=? WHERE user_id=?" % sets, list(ok.values()) + [_now_iso(), uid])
            self.db.commit()
            if cur.rowcount == 0:
                raise ValueError("প্রোফাইল পাওয়া যায়নি")

    # ---- প্রোফাইল (সিক্রেটসহ) ----




    # ---- ফোল্ডার ----
    def list_folders(self, uid, kind="strategy"):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT folder_id,name,kind,sort_order FROM folders WHERE user_id=? AND kind=? ORDER BY sort_order,created_at", (uid, kind))]

    def _folder_by_name(self, uid, name, kind="strategy", create=False):
        with self.lock:
            r = self.db.execute("SELECT folder_id FROM folders WHERE user_id=? AND kind=? AND name=?", (uid, kind, name)).fetchone()
            if r:
                return r["folder_id"]
        return self.create_folder(uid, name, kind) if create else None

    def create_folder(self, uid, name, kind="strategy"):
        name = (name or "").strip()
        if not name:
            raise ValueError("ফোল্ডারের নাম দিন")
        with self.lock:
            if self.db.execute("SELECT 1 FROM folders WHERE user_id=? AND kind=? AND name=?", (uid, kind, name)).fetchone():
                raise ValueError("এই নামে ফোল্ডার আছে")
            fid = "fl_" + secrets.token_hex(4)
            n = self.db.execute("SELECT COUNT(*) c FROM folders WHERE user_id=? AND kind=?", (uid, kind)).fetchone()["c"]
            self.db.execute("INSERT INTO folders VALUES(?,?,?,?,?,?)", (fid, uid, name, kind, n, _now_iso()))
            self.db.commit()
        return fid

    def rename_folder(self, uid, folder_id, name):
        name = (name or "").strip()
        if not name:
            raise ValueError("নাম দিন")
        with self.lock:
            r = self.db.execute("SELECT name,kind FROM folders WHERE folder_id=? AND user_id=?", (folder_id, uid)).fetchone()
            if not r:
                raise ValueError("ফোল্ডার পাওয়া যায়নি")
            if r["name"] == STORE_GENERAL:
                raise ValueError("'%s' ফোল্ডারের নাম বদলানো যায় না" % STORE_GENERAL)
            self.db.execute("UPDATE folders SET name=? WHERE folder_id=? AND user_id=?", (name, folder_id, uid))
            self.db.commit()

    def delete_folder(self, uid, folder_id):
        """ফোল্ডার মুছলে স্ট্র্যাটেজি কখনো মোছে না — 'সাধারণ'-এ সরে যায়"""
        with self.lock:
            r = self.db.execute("SELECT name,kind FROM folders WHERE folder_id=? AND user_id=?", (folder_id, uid)).fetchone()
            if not r:
                raise ValueError("ফোল্ডার পাওয়া যায়নি")
            if r["name"] == STORE_GENERAL:
                raise ValueError("'%s' ফোল্ডার মোছা যায় না" % STORE_GENERAL)
            gid = self._folder_by_name(uid, STORE_GENERAL, r["kind"], create=True)
            self.db.execute("UPDATE strategies SET folder_id=? WHERE folder_id=? AND user_id=?", (gid, folder_id, uid))
            self.db.execute("UPDATE watchlists SET folder_id=? WHERE folder_id=? AND user_id=?", (gid, folder_id, uid))
            self.db.execute("DELETE FROM folders WHERE folder_id=? AND user_id=?", (folder_id, uid))
            self.db.commit()

    # ---- স্ট্র্যাটেজি ----
    def _srow(self, r, full=True):
        d = {"id": r["strategy_id"], "name": r["name"], "note": r["note"] or "", "inst": r["inst"] or "", "folder_id": r["folder_id"], "pinned": bool(r["pinned"]),
             "tags": json.loads(r["tags_json"] or "[]"), "stats": json.loads(r["stats_json"] or "null"), "created_at": r["created_at"], "updated_at": r["updated_at"],
             "deleted_at": r["deleted_at"], "schema_ver": r["schema_ver"]}
        if "fname" in r.keys():
            d["folder"] = r["fname"]
        if full:
            d["settings"] = json.loads(r["settings_json"] or "{}")
        return d

    def save_strategy(self, uid, name, settings, folder=None, note="", stats=None, inst="", strategy_id=None, tags=None):
        name = (name or "").strip()
        if not name:
            raise ValueError("স্ট্র্যাটেজির নাম দিন")
        now = _now_iso()
        with self.lock:
            fid = self._folder_by_name(uid, folder or STORE_GENERAL, create=True)
            if strategy_id:
                r = self.db.execute("SELECT 1 FROM strategies WHERE strategy_id=? AND user_id=? AND deleted_at IS NULL", (strategy_id, uid)).fetchone()
                if not r:
                    raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
                self.db.execute("UPDATE strategies SET name=?, note=?, inst=?, folder_id=?, settings_json=?, stats_json=?, updated_at=?, schema_ver=? WHERE strategy_id=? AND user_id=?",
                                (name, note, inst, fid, json.dumps(settings, ensure_ascii=False), json.dumps(stats), now, STORE_SCHEMA, strategy_id, uid))
                sid = strategy_id
            else:
                sid = "st_" + secrets.token_hex(6)
                self.db.execute("INSERT INTO strategies VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (sid, uid, fid, STORE_SCHEMA, name, note, inst, json.dumps(tags or []), 0,
                                                                                               json.dumps(settings, ensure_ascii=False), json.dumps(stats), now, now, None))
            self.db.commit()
        return sid

    def get_strategy(self, uid, sid):
        with self.lock:
            r = self.db.execute("SELECT s.*, f.name fname FROM strategies s LEFT JOIN folders f ON f.folder_id=s.folder_id WHERE s.strategy_id=? AND s.user_id=?", (sid, uid)).fetchone()
        return self._srow(r) if r else None

    def list_strategies(self, uid, folder="ALL", trash=False, q="", sort="updated"):
        sql = "SELECT s.*, f.name fname FROM strategies s LEFT JOIN folders f ON f.folder_id=s.folder_id WHERE s.user_id=? AND s.deleted_at IS %s" % ("NOT NULL" if trash else "NULL")
        args = [uid]
        if folder and folder != "ALL":
            sql += " AND f.name=?"
            args.append(folder)
        if q:
            sql += " AND (s.name LIKE ? OR s.note LIKE ?)"
            args += ["%" + q + "%"] * 2
        with self.lock:
            rows = [self._srow(r, full=False) for r in self.db.execute(sql, args)]
        if sort == "net":
            rows.sort(key=lambda x: -((x["stats"] or {}).get("net") or -1e18))
        elif sort == "pf":
            rows.sort(key=lambda x: -((x["stats"] or {}).get("pf") or -1e18))
        else:
            rows.sort(key=lambda x: x["updated_at"] or "", reverse=True)
        rows.sort(key=lambda x: not x["pinned"])
        return rows

    def update_strategy(self, uid, sid, name=None, folder=None, pinned=None, note=None, stats=None, settings=None):
        sets, args = [], []
        with self.lock:
            if not self.db.execute("SELECT 1 FROM strategies WHERE strategy_id=? AND user_id=?", (sid, uid)).fetchone():
                raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
            if name is not None:
                sets.append("name=?"); args.append(name)
            if folder is not None:
                sets.append("folder_id=?"); args.append(self._folder_by_name(uid, folder, create=True))
            if pinned is not None:
                sets.append("pinned=?"); args.append(1 if pinned else 0)
            if note is not None:
                sets.append("note=?"); args.append(note)
            if stats is not None:
                sets.append("stats_json=?"); args.append(json.dumps(stats))
            if settings is not None:
                sets.append("settings_json=?"); args.append(json.dumps(settings, ensure_ascii=False))
            if sets:
                self.db.execute("UPDATE strategies SET %s, updated_at=? WHERE strategy_id=? AND user_id=?" % ", ".join(sets), args + [_now_iso(), sid, uid])
                self.db.commit()

    def import_strategy_raw(self, uid, rec):
        """পুরনো ফাইল-ভল্টের রেকর্ড আইডি/তারিখসহ হুবহু আমদানি (আইডি আগে থাকলে বাদ)"""
        with self.lock:
            if self.db.execute("SELECT 1 FROM strategies WHERE strategy_id=?", (rec["id"],)).fetchone():
                return False
            fid = self._folder_by_name(uid, rec.get("folder") or STORE_GENERAL, create=True)
            now = _now_iso()
            self.db.execute("INSERT INTO strategies VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rec["id"], uid, fid, STORE_SCHEMA, rec.get("name") or "?", rec.get("note") or "", rec.get("inst") or "",
                            json.dumps(rec.get("tags") or []), 1 if rec.get("pinned") else 0, json.dumps(rec.get("settings") or {}, ensure_ascii=False), json.dumps(rec.get("summary")),
                            rec.get("created") or now, rec.get("updated") or now, rec.get("deleted")))
            self.db.commit()
        return True


    def delete_strategy(self, uid, sid, permanent=False):
        with self.lock:
            r = self.db.execute("SELECT deleted_at FROM strategies WHERE strategy_id=? AND user_id=?", (sid, uid)).fetchone()
            if not r:
                raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
            if permanent:
                if r["deleted_at"] is None:
                    raise ValueError("স্থায়ীভাবে মুছতে হলে আগে ট্র্যাশে পাঠান")
                self.db.execute("DELETE FROM strategies WHERE strategy_id=? AND user_id=?", (sid, uid))
            else:
                self.db.execute("UPDATE strategies SET deleted_at=?, updated_at=? WHERE strategy_id=? AND user_id=?", (_now_iso(), _now_iso(), sid, uid))
            self.db.commit()

    def restore_strategy(self, uid, sid):
        with self.lock:
            cur = self.db.execute("UPDATE strategies SET deleted_at=NULL, updated_at=? WHERE strategy_id=? AND user_id=? AND deleted_at IS NOT NULL", (_now_iso(), sid, uid))
            self.db.commit()
            if cur.rowcount == 0:
                raise ValueError("ট্র্যাশে এমন স্ট্র্যাটেজি নেই")

    # ---- পোর্টফোলিও ----
    def list_holdings(self, uid):
        with self.lock:
            return [dict(r, tags=json.loads(r["tags_json"] or "[]")) for r in self.db.execute("SELECT * FROM portfolios WHERE user_id=? ORDER BY updated_at DESC", (uid,))]

    def save_holding(self, uid, h):
        sym = str(h.get("symbol", "")).strip().upper()
        if not sym:
            raise ValueError("সিম্বল দিন")
        hid = h.get("holding_id") or ("hld_" + secrets.token_hex(5))
        vals = (h.get("portfolio_name") or "Main Portfolio", sym, h.get("exchange") or "NSE", h.get("asset_type") or "EQ", float(h.get("qty") or 0), float(h.get("avg_price") or 0),
                float(h.get("target") or 0), float(h.get("sl") or 0), h.get("buy_date") or "", h.get("thesis") or "", json.dumps(h.get("tags") or []), h.get("status") or "OPEN", _now_iso())
        with self.lock:
            if self.db.execute("SELECT 1 FROM portfolios WHERE holding_id=? AND user_id=?", (hid, uid)).fetchone():
                self.db.execute("UPDATE portfolios SET portfolio_name=?,symbol=?,exchange=?,asset_type=?,qty=?,avg_price=?,target=?,sl=?,buy_date=?,thesis=?,tags_json=?,status=?,updated_at=? WHERE holding_id=? AND user_id=?", vals + (hid, uid))
            else:
                if self.db.execute("SELECT 1 FROM portfolios WHERE holding_id=?", (hid,)).fetchone():
                    raise ValueError("এই আইডি অন্য প্রোফাইলের — ব্যবহার করা যাবে না")
                self.db.execute("INSERT INTO portfolios VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (hid, uid) + vals[:11] + (vals[11], vals[12]))
            self.db.commit()
        return hid

    def delete_holding(self, uid, hid):
        with self.lock:
            cur = self.db.execute("DELETE FROM portfolios WHERE holding_id=? AND user_id=?", (hid, uid))
            self.db.commit()
            if cur.rowcount == 0:
                raise ValueError("হোল্ডিং পাওয়া যায়নি")

    # ---- ওয়াচলিস্ট ----
    def list_watchlists(self, uid):
        with self.lock:
            return [{"list_id": r["list_id"], "name": r["name"], "folder_id": r["folder_id"], "symbols": json.loads(r["symbols_json"] or "[]"), "updated_at": r["updated_at"]}
                    for r in self.db.execute("SELECT * FROM watchlists WHERE user_id=? ORDER BY updated_at DESC", (uid,))]

    def save_watchlist(self, uid, w):
        name = (w.get("name") or "").strip()
        if not name:
            raise ValueError("লিস্টের নাম দিন")
        syms = w.get("symbols") or []
        if isinstance(syms, str):
            syms = [{"symbol": x.strip().upper(), "exchange": "NSE"} for x in syms.replace("\n", ",").split(",") if x.strip()]
        lid = w.get("list_id") or ("wl_" + secrets.token_hex(5))
        with self.lock:
            if self.db.execute("SELECT 1 FROM watchlists WHERE list_id=? AND user_id=?", (lid, uid)).fetchone():
                self.db.execute("UPDATE watchlists SET name=?, symbols_json=?, updated_at=? WHERE list_id=? AND user_id=?", (name, json.dumps(syms, ensure_ascii=False), _now_iso(), lid, uid))
            else:
                if self.db.execute("SELECT 1 FROM watchlists WHERE list_id=?", (lid,)).fetchone():
                    raise ValueError("এই আইডি অন্য প্রোফাইলের")
                self.db.execute("INSERT INTO watchlists VALUES(?,?,?,?,?,?)", (lid, uid, w.get("folder_id"), name, json.dumps(syms, ensure_ascii=False), _now_iso()))
            self.db.commit()
        return lid

    def delete_watchlist(self, uid, lid):
        with self.lock:
            cur = self.db.execute("DELETE FROM watchlists WHERE list_id=? AND user_id=?", (lid, uid))
            self.db.commit()
            if cur.rowcount == 0:
                raise ValueError("ওয়াচলিস্ট পাওয়া যায়নি")

    # ---- ট্রেড-সেশন ----
    def save_session(self, uid, s, strategy_id=None):
        closed = s.get("closed") or []
        pnl = float(sum(t.get("net", 0) for t in closed))
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO trade_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (str(s["id"]), uid, strategy_id, s.get("name"), s.get("mode"), s.get("inst"), s.get("status"),
                             float(((s.get("settings") or {}).get("general") or {}).get("capital") or 0), pnl, s.get("from"), s.get("to"),
                             json.dumps(clean(closed), ensure_ascii=False), json.dumps(clean(s.get("events") or []), ensure_ascii=False),
                             json.dumps(clean(s.get("settings") or {}), ensure_ascii=False), s.get("started"), s.get("ended") or (_now_iso() if s.get("status") not in ("running", None) else None)))
            self.db.commit()

    def get_session(self, uid, sid):
        with self.lock:
            r = self.db.execute("SELECT * FROM trade_sessions WHERE session_id=? AND user_id=?", (str(sid), uid)).fetchone()
        if not r:
            return None
        return {"id": r["session_id"], "name": r["name"], "mode": r["mode"], "inst": r["inst"], "status": r["status"], "from": r["from_date"], "to": r["to_date"],
                "closed": json.loads(r["trades_json"] or "[]"), "events": json.loads(r["events_json"] or "[]"), "settings": json.loads(r["settings_json"] or "{}"),
                "started": r["started_at"], "ended": r["ended_at"], "pnl": r["pnl"]}

    def list_sessions(self, uid, limit=30):
        with self.lock:
            rows = self.db.execute("SELECT session_id,name,mode,from_date,to_date,status,pnl,trades_json,started_at FROM trade_sessions WHERE user_id=? ORDER BY started_at DESC LIMIT ?", (uid, limit)).fetchall()
        res = []
        for r in rows:
            try:
                n = len(json.loads(r["trades_json"] or "[]"))
            except Exception:
                n = 0
            res.append({"id": r["session_id"], "name": r["name"], "mode": r["mode"], "from": r["from_date"], "to": r["to_date"], "n": n, "net": r["pnl"], "status": r["status"]})
        return res

    # ---- StoreCommon-এর primitive ----
    def _profile_row(self, uid):
        with self.lock:
            r = self.db.execute("SELECT * FROM profiles WHERE user_id=?", (uid,)).fetchone()
        return dict(r) if r else None

    def _profile_write(self, uid, b_enc, a_enc, l_enc, prefs_json, now):
        with self.lock:
            self.db.execute("UPDATE profiles SET brokers_enc=?, alerts_enc=?, llm_enc=?, prefs_json=?, updated_at=? WHERE user_id=?", (b_enc, a_enc, l_enc, prefs_json, now, uid))
            self.db.commit()

    def _profile_write_brokers(self, uid, b_enc):
        with self.lock:
            self.db.execute("UPDATE profiles SET brokers_enc=? WHERE user_id=?", (b_enc, uid))
            self.db.commit()

    def _wipe_user_data(self, uid):
        with self.lock:
            for t in ("strategies", "portfolios", "watchlists", "trade_sessions"):
                self.db.execute("DELETE FROM %s WHERE user_id=?" % t, (uid,))
            self.db.commit()

    # ---- তথ্য ----
    def counts(self, uid):
        with self.lock:
            g = lambda sql, *a: self.db.execute(sql, a).fetchone()[0]
            return {"strategies": g("SELECT COUNT(*) FROM strategies WHERE user_id=? AND deleted_at IS NULL", uid), "trash": g("SELECT COUNT(*) FROM strategies WHERE user_id=? AND deleted_at IS NOT NULL", uid),
                    "holdings": g("SELECT COUNT(*) FROM portfolios WHERE user_id=?", uid), "watchlists": g("SELECT COUNT(*) FROM watchlists WHERE user_id=?", uid),
                    "sessions": g("SELECT COUNT(*) FROM trade_sessions WHERE user_id=?", uid)}

    def info(self, uid=None):
        try:
            jm = self.db.execute("PRAGMA journal_mode").fetchone()[0]
        except Exception:
            jm = "?"
        return {"engine": "SQLite (%s)" % str(jm).upper(), "path": self.path, "schema_ver": int(self._meta("schema_ver", STORE_SCHEMA)), "mongo": False,
                "counts": self.counts(uid or self.active_user())}

    # ---- ব্যাকআপ / রিস্টোর ----


    # ---- একবার-চলা মাইগ্রেশন ----


class MongoStore(StoreCommon, AppStore):
    """MongoDB ব্যাকএন্ড — SQLiteStore-এর হুবহু পাবলিক মেথড। pymongo লেজি-ইমপোর্ট (না থাকলে অ্যাপ SQLite-এ চলে)।
    শুধু সরল ইকুয়ালিটি-ফিল্টার ব্যবহার করা হয়েছে (সর্টিং/সার্চ পাইথনে), তাই API-সাবসেট ছোট ও ফেক দিয়ে পরীক্ষাযোগ্য।"""
    ENGINE = "MongoDB"

    def __init__(self, uri=None, dbname="greenbull", master_key=None, client=None, key_dir=None):
        self.lock = threading.RLock()
        self.uri = uri or ""
        self.dir = key_dir or os.path.join(os.path.expanduser("~"), ".greenbull_data")
        os.makedirs(self.dir, exist_ok=True)
        self.path = "mongodb://…/" + dbname
        self.box = SecretBox(master_key or SQLiteStore._load_master(self))
        if client is None:
            import pymongo                                       # লেজি
            client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=5000)
            client.admin.command("ping")
        self.cli = client
        self.m = client[dbname]
        for c, keys in (("folders", ["user_id"]), ("strategies", ["user_id"]), ("portfolios", ["user_id"]), ("watchlists", ["user_id"]), ("trade_sessions", ["user_id"])):
            try:
                self.m[c].create_index(keys[0])
            except Exception:
                pass
        self._set_meta_if_absent("schema_ver", STORE_SCHEMA)
        self._ensure_default_user()

    def _col(self, n):
        return self.m[n]

    # ---- meta ----
    def _meta(self, k, default=None):
        d = self._col("schema_meta").find_one({"_id": k})
        return d["val"] if d else default

    def _set_meta(self, k, v):
        self._col("schema_meta").replace_one({"_id": k}, {"_id": k, "val": str(v)}, upsert=True)

    def _set_meta_if_absent(self, k, v):
        if self._meta(k) is None:
            self._set_meta(k, v)

    # ---- users ----
    def _ensure_default_user(self):
        if self._col("users").count_documents({}) == 0:
            self.create_user("Local Trader", user_id="local_admin", role="admin")
        if not self._meta("active_user"):
            us = sorted(self._col("users").find({}), key=lambda d: d["created_at"])
            self._set_meta("active_user", us[0]["_id"])

    def active_user(self):
        u = self._meta("active_user")
        d = self._col("users").find_one({"_id": u}) if u else None
        if d and d.get("is_active"):
            return u
        us = sorted([x for x in self._col("users").find({}) if x.get("is_active")], key=lambda d: d["created_at"])
        return us[0]["_id"] if us else "local_admin"

    def set_active_user(self, uid):
        d = self._col("users").find_one({"_id": uid})
        if not d or not d.get("is_active"):
            raise ValueError("প্রোফাইল পাওয়া যায়নি")
        self._set_meta("active_user", uid)

    @staticmethod
    def _u(d, full=False):
        o = {"user_id": d["_id"], "name": d.get("name"), "phone": d.get("phone"), "email": d.get("email"), "role": d.get("role"), "is_active": int(bool(d.get("is_active"))), "created_at": d.get("created_at")}
        if full:
            o["updated_at"] = d.get("updated_at")
        return o

    def list_users(self):
        return [self._u(d) for d in sorted((x for x in self._col("users").find({}) if x.get("is_active")), key=lambda d: d["created_at"])]

    def get_user(self, uid):
        d = self._col("users").find_one({"_id": uid})
        return self._u(d, True) if d else None

    def create_user(self, name, phone="", email="", user_id=None, role="user", password=None):
        uid = user_id or ("usr_" + secrets.token_hex(4))
        if self._col("users").find_one({"_id": uid}):
            raise ValueError("এই user_id আগেই আছে")
        ph = ""
        if password:
            salt = secrets.token_bytes(16)
            ph = "pbkdf2$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100000)).decode()
        now = _now_iso()
        self._col("users").insert_one({"_id": uid, "name": name or "ইউজার", "phone": phone, "email": email, "pass_hash": ph, "role": role, "is_active": 1, "created_at": now, "updated_at": now})
        parts = default_profile_parts()
        self._col("profiles").replace_one({"_id": uid}, {"_id": uid, "brokers_enc": self.box.encrypt(json.dumps(parts["brokers"])), "alerts_enc": self.box.encrypt(json.dumps(parts["alerts"])),
                                                         "llm_enc": self.box.encrypt(json.dumps(parts["llm"])), "prefs_json": json.dumps(parts["prefs"]), "updated_at": now}, upsert=True)
        for i, fn in enumerate(STORE_DEFAULT_FOLDERS):
            fid = "fl_" + secrets.token_hex(4)
            self._col("folders").insert_one({"_id": fid, "user_id": uid, "name": fn, "kind": "strategy", "sort_order": i, "created_at": now})
        return uid

    def update_user(self, uid, fields):
        ok = {k: str(fields[k]) for k in ("name", "phone", "email") if k in fields}
        if not ok:
            return
        if not self._col("users").find_one({"_id": uid}):
            raise ValueError("প্রোফাইল পাওয়া যায়নি")
        ok["updated_at"] = _now_iso()
        self._col("users").update_one({"_id": uid}, {"$set": ok})

    # ---- profile primitives ----
    def _profile_row(self, uid):
        d = self._col("profiles").find_one({"_id": uid})
        return dict(d) if d else None

    def _profile_write(self, uid, b_enc, a_enc, l_enc, prefs_json, now):
        self._col("profiles").update_one({"_id": uid}, {"$set": {"brokers_enc": b_enc, "alerts_enc": a_enc, "llm_enc": l_enc, "prefs_json": prefs_json, "updated_at": now}})

    def _profile_write_brokers(self, uid, b_enc):
        self._col("profiles").update_one({"_id": uid}, {"$set": {"brokers_enc": b_enc}})

    def _wipe_user_data(self, uid):
        for c in ("strategies", "portfolios", "watchlists", "trade_sessions"):
            self._col(c).delete_many({"user_id": uid})

    # ---- folders ----
    def list_folders(self, uid, kind="strategy"):
        rows = [d for d in self._col("folders").find({"user_id": uid}) if d.get("kind") == kind]
        rows.sort(key=lambda d: (d.get("sort_order", 0), d.get("created_at", "")))
        return [{"folder_id": d["_id"], "name": d["name"], "kind": d["kind"], "sort_order": d.get("sort_order", 0)} for d in rows]

    def _folder_by_name(self, uid, name, kind="strategy", create=False):
        for f in self.list_folders(uid, kind):
            if f["name"] == name:
                return f["folder_id"]
        return self.create_folder(uid, name, kind) if create else None

    def create_folder(self, uid, name, kind="strategy"):
        name = (name or "").strip()
        if not name:
            raise ValueError("ফোল্ডারের নাম দিন")
        fl = self.list_folders(uid, kind)
        if any(f["name"] == name for f in fl):
            raise ValueError("এই নামে ফোল্ডার আছে")
        fid = "fl_" + secrets.token_hex(4)
        self._col("folders").insert_one({"_id": fid, "user_id": uid, "name": name, "kind": kind, "sort_order": len(fl), "created_at": _now_iso()})
        return fid

    def _own_folder(self, uid, fid):
        d = self._col("folders").find_one({"_id": fid})
        if not d or d["user_id"] != uid:
            raise ValueError("ফোল্ডার পাওয়া যায়নি")
        return d

    def rename_folder(self, uid, folder_id, name):
        name = (name or "").strip()
        if not name:
            raise ValueError("নাম দিন")
        d = self._own_folder(uid, folder_id)
        if d["name"] == STORE_GENERAL:
            raise ValueError("'%s' ফোল্ডারের নাম বদলানো যায় না" % STORE_GENERAL)
        self._col("folders").update_one({"_id": folder_id}, {"$set": {"name": name}})

    def delete_folder(self, uid, folder_id):
        d = self._own_folder(uid, folder_id)
        if d["name"] == STORE_GENERAL:
            raise ValueError("'%s' ফোল্ডার মোছা যায় না" % STORE_GENERAL)
        gid = self._folder_by_name(uid, STORE_GENERAL, d["kind"], create=True)
        for c in ("strategies", "watchlists"):
            for x in self._col(c).find({"user_id": uid}):
                if x.get("folder_id") == folder_id:
                    self._col(c).update_one({"_id": x["_id"]}, {"$set": {"folder_id": gid}})
        self._col("folders").delete_one({"_id": folder_id})

    # ---- strategies ----
    def _fname(self, uid, fid):
        for f in self.list_folders(uid):
            if f["folder_id"] == fid:
                return f["name"]
        return None

    def _srow(self, uid, d, full=True):
        o = {"id": d["_id"], "name": d["name"], "note": d.get("note") or "", "inst": d.get("inst") or "", "folder_id": d.get("folder_id"), "pinned": bool(d.get("pinned")),
             "tags": json.loads(d.get("tags_json") or "[]"), "stats": json.loads(d.get("stats_json") or "null"), "created_at": d.get("created_at"), "updated_at": d.get("updated_at"),
             "deleted_at": d.get("deleted_at"), "schema_ver": d.get("schema_ver"), "folder": self._fname(uid, d.get("folder_id"))}
        if full:
            o["settings"] = json.loads(d.get("settings_json") or "{}")
        return o

    def _own_strat(self, uid, sid):
        d = self._col("strategies").find_one({"_id": sid})
        return d if (d and d["user_id"] == uid) else None

    def save_strategy(self, uid, name, settings, folder=None, note="", stats=None, inst="", strategy_id=None, tags=None):
        name = (name or "").strip()
        if not name:
            raise ValueError("স্ট্র্যাটেজির নাম দিন")
        now = _now_iso()
        fid = self._folder_by_name(uid, folder or STORE_GENERAL, create=True)
        if strategy_id:
            d = self._own_strat(uid, strategy_id)
            if not d or d.get("deleted_at"):
                raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
            self._col("strategies").update_one({"_id": strategy_id}, {"$set": {"name": name, "note": note, "inst": inst, "folder_id": fid, "settings_json": json.dumps(settings, ensure_ascii=False),
                                                                            "stats_json": json.dumps(stats), "updated_at": now, "schema_ver": STORE_SCHEMA}})
            return strategy_id
        sid = "st_" + secrets.token_hex(6)
        self._col("strategies").insert_one({"_id": sid, "user_id": uid, "folder_id": fid, "schema_ver": STORE_SCHEMA, "name": name, "note": note, "inst": inst, "tags_json": json.dumps(tags or []),
                                            "pinned": 0, "settings_json": json.dumps(settings, ensure_ascii=False), "stats_json": json.dumps(stats), "created_at": now, "updated_at": now, "deleted_at": None})
        return sid

    def import_strategy_raw(self, uid, rec):
        if self._col("strategies").find_one({"_id": rec["id"]}):
            return False
        fid = self._folder_by_name(uid, rec.get("folder") or STORE_GENERAL, create=True)
        now = _now_iso()
        self._col("strategies").insert_one({"_id": rec["id"], "user_id": uid, "folder_id": fid, "schema_ver": STORE_SCHEMA, "name": rec.get("name") or "?", "note": rec.get("note") or "", "inst": rec.get("inst") or "",
                                            "tags_json": json.dumps(rec.get("tags") or []), "pinned": 1 if rec.get("pinned") else 0, "settings_json": json.dumps(rec.get("settings") or {}, ensure_ascii=False),
                                            "stats_json": json.dumps(rec.get("summary")), "created_at": rec.get("created") or now, "updated_at": rec.get("updated") or now, "deleted_at": rec.get("deleted")})
        return True

    def get_strategy(self, uid, sid):
        d = self._own_strat(uid, sid)
        return self._srow(uid, d) if d else None

    def list_strategies(self, uid, folder="ALL", trash=False, q="", sort="updated"):
        rows = []
        for d in self._col("strategies").find({"user_id": uid}):
            if bool(d.get("deleted_at")) != bool(trash):
                continue
            r = self._srow(uid, d, full=False)
            if folder and folder != "ALL" and r["folder"] != folder:
                continue
            if q and q.lower() not in (r["name"] or "").lower() and q.lower() not in (r["note"] or "").lower():
                continue
            rows.append(r)
        if sort == "net":
            rows.sort(key=lambda x: -((x["stats"] or {}).get("net") or -1e18))
        elif sort == "pf":
            rows.sort(key=lambda x: -((x["stats"] or {}).get("pf") or -1e18))
        else:
            rows.sort(key=lambda x: x["updated_at"] or "", reverse=True)
        rows.sort(key=lambda x: not x["pinned"])
        return rows

    def update_strategy(self, uid, sid, name=None, folder=None, pinned=None, note=None, stats=None, settings=None):
        if not self._own_strat(uid, sid):
            raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
        st = {}
        if name is not None:
            st["name"] = name
        if folder is not None:
            st["folder_id"] = self._folder_by_name(uid, folder, create=True)
        if pinned is not None:
            st["pinned"] = 1 if pinned else 0
        if note is not None:
            st["note"] = note
        if stats is not None:
            st["stats_json"] = json.dumps(stats)
        if settings is not None:
            st["settings_json"] = json.dumps(settings, ensure_ascii=False)
        if st:
            st["updated_at"] = _now_iso()
            self._col("strategies").update_one({"_id": sid}, {"$set": st})

    def delete_strategy(self, uid, sid, permanent=False):
        d = self._own_strat(uid, sid)
        if not d:
            raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
        if permanent:
            if not d.get("deleted_at"):
                raise ValueError("স্থায়ীভাবে মুছতে হলে আগে ট্র্যাশে পাঠান")
            self._col("strategies").delete_one({"_id": sid})
        else:
            self._col("strategies").update_one({"_id": sid}, {"$set": {"deleted_at": _now_iso(), "updated_at": _now_iso()}})

    def restore_strategy(self, uid, sid):
        d = self._own_strat(uid, sid)
        if not d or not d.get("deleted_at"):
            raise ValueError("ট্র্যাশে এমন স্ট্র্যাটেজি নেই")
        self._col("strategies").update_one({"_id": sid}, {"$set": {"deleted_at": None, "updated_at": _now_iso()}})

    # ---- portfolio / watchlist ----
    def list_holdings(self, uid):
        rows = sorted(self._col("portfolios").find({"user_id": uid}), key=lambda d: d.get("updated_at") or "", reverse=True)
        out = []
        for d in rows:
            o = {k: v for k, v in d.items() if k != "_id"}
            o["holding_id"] = d["_id"]
            o["tags"] = json.loads(o.get("tags_json") or "[]")
            out.append(o)
        return out

    def save_holding(self, uid, h):
        sym = str(h.get("symbol", "")).strip().upper()
        if not sym:
            raise ValueError("সিম্বল দিন")
        hid = h.get("holding_id") or ("hld_" + secrets.token_hex(5))
        old = self._col("portfolios").find_one({"_id": hid})
        if old and old["user_id"] != uid:
            raise ValueError("এই আইডি অন্য প্রোফাইলের — ব্যবহার করা যাবে না")
        doc = {"_id": hid, "user_id": uid, "portfolio_name": h.get("portfolio_name") or "Main Portfolio", "symbol": sym, "exchange": h.get("exchange") or "NSE", "asset_type": h.get("asset_type") or "EQ",
               "qty": float(h.get("qty") or 0), "avg_price": float(h.get("avg_price") or 0), "target": float(h.get("target") or 0), "sl": float(h.get("sl") or 0), "buy_date": h.get("buy_date") or "",
               "thesis": h.get("thesis") or "", "tags_json": json.dumps(h.get("tags") or []), "status": h.get("status") or "OPEN", "updated_at": _now_iso()}
        self._col("portfolios").replace_one({"_id": hid}, doc, upsert=True)
        return hid

    def delete_holding(self, uid, hid):
        d = self._col("portfolios").find_one({"_id": hid})
        if not d or d["user_id"] != uid:
            raise ValueError("হোল্ডিং পাওয়া যায়নি")
        self._col("portfolios").delete_one({"_id": hid})

    def list_watchlists(self, uid):
        rows = sorted(self._col("watchlists").find({"user_id": uid}), key=lambda d: d.get("updated_at") or "", reverse=True)
        return [{"list_id": d["_id"], "name": d["name"], "folder_id": d.get("folder_id"), "symbols": json.loads(d.get("symbols_json") or "[]"), "updated_at": d.get("updated_at")} for d in rows]

    def save_watchlist(self, uid, w):
        name = (w.get("name") or "").strip()
        if not name:
            raise ValueError("লিস্টের নাম দিন")
        syms = w.get("symbols") or []
        if isinstance(syms, str):
            syms = [{"symbol": x.strip().upper(), "exchange": "NSE"} for x in syms.replace("\n", ",").split(",") if x.strip()]
        lid = w.get("list_id") or ("wl_" + secrets.token_hex(5))
        old = self._col("watchlists").find_one({"_id": lid})
        if old and old["user_id"] != uid:
            raise ValueError("এই আইডি অন্য প্রোফাইলের")
        self._col("watchlists").replace_one({"_id": lid}, {"_id": lid, "user_id": uid, "folder_id": w.get("folder_id") or (old or {}).get("folder_id"), "name": name,
                                                           "symbols_json": json.dumps(syms, ensure_ascii=False), "updated_at": _now_iso()}, upsert=True)
        return lid

    def delete_watchlist(self, uid, lid):
        d = self._col("watchlists").find_one({"_id": lid})
        if not d or d["user_id"] != uid:
            raise ValueError("ওয়াচলিস্ট পাওয়া যায়নি")
        self._col("watchlists").delete_one({"_id": lid})

    # ---- sessions ----
    def save_session(self, uid, s, strategy_id=None):
        closed = s.get("closed") or []
        key = uid + ":" + str(s["id"])
        self._col("trade_sessions").replace_one({"_id": key}, {"_id": key, "session_id": str(s["id"]), "user_id": uid, "strategy_id": strategy_id, "name": s.get("name"), "mode": s.get("mode"), "inst": s.get("inst"),
            "status": s.get("status"), "capital": float(((s.get("settings") or {}).get("general") or {}).get("capital") or 0), "pnl": float(sum(t.get("net", 0) for t in closed)),
            "from_date": s.get("from"), "to_date": s.get("to"), "trades_json": json.dumps(clean(closed), ensure_ascii=False), "events_json": json.dumps(clean(s.get("events") or []), ensure_ascii=False),
            "settings_json": json.dumps(clean(s.get("settings") or {}), ensure_ascii=False), "started_at": s.get("started"),
            "ended_at": s.get("ended") or (_now_iso() if s.get("status") not in ("running", None) else None)}, upsert=True)

    def get_session(self, uid, sid):
        d = self._col("trade_sessions").find_one({"_id": uid + ":" + str(sid)})
        if not d:
            return None
        return {"id": d["session_id"], "name": d["name"], "mode": d["mode"], "inst": d["inst"], "status": d["status"], "from": d["from_date"], "to": d["to_date"],
                "closed": json.loads(d["trades_json"] or "[]"), "events": json.loads(d["events_json"] or "[]"), "settings": json.loads(d["settings_json"] or "{}"),
                "started": d["started_at"], "ended": d["ended_at"], "pnl": d["pnl"]}

    def list_sessions(self, uid, limit=30):
        rows = sorted(self._col("trade_sessions").find({"user_id": uid}), key=lambda d: d.get("started_at") or "", reverse=True)[:limit]
        return [{"id": d["session_id"], "name": d["name"], "mode": d["mode"], "from": d["from_date"], "to": d["to_date"], "n": len(json.loads(d["trades_json"] or "[]")), "net": d["pnl"], "status": d["status"]} for d in rows]

    def counts(self, uid):
        n = lambda c, **f: sum(1 for _ in self._col(c).find({"user_id": uid, **f}))
        st = list(self._col("strategies").find({"user_id": uid}))
        return {"strategies": sum(1 for d in st if not d.get("deleted_at")), "trash": sum(1 for d in st if d.get("deleted_at")), "holdings": n("portfolios"), "watchlists": n("watchlists"), "sessions": n("trade_sessions")}

    def info(self, uid=None):
        return {"engine": "MongoDB", "path": self.path, "schema_ver": int(self._meta("schema_ver", STORE_SCHEMA)), "mongo": True, "counts": self.counts(uid or self.active_user())}


def migrate_sqlite_to_mongo(sqlite_path, mongo_uri, dbname="greenbull", client=None):
    """--migrate-to-mongo: SQLite → MongoDB হুবহু কপি (আইডিসহ; এনক্রিপ্টেড সিক্রেট যেমন আছে তেমনই — তাই একই মাস্টার-কী লাগবে)"""
    src = SQLiteStore(sqlite_path)
    dst = MongoStore(mongo_uri, dbname, master_key=None, client=client, key_dir=src.dir)
    pk = {"users": "user_id", "profiles": "user_id", "folders": "folder_id", "strategies": "strategy_id", "portfolios": "holding_id", "watchlists": "list_id"}
    n = {}
    with src.lock:
        for t, k in pk.items():
            c = 0
            for r in src.db.execute("SELECT * FROM %s" % t):
                d = dict(r)
                d["_id"] = d[k] if t not in ("folders",) else d["folder_id"]
                dst._col(t).replace_one({"_id": d["_id"]}, d, upsert=True)
                c += 1
            n[t] = c
        c = 0
        for r in src.db.execute("SELECT * FROM trade_sessions"):
            d = dict(r)
            d["_id"] = d["user_id"] + ":" + d["session_id"]
            dst._col("trade_sessions").replace_one({"_id": d["_id"]}, d, upsert=True)
            c += 1
        n["trade_sessions"] = c
    dst._set_meta("active_user", src.active_user())
    for k in ("mig_presets", "mig_paper", "mig_vault"):
        if src._meta(k):
            dst._set_meta(k, src._meta(k))
    return n


STORE = None


def init_store(app_data_dir):
    """GB_MONGO_URI থাকলে MongoDB (pymongo লাগবে), না হলে/ব্যর্থ হলে SQLite"""
    global STORE
    uri = os.environ.get("GB_MONGO_URI")
    if uri:
        try:
            STORE = MongoStore(uri, os.environ.get("GB_MONGO_DB", "greenbull"), key_dir=app_data_dir)
            print("✔ MongoDB ব্যবহার হচ্ছে")
            return STORE
        except Exception as e:
            print("⚠ MongoDB সংযোগ ব্যর্থ (%s) — SQLite ব্যবহার হচ্ছে।" % e)
    STORE = SQLiteStore(os.path.join(app_data_dir, "gb_app.db"))
    return STORE


def app_data_dir(db_dir=None):
    d = os.environ.get("GB_DATA_DIR")
    cands = [d] if d else []
    if db_dir:
        cands.append(os.path.join(db_dir, "app_data"))
    cands.append(os.path.join(os.path.expanduser("~"), ".greenbull_data"))
    for c in cands:
        try:
            os.makedirs(c, exist_ok=True)
            tp = os.path.join(c, ".w")
            open(tp, "w").close()
            os.remove(tp)
            return c
        except Exception:
            continue
    raise RuntimeError("ইউজার-ডেটার জন্য লেখার মতো ফোল্ডার পাওয়া যায়নি")


def get_current_user(handler=None):
    """একটিমাত্র হুক: এখন সক্রিয় লোকাল প্রোফাইল; পরে JWT/কুকি-অথেন্টিকেশনে বদলালেও রুট বদলাতে হবে না"""
    return STORE.active_user() if STORE else "local_admin"


# ---------------- অ্যালার্ট ----------------
ALERT_EVENT_MAP = {"ENTRY": "entry_exit", "EXIT": "entry_exit", "PARTIAL": "partial", "KILL": "kill_switch", "FEED_ERROR": "feed_error", "EOD": "eod_summary"}


def _http_get_post(url, data=None, timeout=12):
    try:
        import requests
        r = requests.post(url, json=data, timeout=timeout) if data is not None else requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
        return r.status_code, r.text[:300]
    except ImportError:
        import urllib.request, urllib.error
        try:
            req = urllib.request.Request(url, data=(json.dumps(data).encode() if data is not None else None), headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")[:300]
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")[:300]


def _send_tg(al, text):
    t = al.get("telegram", {})
    return _http_get_post("https://api.telegram.org/bot%s/sendMessage" % t.get("token", ""), {"chat_id": t.get("chat_id", ""), "text": text})


def _send_wa(al, text):
    from urllib.parse import quote
    w = al.get("whatsapp", {})
    return _http_get_post("https://api.callmebot.com/whatsapp.php?phone=%s&text=%s&apikey=%s" % (quote(str(w.get("phone", "")).replace(" ", "")), quote(text), quote(str(w.get("apikey", "")))))


def send_alert(uid, event_type, title, body=""):
    """ইভেন্ট-টগল দেখে Telegram/WhatsApp-এ ডেমন-থ্রেডে (১২ সেকেন্ড টাইমআউট) পাঠায় — লাইভ লুপ কখনো আটকায় না"""
    if STORE is None:
        return False
    try:
        al = STORE.get_profile_secret(uid)["alerts"]
    except Exception:
        return False
    key = ALERT_EVENT_MAP.get(event_type, event_type)
    if not al.get("events", {}).get(key, False):
        return False
    text = "%s\n%s" % (title, body) if body else title
    chans = []
    if al.get("telegram", {}).get("on") and al["telegram"].get("token") and al["telegram"].get("chat_id"):
        chans.append(_send_tg)
    if al.get("whatsapp", {}).get("on") and al["whatsapp"].get("phone") and al["whatsapp"].get("apikey"):
        chans.append(_send_wa)
    if not chans:
        return False

    def go():
        for f in chans:
            try:
                f(al, text)
            except Exception:
                pass
    threading.Thread(target=go, daemon=True).start()
    return True


def test_alert(uid, channel):
    al = STORE.get_profile_secret(uid)["alerts"]
    try:
        if channel == "telegram":
            t = al["telegram"]
            if not t.get("token") or not t.get("chat_id"):
                return {"ok": False, "msg": "Telegram Bot Token ও Chat ID দুটোই দিন (সেভ করে তারপর টেস্ট)"}
            st, body = _send_tg(al, "✅ Green Bull: Telegram অ্যালার্ট সংযোগ ঠিক আছে")
        elif channel == "whatsapp":
            w = al["whatsapp"]
            if not w.get("phone") or not w.get("apikey"):
                return {"ok": False, "msg": "WhatsApp নম্বর (+91...) ও CallMeBot API Key দুটোই দিন (সেভ করে তারপর টেস্ট)"}
            st, body = _send_wa(al, "✅ Green Bull: WhatsApp অ্যালার্ট সংযোগ ঠিক আছে")
        else:
            return {"ok": False, "msg": "অজানা চ্যানেল"}
    except Exception as e:
        return {"ok": False, "msg": "নেটওয়ার্ক ত্রুটি: %s" % e}
    ok = 200 <= st < 300
    return {"ok": ok, "status": st, "msg": ("✅ বার্তা পাঠানো হয়েছে (HTTP %d)" % st) if ok else "❌ ব্যর্থ — HTTP %d: %s" % (st, body[:120])}


def profile_token(uid, broker="upstox"):
    """সক্রিয় ব্রোকারের ডিক্রিপ্ট করা টোকেন; প্রোফাইলে না থাকলে ''"""
    try:
        b = STORE.get_profile_secret(uid)["brokers"].get(broker, {})
        return (b.get("access_token") or b.get("token") or "").strip()
    except Exception:
        return ""


def sync_token_file(token):
    """লোকাল মোডে প্রোফাইলের Upstox-টোকেন আবার upstox_token.txt-এ লিখি, যাতে downloader.py/options.py আগের মতো চলে"""
    d = (DATA.get("src") or {}).get("db_dir")
    if not d or not token:
        return False
    try:
        fp = os.path.join(d, "upstox_token.txt")
        with open(fp + ".tmp", "w", encoding="utf-8") as f:
            f.write(token)
        os.replace(fp + ".tmp", fp)
        return True
    except Exception:
        return False


def profile_api(path, body, uid):
    """/api/profile/* — সব uid-স্কোপড"""
    S = STORE
    if path == "get":
        return {"user": S.get_user(uid), "profile": S.get_profile(uid), "db": S.info(uid), "users": S.list_users(), "active": uid}
    if path == "save":
        r = S.save_profile(uid, body or {})
        if r["upstox_token_changed"]:
            sync_token_file(r["upstox_token"])
        return profile_api("get", {}, uid)
    if path == "list":
        return {"users": S.list_users(), "active": uid}
    if path == "create":
        nid = S.create_user(body.get("name"), body.get("phone", ""), body.get("email", ""))
        S.set_active_user(nid)
        return {"ok": True, "user_id": nid}
    if path == "switch":
        S.set_active_user(str(body.get("user_id", "")))
        return {"ok": True, "user_id": body.get("user_id")}
    if path == "test-alert":
        return test_alert(uid, str(body.get("channel", "")))
    if path == "test-broker":
        return live_selftest(body.get("inst") or (DATA.get("src") or {}).get("inst") or "N50", body.get("provider", "upstox"))
    if path == "backup":
        return S.export_user_bundle(uid, bool(body.get("include_secrets")))
    if path == "restore":
        b = body.get("bundle")
        if isinstance(b, str):
            b = json.loads(b)
        return {"ok": True, "imported": S.import_user_bundle(uid, b, body.get("mode", "merge"))}
    raise ValueError("অজানা প্রোফাইল-API: " + path)



def list_api(path, b, uid):
    """/api/portfolio/*, /api/watchlist/*"""
    S = STORE
    kind, op = path.split("/", 1)
    if kind == "portfolio":
        if op == "list":
            return {"items": S.list_holdings(uid)}
        if op == "save":
            return {"ok": True, "id": S.save_holding(uid, b)}
        if op == "delete":
            S.delete_holding(uid, b.get("holding_id")); return {"ok": True}
    if kind == "watchlist":
        if op == "list":
            return {"items": S.list_watchlists(uid)}
        if op == "save":
            return {"ok": True, "id": S.save_watchlist(uid, b)}
        if op == "delete":
            S.delete_watchlist(uid, b.get("list_id")); return {"ok": True}
    raise ValueError("অজানা API: " + path)

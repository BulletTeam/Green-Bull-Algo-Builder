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
        import stat
        import tempfile
        import fcntl
        kp = os.path.join(self.dir, ".master.key")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        dfd = os.open(self.dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(dfd, fcntl.LOCK_EX)
            try:
                fd = os.open(kp, flags)
            except FileNotFoundError:
                existing_db = getattr(self, "path", None)
                if existing_db and os.path.isfile(existing_db) and os.path.getsize(existing_db):
                    raise ValueError("Restore the original master key for the existing database")
                tmp_path = None
                try:
                    with tempfile.NamedTemporaryFile(dir=self.dir, prefix=".gb-key-", delete=False) as tmp:
                        tmp_path = tmp.name
                        tmp.write(secrets.token_hex(32).encode("ascii"))
                        tmp.flush()
                        os.fsync(tmp.fileno())
                    os.replace(tmp_path, kp)
                    os.fsync(dfd)
                finally:
                    if tmp_path is not None:
                        try:
                            os.unlink(tmp_path)
                        except FileNotFoundError:
                            pass
                fd = os.open(kp, flags)
            with os.fdopen(fd, "rb") as src:
                info = os.fstat(src.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise PermissionError("Master key must be a private file owned by the current user")
                key = src.read(4097)
                if not key.strip() or len(key) > 4096:
                    raise ValueError("Invalid master key file")
                return key.decode("utf-8").strip()
        finally:
            os.close(dfd)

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
            CREATE TABLE IF NOT EXISTS strategy_revisions (
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                strategy_id TEXT NOT NULL REFERENCES strategies(strategy_id) ON DELETE CASCADE,
                snapshot_hash TEXT NOT NULL, name TEXT NOT NULL, inst TEXT NOT NULL,
                settings_json TEXT NOT NULL, created_at TEXT NOT NULL,
                PRIMARY KEY(user_id,strategy_id,snapshot_hash));
            CREATE TABLE IF NOT EXISTS completed_backtests (
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                run_id TEXT NOT NULL, strategy_id TEXT NOT NULL UNIQUE REFERENCES strategies(strategy_id) ON DELETE CASCADE,
                snapshot_hash TEXT NOT NULL, report_json TEXT NOT NULL, charts BLOB NOT NULL,
                PRIMARY KEY(user_id,run_id));
            CREATE TABLE IF NOT EXISTS portfolios (holding_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                portfolio_name TEXT DEFAULT 'Main Portfolio', symbol TEXT, exchange TEXT DEFAULT 'NSE', asset_type TEXT DEFAULT 'EQ', qty REAL, avg_price REAL,
                target REAL, sl REAL, buy_date TEXT, thesis TEXT, tags_json TEXT, status TEXT DEFAULT 'OPEN', updated_at TEXT);
            CREATE TABLE IF NOT EXISTS watchlists (list_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, folder_id TEXT,
                name TEXT, symbols_json TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS trade_sessions (session_id TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                strategy_id TEXT, name TEXT, mode TEXT, inst TEXT, status TEXT, capital REAL, pnl REAL, from_date TEXT, to_date TEXT, trades_json TEXT,
                events_json TEXT, settings_json TEXT, started_at TEXT, ended_at TEXT, PRIMARY KEY (user_id, session_id));
            CREATE TABLE IF NOT EXISTS paper_archive_state (
                user_id TEXT NOT NULL, session_id TEXT NOT NULL, state_json TEXT NOT NULL,
                PRIMARY KEY(user_id, session_id), FOREIGN KEY(user_id, session_id)
                REFERENCES trade_sessions(user_id, session_id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS ai_memory (mem_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, kind TEXT, symbol TEXT,
                regime_tag TEXT, summary_json TEXT, keywords TEXT, created_at TEXT);
            CREATE TABLE IF NOT EXISTS ai_chat_log (msg_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, thread_key TEXT, tab TEXT,
                role TEXT, content TEXT, meta_json TEXT, created_at TEXT);
            CREATE INDEX IF NOT EXISTS ix_mem_u ON ai_memory(user_id, created_at);
            CREATE INDEX IF NOT EXISTS ix_chat_u ON ai_chat_log(user_id, thread_key, created_at);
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
        if "run_id" in r.keys() and r["run_id"]:
            d["run_id"]=r["run_id"]
        if full:
            d["settings"] = json.loads(r["settings_json"] or "{}")
        return d

    def _retain_strategy_revision(self, uid, sid, name, inst, settings, now):
        raw=paper_snapshot_json(settings)
        digest=hashlib.sha256(raw.encode("utf-8")).hexdigest()
        self.db.execute("""INSERT INTO strategy_revisions
            (user_id,strategy_id,snapshot_hash,name,inst,settings_json,created_at)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,strategy_id,snapshot_hash) DO NOTHING""",
            (uid,sid,digest,name,inst or "",raw,now))
        retained=self.db.execute("""SELECT inst,settings_json FROM strategy_revisions
            WHERE user_id=? AND strategy_id=? AND snapshot_hash=?""",(uid,sid,digest)).fetchone()
        if retained["inst"]!=(inst or "") or retained["settings_json"]!=raw:
            raise ValueError("Revision identity conflicts with a saved instrument; Save As a new strategy")

    def paper_revision_items(self, uid, sid):
        """Only explicit saved snapshots, including exact retained backtests."""
        with self.lock:
            rows=self.db.execute("""SELECT r.snapshot_hash,r.name,r.inst,r.created_at
                FROM strategy_revisions r JOIN strategies s
                ON s.strategy_id=r.strategy_id AND s.user_id=r.user_id
                WHERE r.user_id=? AND r.strategy_id=? AND s.deleted_at IS NULL
                ORDER BY r.created_at DESC,r.snapshot_hash""",(uid,sid)).fetchall()
            out=[dict(r) for r in rows]
            # Pre-GB-08-10 completed reports have an authentic saved snapshot,
            # unlike mutable summary-only Library records.
            old=self.db.execute("""SELECT b.snapshot_hash,s.name,s.created_at,
                       json_extract(b.report_json,'$.report.archive.instrument') AS inst
                FROM completed_backtests b JOIN strategies s
                ON s.strategy_id=b.strategy_id AND s.user_id=b.user_id
                WHERE b.user_id=? AND b.strategy_id=? AND s.deleted_at IS NULL
                AND NOT EXISTS(SELECT 1 FROM strategy_revisions r WHERE r.user_id=b.user_id
                    AND r.strategy_id=b.strategy_id AND r.snapshot_hash=b.snapshot_hash)""",(uid,sid)).fetchone()
            if old and old["inst"]:
                # The actual snapshot digest is rechecked before execution.
                out.append(dict(old))
        return out

    def get_paper_revision(self, uid, sid, digest):
        with self.lock:
            row=self.db.execute("""SELECT r.name,r.inst,r.settings_json FROM strategy_revisions r
                JOIN strategies s ON s.strategy_id=r.strategy_id AND s.user_id=r.user_id
                WHERE r.user_id=? AND r.strategy_id=? AND r.snapshot_hash=? AND s.deleted_at IS NULL""",
                (uid,sid,digest)).fetchone()
            if row:
                saved=dict(name=row["name"],inst=row["inst"],settings=json.loads(row["settings_json"]))
            else:
                old=self.db.execute("""SELECT b.report_json,s.name FROM completed_backtests b
                    JOIN strategies s ON s.strategy_id=b.strategy_id AND s.user_id=b.user_id
                    WHERE b.user_id=? AND b.strategy_id=? AND b.snapshot_hash=? AND s.deleted_at IS NULL""",
                    (uid,sid,digest)).fetchone()
                if not old:return None
                receipt=json.loads(old["report_json"])["report"]
                saved=dict(name=old["name"],inst=receipt.get("archive",{}).get("instrument"),
                           settings=receipt["settings"])
            if paper_snapshot_hash(saved["settings"])!=digest:
                raise ValueError("Saved strategy revision hash mismatch")
            return saved

    def save_strategy(self, uid, name, settings, folder=None, note="", stats=None, inst="", strategy_id=None, tags=None):
        name = (name or "").strip()
        if not name:
            raise ValueError("স্ট্র্যাটেজির নাম দিন")
        now = _now_iso()
        # Validate before any write; settings and their revision commit together.
        paper_snapshot_json(settings)
        with self.lock, self.db:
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
            self._retain_strategy_revision(uid,sid,name,inst,settings,now)
        return sid

    def save_completed_backtest(self, uid, run_id, inst, result, charts, folder=None):
        """Atomic, owner-scoped historical copy; retries never overwrite it."""
        import zlib
        if not isinstance(run_id,str) or not re.fullmatch(r"[0-9a-f]{32}",run_id):
            raise ValueError("Invalid completed run identity")
        receipt=result["report"]
        settings=receipt["settings"]
        digest=receipt["settings_sha256"]
        sid="st_"+run_id
        canonical=lambda value:json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
        if hashlib.sha256(canonical(settings).encode("utf-8")).hexdigest()!=digest:
            raise ValueError("Completed run settings digest mismatch")
        frozen=copy.deepcopy(result)
        frozen["saved_run"]={"run_id":run_id,"strategy_id":sid,"snapshot_hash":digest}
        report_json=canonical(frozen)
        chart_json=canonical(charts).encode("utf-8")
        if len(report_json.encode("utf-8"))>16*1024*1024 or len(chart_json)>64*1024*1024:
            raise ValueError("Completed report exceeds storage limit; narrow the date range")
        with self.lock:
            existing=self.db.execute("SELECT report_json,snapshot_hash FROM completed_backtests WHERE user_id=? AND run_id=?",(uid,run_id)).fetchone()
            if existing:
                if existing["report_json"]!=report_json:
                    raise ValueError("Conflicting completed run identity")
                return json.loads(existing["report_json"])
            if not self.get_user(uid):
                raise ValueError("Backtest owner unavailable")
            fid=self._folder_by_name(uid,folder) if isinstance(folder,str) else None
            if fid is None:fid=self._folder_by_name(uid,STORE_GENERAL,create=True)
            a=frozen["stats"]["all"];m=frozen["meta"]
            summary=dict(n=a["n"],net=a["net"],dd=a["dd"],pf=a.get("pf"),win=a.get("win"),from_=m.get("from"),to=m.get("to"))
            summary["from"]=summary.pop("from_")
            now=_now_iso()
            name="Backtest "+(inst or "Strategy")+" "+run_id[:8]
            with self.db:
                self.db.execute("INSERT INTO strategies VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (sid,uid,fid,STORE_SCHEMA,name,"Automatically retained completed backtest",inst,"[]",0,
                     canonical(settings),canonical(summary),now,now,None))
                self.db.execute("INSERT INTO completed_backtests VALUES(?,?,?,?,?,?)",
                    (uid,run_id,sid,digest,report_json,zlib.compress(chart_json)))
                self._retain_strategy_revision(uid,sid,name,inst,settings,now)
        return frozen

    def read_completed_backtest(self,uid,run_id):
        with self.lock:
            r=self.db.execute("""SELECT b.report_json,b.snapshot_hash FROM completed_backtests b
                JOIN strategies s ON s.strategy_id=b.strategy_id AND s.user_id=b.user_id
                WHERE b.user_id=? AND b.run_id=? AND s.deleted_at IS NULL""",(uid,run_id)).fetchone()
        if not r:raise ValueError("Saved backtest not found")
        result=json.loads(r["report_json"])
        return {"run_id":run_id,"snapshot_hash":r["snapshot_hash"],
                "settings":result["report"]["settings"],"result":result}

    def read_completed_backtest_chart(self,uid,run_id,trade_index,leg_index):
        import zlib
        if type(trade_index) is not int or type(leg_index) is not int or min(trade_index,leg_index)<0:
            raise ValueError("Invalid saved chart identity")
        with self.lock:
            row=self.db.execute("""SELECT b.charts FROM completed_backtests b
                JOIN strategies s ON s.strategy_id=b.strategy_id AND s.user_id=b.user_id
                WHERE b.user_id=? AND b.run_id=? AND s.deleted_at IS NULL""",(uid,run_id)).fetchone()
        if not row:raise ValueError("Saved backtest not found")
        chart=json.loads(zlib.decompress(row["charts"])).get(f"{trade_index}:{leg_index}")
        if chart is None:raise ValueError("Saved chart unavailable")
        return chart

    def get_strategy(self, uid, sid):
        with self.lock:
            r = self.db.execute("SELECT s.*, f.name fname, b.run_id FROM strategies s LEFT JOIN folders f ON f.folder_id=s.folder_id LEFT JOIN completed_backtests b ON b.strategy_id=s.strategy_id AND b.user_id=s.user_id WHERE s.strategy_id=? AND s.user_id=?", (sid, uid)).fetchone()
        return self._srow(r) if r else None

    def list_strategies(self, uid, folder="ALL", trash=False, q="", sort="updated"):
        sql = "SELECT s.*, f.name fname, b.run_id FROM strategies s LEFT JOIN folders f ON f.folder_id=s.folder_id LEFT JOIN completed_backtests b ON b.strategy_id=s.strategy_id AND b.user_id=s.user_id WHERE s.user_id=? AND s.deleted_at IS %s" % ("NOT NULL" if trash else "NULL")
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
        if settings is not None:paper_snapshot_json(settings)
        with self.lock, self.db:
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
                now=_now_iso()
                self.db.execute("UPDATE strategies SET %s, updated_at=? WHERE strategy_id=? AND user_id=?" % ", ".join(sets), args + [now, sid, uid])
                if settings is not None:
                    current=self.db.execute("SELECT name,inst FROM strategies WHERE strategy_id=? AND user_id=?",(sid,uid)).fetchone()
                    self._retain_strategy_revision(uid,sid,current["name"],current["inst"],settings,now)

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
        closed = paper_archive_trades(s)
        pnl = float(sum(t.get("net", 0) for t in closed))
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO trade_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (str(s["id"]), uid, strategy_id or s.get("strategy_id"), s.get("name"), s.get("mode"), s.get("inst"), s.get("status"),
                             float(((s.get("settings") or {}).get("general") or {}).get("capital") or 0), pnl, s.get("from"), s.get("to"),
                             json.dumps(clean(closed), ensure_ascii=False), json.dumps(clean(s.get("events") or []), ensure_ascii=False),
                             json.dumps(clean(s.get("settings") or {}), ensure_ascii=False), s.get("started"), s.get("ended") or (_now_iso() if s.get("status") not in ("running", None) else None)))
            self.db.execute("INSERT OR REPLACE INTO paper_archive_state VALUES(?,?,?)",
                            (uid, str(s["id"]), json.dumps(paper_archive_state(s))))

    def get_session(self, uid, sid):
        with self.lock:
            r = self.db.execute("SELECT * FROM trade_sessions WHERE session_id=? AND user_id=?", (str(sid), uid)).fetchone()
            state = self.db.execute("SELECT state_json FROM paper_archive_state WHERE user_id=? AND session_id=?",
                                    (uid, str(sid))).fetchone()
        if not r:
            return None
        return {**(json.loads(state[0]) if state else {}), "id": r["session_id"], "name": r["name"], "mode": r["mode"], "inst": r["inst"], "status": r["status"], "from": r["from_date"], "to": r["to_date"],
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
            for t in ("strategies", "portfolios", "watchlists", "trade_sessions", "ai_memory", "ai_chat_log"):
                self.db.execute("DELETE FROM %s WHERE user_id=?" % t, (uid,))
            self.db.commit()

    # ---- তথ্য ----
    def counts(self, uid):
        with self.lock:
            g = lambda sql, *a: self.db.execute(sql, a).fetchone()[0]
            return {"strategies": g("SELECT COUNT(*) FROM strategies WHERE user_id=? AND deleted_at IS NULL", uid), "trash": g("SELECT COUNT(*) FROM strategies WHERE user_id=? AND deleted_at IS NOT NULL", uid),
                    "holdings": g("SELECT COUNT(*) FROM portfolios WHERE user_id=?", uid), "watchlists": g("SELECT COUNT(*) FROM watchlists WHERE user_id=?", uid),
                    "sessions": g("SELECT COUNT(*) FROM trade_sessions WHERE user_id=?", uid), "ai_memory": g("SELECT COUNT(*) FROM ai_memory WHERE user_id=?", uid)}

    # ---- AI মেমরি/চ্যাট primitive ----
    def _mem_insert(self, r):
        with self.lock, self.db:
            result = self.db.execute("""INSERT INTO ai_memory(mem_id,user_id,kind,symbol,regime_tag,summary_json,keywords,created_at) VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(mem_id) DO UPDATE SET
                    kind=excluded.kind,
                    symbol=excluded.symbol,
                    regime_tag=excluded.regime_tag,
                    summary_json=excluded.summary_json,
                    keywords=excluded.keywords,
                    created_at=excluded.created_at
                WHERE ai_memory.user_id=excluded.user_id""",
                            (r["mem_id"], r["user_id"], r["kind"], r["symbol"], r["regime_tag"], r["summary_json"], r["keywords"], r["created_at"]))
            if result.rowcount != 1:
                raise ValueError("Record ID already in use")

    def _mem_fetch(self, uid, limit):
        with self.lock:
            rows = self.db.execute("SELECT * FROM ai_memory WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (uid, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def _chat_insert(self, r):
        with self.lock, self.db:
            result = self.db.execute("""INSERT INTO ai_chat_log(msg_id,user_id,thread_key,tab,role,content,meta_json,created_at) VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(msg_id) DO UPDATE SET
                    thread_key=excluded.thread_key,
                    tab=excluded.tab,
                    role=excluded.role,
                    content=excluded.content,
                    meta_json=excluded.meta_json,
                    created_at=excluded.created_at
                WHERE ai_chat_log.user_id=excluded.user_id""",
                            (r["msg_id"], r["user_id"], r["thread_key"], r["tab"], r["role"], r["content"], r["meta_json"], r["created_at"]))
            if result.rowcount != 1:
                raise ValueError("Record ID already in use")

    def _chat_fetch(self, uid, thread, limit):
        with self.lock:
            rows = self.db.execute("SELECT * FROM ai_chat_log WHERE user_id=? AND thread_key=? ORDER BY created_at DESC, rowid DESC LIMIT ?", (uid, thread, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_ai_chat(self, uid, thread_key=None):
        with self.lock:
            if thread_key:
                cur = self.db.execute("DELETE FROM ai_chat_log WHERE user_id=? AND thread_key=?", (uid, thread_key))
            else:
                cur = self.db.execute("DELETE FROM ai_chat_log WHERE user_id=?", (uid,))
            self.db.commit()
            return cur.rowcount

    def info(self, uid=None):
        try:
            jm = self.db.execute("PRAGMA journal_mode").fetchone()[0]
        except Exception:
            jm = "?"
        return {"engine": "SQLite (%s)" % str(jm).upper(), "path": self.path, "schema_ver": int(self._meta("schema_ver", STORE_SCHEMA)), "mongo": False,
                "counts": self.counts(uid or self.active_user())}

    # ---- ব্যাকআপ / রিস্টোর ----


    # ---- একবার-চলা মাইগ্রেশন ----



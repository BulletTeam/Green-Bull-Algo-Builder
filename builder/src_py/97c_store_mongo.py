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
        for c, keys in (("folders", ["user_id"]), ("strategies", ["user_id"]), ("portfolios", ["user_id"]), ("watchlists", ["user_id"]), ("trade_sessions", ["user_id"]), ("ai_memory", ["user_id"]), ("ai_chat_log", ["user_id"])):
            try:
                self.m[c].create_index(keys[0])
            except Exception:
                pass
        self._set_meta_if_absent("schema_ver", STORE_SCHEMA)
        self._ensure_default_user()

    def _col(self, n):
        return self.m[n]

    # ---- meta ----
    def paper_checkpoint_dir(self, directory):
        # A stable database identity survives credential and host alias changes.
        key = "paper_checkpoint_namespace"
        self._col("schema_meta").update_one({"_id": key},
            {"$setOnInsert": {"val": uuid.uuid4().hex}}, upsert=True)
        return os.path.join(directory, "mongo-paper", uuid.UUID(self._meta(key)).hex)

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
        for c in ("strategies", "portfolios", "watchlists", "trade_sessions", "ai_memory", "ai_chat_log"):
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
        closed = paper_archive_trades(s)
        key = uid + ":" + str(s["id"])
        self._col("trade_sessions").replace_one({"_id": key}, {"_id": key, "session_id": str(s["id"]), "user_id": uid, "strategy_id": strategy_id, "name": s.get("name"), "mode": s.get("mode"), "inst": s.get("inst"),
            "status": s.get("status"), "capital": float(((s.get("settings") or {}).get("general") or {}).get("capital") or 0), "pnl": float(sum(t.get("net", 0) for t in closed)),
            "from_date": s.get("from"), "to_date": s.get("to"), "trades_json": json.dumps(clean(closed), ensure_ascii=False), "events_json": json.dumps(clean(s.get("events") or []), ensure_ascii=False),
            "settings_json": json.dumps(clean(s.get("settings") or {}), ensure_ascii=False), "started_at": s.get("started"),
            "paper_state": paper_archive_state(s), "ended_at": s.get("ended") or (_now_iso() if s.get("status") not in ("running", None) else None)}, upsert=True)

    def get_session(self, uid, sid):
        d = self._col("trade_sessions").find_one({"_id": uid + ":" + str(sid)})
        if not d:
            return None
        return {**d.get("paper_state", {}), "id": d["session_id"], "name": d["name"], "mode": d["mode"], "inst": d["inst"], "status": d["status"], "from": d["from_date"], "to": d["to_date"],
                "closed": json.loads(d["trades_json"] or "[]"), "events": json.loads(d["events_json"] or "[]"), "settings": json.loads(d["settings_json"] or "{}"),
                "started": d["started_at"], "ended": d["ended_at"], "pnl": d["pnl"]}

    def list_sessions(self, uid, limit=30):
        rows = sorted(self._col("trade_sessions").find({"user_id": uid}), key=lambda d: d.get("started_at") or "", reverse=True)[:limit]
        return [{"id": d["session_id"], "name": d["name"], "mode": d["mode"], "from": d["from_date"], "to": d["to_date"], "n": len(json.loads(d["trades_json"] or "[]")), "net": d["pnl"], "status": d["status"]} for d in rows]

    def counts(self, uid):
        n = lambda c, **f: sum(1 for _ in self._col(c).find({"user_id": uid, **f}))
        st = list(self._col("strategies").find({"user_id": uid}))
        return {"strategies": sum(1 for d in st if not d.get("deleted_at")), "trash": sum(1 for d in st if d.get("deleted_at")), "holdings": n("portfolios"), "watchlists": n("watchlists"), "sessions": n("trade_sessions"), "ai_memory": n("ai_memory")}

    # ---- AI মেমরি/চ্যাট primitive ----
    def _mem_insert(self, r):
        self._col("ai_memory").replace_one({"_id": r["mem_id"], "user_id": r["user_id"]}, dict(r, _id=r["mem_id"]), upsert=True)

    def _mem_fetch(self, uid, limit):
        rows = sorted(self._col("ai_memory").find({"user_id": uid}), key=lambda d: d.get("created_at", ""), reverse=True)[:int(limit)]
        return [{k: v for k, v in d.items() if k != "_id"} for d in rows]

    def _chat_insert(self, r):
        self._col("ai_chat_log").replace_one({"_id": r["msg_id"], "user_id": r["user_id"]}, dict(r, _id=r["msg_id"]), upsert=True)

    def _chat_fetch(self, uid, thread, limit):
        rows = sorted(self._col("ai_chat_log").find({"user_id": uid, "thread_key": thread}), key=lambda d: d.get("created_at", ""), reverse=True)[:int(limit)]
        return [{k: v for k, v in d.items() if k != "_id"} for d in reversed(rows)]

    def clear_ai_chat(self, uid, thread_key=None):
        q = {"user_id": uid}
        if thread_key:
            q["thread_key"] = thread_key
        return self._col("ai_chat_log").delete_many(q).deleted_count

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



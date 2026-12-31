# Durable Builder paper replay snapshots. The local supervisor owns the DB
# for its entire lifetime, including publication of completed session archives.
class PaperReplayStore:
    def __init__(self, directory):
        import fcntl
        os.makedirs(directory, mode=0o700, exist_ok=True)
        self.guard = open(os.path.join(directory, "replay-worker.lock"), "a+b")
        try:
            fcntl.flock(self.guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            path = os.path.join(directory, "paper_replays.db")
            self.db = sqlite3.connect(path, check_same_thread=False)
            os.chmod(path, 0o600)
            self.db.execute("PRAGMA synchronous=FULL")
            # Upgrade the old one-row-per-owner schema atomically.
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                cols = [row[1] for row in self.db.execute("PRAGMA table_info(runs)")]
                if cols == ["owner", "snapshot"]:
                    self.db.execute("ALTER TABLE runs RENAME TO runs_legacy")
                elif cols and cols != ["owner", "run_id", "snapshot"]:
                    raise RuntimeError("Unknown paper checkpoint schema")
                self.db.execute("CREATE TABLE IF NOT EXISTS runs "
                                "(owner TEXT NOT NULL, run_id TEXT NOT NULL, snapshot TEXT NOT NULL, PRIMARY KEY(owner,run_id))")
                if cols == ["owner", "snapshot"]:
                    for owner,raw in self.db.execute("SELECT owner,snapshot FROM runs_legacy").fetchall():
                        sid=json.loads(raw)["id"]
                        if not isinstance(sid,str) or not sid:raise ValueError("Invalid legacy run id")
                        self.db.execute("INSERT INTO runs VALUES(?,?,?)",(owner,sid,raw))
                    self.db.execute("DROP TABLE runs_legacy")
        except BaseException:
            if hasattr(self, "db"):
                self.db.close()
            self.guard.close()
            raise
        self.lock = threading.Lock()
        self.cancelled = set()

    def save(self, sess, new=False):
        snapshot = {k: v for k, v in sess.items() if not k.startswith("_")}
        if "_feed_cache" in sess:
            snapshot["_feed_cache"] = sess["_feed_cache"]
        with self.lock, self.db:
            key=(sess["_uid"],sess["id"])
            if key in self.cancelled:
                snapshot["status"] = "stopped"
            sql = "INSERT INTO runs VALUES (?, ?, ?)" if new else "UPDATE runs SET snapshot=? WHERE owner=? AND run_id=?"
            raw = json.dumps(clean(snapshot), allow_nan=False)
            cursor = self.db.execute(sql, (*key, raw) if new else (raw, *key))
            if cursor.rowcount != 1:
                raise RuntimeError("Replay checkpoint missing")

    def cancel(self, uid, sid):
        key=(uid,sid)
        with self.lock, self.db:
            row = self.db.execute("SELECT snapshot FROM runs WHERE owner=? AND run_id=?", key).fetchone()
            if row:
                snapshot = json.loads(row[0])
                snapshot["status"] = "stopped"
                self.db.execute("UPDATE runs SET snapshot=? WHERE owner=? AND run_id=?", (json.dumps(snapshot), *key))
                self.cancelled.add(key)

    def pending(self):
        with self.lock:
            pending=[]
            for uid,sid,raw in self.db.execute("SELECT owner,run_id,snapshot FROM runs ORDER BY owner,run_id"):
                sess=json.loads(raw)
                if sess.get("id")!=sid:raise RuntimeError("Paper checkpoint identity mismatch")
                pending.append((uid,sess))
            return pending

    def archived(self, uid, sid):
        with self.lock, self.db:
            self.cancelled.discard((uid,sid))
            self.db.execute("DELETE FROM runs WHERE owner=? AND run_id=?", (uid,sid))

    def close(self):
        self.db.close()
        self.guard.close()


REPLAY_STORE = None
REPLAY_STOPPING = False



def _archive_group_overflow_possible(times,values):
    if values is None or len(times)!=len(values) or not len(times):return False
    v=np.asarray(values,dtype="float64")
    finite=np.isfinite(v)
    if np.any(finite&(v>MAX_ARCHIVE_EXACT_COUNT)):return True
    valid=finite&(v>=0)&(v==np.floor(v))
    # A complete nominal session has at most 375 observations.
    if not np.any(valid&(v>MAX_ARCHIVE_EXACT_COUNT/375)):return False
    days=np.asarray(times,dtype="int64")//1440
    starts=np.r_[0,np.flatnonzero(days[1:]!=days[:-1])+1]
    ends=np.r_[starts[1:],len(days)]
    if np.any(ends-starts>375):return True
    totals=np.add.reduceat(np.where(valid,v,0).astype("int64"),starts)
    return bool(np.any(totals>MAX_ARCHIVE_EXACT_COUNT))

def replay_dataset_digest(D):
    digest = hashlib.sha256()
    def add_array(a):
        a = np.ascontiguousarray(a)
        digest.update(str((a.shape, a.dtype.str)).encode())
        digest.update(memoryview(a).cast('B'))
    for a in (D.t, D.o, D.h, D.l, D.c, D.v):
        add_array(a)
    for key in sorted(D.opt):
        digest.update(repr(key).encode())
        for a in D.opt[key]:
            add_array(a)
    if getattr(D,"opt_liq",{}) or getattr(D,"opt_contract_lot",{}):
        digest.update(b"option-liquidity-v1")
        for key,(volume,oi,interval) in sorted(getattr(D,"opt_liq",{}).items()):
            digest.update(repr((key,interval)).encode())
            for a in (volume,oi):
                if a is None:digest.update(b"missing")
                else:add_array(a)
        digest.update(repr(sorted(getattr(D,"opt_contract_lot",{}).items())).encode())
    digest.update(repr(sorted(D.exp_lot.items())).encode())
    digest.update(repr(sorted(D.exp_range.items())).encode())
    # Old local replay checkpoints must not silently continue if an
    # unchanged source array can now produce a different grouped volume.
    # Normal bounded archives and unmarked PG/live model inputs retain
    # their existing identity; actual minute changes already alter it.
    if getattr(D,"_exact_archive_counts",False) and (
            _archive_group_overflow_possible(D.t,D.v) or any(
                key in D.opt and _archive_group_overflow_possible(D.opt[key][0],series[0])
                for key,series in getattr(D,"opt_liq",{}).items())):
        digest.update(b"local-exact-grouped-volume-v1")
    return digest.hexdigest()


def replay_slot(uid,sid):
    return REPLAY_SLOTS.setdefault((uid,sid), {"sess": None, "thread": None, "stop": False})


def replay_store_for(sess):
    return sess.get("_checkpoint_store", REPLAY_STORE)


def checkpoint_replay(sess):
    if "_slot" in sess:
        replay_store_for(sess).save(sess)
        for callback, args in sess.pop("_notifications", []):
            try:
                callback(*args)
            except Exception:
                traceback.print_exc()


def archive_replay(sess):
    if "_checkpoint_store" in sess:
        # The same authoritative PostgreSQL row is the final archive.
        replay_store_for(sess).archived(sess["_uid"],sess["id"])
        return
    public = {k: v for k, v in sess.items() if not k.startswith("_")}
    STORE.save_session(sess["_uid"], public)
    REPLAY_STORE.archived(sess["_uid"],sess["id"])


def start_replay_supervisor(directory):
    global REPLAY_STORE
    with PAPER_CONTROL:
        if REPLAY_STORE is not None or REPLAY_STOPPING:
            raise RuntimeError("Replay supervisor already active or stopping")
        store = PaperReplayStore(directory)
        try:
            pending = store.pending()
            dataset = DATA["D"]
            digest = replay_dataset_digest(dataset) if pending else None
        except BaseException:
            store.close()
            raise
        REPLAY_STORE = store
    for uid, sess in pending:
        owner = STORE.get_user(uid)
        sess["_uid"] = uid
        if owner is None:
            # Missing identity is not proof of deletion or safe archival.
            # Retain the original checkpoint for authorized review; no launch.
            sess.update(status="interrupted", msg="Replay owner unavailable; checkpoint retained",
                        recovery_disposition="owner_unavailable")
            REPLAY_STORE.save(sess)
            continue
        if sess.get("recovery_disposition")=="owner_unavailable":
            # An explicit review is needed even if the identity later returns.
            continue
        if sess["status"] == "running" and sess["mode"] == "live" and sess.get("now"):
            sess["feed_recovery"] = {
                "checkpoint_minute": sess["now"], "result": "unchecked",
                "had_position": bool(sess.get("open")), "day_pnl": sess.get("day_pnl"),
            }
        if not owner["is_active"]:
            sess["status"] = "stopped"
        if sess["status"]=="running" and "saved_strategy_revision" in sess:
            try:
                if (paper_snapshot_hash(sess["saved_strategy_snapshot"])!=sess["saved_strategy_revision"]
                        or hashlib.sha256(json.dumps(sess["settings"],sort_keys=True,
                            separators=(",",":"),allow_nan=False).encode()).hexdigest()!=sess["strategy_revision"]):
                    raise ValueError("hash mismatch")
            except (ValueError,TypeError,KeyError):
                sess.update(status="error",msg="Saved strategy revision changed before recovery")
        if sess["status"]=="running" and not paper_model_revision_matches(sess):
            # Preserve the exact old checkpoint for review; never launch a
            # worker that could silently revise its prior modeled quantities.
            sess.update(status="interrupted",msg="Saved Paper model revision incompatible; checkpoint retained for review",
                        recovery_disposition="model_revision_changed")
        if sess["status"] == "running" and (sess["replay_data_sha256"] != digest
                or sess["inst"] != (DATA.get("src") or {}).get("inst", "")):
            sess.update(status="error", msg="Replay workspace changed before recovery")
        if sess["status"]=="running" and not paper_gap_filter_revision_matches(sess):
            sess.update(status="interrupted",msg="Saved Paper gap filter revision incompatible; checkpoint retained for review",
                        gap_filter_recovery="unverified_model_revision")
        if sess["status"]=="running" and not paper_fresh_entry_revision_matches(sess):
            sess.update(status="interrupted",msg="Saved Paper fresh condition revision incompatible; checkpoint retained for review",
                        fresh_entry_recovery="unverified_model_revision")
        if sess["status"] != "running":
            archive_replay(sess)
            continue
        sess["_prev"] = {_tkey(t): (bool(t["open"]), paper_progress_count(t))
                         for t in sess["today"]}
        launch_replay(sess, dataset, recovering=True)


def launch_replay(sess, dataset, recovering=False):
    with PAPER_CONTROL:
        if REPLAY_STOPPING:
            raise RuntimeError("Replay supervisor stopping")
        key = (sess["_uid"],sess["id"])
        slot = replay_slot(*key)
        if slot["thread"] is not None and slot["thread"].is_alive():
            raise RuntimeError("Replay worker already active")
        wake = threading.Event()
        sess.update(_slot=slot, _wake=wake, _data=dataset)
        if not recovering:
            try:
                replay_store_for(sess).save(sess, new=True)
            except Exception:
                REPLAY_SLOTS.pop((sess["_uid"],sess["id"]), None)
                raise
        slot.update(sess=sess, stop=False, shutdown=False)

        def run():
            try:
                (paper_live if sess["mode"] == "live" else paper_replay)(sess)
            except Exception as exc:
                if "_checkpoint_store" in sess:
                    sess.update(status="interrupted", msg="Bound strategy failed; review saved state")
                else:
                    traceback.print_exc()
                    sess.update(status="error", msg=str(exc))
            with PAPER_CONTROL:
                if slot["shutdown"] and sess["status"] == "running" and not sess.get("killed"):
                    return
                if sess["status"] == "running":
                    sess["status"] = "stopped" if slot["stop"] else "done"
                try:
                    checkpoint_replay(sess)
                    archive_replay(sess)
                finally:
                    sess.pop("_data", None)
                    sess.pop("_feed_cache", None)
                    sess.pop("_bound_feed", None)

        slot["thread"] = threading.Thread(target=run, daemon=True)
        try:
            slot["thread"].start()
        except BaseException:
            # The durable checkpoint remains authoritative for a later recovery.
            if not slot["thread"].is_alive():
                REPLAY_SLOTS.pop(key,None)
                sess.pop("_slot",None)
                sess.pop("_wake",None)
                sess.pop("_data",None)
            raise


def stop_replay_supervisor():
    global REPLAY_STORE,REPLAY_STOPPING
    with PAPER_CONTROL:
        if REPLAY_STOPPING:
            raise RuntimeError("Replay supervisor already stopping")
        REPLAY_STOPPING = True
        slots = list(REPLAY_SLOTS.values())
        for slot in slots:
            if slot["thread"] and slot["thread"].is_alive():
                slot.update(shutdown=True, stop=True)
                slot["sess"]["_wake"].set()
    try:
        for slot in slots:
            if slot["thread"] and slot["thread"].ident is not None:
                slot["thread"].join()
        with PAPER_CONTROL:
            REPLAY_SLOTS.clear()
            if REPLAY_STORE is not None:
                REPLAY_STORE.close()
                REPLAY_STORE = None
    finally:
        with PAPER_CONTROL:
            REPLAY_STOPPING = False

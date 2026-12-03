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
            self.db.execute("CREATE TABLE IF NOT EXISTS runs "
                            "(owner TEXT PRIMARY KEY, snapshot TEXT NOT NULL)")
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
            if sess["_uid"] in self.cancelled:
                snapshot["status"] = "stopped"
            sql = "INSERT INTO runs VALUES (?, ?)" if new else "UPDATE runs SET snapshot=? WHERE owner=?"
            raw = json.dumps(clean(snapshot), allow_nan=False)
            cursor = self.db.execute(sql, (sess["_uid"], raw) if new else (raw, sess["_uid"]))
            if cursor.rowcount != 1:
                raise RuntimeError("Replay checkpoint missing")

    def cancel(self, uid):
        with self.lock, self.db:
            row = self.db.execute("SELECT snapshot FROM runs WHERE owner=?", (uid,)).fetchone()
            if row:
                snapshot = json.loads(row[0])
                snapshot["status"] = "stopped"
                self.db.execute("UPDATE runs SET snapshot=? WHERE owner=?", (json.dumps(snapshot), uid))
                self.cancelled.add(uid)

    def pending(self):
        with self.lock:
            return [(uid, json.loads(raw)) for uid, raw in self.db.execute("SELECT * FROM runs")]

    def archived(self, uid):
        with self.lock, self.db:
            self.cancelled.discard(uid)
            self.db.execute("DELETE FROM runs WHERE owner=?", (uid,))

    def close(self):
        self.db.close()
        self.guard.close()


REPLAY_STORE = None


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
    return digest.hexdigest()


def replay_slot(uid):
    return REPLAY_SLOTS.setdefault(uid, {"sess": None, "thread": None, "stop": False})


def checkpoint_replay(sess):
    if "_slot" in sess:
        REPLAY_STORE.save(sess)
        for callback, args in sess.pop("_notifications", []):
            try:
                callback(*args)
            except Exception:
                traceback.print_exc()


def archive_replay(sess):
    public = {k: v for k, v in sess.items() if not k.startswith("_")}
    STORE.save_session(sess["_uid"], public)
    REPLAY_STORE.archived(sess["_uid"])


def start_replay_supervisor(directory):
    global REPLAY_STORE
    REPLAY_STORE = PaperReplayStore(directory)
    pending = REPLAY_STORE.pending()
    dataset = DATA["D"]
    digest = replay_dataset_digest(dataset) if pending else None
    for uid, sess in pending:
        owner = STORE.get_user(uid)
        if owner is None:
            REPLAY_STORE.archived(uid)
            continue
        sess["_uid"] = uid
        if sess["status"] == "running" and sess["mode"] == "live" and sess.get("now"):
            sess["feed_recovery"] = {
                "checkpoint_minute": sess["now"], "result": "unchecked",
                "had_position": bool(sess.get("open")), "day_pnl": sess.get("day_pnl"),
            }
        if not owner["is_active"]:
            sess["status"] = "stopped"
        if sess["status"] == "running" and (sess["replay_data_sha256"] != digest
                or sess["inst"] != (DATA.get("src") or {}).get("inst", "")):
            sess.update(status="error", msg="Replay workspace changed before recovery")
        if sess["status"] != "running":
            archive_replay(sess)
            continue
        sess["_prev"] = {_tkey(t): (bool(t["open"]), len(t.get("legs") or [None]))
                         for t in sess["today"]}
        launch_replay(sess, dataset, recovering=True)


def launch_replay(sess, dataset, recovering=False):
    slot = replay_slot(sess["_uid"])
    wake = threading.Event()
    sess.update(_slot=slot, _wake=wake, _data=dataset)
    if not recovering:
        REPLAY_STORE.save(sess, new=True)
    slot.update(sess=sess, stop=False, shutdown=False)

    def run():
        try:
            (paper_live if sess["mode"] == "live" else paper_replay)(sess)
        except Exception as exc:
            traceback.print_exc()
            sess.update(status="error", msg=str(exc))
        with PAPER_CONTROL:
            if slot["shutdown"] and sess["status"] == "running" and not sess.get("killed"):
                return
            if sess["status"] == "running":
                sess["status"] = "stopped" if slot["stop"] else "done"
            checkpoint_replay(sess)
            archive_replay(sess)
            sess.pop("_data", None)
            sess.pop("_feed_cache", None)

    slot["thread"] = threading.Thread(target=run, daemon=True)
    slot["thread"].start()


def stop_replay_supervisor():
    global REPLAY_STORE
    with PAPER_CONTROL:
        slots = list(REPLAY_SLOTS.values())
        for slot in slots:
            if slot["thread"] and slot["thread"].is_alive():
                slot.update(shutdown=True, stop=True)
                slot["sess"]["_wake"].set()
    for slot in slots:
        if slot["thread"]:
            slot["thread"].join()
    REPLAY_SLOTS.clear()
    REPLAY_STORE.close()
    REPLAY_STORE = None

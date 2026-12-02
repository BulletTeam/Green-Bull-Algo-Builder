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
            print("⚠ MongoDB সংযোগ ব্যর্থ (%s) — SQLite ব্যবহার হচ্ছে।" % type(e).__name__)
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
    if event_type in ALERT_EVENT_MAP:      # অ্যালগো/ডেটা ইভেন্ট Alerts Center-এর লগেও যায়
        try:
            log_event(uid, "data" if event_type == "FEED_ERROR" else "algo", "critical" if event_type in ("KILL", "FEED_ERROR") else "info", title, body)
        except Exception:
            pass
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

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


CRITICAL_EVENTS = ("KILL", "FEED_ERROR")   # never deduped, rate-limited or muted by quiet hours
_RECENT = {}
RETRY_DELAYS = (1.0, 3.0)                  # 3 attempts total, bounded backoff
DEDUPE_SECONDS = 60
MAX_RECENT = 256


def in_quiet_hours(quiet, hhmm):
    """quiet = {"start": "HH:MM", "end": "HH:MM"}; wraps midnight; invalid/missing = not quiet."""
    try:
        a, b = quiet["start"], quiet["end"]
        for t in (a, b, hhmm):
            h, m = t.split(":")
            if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                return False
    except Exception:
        return False
    if a == b:
        return False
    return (a <= hhmm < b) if a < b else (hhmm >= a or hhmm < b)


def is_duplicate(key, now):
    """Repeat of the same non-critical event within DEDUPE_SECONDS; bounded memory."""
    last = _RECENT.get(key)
    _RECENT[key] = now
    if len(_RECENT) > MAX_RECENT:
        for k in sorted(_RECENT, key=_RECENT.get)[:len(_RECENT) - MAX_RECENT]:
            _RECENT.pop(k, None)
    return last is not None and now - last < DEDUPE_SECONDS


def deliver(channels, al, text, sleep=None):
    """Try each channel up to len(RETRY_DELAYS)+1 times; returns {channel: attempts|None}.
    None = every attempt failed. Never raises and never records message secrets."""
    sleep = sleep or time.sleep
    out = {}
    for f in channels:
        out[f.__name__] = None
        for n in range(len(RETRY_DELAYS) + 1):
            if n:
                sleep(RETRY_DELAYS[n - 1])
            try:
                st, _ = f(al, text)
                if 200 <= st < 300:
                    out[f.__name__] = n + 1
                    break
            except Exception:
                pass
    return out


def send_alert(uid, event_type, title, body="", dedupe_key=None):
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
    critical = event_type in CRITICAL_EVENTS
    if not critical:
        if in_quiet_hours(al.get("quiet"), time.strftime("%H:%M")):
            return False
        # Explicit model event identity is only used by trusted Paper target
        # notifications; unkeyed callers retain the existing title dedupe.
        key=(uid,event_type,title)
        if dedupe_key is not None:
            key=key+(dedupe_key,)
        if is_duplicate(key, time.time()):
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
        result = deliver(chans, al, text)
        failed = sorted(k for k, v in result.items() if v is None)
        if failed:   # disclose unavailable channels; critical failures are loud
            try:
                log_event(uid, "data", "critical" if critical else "warning", "অ্যালার্ট ডেলিভারি ব্যর্থ",
                          "চ্যানেল: " + ", ".join(failed))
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

# ============================================================
# মার্কেট-ডেটা লেয়ার: ইউনিভার্স + অ্যাডাপ্টার (Yahoo / DEMO) + ক্যাশ
# সব রেসপন্সে "demo": true/false থাকে — UI ডেমো ডেটাকে স্পষ্ট লেবেল করে।
# নতুন উৎস যোগ: register_mdata(name, obj) — obj.daily(sym) / .quote_info(sym) / .news(q)
# ============================================================
import urllib.request as _ur
import http.cookiejar as _cj
import re as _re
from concurrent.futures import ThreadPoolExecutor

UNIVERSE = [
    ("RELIANCE", "Energy"), ("TCS", "IT"), ("HDFCBANK", "Banking"), ("INFY", "IT"), ("ICICIBANK", "Banking"),
    ("HINDUNILVR", "FMCG"), ("ITC", "FMCG"), ("SBIN", "Banking"), ("BHARTIARTL", "Telecom"), ("KOTAKBANK", "Banking"),
    ("LT", "Infra"), ("AXISBANK", "Banking"), ("ASIANPAINT", "Consumer"), ("MARUTI", "Auto"), ("SUNPHARMA", "Pharma"),
    ("TITAN", "Consumer"), ("BAJFINANCE", "Financials"), ("HCLTECH", "IT"), ("WIPRO", "IT"), ("ULTRACEMCO", "Infra"),
    ("NTPC", "Power"), ("POWERGRID", "Power"), ("ONGC", "Energy"), ("TATAMOTORS", "Auto"), ("TATASTEEL", "Metals"),
    ("JSWSTEEL", "Metals"), ("M&M", "Auto"), ("NESTLEIND", "FMCG"), ("DRREDDY", "Pharma"), ("CIPLA", "Pharma"),
    ("COALINDIA", "Energy"), ("ADANIPORTS", "Infra"), ("TECHM", "IT"), ("HINDALCO", "Metals"), ("BAJAJFINSV", "Financials"),
]
SECTOR_OF = dict(UNIVERSE)
GLOBAL_IDX = [("^NSEI", "NIFTY 50"), ("^NSEBANK", "BANK NIFTY"), ("^BSESN", "SENSEX"), ("^INDIAVIX", "India VIX"), ("^GSPC", "S&P 500"),
              ("^IXIC", "NASDAQ"), ("^FTSE", "FTSE 100"), ("^N225", "Nikkei 225"), ("^HSI", "Hang Seng")]
MDATA = {}            # name -> adapter
MD_CACHE = {}         # key -> (ts, value)
MD_TTL = {"daily": 600, "info": 6 * 3600, "news": 900}
MD_LOCK = threading.Lock()


def _ysym(s):
    if s.startswith("^"):
        return s
    return s.replace("&", "%26") + ".NS"


def _http(url, headers=None, opener=None, timeout=12):
    rq = _ur.Request(url, headers=dict({"User-Agent": "Mozilla/5.0 (Linux; Android 13) GreenBull"}, **(headers or {})))
    r = (opener.open(rq, timeout=timeout) if opener else _ur.urlopen(rq, timeout=timeout))
    return r.read().decode("utf-8", "replace")


class YahooData:
    name = "yahoo"
    demo = False

    def __init__(self):
        self._crumb = None
        self._op = None

    def daily(self, sym, rng="2y"):
        t = _http("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=1d" % (_ysym(sym), rng))
        try:
            result = json.loads(t)["chart"]["result"]
            if not isinstance(result, list) or len(result) != 1:
                raise ValueError("ambiguous daily price result")
            j = result[0]
            if j["meta"]["symbol"] != _ysym(sym).replace("%26", "&"):
                raise ValueError("daily price instrument mismatch")
            times = j["timestamp"]
            q = j["indicators"]["quote"][0]
            if not isinstance(times, list) or not 2 <= len(times) <= 3000:
                raise ValueError("invalid daily timestamp count")
            columns = [q[k] for k in ("open","high","low","close")]
            columns.append(q.get("volume", [None]*len(times)))
            if any(not isinstance(c,list) or len(c)!=len(times) for c in columns):
                raise ValueError("incomplete daily price columns")
        except (AttributeError,KeyError,IndexError,TypeError) as exc:
            raise ValueError("invalid daily price envelope") from exc
        rows = []
        previous_day = -1
        for ts,o,h,l,c,v in zip(times,*columns):
            if type(ts) is not int or not 0 < ts < 2**40:
                raise ValueError("invalid daily timestamp")
            stamp = ts + 19800   # legacy Builder convention: naive IST epoch seconds
            day = stamp // 86400
            if day <= previous_day:
                raise ValueError("unordered or duplicate daily price observations")
            previous_day = day
            if all(p is None for p in (o,h,l,c)):
                continue
            if (any(type(p) not in (int,float) or not 0 < p < 10**12 for p in (o,h,l,c))
                    or l > min(o,c) or h < max(o,c)):
                raise ValueError("invalid daily price observation")
            if v is not None:
                if type(v) not in (int,float) or not 0 <= v < 2**63 or v != int(v):
                    raise ValueError("invalid daily volume observation")
                v = int(v)
            rows.append((stamp,o,h,l,c,v))
        if len(rows) < 2:
            raise ValueError("ডেটা নেই")
        return rows

    def _login(self):
        self._op = _ur.build_opener(_ur.HTTPCookieProcessor(_cj.CookieJar()))
        try:
            _http("https://fc.yahoo.com", opener=self._op)
        except Exception:
            pass                       # কুকি সেট হলেই চলে (৪০৪ স্বাভাবিক)
        self._crumb = _http("https://query1.finance.yahoo.com/v1/test/getcrumb", opener=self._op).strip()

    def quote_info(self, sym):
        if not self._crumb:
            self._login()
        mods = "financialData,defaultKeyStatistics,summaryDetail,assetProfile,price"
        t = _http("https://query2.finance.yahoo.com/v10/finance/quoteSummary/%s?modules=%s&crumb=%s" % (_ysym(sym), mods, self._crumb), opener=self._op)
        r = json.loads(t)["quoteSummary"]["result"][0]
        g = lambda m, k: ((r.get(m) or {}).get(k) or {}).get("raw") if isinstance((r.get(m) or {}).get(k), dict) else (r.get(m) or {}).get(k)
        return {"name": (r.get("price") or {}).get("longName") or sym, "sector": (r.get("assetProfile") or {}).get("sector"),
                "summary": (r.get("assetProfile") or {}).get("longBusinessSummary"), "mcap": g("price", "marketCap"),
                "pe": g("summaryDetail", "trailingPE"), "pb": g("defaultKeyStatistics", "priceToBook"), "roe": g("financialData", "returnOnEquity"),
                "de": g("financialData", "debtToEquity"), "rev_g": g("financialData", "revenueGrowth"), "margin": g("financialData", "profitMargins"),
                "div_y": g("summaryDetail", "dividendYield"), "revenue": g("financialData", "totalRevenue"), "eps": g("defaultKeyStatistics", "trailingEps"),
                "hi52": g("summaryDetail", "fiftyTwoWeekHigh"), "lo52": g("summaryDetail", "fiftyTwoWeekLow"),
                "inst_pct": g("defaultKeyStatistics", "heldPercentInstitutions"), "insider_pct": g("defaultKeyStatistics", "heldPercentInsiders")}

    def news(self, q):
        t = _http("https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % _ur.quote(q))
        out = []
        for it in _re.findall(r"<item>(.*?)</item>", t, _re.S)[:15]:
            ti = _re.search(r"<title>(.*?)</title>", it, _re.S)
            lk = _re.search(r"<link>(.*?)</link>", it, _re.S)
            sr = _re.search(r"<source[^>]*>(.*?)</source>", it, _re.S)
            pd_ = _re.search(r"<pubDate>(.*?)</pubDate>", it, _re.S)
            if ti:
                out.append({"title": _re.sub(r"<!\[CDATA\[|\]\]>|&amp;|&#39;|&quot;", lambda m: {"&amp;": "&", "&#39;": "'", "&quot;": '"'}.get(m.group(0), ""), ti.group(1)).strip(),
                            "url": (lk.group(1).strip() if lk else ""), "src": (sr.group(1).strip() if sr else ""), "time": (pd_.group(1).strip() if pd_ else "")})
        return out


class DemoData:
    """নির্ধারিত (deterministic) নকল ডেটা — শুধু পরীক্ষা/অফলাইন ডেমোর জন্য। UI-তে 'DEMO' ব্যাজ।"""
    name = "demo"
    demo = True

    def daily(self, sym, rng="2y"):
        seed = sum(ord(c) * (i + 3) for i, c in enumerate(sym)) % 100000
        rs = np.random.RandomState(seed)
        n = 520
        base = 100 + seed % 2400
        drift = (rs.rand() - 0.45) * 0.0012
        r = rs.randn(n) * 0.014 + drift
        c = base * np.exp(np.cumsum(r))
        o = np.concatenate([[base], c[:-1]]) * (1 + rs.randn(n) * 0.002)
        hi = np.maximum(o, c) * (1 + np.abs(rs.randn(n)) * 0.006)
        lo = np.minimum(o, c) * (1 - np.abs(rs.randn(n)) * 0.006)
        v = (rs.rand(n) * 4e6 + 5e5).astype(int)
        day0 = dt.date(2025, 11, 28).toordinal()
        d = []
        k = 0
        while len(d) < n:
            dd = dt.date.fromordinal(day0 + k)
            k += 1
            if dd.weekday() < 5:
                d.append(int(dt.datetime(dd.year, dd.month, dd.day, 9, 15).timestamp()))
        return [(d[i] + 19800 - 0, float(o[i]), float(hi[i]), float(lo[i]), float(c[i]), int(v[i])) for i in range(n)]

    def quote_info(self, sym):
        rs = np.random.RandomState(sum(ord(c) for c in sym))
        return {"name": sym + " (DEMO)", "sector": SECTOR_OF.get(sym, "—"), "summary": "ডেমো ডেটা — আসল কোম্পানি তথ্য নয়।",
                "mcap": float(rs.randint(50, 2000)) * 1e9, "pe": round(10 + rs.rand() * 30, 1), "pb": round(1 + rs.rand() * 8, 1),
                "roe": round(rs.rand() * 0.3, 3), "de": round(rs.rand() * 120, 1), "rev_g": round(rs.rand() * 0.25 - 0.03, 3),
                "margin": round(rs.rand() * 0.25, 3), "div_y": round(rs.rand() * 0.03, 4), "revenue": float(rs.randint(10, 900)) * 1e9,
                "eps": round(rs.rand() * 120, 1), "hi52": None, "lo52": None, "inst_pct": round(0.2 + rs.rand() * 0.4, 3), "insider_pct": round(0.3 + rs.rand() * 0.3, 3)}

    def news(self, q):
        return [{"title": "DEMO: ডেমো সংবাদ — আসল খবর নয় (%s)" % q, "url": "", "src": "demo", "time": ""}]


MDATA["yahoo"] = YahooData()
MDATA["demo"] = DemoData()
MD_SRC = {"pref": "yahoo", "fail": {}}         # pref: yahoo|demo ; fail: কারণ লগ


def register_mdata(name, obj):
    MDATA[name] = obj


def md_set_pref(name):
    if name in MDATA:
        MD_SRC["pref"] = name
    return MD_SRC["pref"]


def md_daily(sym):
    return md_get("daily", sym, "daily", sym)


def md_daily_many(syms, workers=6):
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda s: md_daily(s), syms))
    return dict(zip(syms, res))


def mdata_status():
    return {"pref": MD_SRC["pref"], "sources": list(MDATA), "last_errors": MD_SRC["fail"]}

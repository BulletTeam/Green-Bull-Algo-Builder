"""Bounded, read-only public company headlines. No account data leaves Green Bull."""
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET
import re

HOST = "news.google.com"
MAX_BYTES = 262144
TITLES = {"RELIANCE": "Reliance Industries"}
_cache, _attempts, _inflight = OrderedDict(), deque(), set()
_lock = Lock()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def safe_link(value):
    if not isinstance(value, str) or len(value) > 1400 or not value.isascii():
        return False
    return bool(re.fullmatch(r"https://news\.google\.com/(?:rss/)?articles/[A-Za-z0-9_-]+(?:\?[A-Za-z0-9=&_%-]+)?", value))


def _plain(value, length):
    return " ".join(value.split())[:length] if value else ""


def _terms(value):
    return re.findall(r"[a-z0-9]+", value.lower())


def parse_public_headlines(raw, company, *, clock):
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES or re.search(br"<!\s*(?:doctype|entity)", raw, re.I):
        raise ValueError("invalid RSS envelope")
    root = ET.fromstring(raw)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise ValueError("invalid RSS channel")
    terms = _terms(company)
    while len(terms) > 1 and terms[-1] in {"limited", "ltd", "inc", "plc"}:
        terms.pop()
    if not terms:
        raise ValueError("empty company identity")
    items, seen = [], set()
    for item in channel.findall("item")[:48]:
        title = _plain(item.findtext("title"), 220)
        publisher = _plain(item.findtext("source"), 100)
        url = item.findtext("link") or ""
        if not (title and publisher and safe_link(url)):
            continue
        words = _terms(title)
        if not any(words[i:i+len(terms)] == terms for i in range(len(words))):
            continue
        try:
            stamp = parsedate_to_datetime(item.findtext("pubDate") or "")
            if stamp.utcoffset() is None:
                continue
            stamp = stamp.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            continue
        if not clock-timedelta(days=7) <= stamp <= clock or title.lower() in seen:
            continue
        seen.add(title.lower())
        items.append(dict(title=title, publisher=publisher, published_at=stamp.isoformat(), url=url))
    return sorted(items, key=lambda row: row["published_at"], reverse=True)[:5]


def _fetch(company, exchange, clock):
    query = urlencode({"q": f'"{company}" {exchange} when:7d', "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    request = Request("https://"+HOST+"/rss/search?"+query,
                      headers={"Accept":"application/rss+xml, application/xml, text/xml", "User-Agent":"GreenBull-News/1.0"})
    with build_opener(NoRedirect()).open(request, timeout=3) as response:
        url = urlsplit(response.url)
        if (url.scheme, url.netloc, url.path) != ("https", HOST, "/rss/search"):
            raise ValueError("invalid RSS origin")
        if response.headers.get_content_type() not in {"application/rss+xml","application/xml","text/xml"}:
            raise ValueError("invalid RSS media type")
        return parse_public_headlines(response.read(MAX_BYTES+1), company, clock=clock)


def public_company_news(company, exchange):
    if (exchange not in {"NSE","BSE"} or not isinstance(company,str) or not 1 <= len(company) <= 100
            or not re.fullmatch(r"[A-Za-z0-9 .&()'/-]+", company)):
        return dict(state="unknown_instrument", items=[])
    key = (exchange, company)
    t = monotonic()
    with _lock:
        cached = _cache.get(key)
        if cached and cached[0] > t:
            _cache.move_to_end(key)
            return cached[1]
        while _attempts and _attempts[0] <= t-60:
            _attempts.popleft()
        if key in _inflight or len(_inflight) >= 3 or len(_attempts) >= 18:
            return dict(state="unavailable", items=[])
        _inflight.add(key)
        _attempts.append(t)
    result = dict(state="unavailable", items=[])
    try:
        items = _fetch(company, exchange, datetime.now(timezone.utc))
        result = dict(state="available" if items else "empty", items=items)
    except (OSError, ValueError, ET.ParseError, URLError):
        pass
    finally:
        with _lock:
            _inflight.discard(key)
            _cache[key] = (monotonic()+(60 if result["state"]=="unavailable" else 300),result)
            _cache.move_to_end(key)
            while len(_cache) > 128:
                _cache.popitem(last=False)
    return result

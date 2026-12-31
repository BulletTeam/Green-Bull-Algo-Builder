LIVE_KEYS = {"BN": "NSE_INDEX|Nifty Bank", "N50": "NSE_INDEX|Nifty 50", "FIN": "NSE_INDEX|Nifty Fin Service",
             "SEN": "BSE_INDEX|SENSEX"}


def ist_now():
    n = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=5, minutes=30)
    return int((n.date().toordinal() - 719163) * 1440 + n.hour * 60 + n.minute), n.second


def _cmin(ts):
    """Upstox ক্যান্ডেলের সময় ('2026-11-27T09:15:00+05:30') → IST মিনিট (epoch থেকে)"""
    p = pd.Timestamp(str(ts))
    if pd.isna(p) or p.tzinfo is None or p.second or p.microsecond or p.nanosecond:
        raise ValueError("Candle timestamp requires an exact timezone-aware minute")
    p = p.tz_convert("Asia/Kolkata").tz_localize(None)
    return int((p - EPOCH) // pd.Timedelta(minutes=1))


def _exp_date(x):
    if isinstance(x, (int, float)):
        return (dt.datetime.fromtimestamp(x / 1000.0, dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=5, minutes=30)).date()
    return dt.date.fromisoformat(str(x)[:10])


class UpstoxFeed:
    name = "Upstox"
    V2 = "https://api.upstox.com/v2"
    V3 = "https://api.upstox.com/v3"
    token_fn = None

    def __init__(self, token_file, token_fn=None):
        self.token_file = token_file
        self.token_fn = token_fn
        self.sleep = 0.35
        self._tl = threading.local()

    def token(self):
        if self.token_fn is not None:
            token = (self.token_fn() or "").strip()
            if not token:
                raise ValueError("প্রোফাইল হাবে Upstox Access Token দিন")
            return token
        with open(self.token_file, encoding="utf-8") as src:
            return src.read().strip()

    def has_token(self):
        try:
            return len(self.token()) > 10
        except ValueError:
            return False

    @property
    def last_body(self):
        return getattr(self._tl, "b", {})

    @last_body.setter
    def last_body(self, v):
        self._tl.b = v

    def get(self, url):
        tok = self.token()
        hdr = {"Accept": "application/json", "Authorization": "Bearer " + tok,
               "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}
        try:
            try:
                import requests          # backend-এর মতোই (WAF অনেক সময় urllib-এর UA আটকায়)
                r = requests.get(url, headers=dict(hdr, **{"User-Agent": "python-requests/2.32"}), timeout=30)
                st, txt = r.status_code, r.text
            except ImportError:
                import urllib.request, urllib.error
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30) as r:
                        st, txt = r.status, r.read().decode("utf-8")
                except urllib.error.HTTPError as e:
                    st, txt = e.code, e.read().decode("utf-8", "replace")
        except Exception as e:
            return 0, {"error": str(e)}
        try:
            body = json.loads(txt or "{}")
        except Exception:
            body = {"raw": (txt or "")[:200]}
        self.last_body = body
        time.sleep(self.sleep)
        return st, body

    @staticmethod
    def why(body):
        """ব্যর্থ উত্তর থেকে ছোট কারণ-বাক্য (বিশ্লেষণের জন্য)"""
        try:
            e = (body.get("errors") or [{}])[0]
            return (e.get("message") or e.get("errorCode") or body.get("message") or body.get("error") or body.get("raw") or "")[:140]
        except Exception:
            return ""

    def _candles(self, key):
        from urllib.parse import quote
        st, body = self.get("%s/historical-candle/intraday/%s/minutes/1" % (self.V3, quote(key, safe="")))
        if st == 401:
            raise ValueError("Upstox টোকেন কাজ করছে না (401) — নতুন টোকেন দিন")
        cs = ((body or {}).get("data") or {}).get("candles") or []
        rows = []
        for r in cs:
            try:
                t=_cmin(r[0])
                if any(isinstance(x,bool) for x in r[1:6]):continue
                o,h,l,c=map(float,r[1:5])
                if not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or h<max(o,l,c) or l>min(o,c):
                    continue
                v=float(r[5]) if r[5] is not None else None
                if v is not None and (not math.isfinite(v) or v<0):v=None
                rows.append((t,o,h,l,c,v))
            except Exception:
                pass
        rows.sort()
        return st, rows

    def spot_today(self, key):
        return self._candles(key)

    def option_today(self, ikey):
        return self._candles(ikey)

    def contracts(self, key):
        from urllib.parse import quote
        st, body = self.get("%s/option/contract?instrument_key=%s" % (self.V2, quote(key, safe="")))
        if st == 401:
            raise ValueError("Upstox টোকেন কাজ করছে না (401) — নতুন টোকেন দিন")
        d = (body or {}).get("data")
        return st, (d if isinstance(d, list) else [])


_PAYOFF_CATALOG_LOCK = threading.Lock()
_PAYOFF_CATALOG_CACHE = {}


def current_payoff_catalog(inst, source):
    """Explicit public metadata source only. No credentials or order access."""
    if source != "groww_public_csv" or inst not in LIVE_KEYS:
        raise ValueError("Unsupported current expiry catalog source or instrument")
    from pathlib import Path
    backend = Path(__file__).resolve().parent.parent / "backend"
    if not (backend / "groww_builder_feed.py").is_file():
        raise ValueError("Current expiry catalog requires the full repository")
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from groww_builder_feed import INDEX_KEYS
    from groww_instruments import download, parse
    from groww_paper_mapping import current_expiry_choices
    import requests
    key = LIVE_KEYS[inst]
    if key not in INDEX_KEYS:
        raise ValueError("Selected instrument is not supported by this catalog")
    exchange, symbol = INDEX_KEYS[key]
    with _PAYOFF_CATALOG_LOCK:
        bucket = int(dt.datetime.now(dt.timezone.utc).timestamp()) // 60
        cached = _PAYOFF_CATALOG_CACHE.get(inst)
        if cached and cached[0] == bucket:
            if cached[1] is None:
                raise ValueError("Current catalog unavailable; retry in the next minute")
            return copy.deepcopy(cached[1])
        _PAYOFF_CATALOG_CACHE[inst] = (bucket, None)
        try:
            with requests.Session() as session:
                session.trust_env = False
                rows, _ = parse(download(session))
            spots = [r for r in rows.values() if
                     (r["exchange"],r["segment"],r["trading_symbol"],r["instrument_type"])
                     == (exchange,"CASH",symbol,"INDEX")]
            if len(spots) != 1:
                raise ValueError("Exact underlying identity unavailable")
            result = current_expiry_choices(rows, exchange=exchange, spot_symbol=symbol,
                                            spot_token=spots[0]["exchange_token"], now=dt.datetime.now(dt.timezone.utc))
            result["instrument"] = inst
            _PAYOFF_CATALOG_CACHE[inst] = (int(dt.datetime.now(dt.timezone.utc).timestamp()) // 60, result)
            return copy.deepcopy(result)
        except Exception:
            raise ValueError("Current expiry catalog unavailable or invalid") from None


def groww_local_credentials(uid):
    if STORE is None:
        raise ValueError("Groww requires the owner-scoped local profile vault")
    try:
        profile = STORE.get_profile_secret(uid)["brokers"]["groww"]
        token, ucc = profile["access_token"], profile["ucc"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("Configure Groww UCC and access token in Profile Hub") from None
    import re
    if not isinstance(ucc, str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}", ucc) or not isinstance(token, str) or not token.strip():
        raise ValueError("Configure Groww UCC and access token in Profile Hub")
    return token, ucc


def make_groww_feed(uid):
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parent.parent / "backend"
    if not (backend / "groww_builder_feed.py").is_file():
        raise ValueError("Groww paper requires the full Green Bull repository, not the standalone Builder file")
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    try:
        from groww_builder_feed import GrowwPaperFeed
    except ImportError:
        raise ValueError("Groww paper backend dependencies unavailable") from None
    return GrowwPaperFeed(lambda: groww_local_credentials(uid))


LIVE_FEEDS = {"upstox": UpstoxFeed, "groww": make_groww_feed}


def paper_provider(name):
    if not isinstance(name, str) or not name:
        raise ValueError("পেপার সেশনের জন্য ডেটা ব্রোকার নির্বাচন করুন")
    if name not in LIVE_FEEDS:
        raise ValueError("নির্বাচিত ব্রোকারের পেপার ফিড এখনো সমর্থিত নয়")
    return name


def paper_feed_binding(sess):
    if "_checkpoint_store" in sess or sess.get("feed_binding",{}).get("authority")=="postgresql":
        bound=sess.get("_bound_feed")
        binding=sess.get("_route_binding")
        if (bound is None or not isinstance(binding,dict)
                or binding.get("authority")!="postgresql"
                or binding.get("owner")!=sess["_uid"] or binding.get("instrument")!=sess["inst"]
                or sess.get("execution_mode")!="paper" or not bound.has_token()):
            raise ValueError("PostgreSQL paper binding unavailable")
        return copy.deepcopy(binding)
    binding = {"provider": paper_provider(sess.get("feed")), "owner": sess["_uid"], "instrument": sess["inst"]}
    if binding["provider"] == "groww":
        _, ucc = groww_local_credentials(binding["owner"])
        binding["account_fingerprint"] = hashlib.sha256((str(binding["owner"]) + "\0groww\0" + ucc).encode()).hexdigest()
    return binding


def make_feed(name, uid=None):
    name = paper_provider(name)
    cls = LIVE_FEEDS[name]
    src = DATA.get("src") or {}
    uid = get_current_user() if uid is None else uid
    if name == "groww":
        return cls(uid)
    feed = cls(os.path.join(src.get("db_dir") or os.getcwd(), name + "_token.txt"))
    if STORE is not None:
        feed.token_fn = lambda: profile_token(uid, name)
    return feed


def paper_feed_rows(rows, minute):
    # Keep only exact observed session rows. Identical duplicates are harmless;
    # conflicting duplicate prices must never become a synthetic revision.
    by_time,conflicts={},set()
    for row in rows:
        if not isinstance(row,(list,tuple)) or len(row)<6:continue
        t=row[0]
        if (type(t) is not int or t//1440!=minute//1440 or t>minute
                or not OPEN_MIN<=t%1440<OPEN_MIN+375 or t in conflicts):continue
        o,h,l,c=row[1:5]
        if (not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (o,h,l,c))
                or h<max(o,l,c) or l>min(o,c)):continue
        v=row[5]
        if v is not None and (type(v) not in (int,float) or not math.isfinite(v) or v<0):continue
        value=tuple(row)
        if t in by_time and tuple(by_time[t])!=value:
            conflicts.add(t);del by_time[t]
        elif t not in by_time:by_time[t]=row
    return [by_time[t] for t in sorted(by_time)]


class LiveState:
    def __init__(self, feed, inst, band, min_dte):
        self.feed, self.inst, self.band, self.min_dte = feed, inst, band, min_dte
        self.key = LIVE_KEYS[inst]
        self.contracts = None       # নির্বাচিত এক্সপায়ারির কন্ট্র্যাক্ট: {(typ, strike): (ikey, lot)}
        self.expiry = None
        self.next_expiry = None
        self.expiry_count = 1
        self.selected_expiries = []
        self.spot = []
        self.opt = {}               # (typ, strike) -> rows
        self.fetched = set()
        self.last_err = ""

    def contract_key(self, typ, strike, expiry=None):
        # Keep legacy near-expiry keys byte-compatible. Far legs carry the
        # full expiry date so equal strikes never overwrite one another.
        if expiry is None or (self.expiry and expiry == self.expiry.isoformat()):
            return (typ,float(strike))
        return (typ,float(strike),expiry)

    def key_expiry(self, key):
        return self.expiry if len(key)==2 else dt.date.fromisoformat(key[2])

    def expiry_for_role(self,role):
        if role=="near":return self.expiry
        if role=="next":return self.next_expiry
        return dt.date.fromisoformat(exact_expiry_date(role))

    def checkpoint(self,through=None):
        # A catch-up checkpoint must never contain candles from its future.
        result = {"expiry": self.expiry.isoformat() if self.expiry else None,
                  "contracts": [[*k, *v] for k, v in (self.contracts or {}).items()],
                  "options": [[*k, rows if through is None else [r for r in rows if r[0]<through]]
                              for k, rows in self.opt.items()],
                  "fetched": list(self.fetched)}
        if self.expiry_count==2:
            result["next_expiry"] = self.next_expiry.isoformat() if self.next_expiry else None
        if self.selected_expiries:result["selected_expiries"]=list(self.selected_expiries)
        return result

    def restore(self, cache):
        if cache.get("selected_expiries",[])!=list(self.selected_expiries):
            raise ValueError("Saved paper selected expiry identity changed")
        if cache["expiry"]:
            self.expiry = dt.date.fromisoformat(cache["expiry"])
            self.next_expiry = dt.date.fromisoformat(cache["next_expiry"]) if cache.get("next_expiry") else None
            if (self.expiry_count==2)!=(self.next_expiry is not None) or (self.next_expiry and self.next_expiry<=self.expiry):
                raise ValueError("Saved paper expiry selection changed")
            self.contracts = {tuple(row[:-2]): tuple(row[-2:]) for row in cache["contracts"]}
            if not set(self.selected_expiries)<={self.key_expiry(k).isoformat() for k in self.contracts}:
                raise ValueError("Saved paper selected expiry mapping unavailable")
        self.opt = {tuple(row[:-1]): row[-1] for row in cache["options"]}
        self.fetched = {tuple(k) for k in cache["fetched"]}
        if not (set(self.opt)|self.fetched)<=set(self.contracts or {}):
            raise ValueError("Saved paper option mapping unavailable")

    def pick_expiry(self, today):
        strict = getattr(self.feed, "strict_complete", False) is True
        if strict and self.selected_expiries:
            st, cons=self.feed.contracts(self.key,min_dte=self.min_dte,expiry_count=self.expiry_count,selected_expiries=self.selected_expiries)
        elif strict and self.expiry_count==2:
            st, cons = self.feed.contracts(self.key, min_dte=self.min_dte, expiry_count=2)
        else:
            st, cons = self.feed.contracts(self.key, min_dte=self.min_dte) if strict else self.feed.contracts(self.key)
        if st != 200 or not cons:
            raise ValueError("কন্ট্র্যাক্ট তালিকা আসেনি (status %s %s)" % (st, UpstoxFeed.why(getattr(self.feed, "last_body", {}))))
        self.select_contracts(cons, today)

    def select_contracts(self, cons, today):
        by = {}
        identities={}
        for c in cons:
            try:
                e = _exp_date(c.get("expiry"))
                stk = float(c.get("strike_price"))
                typ=c.get("instrument_type")
                key=c.get("instrument_key")
                raw_lot=c.get("lot_size")
                if (typ not in ("CE","PE") or not isinstance(key,str) or not key or
                        not math.isfinite(stk) or stk<=0 or isinstance(raw_lot,bool)):
                    continue
                lot=int(raw_lot or 0)
                if lot<0 or (raw_lot is not None and float(raw_lot)!=lot):continue
            except (TypeError,ValueError,OverflowError,AttributeError):
                continue
            identity=(e,typ,stk)
            candidate=(key,lot)
            existing=by.setdefault(e,{}).get((typ,stk))
            if (existing is not None and existing!=candidate) or (
                    key in identities and identities[key]!=identity):
                raise ValueError("Ambiguous option contract identity")
            identities[key]=identity
            by[e][(typ,stk)]=candidate
        tgt = dt.date.fromordinal(719163 + today) + dt.timedelta(days=self.min_dte)
        ex = [e for e in sorted(by) if e >= tgt]
        if not ex:
            raise ValueError("আজ বা পরের কোনো এক্সপায়ারি পাওয়া যায়নি")
        if self.expiry_count==2 and len(ex)<2:
            raise ValueError("Next expiry unavailable")
        self.expiry = ex[0]
        self.next_expiry = ex[1] if self.expiry_count==2 else None
        self.contracts = dict(by[self.expiry])
        for expiry in [self.next_expiry]+[dt.date.fromisoformat(x) for x in self.selected_expiries]:
            if expiry is None or expiry==self.expiry:continue
            if expiry not in by:raise ValueError("Selected expiry unavailable")
            self.contracts.update({(typ,stk,expiry.isoformat()):value
                                   for (typ,stk),value in by[expiry].items()})

    def refresh(self, now):
        today = now // 1440
        strict = getattr(self.feed, "strict_complete", False) is True
        if strict:
            self.feed.set_minute(now)
            previous = (self.expiry, self.next_expiry, self.contracts)
            self.pick_expiry(today)
            if previous[2] is not None and previous != (self.expiry, self.next_expiry, self.contracts):
                self.expiry, self.next_expiry, self.contracts = previous
                raise ValueError("Groww contract mapping changed; review the saved position")
        elif self.contracts is None:
            self.pick_expiry(today)
        st, rows = self.feed.spot_today(self.key)
        if st != 200:
            raise ValueError("স্পট ক্যান্ডেল আসেনি (status %s %s)" % (st, UpstoxFeed.why(getattr(self.feed, "last_body", {}))))
        self.spot = paper_feed_rows(rows, now)
        if not self.spot or self.spot[-1][0] < now - 1:
            return False
        strikes = sorted({k[1] for k in self.contracts if len(k)==2})
        last = self.spot[-1][4]
        i = int(np.argmin(np.abs(np.array(strikes) - last)))
        for j in range(max(0, i - self.band), min(len(strikes), i + self.band + 1)):
            for typ in ("CE", "PE"):
                if (typ, strikes[j]) in self.contracts:
                    self.fetched.add((typ, strikes[j]))
        if strict:
            # Include each fixed-offset leg for every completed spot sample.
            # This covers historical signal reference changes and distant hedges.
            # The existing 24-contract budget still fails closed.
            for typ,off,expiry_role in getattr(self,"basket_offsets",()):
                expiry=self.expiry_for_role(expiry_role)
                if expiry is None:raise ValueError("Basket expiry unavailable")
                grid=np.array(sorted(k[1] for k in self.contracts
                                     if k[0]==typ and self.key_expiry(k)==expiry))
                if not len(grid):raise ValueError("Basket option side unavailable")
                for row in self.spot:
                    for ref in (row[1],row[4]):
                        atm=int(np.argmin(np.abs(grid-ref)))
                        k=atm+(off if typ=="CE" else -off)
                        if not 0<=k<len(grid):raise ValueError("Basket offset unavailable")
                        self.fetched.add(self.contract_key(typ,grid[k],expiry.isoformat()))
            for typ,target,expiry_role in getattr(self,"basket_fixed",()):
                expiry=self.expiry_for_role(expiry_role)
                if expiry is None:raise ValueError("Fixed strike expiry unavailable")
                grid=[k[1] for k in self.contracts if k[0]==typ and self.key_expiry(k)==expiry]
                self.fetched.add(self.contract_key(typ,exact_fixed_strike(grid,target),expiry.isoformat()))
            # Dynamic selection needs every candidate in the same window the
            # evaluator uses. Include historical spot references as the worker
            # replays today's completed minutes. Never truncate to fit budget.
            for typ,steps,expiry_role in getattr(self,"basket_dynamic",()):
                expiry=self.expiry_for_role(expiry_role)
                if expiry is None:raise ValueError("Basket expiry unavailable")
                grid=np.array(sorted(k[1] for k in self.contracts
                                     if k[0]==typ and self.key_expiry(k)==expiry))
                if not len(grid):raise ValueError("Basket option side unavailable")
                for row in self.spot:
                    for ref in (row[1],row[4]):
                        for stk in basket_strike_window(grid,ref,steps):
                            self.fetched.add(self.contract_key(typ,stk,expiry.isoformat()))
        from concurrent.futures import ThreadPoolExecutor
        keep = set(getattr(self, 'hold_keys', ()) or ())     # খোলা ট্রেডের কন্ট্র্যাক্ট কখনো বাদ নয়
        if strict and not keep<=set(self.contracts):
            raise ValueError("Open paper contract missing from mapped expiries")
        far = {k for k in self.fetched if k not in keep and abs(strikes.index(k[1]) - i) > self.band + 2} if not strict else set()
        self.fetched.update(keep.intersection(self.contracts))
        if strict:
            # The strategy re-evaluates today's history. Do not reuse stale
            # option series for a previously observed contract.
            self.fetched.update(self.opt)
            if len(self.fetched) > 24:
                raise ValueError("Groww paper contract budget exceeded")
        else:
            self.fetched -= far          # দাম অনেক সরে গেলে পুরনো দূরের স্ট্রাইক আর পোল নয়
        ks = sorted(self.fetched)

        def one(k):
            if getattr(self, "slot", PAPER)["stop"]:
                return k, 0, []
            st, r = self.feed.option_today(self.contracts[k][0])
            return k, st, r
        staged = {}
        with ThreadPoolExecutor(max_workers=1 if strict else 4) as ex:
            for k, st, r in ex.map(one, ks):
                if st == 200:
                    rows = paper_feed_rows(r, now)
                    if strict and (not rows or rows[-1][0] != self.spot[-1][0]):
                        return False
                    if strict:
                        staged[k] = rows
                    else:
                        self.opt[k] = rows
                elif strict:
                    return False
                elif st:
                    self.last_err = "অপশন %s %s: status %s" % (k[0], k[1], st)
        if strict:
            if not staged:
                return False
            self.opt.update(staged)
        return True

    def build(self, Dh, now):
        """ইতিহাস (Dh-এর শেষ ৩০ দিন) + আজকের লাইভ বার → ডেটা-অবজেক্ট"""
        today = now // 1440
        i0 = int(np.searchsorted(Dh.day, today - 30, "left"))
        i1 = int(np.searchsorted(Dh.day, today, "left"))
        strict=getattr(self.feed,"strict_complete",False) is True
        spot=[r for r in self.spot if r[0]<now] if strict else self.spot
        if not spot:raise ValueError("No completed spot candle for requested minute")
        a = np.array(spot, dtype="float64")
        t = np.r_[Dh.t[i0:i1], a[:, 0].astype("int64")]
        V = Data()
        V._bars, V._cache = {}, {}
        V.t = t
        V.o, V.h, V.l, V.c, V.v = (np.r_[getattr(Dh, n)[i0:i1], a[:, k]] for n, k in (("o", 1), ("h", 2), ("l", 3), ("c", 4), ("v", 5)))
        _spot_finish(V, lambda *x: None, view=True)
        if getattr(self.feed,"strict_complete",False) is True and getattr(Dh,"base",None)==1:
            V.base=1
        V.opt, V.strikes, V.exp_lot, V.exp_range = {}, {}, {}, {}
        V.opt_liq, V.opt_contract_lot = {}, {}
        for contract_key, rows in self.opt.items():
            if strict:rows=[r for r in rows if r[0]<now]
            if not rows:
                continue
            typ,stk=contract_key[:2]
            ex=day_int(self.key_expiry(contract_key).isoformat())
            b = np.array(rows, dtype="float64")
            key=(ex,typ,float(stk))
            V.opt[key] = (b[:, 0].astype("int64"), b[:, 1], b[:, 2], b[:, 3], b[:, 4])
            V.opt_liq[key] = (b[:,5].copy() if b.shape[1]>5 else None,None,1)
            lot=self.contracts[contract_key][1]
            if lot:
                V.opt_contract_lot[key] = int(lot)
                V.exp_lot[ex] = lot
            lo,hi=V.exp_range.get(ex,(int(b[0,0]),int(b[-1,0])))
            V.exp_range[ex]=(min(lo,int(b[0,0])),max(hi,int(b[-1,0])))
        _opt_finish(V, lambda *x: None)
        V._strict_paper=getattr(self.feed,"strict_complete",False) is True
        if V._strict_paper and (getattr(self,"basket_offsets",()) or getattr(self,"basket_dynamic",()) or getattr(self,"basket_fixed",())):
            V._basket_catalog_strikes={(day_int(expiry.isoformat()),typ):
                np.array(sorted(k[1] for k in self.contracts if k[0]==typ and self.key_expiry(k)==expiry))
                for expiry in sorted({self.key_expiry(k) for k in self.contracts}) for typ in ("CE","PE")}
        return V


def live_selftest(inst, provider="upstox"):
    """সাবধানী কানেকশন টেস্ট: প্রতিটি ধাপের status ও কয়টা বার এল — সমস্যা হলে এই আউটপুট পাঠান।"""
    out = []

    def status_code(value):
        return str(value) if type(value) is int and 100<=value<=599 else "unavailable"

    def summary():
        return {"checks":out,"all_ok":bool(out) and all(c["ok"] for c in out),
                "scope":"read_only_connectivity","execution_eligible":False,"live_orders_enabled":False}

    def ck(name, ok, detail):
        out.append({"name": name, "ok": bool(ok), "detail": detail})
    try:
        feed = make_feed(provider)
        has = feed.has_token()
        ck("ব্রোকার টোকেন", has, "প্রোফাইল/টোকেন-ফাইলে পাওয়া গেছে" if has else "নেই — নির্বাচিত ব্রোকারের প্রোফাইল যাচাই করুন")
        if not has:
            return summary()
        state = LiveState(feed, inst, 0, 0)
        if getattr(feed, "strict_complete", False) is True:
            minute = ist_now()[0]
            feed.set_minute(minute)
            state.pick_expiry(minute // 1440)

        st, rows = feed.spot_today(state.key)
        rows = paper_feed_rows(rows, ist_now()[0])
        spot_ok = type(st) is int and st == 200 and bool(rows)
        ck("স্পট আজকের ১-মিনিট ক্যান্ডেল", spot_ok,
           "status %s, %d বার%s" % (status_code(st), len(rows), (", শেষ " + hm_str(rows[-1][0]) + " IST") if rows else ""))
        st, cons = feed.contracts(state.key)
        ck("চলতি অপশন কন্ট্র্যাক্ট তালিকা", type(st) is int and st == 200 and bool(cons), "status %s, %d কন্ট্র্যাক্ট" % (status_code(st), len(cons)))
        if type(st) is int and st == 200 and cons:
            state.select_contracts(cons, ist_now()[0] // 1440)
            ck("এক্সপায়ারি", True, state.expiry.isoformat())
        calls = [k for k in state.contracts or {} if k[0] == "CE" and math.isfinite(k[1])]
        name = "অপশন (ATM CE) ১-মিনিট"
        if spot_ok and calls:
            strike = min(calls, key=lambda k: abs(k[1] - rows[-1][4]))
            st, bars = feed.option_today(state.contracts[strike][0])
            bars = paper_feed_rows(bars, ist_now()[0])
            ck(name, type(st) is int and st == 200 and bool(bars), "%s স্ট্রাইক %s: status %s, %d বার%s" %
               (state.expiry, strike[1], status_code(st), len(bars), (", শেষ " + hm_str(bars[-1][0]) + " IST") if bars else ""))
        else:
            ck(name, False, "আজকের স্পট বা নির্বাচিত এক্সপায়ারির কল কন্ট্র্যাক্ট পাওয়া যায়নি")
    except Exception:
        ck("ত্রুটি", False, "নির্বাচিত ফিডের সংযোগ বা ডেটা যাচাই করা যায়নি")
    return summary()



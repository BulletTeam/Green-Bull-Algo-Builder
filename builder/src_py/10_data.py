# =====================================================================
#  ডেটা লোড
# =====================================================================


class Data:
    pass


# Model arithmetic uses float64. Validate exact archive counts before casting,
# rather than accepting a rounded integer as provider-reported evidence.
from decimal import Decimal as _ArchiveDecimal, InvalidOperation as _ArchiveCountInvalid
MAX_ARCHIVE_EXACT_COUNT=2**53


def archive_count(value):
    if value is None or value is pd.NA:
        return float("nan"),"missing"
    if isinstance(value,(bool,np.bool_)):
        return float("nan"),"invalid"
    if isinstance(value,(int,np.integer)):
        if value<0:return float("nan"),"invalid"
        if value>MAX_ARCHIVE_EXACT_COUNT:return float("nan"),"precision_limited"
        return float(value),"observed"
    if isinstance(value,(float,np.floating)):
        v=float(value)
        if math.isnan(v):return float("nan"),"missing"
        if not math.isfinite(v) or v<0 or not v.is_integer():
            return float("nan"),"invalid"
        # REAL input may have rounded 2**53+1 to 2**53 before this read.
        if v>=MAX_ARCHIVE_EXACT_COUNT:return float("nan"),"precision_limited"
        return v,"observed"
    if not isinstance(value,(str,_ArchiveDecimal)):
        return float("nan"),"invalid"
    raw=str(value).strip()
    if not raw:return float("nan"),"missing"
    if len(raw)>64:return float("nan"),"invalid"
    try:v=_ArchiveDecimal(raw)
    except _ArchiveCountInvalid:return float("nan"),"invalid"
    if not v.is_finite() or v<0 or v!=v.to_integral_value():
        return float("nan"),"invalid"
    if v>MAX_ARCHIVE_EXACT_COUNT:return float("nan"),"precision_limited"
    return float(v),"observed"


def archive_count_tally():
    return {"observed":0,"missing":0,"invalid":0,"precision_limited":0,"observed_zero":0}


def archive_count_array(values,tally):
    def checked():
        for raw in values:
            value,state=archive_count(raw)
            tally[state]+=1
            if state=="observed" and value==0:tally["observed_zero"]+=1
            yield value
    return np.fromiter(checked(),dtype="float64",count=len(values))


def _read_count_csv(path,**kwargs):
    # Preserve original count lexemes even when a column mixes integers and
    # blanks. Pandas' inferred float dtype can round before validation.
    headers=pd.read_csv(path,nrows=0,**kwargs).columns
    dtypes={c:"string" for c in headers if c.strip().lower() in ("volume","oi","open_interest")}
    return pd.read_csv(path,dtype=dtypes,**kwargs)


def _archive_count_receipt(D,tallies,volume_basis):
    D._exact_archive_counts=True
    D.historical_input["count_evidence"]={"model_max_exact_source_integer":MAX_ARCHIVE_EXACT_COUNT,
          "real_boundary_precision_unknown":True,"unknown_not_zero":True,
          "grouped_volume_above_exact_limit":"unknown",
          "derived_volume_indicators":"float_model_not_exact_raw_count_attestation",
          "volume_model_basis":volume_basis,**tallies}


def _to_min(series):
    d = pd.to_datetime(series)
    if getattr(d.dt, "tz", None) is not None:
        d = d.dt.tz_localize(None)
    return ((d - EPOCH) // pd.Timedelta(minutes=1)).to_numpy().astype("int64")


def _to_days(series):
    d = pd.to_datetime(series)
    if getattr(d.dt, "tz", None) is not None:
        d = d.dt.tz_localize(None)
    return ((d - EPOCH) // pd.Timedelta(days=1)).to_numpy().astype("int64")


def day_str(d):
    return dt.date.fromordinal(719163 + int(d)).isoformat()


def day_int(s):
    return dt.date.fromisoformat(s).toordinal() - 719163


def hm_str(m):
    m = int(m) % 1440
    return "%02d:%02d" % (m // 60, m % 60)


def hm(s):
    a, b = str(s).strip().split(":")
    return int(a) * 60 + int(b)


def _spot_finish(D, log, view=False):
    """D.t/o/h/l/c/v ভরা থাকলে বাকি স্পট-হিসাব (দিন, BASE_TF, দৈনিক OHLC) বানায়"""
    D.day = D.t // 1440
    D.mod = D.t % 1440
    global BASE_TF
    if not len(D.t):
        if not view:
            raise ValueError("No spot candles inside the trading session")
        D.base = BASE_TF
        D.du = D.day
        D.dO, D.dH, D.dL, D.dC = D.o, D.h, D.l, D.c
        return
    if np.any(np.diff(D.t) <= 0):
        raise ValueError("Duplicate or unordered spot candle minute")
    if not view:
        dd = np.diff(D.t)[np.diff(D.day) == 0]
        BASE_TF = int(np.median(dd)) if len(dd) else 5
    D.base = BASE_TF
    D.du = np.unique(D.day)
    st = np.flatnonzero(np.r_[True, D.day[1:] != D.day[:-1]])
    en = np.r_[st[1:], len(D.day)]
    D.dO = D.o[st]
    D.dH = np.maximum.reduceat(D.h, st)
    D.dL = np.minimum.reduceat(D.l, st)
    D.dC = D.c[en - 1]
    log("স্পট ডেটা: %d ক্যান্ডেল, %d দিন (%s → %s)" % (len(D.t), len(D.du), day_str(D.du[0]), day_str(D.du[-1])))


def _opt_finish(D, log):
    for (ex, typ, stk) in D.opt:
        D.strikes.setdefault((ex, typ), set()).add(stk)
    D.strikes = {k: np.array(sorted(v), dtype="float64") for k, v in D.strikes.items()}
    D.expiries = sorted(D.exp_range.keys())
    log("অপশন ডেটা: %d এক্সপায়ারি, %d কন্ট্র্যাক্ট" % (len(D.expiries), len(D.opt)))



def _historical_input(D, source, requested_from, requested_to, options):
    """Coverage of the reads, not a claim of complete historical listings."""
    D.historical_input = dict(
        source=source, requested_from=requested_from, requested_to=requested_to,
        observed_from=day_str(D.du[0]), observed_to=day_str(D.du[-1]),
        spot_days=int(len(D.du)), spot_bars=int(len(D.t)),
        options=options, option_contracts=len(D.opt),
        point_in_time_universe_verified=False,
        limits=["observed_bars_not_exchange_coverage",
                "listed_and_delisted_contract_history_not_certified",
                "option_ohlc_not_executable_quotes"],
    )


def _read_archive(path):
    from pathlib import Path
    import sqlite3
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    conn.execute("BEGIN")
    return conn


def option_liquidity(D, key, entry_minute, quantity, model_lot, slip):
    """Historical evidence for the exact option, strictly before the entry.
    Volume and OI are provider-reported raw values, not executable depth.
    """
    recorded = getattr(D, "opt_contract_lot", {}).get(key)
    result = dict(lot_size=int(model_lot), contract_lot_size=int(recorded) if recorded else None,
                  quantity=int(quantity), volume=None, oi=None, candle_time=None,
                  volume_unit="provider_reported", state="unknown", bid_ask_spread=None,
                  executable_depth=None, slippage_per_unit=float(slip),
                  estimated_entry_slippage=round(float(slip)*int(quantity),2),
                  liquidity_verified=False, execution_eligible=False)
    if recorded is None or recorded != model_lot:
        result["lot_status"] = "unknown" if recorded is None else "mismatch"
    else:
        result["lot_status"] = "matches_stored_contract"
    series = getattr(D, "opt_liq", {}).get(key)
    ct = D.opt.get(key)
    if series is None or ct is None:
        return result
    volume, oi, interval = series
    if interval != 1:
        return result  # Unknown CSV candle interval: cannot establish completion.
    t = int(entry_minute)-1
    if t//1440 != int(entry_minute)//1440:
        return result
    j = int(np.searchsorted(ct[0], t))
    if j >= len(ct[0]) or int(ct[0][j]) != t:
        return result
    result["candle_time"] = hm_str(t)
    def valid(a, positive=False):
        if a is None or j >= len(a):
            return None
        v = float(a[j])
        if not np.isfinite(v) or v < 0 or v != int(v) or (positive and v == 0):
            return None
        return int(v)
    result["volume"] = valid(volume)
    # Older ingesters sometimes encoded missing OI as zero.
    result["oi"] = valid(oi, positive=True)
    if result["volume"] is not None:
        result["state"] = "zero_volume" if result["volume"] == 0 else "volume_observed_depth_unknown"
    return result


def load_data(spot_csv, opt_dir, log=print):
    D = Data()
    D._bars = {}
    D._cache = {}
    tallies={k:archive_count_tally() for k in ("spot_volume","futures_volume","option_volume","option_oi")}
    sp = _read_count_csv(spot_csv)
    sp.columns = [c.strip().lower() for c in sp.columns]
    for c in ["datetime", "open", "high", "low", "close"]:
        if c not in sp.columns:
            raise ValueError("স্পট CSV-তে '%s' কলাম নেই" % c)
    if "volume" not in sp.columns:
        sp["volume"] = pd.NA
    sp["t"] = _to_min(sp["datetime"])
    sp = sp.sort_values("t").drop_duplicates("t")
    mod = sp["t"] % 1440
    sp = sp[(mod >= OPEN_MIN) & (mod <= OPEN_MIN + 374)]
    D.t = sp["t"].to_numpy("int64")
    D.o = sp["open"].to_numpy("float64")
    D.h = sp["high"].to_numpy("float64")
    D.l = sp["low"].to_numpy("float64")
    D.c = sp["close"].to_numpy("float64")
    D.v = archive_count_array(sp["volume"],tallies["spot_volume"])
    _spot_finish(D, log)

    D.opt = {}
    D.opt_liq = {}
    D.opt_contract_lot = {}
    D.strikes = {}
    D.exp_lot = {}
    D.exp_range = {}
    D.expiries = []
    files = sorted(glob.glob(os.path.join(opt_dir, "*.csv.gz")) + glob.glob(os.path.join(opt_dir, "*.csv")))
    want = {"datetime", "expiry", "type", "strike", "lot", "open", "high", "low", "close", "volume", "oi", "open_interest"}
    for f in files:
        try:
            df = _read_count_csv(f, usecols=lambda c: c.strip().lower() in want)
        except Exception as e:
            log("  বাদ (পড়া যায়নি): %s %s" % (f, e))
            continue
        df.columns = [c.strip().lower() for c in df.columns]
        if df.empty:
            continue
        df["t"] = _to_min(df["datetime"])
        df["ex"] = _to_days(df["expiry"])
        df["strike"] = df["strike"].astype(float)
        for (ex, typ, stk), g in df.groupby(["ex", "type", "strike"], sort=False):
            g = g.sort_values("t").drop_duplicates("t")
            key = (int(ex), str(typ), float(stk))
            D.opt[key] = (
                g["t"].to_numpy("int64"), g["open"].to_numpy("float64"),
                g["high"].to_numpy("float64"), g["low"].to_numpy("float64"),
                g["close"].to_numpy("float64"))
            lot_values = pd.to_numeric(g["lot"], errors="coerce")
            lots = lot_values.unique()
            if len(lots)==1 and np.isfinite(lots[0]) and lots[0]>0 and lots[0]==int(lots[0]):
                D.opt_contract_lot[key] = int(lots[0])
            else:
                D.opt_contract_lot.pop(key,None)
            def column(name,field):
                if name not in g:
                    tallies[field]["missing"]+=len(g);return None
                return archive_count_array(g[name],tallies[field])
            # CSV has no authoritative candle interval metadata.
            D.opt_liq[key] = (column("volume","option_volume"),column("oi" if "oi" in g else "open_interest","option_oi"),None)
        for ex, g in df.groupby("ex"):
            ex = int(ex)
            D.exp_lot[ex] = int(g["lot"].mode().iloc[0])
            lo, hi = int(g["t"].min()), int(g["t"].max())
            if ex in D.exp_range:
                lo, hi = min(lo, D.exp_range[ex][0]), max(hi, D.exp_range[ex][1])
            D.exp_range[ex] = (lo, hi)
        log("  লোড: %s (%d সারি)" % (os.path.basename(f), len(df)))
    _opt_finish(D, log)
    _historical_input(D, "csv_archive", None, None,
                      "observed" if D.opt else "no_option_rows")
    _archive_count_receipt(D,tallies,"spot_csv")
    return D


INSTR_NAMES = {"BN": "BankNifty", "N50": "Nifty 50", "FIN": "FinNifty", "SEN": "Sensex"}


def _load_db_raw(db_dir, inst, d0=None, d1=None, log=print, spot_only=False, option_limit=None):
    """নতুন SQLite ডেটা (gb.db স্পট + gb_opt.db অপশন) থেকে D বানায়। d0/d1 = 'YYYY-MM-DD' (ঐচ্ছিক)।
    ফাঁকা থাকলে সব ডেটা (সময় ও মেমোরি বেশি লাগে; দরকারে তারিখ সীমা দিন)।"""
    import sqlite3
    sp_path = os.path.join(db_dir, "gb.db")
    op_path = os.path.join(db_dir, "gb_opt.db")
    if not os.path.exists(sp_path):
        raise ValueError("gb.db পাওয়া যায়নি: %s" % sp_path)
    D = Data()
    D._bars = {}
    D._cache = {}
    con = _read_archive(sp_path)
    try:
        first, last = con.execute("SELECT MIN(t), MAX(t) FROM bars WHERE instr=?", (inst,)).fetchone()
        if last is None:
            raise ValueError("%s-এর স্পট ডেটা gb.db-তে নেই" % inst)
        day1 = day_int(d1) if d1 else int(last // 1440)
        day0 = day_int(d0) if d0 else (max(int(first // 1440), day1-29) if spot_only else int(first // 1440))
        rows = con.execute("SELECT t,o,h,l,c,v FROM bars WHERE instr=? AND t>=? AND t<? ORDER BY t",
                           (inst, day0 * 1440, (day1 + 1) * 1440)).fetchall()
        try:
            fv = con.execute("SELECT t,v FROM fvol WHERE instr=? AND t>=? AND t<? ORDER BY t",
                             (inst, day0 * 1440, (day1 + 1) * 1440)).fetchall()
        except sqlite3.OperationalError:
            fv = []
    finally:
        con.close()
    if not rows:
        raise ValueError("%s: এই সময়ে স্পট ডেটা নেই (%s → %s)" % (inst, day_str(day0), day_str(day1)))
    tallies={k:archive_count_tally() for k in ("spot_volume","futures_volume","option_volume","option_oi")}
    a = np.array([r[:5] for r in rows], dtype="float64")
    t = a[:, 0].astype("int64")
    mod = t % 1440
    keep = (mod >= OPEN_MIN) & (mod <= OPEN_MIN + 374)
    D.t = t[keep]
    D.o, D.h, D.l, D.c = (a[keep, k].copy() for k in (1, 2, 3, 4))
    D.v=archive_count_array([row[5] for row,in_session in zip(rows,keep) if in_session],tallies["spot_volume"])
    if fv:      # স্পট ইনডেক্সে ভলিউম নেই, তাই নিকটতম মাসিক ফিউচারের ভলিউম বসাই
        ft=np.array([row[0] for row in fv],dtype="int64")
        values=archive_count_array([row[1] for row in fv],tallies["futures_volume"])
        idx=np.minimum(np.searchsorted(ft,D.t),len(ft)-1)
        matched=ft[idx]==D.t
        # Missing overlay minute is neither observed zero nor a nearest row.
        D.v=np.where(matched,values[idx],np.nan)
        tallies["futures_volume"]["unmatched_spot_minutes"]=int(np.count_nonzero(~matched))
    _spot_finish(D, log)

    D.opt = {}
    D.opt_liq = {}
    D.opt_contract_lot = {}
    D.strikes = {}
    D.exp_lot = {}
    D.exp_range = {}
    D.expiries = []
    if not spot_only and os.path.exists(op_path):
        oc = _read_archive(op_path)
        try:
            ks = oc.execute("SELECT cid, expiry, otype, strike, lot FROM contracts WHERE instr=? AND expiry>=? AND expiry<=?",
                            (inst, day_str(day0), day_str(day1 + 45))).fetchall()
            lo_t, hi_t = day0 * 1440, (day1 + 1) * 1440
            used=0
            cols={row[1] for row in oc.execute("PRAGMA table_info(obars)")}
            volume_col="v" if "v" in cols else "NULL"
            oi_col="oi" if "oi" in cols else "NULL"
            for n, (cid, ex_s, typ, stk, lot) in enumerate(ks, 1):
                query=f"SELECT t,o,h,l,c,{volume_col},{oi_col} FROM obars WHERE cid=? AND t>=? AND t<? ORDER BY t"
                args=(cid,lo_t,hi_t)
                if option_limit is not None:
                    query+=" LIMIT ?"
                    args+=(option_limit-used+1,)
                r=oc.execute(query,args).fetchall()
                used+=len(r)
                if option_limit is not None and used>option_limit:
                    raise ValueError("Option candle budget exceeded; choose a shorter date range")
                if not r:
                    continue
                b = np.array([row[:5] for row in r], dtype="int64")
                ex = day_int(ex_s)
                key = (ex, str(typ), float(stk))
                if key in D.opt:
                    raise ValueError("Ambiguous historical option identity: %s %s %s" %
                                     (ex_s, typ, stk))
                if np.any(np.diff(b[:, 0]) <= 0):
                    raise ValueError("Duplicate or unordered option candle minute")
                D.opt[key] = (b[:, 0].copy(), b[:, 1] / 100.0, b[:, 2] / 100.0,
                              b[:, 3] / 100.0, b[:, 4] / 100.0)
                def count_column(column,offset,field):
                    if column not in cols:
                        tallies[field]["missing"]+=len(r);return None
                    return archive_count_array([row[offset] for row in r],tallies[field])
                D.opt_liq[key] = (count_column("v",5,"option_volume"),count_column("oi",6,"option_oi"),1)
                if lot:
                    D.exp_lot[ex] = int(lot)
                    if isinstance(lot,(int,float)) and lot>0 and int(lot)==lot:
                        D.opt_contract_lot[key] = int(lot)
                lo, hi = int(b[0, 0]), int(b[-1, 0])
                if ex in D.exp_range:
                    lo, hi = min(lo, D.exp_range[ex][0]), max(hi, D.exp_range[ex][1])
                D.exp_range[ex] = (lo, hi)
                if n % 300 == 0:
                    log("  অপশন লোড: %d/%d" % (n, len(ks)))
        finally:
            oc.close()
    _opt_finish(D, log)
    option_state = ("not_requested" if spot_only else "observed" if D.opt else
                    "no_option_rows" if os.path.exists(op_path) else "archive_missing")
    _historical_input(D, "sqlite_archive", d0, d1, option_state)
    _archive_count_receipt(D,tallies,"futures_exact_minute_overlay" if fv else "spot_sqlite")
    return D


def _archive_cache_signature(db_dir):
    # WAL commits can be visible without touching the main DB file. Bypass the
    # cache while a writer has a populated WAL, including on older installs.
    sig = []
    for fn in ("gb.db", "gb_opt.db"):
        pth = os.path.join(db_dir, fn)
        for suffix in ("", "-wal", "-journal"):
            try:
                stt = os.stat(pth + suffix)
            except FileNotFoundError:
                sig.append((fn, suffix, None))
                continue
            if suffix and stt.st_size:
                return None
            sig.append((fn, suffix, stt.st_ino, stt.st_size, stt.st_mtime_ns, stt.st_ctime_ns))
    return tuple(sig)


def load_db(db_dir, inst, d0=None, d1=None, log=print, spot_only=False, option_limit=None):
    """SQLite থেকে লোড; প্রথমবারের পর ডিস্ক-ক্যাশ (pickle) থেকে কয়েক সেকেন্ডে। ডেটাবেস বদলালে (আপডেট) ক্যাশ নিজে বাতিল।"""
    if spot_only or option_limit is not None:
        return _load_db_raw(db_dir, inst, d0, d1, log, spot_only=spot_only, option_limit=option_limit)
    import pickle, hashlib
    global BASE_TF
    try:
        sig = _archive_cache_signature(db_dir)
        if sig is None:
            return _load_db_raw(db_dir, inst, d0, d1, log)
        key = hashlib.sha256(repr((sig, inst, d0, d1, "v3-historical-input")).encode()).hexdigest()[:20]
        cdir = os.path.join(db_dir, "cache")
        cf = os.path.join(cdir, "D_%s_%s.pkl" % (inst, key))
    except Exception:
        return _load_db_raw(db_dir, inst, d0, d1, log)
    if os.path.exists(cf):
        try:
            t0 = time.time()
            with open(cf, "rb") as f:
                D = pickle.load(f)
            BASE_TF = int(D.base)
            D._bars, D._cache = {}, {}
            log("ক্যাশ থেকে লোড (%.1f সেকেন্ড): %s, %d দিন, %d কন্ট্র্যাক্ট" % (time.time() - t0, inst, len(D.du), len(D.opt)))
            return D
        except Exception as e:
            log("ক্যাশ পড়া গেল না (%s), নতুন করে লোড হচ্ছে" % e)
    D = _load_db_raw(db_dir, inst, d0, d1, log)
    try:
        if _archive_cache_signature(db_dir) != sig:
            return D
        import tempfile
        os.makedirs(cdir, exist_ok=True)
        D._bars, D._cache = {}, {}
        # Unique temp per load, and readers only ever see a complete pickle.
        with tempfile.NamedTemporaryFile(dir=cdir, prefix="snapshot-", delete=False) as f:
            tmp = f.name
            try:
                pickle.dump(D, f, protocol=5)
                f.close()
                os.replace(tmp, cf)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        log("ক্যাশ সেভ হয়েছে — পরেরবার দ্রুত খুলবে (%.0f MB)" % (os.path.getsize(cf) / 1e6))
    except Exception as e:
        log("ক্যাশ সেভ হয়নি: %s" % e)
    return D


def datasets_info(db_dir):
    """gb.db / gb_opt.db-তে কোন ইনডেক্সের কতটা ডেটা আছে (UI-র তালিকার জন্য)"""
    import sqlite3
    out = {}
    con = sqlite3.connect(os.path.join(db_dir, "gb.db"), timeout=30)
    try:
        for inst, t0, t1 in con.execute("SELECT instr, MIN(t), MAX(t) FROM bars GROUP BY instr"):
            out[inst] = {"inst": inst, "name": INSTR_NAMES.get(inst, inst), "spot_from": day_str(t0 // 1440),
                         "spot_to": day_str(t1 // 1440), "contracts": 0, "done": 0, "opt_from": "", "opt_to": ""}
    finally:
        con.close()
    op = os.path.join(db_dir, "gb_opt.db")
    if os.path.exists(op):
        oc = sqlite3.connect(op, timeout=30)
        try:
            q = ("SELECT k.instr, COUNT(*), COALESCE(SUM(s.done),0), MIN(k.expiry), MAX(k.expiry) "
                 "FROM contracts k LEFT JOIN ostate s ON s.cid=k.cid GROUP BY k.instr")
            for inst, n, done, e0, e1 in oc.execute(q):
                if inst in out:
                    out[inst].update(contracts=n, done=int(done), opt_from=e0, opt_to=e1)
        finally:
            oc.close()
    order = ["BN", "N50", "FIN", "SEN"]
    return sorted(out.values(), key=lambda d: order.index(d["inst"]) if d["inst"] in order else 9)



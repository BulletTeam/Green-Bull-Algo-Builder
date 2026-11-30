#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ALGO BUILDER - অপশন প্রিমিয়াম ব্যাকটেস্ট বিল্ডার (সব টিউনিং সেটিংস থেকে, কোডিং লাগে না)

চালানো (Termux বা যেকোনো Python-এ):
    python algo_builder.py
তারপর ফোনের ব্রাউজারে খুলুন:   http://127.0.0.1:8000

একই ফোল্ডারে থাকতে হবে:
    banknifty_5min.csv       (স্পট ইনডেক্সের ৫ মিনিট ডেটা)
    data_opt/opt_*.csv.gz    (download_options.py যা নামিয়েছে)
অন্য নামে থাকলে:  python algo_builder.py --spot FILE.csv --opt FOLDER --port 8000

লাগে শুধু: numpy, pandas (আপনার Termux-এ আগে থেকেই আছে)
"""
import os
import sys
import json
import uuid
import time
import math
import copy
import glob
import bisect
import argparse
import itertools
import threading
import subprocess
import traceback
import datetime as dt
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import numpy as np
import pandas as pd

NAN = float("nan")
OPEN_MIN = 555          # 09:15
BASE_TF = 5             # ডেটার ক্যান্ডেল মিনিট (লোডের সময় নিজে বের হয়)
EPOCH = pd.Timestamp("1970-01-01")

# =====================================================================
#  ডেটা লোড
# =====================================================================


class Data:
    pass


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


def load_data(spot_csv, opt_dir, log=print):
    D = Data()
    D._bars = {}
    D._cache = {}
    sp = pd.read_csv(spot_csv)
    sp.columns = [c.strip().lower() for c in sp.columns]
    for c in ["datetime", "open", "high", "low", "close"]:
        if c not in sp.columns:
            raise ValueError("স্পট CSV-তে '%s' কলাম নেই" % c)
    if "volume" not in sp.columns:
        sp["volume"] = 0
    sp["t"] = _to_min(sp["datetime"])
    sp = sp.sort_values("t").drop_duplicates("t")
    mod = sp["t"] % 1440
    sp = sp[(mod >= OPEN_MIN) & (mod <= OPEN_MIN + 374)]
    D.t = sp["t"].to_numpy("int64")
    D.o = sp["open"].to_numpy("float64")
    D.h = sp["high"].to_numpy("float64")
    D.l = sp["low"].to_numpy("float64")
    D.c = sp["close"].to_numpy("float64")
    D.v = sp["volume"].fillna(0).to_numpy("float64")
    _spot_finish(D, log)

    D.opt = {}
    D.strikes = {}
    D.exp_lot = {}
    D.exp_range = {}
    D.expiries = []
    files = sorted(glob.glob(os.path.join(opt_dir, "*.csv.gz")) + glob.glob(os.path.join(opt_dir, "*.csv")))
    want = {"datetime", "expiry", "type", "strike", "lot", "open", "high", "low", "close"}
    for f in files:
        try:
            df = pd.read_csv(f, usecols=lambda c: c.strip().lower() in want)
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
            D.opt[(int(ex), str(typ), float(stk))] = (
                g["t"].to_numpy("int64"), g["open"].to_numpy("float64"),
                g["high"].to_numpy("float64"), g["low"].to_numpy("float64"),
                g["close"].to_numpy("float64"))
        for ex, g in df.groupby("ex"):
            ex = int(ex)
            D.exp_lot[ex] = int(g["lot"].mode().iloc[0])
            lo, hi = int(g["t"].min()), int(g["t"].max())
            if ex in D.exp_range:
                lo, hi = min(lo, D.exp_range[ex][0]), max(hi, D.exp_range[ex][1])
            D.exp_range[ex] = (lo, hi)
        log("  লোড: %s (%d সারি)" % (os.path.basename(f), len(df)))
    _opt_finish(D, log)
    return D


INSTR_NAMES = {"BN": "BankNifty", "N50": "Nifty 50", "FIN": "FinNifty", "SEN": "Sensex"}


def _load_db_raw(db_dir, inst, d0=None, d1=None, log=print):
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
    con = sqlite3.connect(sp_path, timeout=30)
    try:
        first, last = con.execute("SELECT MIN(t), MAX(t) FROM bars WHERE instr=?", (inst,)).fetchone()
        if last is None:
            raise ValueError("%s-এর স্পট ডেটা gb.db-তে নেই" % inst)
        day1 = day_int(d1) if d1 else int(last // 1440)
        day0 = day_int(d0) if d0 else int(first // 1440)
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
    a = np.array(rows, dtype="float64")
    t = a[:, 0].astype("int64")
    mod = t % 1440
    keep = (mod >= OPEN_MIN) & (mod <= OPEN_MIN + 374)
    D.t = t[keep]
    D.o, D.h, D.l, D.c, D.v = (a[keep, k].copy() for k in (1, 2, 3, 4, 5))
    if fv:      # স্পট ইনডেক্সে ভলিউম নেই, তাই নিকটতম মাসিক ফিউচারের ভলিউম বসাই
        fa = np.array(fv, dtype="float64")
        ft = fa[:, 0].astype("int64")
        idx = np.minimum(np.searchsorted(ft, D.t), len(ft) - 1)
        D.v = np.where(ft[idx] == D.t, fa[idx, 1], 0.0)
    _spot_finish(D, log)

    D.opt = {}
    D.strikes = {}
    D.exp_lot = {}
    D.exp_range = {}
    D.expiries = []
    if os.path.exists(op_path):
        oc = sqlite3.connect(op_path, timeout=30)
        try:
            ks = oc.execute("SELECT cid, expiry, otype, strike, lot FROM contracts WHERE instr=? AND expiry>=? AND expiry<=?",
                            (inst, day_str(day0), day_str(day1 + 45))).fetchall()
            lo_t, hi_t = day0 * 1440, (day1 + 1) * 1440
            for n, (cid, ex_s, typ, stk, lot) in enumerate(ks, 1):
                r = oc.execute("SELECT t,o,h,l,c FROM obars WHERE cid=? AND t>=? AND t<? ORDER BY t",
                               (cid, lo_t, hi_t)).fetchall()
                if not r:
                    continue
                b = np.array(r, dtype="int64")
                ex = day_int(ex_s)
                D.opt[(ex, str(typ), float(stk))] = (b[:, 0].copy(), b[:, 1] / 100.0, b[:, 2] / 100.0,
                                                    b[:, 3] / 100.0, b[:, 4] / 100.0)
                if lot:
                    D.exp_lot[ex] = int(lot)
                lo, hi = int(b[0, 0]), int(b[-1, 0])
                if ex in D.exp_range:
                    lo, hi = min(lo, D.exp_range[ex][0]), max(hi, D.exp_range[ex][1])
                D.exp_range[ex] = (lo, hi)
                if n % 300 == 0:
                    log("  অপশন লোড: %d/%d" % (n, len(ks)))
        finally:
            oc.close()
    _opt_finish(D, log)
    return D


def load_db(db_dir, inst, d0=None, d1=None, log=print):
    """SQLite থেকে লোড; প্রথমবারের পর ডিস্ক-ক্যাশ (pickle) থেকে কয়েক সেকেন্ডে। ডেটাবেস বদলালে (আপডেট) ক্যাশ নিজে বাতিল।"""
    import pickle, hashlib
    global BASE_TF
    try:
        sig = []
        for fn in ("gb.db", "gb_opt.db"):
            pth = os.path.join(db_dir, fn)
            stt = os.stat(pth) if os.path.exists(pth) else None
            sig.append("%s:%s:%s" % (fn, stt.st_size if stt else 0, int(stt.st_mtime) if stt else 0))
        key = hashlib.md5(("|".join(sig) + "|%s|%s|%s|v1" % (inst, d0, d1)).encode()).hexdigest()[:12]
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
        os.makedirs(cdir, exist_ok=True)
        for old in glob.glob(os.path.join(cdir, "D_%s_*.pkl" % inst)):
            os.remove(old)
        D._bars, D._cache = {}, {}
        tmp = cf + ".tmp"
        with open(tmp, "wb") as f:
            pickle.dump(D, f, protocol=5)
        os.replace(tmp, cf)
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


# =====================================================================
#  চার্ট বার ও ইন্ডিকেটর
# =====================================================================

class Bars:
    pass


def get_bars(D, tf):
    tf = int(tf)
    if tf in D._bars:
        return D._bars[tf]
    key = D.day * 1000 + (D.mod - OPEN_MIN) // tf
    ch = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    en = np.r_[ch[1:], len(key)]
    B = Bars()
    B.tf = tf
    B.o = D.o[ch]
    B.h = np.maximum.reduceat(D.h, ch)
    B.l = np.minimum.reduceat(D.l, ch)
    B.c = D.c[en - 1]
    B.v = np.add.reduceat(D.v, ch)
    B.t = D.t[ch]
    B.e = B.t + tf
    B.day = D.day[ch]
    B.mod = D.mod[ch]
    B.n = len(ch)
    D._bars[tf] = B
    return B


def shift_arr(a, k):
    k = int(k)
    if k <= 0:
        return a
    out = np.full(len(a), np.nan)
    if k < len(a):
        out[k:] = a[:-k]
    return out


def price_src(X, name):
    if name == "open":
        return X.o
    if name == "high":
        return X.h
    if name == "low":
        return X.l
    if name == "hl2":
        return (X.h + X.l) / 2
    if name == "hlc3":
        return (X.h + X.l + X.c) / 3
    if name == "ohlc4":
        return (X.o + X.h + X.l + X.c) / 4
    return X.c


def wma_calc(x, n):
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    n = int(n)
    if n < 1 or len(x) < n:
        return out
    w = np.arange(1, n + 1, dtype=float)
    win = np.lib.stride_tricks.sliding_window_view(x, n)
    out[n - 1:] = win @ w / w.sum()
    return out


def ma_calc(x, typ, n):
    n = max(int(n), 1)
    s = pd.Series(x)
    if typ == "ema":
        return s.ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()
    if typ == "sma":
        return s.rolling(n).mean().to_numpy()
    if typ == "rma":
        return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy()
    if typ == "wma":
        return wma_calc(x, n)
    if typ == "hma":
        raw = 2 * wma_calc(x, max(n // 2, 1)) - wma_calc(x, n)
        return wma_calc(raw, max(int(round(math.sqrt(n))), 1))
    raise ValueError("অজানা MA টাইপ: %s" % typ)


def rma_arr(x, n):
    return np.array(pd.Series(x).ewm(alpha=1.0 / max(int(n), 1), adjust=False, min_periods=int(n)).mean().to_numpy(), dtype=float)


def rsi_calc(x, n):
    s = pd.Series(x)
    d = s.diff()
    up = d.clip(lower=0)
    dn = (-d).clip(lower=0)
    ru = up.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy()
    rd = dn.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 100 - 100 / (1 + ru / rd)
    r = np.where((rd == 0) & (ru > 0), 100.0, r)
    r = np.where((rd == 0) & (ru == 0), 50.0, r)
    r[np.isnan(ru) | np.isnan(rd)] = np.nan
    return r


def tr_calc(h, l, c):
    pc = shift_arr(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    return tr


def dmi_calc(h, l, c, n, sm):
    up = h - shift_arr(h, 1)
    dn = shift_arr(l, 1) - l
    up = np.nan_to_num(up)
    dn = np.nan_to_num(dn)
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    atr = rma_arr(tr_calc(h, l, c), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        dip = 100 * rma_arr(pdm, n) / atr
        dim = 100 * rma_arr(mdm, n) / atr
        dx = 100 * np.abs(dip - dim) / (dip + dim)
    adx = rma_arr(np.nan_to_num(dx, nan=0.0), sm)
    adx[np.isnan(dip)] = np.nan
    return adx, dip, dim


def supertrend_calc(h, l, c, n, mult):
    atr = rma_arr(tr_calc(h, l, c), n)
    hl2 = (h + l) / 2
    ub = hl2 + mult * atr
    lb = hl2 - mult * atr
    N = len(c)
    st = np.full(N, np.nan)
    di = np.full(N, np.nan)
    fu = np.full(N, np.nan)
    fl = np.full(N, np.nan)
    d = 1
    started = False
    for i in range(N):
        if np.isnan(atr[i]):
            continue
        if not started:
            fu[i], fl[i] = ub[i], lb[i]
            d = 1
            started = True
        else:
            fl[i] = lb[i] if (lb[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
            fu[i] = ub[i] if (ub[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
            if d == 1 and c[i] < fl[i]:
                d = -1
            elif d == -1 and c[i] > fu[i]:
                d = 1
        st[i] = fl[i] if d == 1 else fu[i]
        di[i] = d
    return st, di


def tf_apply(D, B, tf_ind, fn):
    """ইন্ডিকেটর অন্য টাইমফ্রেমে গণনা করে চার্ট বারে বসায় (শুধু সম্পূর্ণ হওয়া HTF বার, রিপেইন্ট নেই)"""
    tf_ind = int(tf_ind or 0)
    if tf_ind <= B.tf:
        return fn(B)
    H = get_bars(D, tf_ind)
    res = fn(H)
    pos = np.searchsorted(H.e, B.e, side="right") - 1
    ok = pos >= 0
    out = {}
    for k, a in res.items():
        m = np.full(B.n, np.nan)
        m[ok] = a[pos[ok]]
        out[k] = m
    return out


SOURCES = [
    ("close", "Close", "দাম"), ("open", "Open", "দাম"), ("high", "High", "দাম"), ("low", "Low", "দাম"),
    ("body", "Candle Body (পয়েন্ট)", "ক্যান্ডেল"), ("bodyp", "Body % (রেঞ্জের)", "ক্যান্ডেল"),
    ("rng", "Candle Range (High-Low)", "ক্যান্ডেল"), ("uw", "Upper Wick (পয়েন্ট)", "ক্যান্ডেল"),
    ("lw", "Lower Wick (পয়েন্ট)", "ক্যান্ডেল"), ("uwp", "Upper Wick % (রেঞ্জের)", "ক্যান্ডেল"),
    ("lwp", "Lower Wick % (রেঞ্জের)", "ক্যান্ডেল"), ("cdir", "Candle রং (+1 সবুজ / -1 লাল)", "ক্যান্ডেল"),
    ("bodyatr", "Body ÷ ATR", "ক্যান্ডেল"),
    ("hl2", "HL2", "দাম"), ("hlc3", "HLC3 (Typical)", "দাম"), ("ohlc4", "OHLC4", "দাম"),
    ("number", "— সংখ্যা (Number) —", "মান"),
    ("volume", "Volume", "ভলিউম"), ("volsma", "Volume SMA", "ভলিউম"),
    ("minsopen", "Minutes Since Open (9:15 থেকে)", "সময়"),
    ("ma1", "MA 1", "ইন্ডিকেটর"), ("ma2", "MA 2", "ইন্ডিকেটর"), ("ma3", "MA 3", "ইন্ডিকেটর"),
    ("rsi", "RSI", "ইন্ডিকেটর"), ("adx", "ADX", "ইন্ডিকেটর"), ("dip", "DI+", "ইন্ডিকেটর"), ("dim", "DI-", "ইন্ডিকেটর"),
    ("atr", "ATR", "ইন্ডিকেটর"),
    ("st1", "Supertrend 1", "ইন্ডিকেটর"), ("st1dir", "Supertrend 1 Dir (+1 উপরে / -1 নিচে)", "ইন্ডিকেটর"),
    ("st2", "Supertrend 2", "ইন্ডিকেটর"), ("st2dir", "Supertrend 2 Dir (+1 / -1)", "ইন্ডিকেটর"),
    ("macd_l", "MACD Line", "ইন্ডিকেটর"), ("macd_s", "MACD Signal", "ইন্ডিকেটর"), ("macd_h", "MACD Histogram", "ইন্ডিকেটর"),
    ("vwap", "VWAP (দিনের শুরু থেকে)", "ইন্ডিকেটর"),
    ("bbup", "BB Upper", "ইন্ডিকেটর"), ("bbmid", "BB Middle", "ইন্ডিকেটর"), ("bblow", "BB Lower", "ইন্ডিকেটর"),
    ("bbw", "BB Width %", "ইন্ডিকেটর"),
    ("donhi", "Highest High (আগের N বার)", "ইন্ডিকেটর"), ("donlo", "Lowest Low (আগের N বার)", "ইন্ডিকেটর"),
    ("orbh", "ORB High", "ORB / দিন"), ("orbl", "ORB Low", "ORB / দিন"), ("orbm", "ORB Mid", "ORB / দিন"),
    ("orbr", "ORB Range (High-Low)", "ORB / দিন"),
    ("dayo", "Day Open", "ORB / দিন"), ("dayh", "Day High (এ পর্যন্ত)", "ORB / দিন"), ("dayl", "Day Low (এ পর্যন্ত)", "ORB / দিন"),
    ("pdh", "Prev Day High", "আগের দিন"), ("pdl", "Prev Day Low", "আগের দিন"), ("pdc", "Prev Day Close", "আগের দিন"),
    ("gap", "Gap % (Day Open vs Prev Close)", "আগের দিন"),
    ("pivp", "Pivot P", "Pivot / CPR"), ("r1", "Pivot R1", "Pivot / CPR"), ("r2", "Pivot R2", "Pivot / CPR"),
    ("r3", "Pivot R3", "Pivot / CPR"), ("s1", "Pivot S1", "Pivot / CPR"), ("s2", "Pivot S2", "Pivot / CPR"),
    ("s3", "Pivot S3", "Pivot / CPR"),
    ("cprt", "CPR Top", "Pivot / CPR"), ("cprb", "CPR Bottom", "Pivot / CPR"), ("cprw", "CPR Width %", "Pivot / CPR"),
    ("swh", "Swing High (নিশ্চিত, ৩ বার)", "প্রাইস অ্যাকশন / SMC"), ("swl", "Swing Low (নিশ্চিত, ৩ বার)", "প্রাইস অ্যাকশন / SMC"),
    ("bos", "BOS (+1 ওপরে ভাঙল / -1 নিচে)", "প্রাইস অ্যাকশন / SMC"), ("choch", "CHoCH (+1 বুলিশ / -1 বেয়ারিশ রিভার্সাল)", "প্রাইস অ্যাকশন / SMC"),
    ("fvgb", "বুলিশ FVG সাইজ % (এই বারে)", "প্রাইস অ্যাকশন / SMC"), ("fvgs", "বেয়ারিশ FVG সাইজ % (এই বারে)", "প্রাইস অ্যাকশন / SMC"),
    ("insb", "Inside Bar (1/0)", "প্রাইস অ্যাকশন / SMC"), ("nr7", "NR7 — ৭ বারের সবচেয়ে ছোট রেঞ্জ (1/0)", "প্রাইস অ্যাকশন / SMC"),
    ("rvol", "Relative Volume (Volume ÷ Vol SMA)", "প্রাইস অ্যাকশন / SMC"),
]
SRC_IDS = {s[0] for s in SOURCES}
OPS = [("cross_above", "Crosses Above"), ("cross_below", "Crosses Below"), ("above", "Is Above"),
       ("below", "Is Below"), ("rising", "Is Rising"), ("falling", "Is Falling")]


def compute_sources(D, tf, ind):
    key = json.dumps([tf, ind], sort_keys=True)
    if key in D._cache:
        return D._cache[key]
    B = get_bars(D, tf)
    n = B.n
    S = {"close": B.c, "open": B.o, "high": B.h, "low": B.l, "hl2": (B.h + B.l) / 2,
         "hlc3": (B.h + B.l + B.c) / 3, "ohlc4": (B.o + B.h + B.l + B.c) / 4, "volume": B.v,
         "minsopen": (B.mod - OPEN_MIN).astype(float)}
    rng_ = B.h - B.l
    top_, bot_ = np.maximum(B.o, B.c), np.minimum(B.o, B.c)
    safe_ = np.where(rng_ > 0, rng_, np.nan)
    S["body"], S["rng"], S["uw"], S["lw"] = np.abs(B.c - B.o), rng_, B.h - top_, bot_ - B.l
    S["bodyp"] = np.nan_to_num(S["body"] / safe_ * 100)
    S["uwp"] = np.nan_to_num(S["uw"] / safe_ * 100)
    S["lwp"] = np.nan_to_num(S["lw"] / safe_ * 100)
    S["cdir"] = np.sign(B.c - B.o)
    S["volsma"] = pd.Series(B.v).rolling(max(int(ind["vol"]["len"]), 1)).mean().to_numpy()

    for k in ("ma1", "ma2", "ma3"):
        p = ind[k]
        S[k] = tf_apply(D, B, p["tf"], lambda X, p=p: {"v": ma_calc(price_src(X, p["src"]), p["type"], p["len"])})["v"]
    p = ind["rsi"]
    S["rsi"] = tf_apply(D, B, p["tf"], lambda X: {"v": rsi_calc(price_src(X, p["src"]), int(p["len"]))})["v"]
    p = ind["adx"]
    r = tf_apply(D, B, p["tf"], lambda X: dict(zip(("adx", "dip", "dim"), dmi_calc(X.h, X.l, X.c, int(p["len"]), int(p["smooth"])))))
    S["adx"], S["dip"], S["dim"] = r["adx"], r["dip"], r["dim"]
    p = ind["atr"]
    S["atr"] = tf_apply(D, B, p["tf"], lambda X: {"v": rma_arr(tr_calc(X.h, X.l, X.c), int(p["len"]))})["v"]
    with np.errstate(all="ignore"):
        S["bodyatr"] = S["body"] / S["atr"]
    for k in ("st1", "st2"):
        p = ind[k]
        r = tf_apply(D, B, p["tf"], lambda X, p=p: dict(zip(("st", "dir"), supertrend_calc(X.h, X.l, X.c, int(p["len"]), float(p["mult"])))))
        S[k], S[k + "dir"] = r["st"], r["dir"]
    p = ind["macd"]

    def _macd(X):
        c = pd.Series(X.c)
        m = c.ewm(span=int(p["fast"]), adjust=False).mean() - c.ewm(span=int(p["slow"]), adjust=False).mean()
        s = m.ewm(span=int(p["sig"]), adjust=False).mean()
        return {"l": m.to_numpy(), "s": s.to_numpy(), "h": (m - s).to_numpy()}
    r = tf_apply(D, B, p["tf"], _macd)
    S["macd_l"], S["macd_s"], S["macd_h"] = r["l"], r["s"], r["h"]
    p = ind["bb"]

    def _bb(X):
        s = pd.Series(price_src(X, p["src"]))
        mid = s.rolling(int(p["len"])).mean()
        sd = s.rolling(int(p["len"])).std(ddof=0)
        up, lo = mid + float(p["mult"]) * sd, mid - float(p["mult"]) * sd
        with np.errstate(divide="ignore", invalid="ignore"):
            w = ((up - lo) / mid * 100)
        return {"up": up.to_numpy(), "mid": mid.to_numpy(), "low": lo.to_numpy(), "w": w.to_numpy()}
    r = tf_apply(D, B, p["tf"], _bb)
    S["bbup"], S["bbmid"], S["bblow"], S["bbw"] = r["up"], r["mid"], r["low"], r["w"]
    nn = max(int(ind["don"]["n"]), 1)
    S["donhi"] = pd.Series(B.h).rolling(nn).max().shift(1).to_numpy()
    S["donlo"] = pd.Series(B.l).rolling(nn).min().shift(1).to_numpy()

    # VWAP (ইনডেক্সে ভলিউম না থাকলে টাইপিক্যাল প্রাইসের গড়)
    tp = (B.h + B.l + B.c) / 3
    df = pd.DataFrame({"d": B.day, "pv": tp * B.v, "v": B.v, "tp": tp})
    g = df.groupby("d")
    cv, cpv = g["v"].cumsum().to_numpy(), g["pv"].cumsum().to_numpy()
    cnt, ctp = (g.cumcount() + 1).to_numpy(), g["tp"].cumsum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        S["vwap"] = np.where(cv > 0, cpv / np.where(cv > 0, cv, 1), ctp / cnt)

    # দিনের লেভেল
    S["dayo"] = pd.Series(B.o).groupby(B.day).transform("first").to_numpy()
    S["dayh"] = pd.Series(B.h).groupby(B.day).cummax().to_numpy()
    S["dayl"] = pd.Series(B.l).groupby(B.day).cummin().to_numpy()
    dpos = np.searchsorted(D.du, B.day)
    pH = np.r_[np.nan, D.dH[:-1]][dpos]
    pL = np.r_[np.nan, D.dL[:-1]][dpos]
    pC = np.r_[np.nan, D.dC[:-1]][dpos]
    S["pdh"], S["pdl"], S["pdc"] = pH, pL, pC
    with np.errstate(divide="ignore", invalid="ignore"):
        S["gap"] = (S["dayo"] - pC) / pC * 100
        P = (pH + pL + pC) / 3
        S["pivp"] = P
        S["r1"], S["s1"] = 2 * P - pL, 2 * P - pH
        S["r2"], S["s2"] = P + (pH - pL), P - (pH - pL)
        S["r3"], S["s3"] = pH + 2 * (P - pL), pL - 2 * (pH - P)
        bc = (pH + pL) / 2
        tc = 2 * P - bc
        S["cprt"], S["cprb"] = np.maximum(tc, bc), np.minimum(tc, bc)
        S["cprw"] = (S["cprt"] - S["cprb"]) / P * 100

    # ORB
    mins = int(ind["orb"]["mins"])
    m = D.mod < OPEN_MIN + mins
    if m.any():
        odf = pd.DataFrame({"d": D.day[m], "h": D.h[m], "l": D.l[m]}).groupby("d").agg(h=("h", "max"), l=("l", "min"))
        orh = pd.Series(B.day).map(odf["h"]).to_numpy(float)
        orl = pd.Series(B.day).map(odf["l"]).to_numpy(float)
    else:
        orh = np.full(n, np.nan)
        orl = np.full(n, np.nan)
    valid = B.mod >= OPEN_MIN + mins
    orh = np.where(valid, orh, np.nan)
    orl = np.where(valid, orl, np.nan)
    S["orbh"], S["orbl"], S["orbm"], S["orbr"] = orh, orl, (orh + orl) / 2, orh - orl

    # ---- প্রাইস অ্যাকশন / SMC (কোনো রিপেইন্ট নেই: সুইং ৩ বার পরে নিশ্চিত হয়, দিন-ভিত্তিক রিসেট) ----
    NSW = 3
    swh = np.full(n, np.nan)
    swl = np.full(n, np.nan)
    bos = np.zeros(n)
    choch = np.zeros(n)
    fvgb = np.zeros(n)
    fvgs = np.zeros(n)
    insb = np.zeros(n)
    nr7 = np.zeros(n)
    day_ = B.day
    hi_, lo_, cl_ = B.h, B.l, B.c
    cur_h = cur_l = np.nan
    trend = 0
    used_h = used_l = False
    for i in range(n):
        if i == 0 or day_[i] != day_[i - 1]:
            cur_h = cur_l = np.nan
            trend = 0
            used_h = used_l = False
            d0 = i
        k = i - NSW                                  # k বারের সুইং এখন নিশ্চিত
        if k - NSW >= d0:
            if hi_[k] == np.max(hi_[k - NSW:i + 1]) and hi_[k] > np.max(hi_[k - NSW:k]):
                cur_h, used_h = hi_[k], False
            if lo_[k] == np.min(lo_[k - NSW:i + 1]) and lo_[k] < np.min(lo_[k - NSW:k]):
                cur_l, used_l = lo_[k], False
        swh[i], swl[i] = cur_h, cur_l
        if not used_h and np.isfinite(cur_h) and cl_[i] > cur_h:
            bos[i] = 1
            used_h = True
            if trend == -1:
                choch[i] = 1
            trend = 1
        elif not used_l and np.isfinite(cur_l) and cl_[i] < cur_l:
            bos[i] = -1
            used_l = True
            if trend == 1:
                choch[i] = -1
            trend = -1
        if i >= d0 + 2:
            if lo_[i] > hi_[i - 2]:
                fvgb[i] = (lo_[i] - hi_[i - 2]) / (cl_[i] if cl_[i] else 1e-9) * 100
            if hi_[i] < lo_[i - 2]:
                fvgs[i] = (lo_[i - 2] - hi_[i]) / (cl_[i] if cl_[i] else 1e-9) * 100
        if i > d0 and hi_[i] < hi_[i - 1] and lo_[i] > lo_[i - 1]:
            insb[i] = 1
        if i >= d0 + 6 and (hi_[i] - lo_[i]) <= np.min(hi_[i - 6:i + 1] - lo_[i - 6:i + 1]) + 1e-12:
            nr7[i] = 1
    S["swh"], S["swl"], S["bos"], S["choch"], S["fvgb"], S["fvgs"], S["insb"], S["nr7"] = swh, swl, bos, choch, fvgb, fvgs, insb, nr7
    with np.errstate(all="ignore"):
        S["rvol"] = B.v / S["volsma"]

    if len(D._cache) >= 6:
        D._cache.pop(next(iter(D._cache)))
    D._cache[key] = (S, B)
    return S, B


# =====================================================================
#  কন্ডিশন
# =====================================================================

def eval_slot(S, sl, n):
    l, r = sl["l"], sl["r"]
    if l not in S:
        raise ValueError("অজানা বাম সোর্স: %s" % l)
    lv = shift_arr(S[l], sl.get("ls", 0))
    if r == "number":
        rv = np.full(n, float(sl.get("num", 0)))
    else:
        if r not in S:
            raise ValueError("অজানা ডান সোর্স: %s" % r)
        rv = shift_arr(S[r], sl.get("rs", 0)) * float(sl.get("mul", 1))
    op = sl["op"]
    with np.errstate(invalid="ignore"):
        if op == "above":
            return lv > rv
        if op == "below":
            return lv < rv
        lp = shift_arr(lv, 1)
        if op == "rising":
            return lv > lp
        if op == "falling":
            return lv < lp
        rp = shift_arr(rv, 1)
        rp = np.where(np.isnan(rp), rv, rp)     # লেভেল সবে তৈরি হলে (যেমন ORB) আগের মান = বর্তমান ধরা হয়
        if op == "cross_above":
            return (lv > rv) & (lp <= rp)
        if op == "cross_below":
            return (lv < rv) & (lp >= rp)
    raise ValueError("অজানা অপারেটর: %s" % op)


def eval_cond(S, slots, n):
    acc = None
    for sl in slots:
        if not sl.get("on", True):
            continue
        v = eval_slot(S, sl, n)
        if acc is None:
            acc = v
        elif sl.get("join", "AND") == "OR":
            acc = acc | v
        else:
            acc = acc & v
    return acc


# =====================================================================
#  ডিফল্ট সেটিংস
# =====================================================================

def slot(l="close", op="above", r="number", num=0.0, ls=0, rs=0, mul=1.0, join="AND", on=True):
    return {"on": on, "join": join, "l": l, "ls": ls, "op": op, "r": r, "rs": rs, "mul": mul, "num": num}


def default_case(i=1):
    return {
        "name": "Case %d" % i, "on": True, "action": "BUY", "opt": "CE",
        "strike": {"mode": "offset", "off": 0, "prem": 300, "band": 30},
        "entry": [slot("close", "cross_above", "orbh"), slot("rsi", "above", "number", 55),
                  slot("close", "above", "vwap")],
        "exit": [slot("close", "cross_below", "orbm", join="OR")],
        "sl": {"mode": "pct", "val": 20}, "tp": {"mode": "pct", "val": 40},
        "trail": {"mode": "none", "val": 15, "act": 0, "trig": 10, "move": 5, "unit": "pct"}, "be": {"on": False, "val": 20},
        "time_stop": 0,
        "trigger": "cond", "entry_time": "09:20",
        "basket": {"mtm_sl": 0, "mtm_tp": 0, "on_leg_sl": "none", "reentry": 0},
        "legs": None,
        "tg": {"on": False, "unit": "pct", "t1": {"val": 20, "qty": 50}, "t2": {"on": False, "val": 40, "qty": 25},
               "a1": {"mode": "be", "val": 5}, "a2": {"mode": "t1"}},
    }


LEG_KEYS = ("action", "opt", "strike", "sl", "tp", "trail", "be", "tg")


def default_leg(action="BUY", opt="CE", role="main", off=0, lots=1):
    c = default_case(1)
    return {"action": action, "opt": opt, "role": role, "exp": "near", "lots": lots,
            "strike": {"mode": "offset", "off": off, "prem": 150, "delta": 0.25, "band": 30},
            "sl": {"mode": "pct", "val": 20}, "tp": {"mode": "none", "val": 40}, "trail": copy.deepcopy(c["trail"]), "be": {"on": False, "val": 20},
            "tg": copy.deepcopy(c["tg"])}


def leg_from_case(c):
    """পুরনো একক-লেগ Case-এর সংশ্লিষ্ট ক্ষেত্র থেকে ১টি লেগ"""
    lg = {"role": "main", "exp": "near", "lots": 1}
    for k in LEG_KEYS:
        lg[k] = copy.deepcopy(c[k])
    lg["strike"].setdefault("delta", 0.25)
    return lg


def case_templates():
    """Quick Strategy Template: Case-এর trigger/basket/legs একসাথে বসায়"""
    L = default_leg
    def sell(opt, off=0, sl=30, role="main", lots=1):
        g = L("SELL", opt, role, off, lots)
        g["sl"] = {"mode": "pct", "val": sl}
        g["tp"] = {"mode": "none", "val": 50}
        return g
    def delta(opt, d, sl=30):
        g = sell(opt, 0, sl)
        g["strike"]["mode"] = "delta"
        g["strike"]["delta"] = d
        return g
    def hedge(opt, off):
        g = L("BUY", opt, "hedge", off)
        g["sl"] = {"mode": "none", "val": 20}
        return g
    tm = {"trigger": "time", "entry_time": "09:20"}
    bk = lambda **kw: dict({"mtm_sl": 0, "mtm_tp": 0, "on_leg_sl": "none", "reentry": 0}, **kw)
    return {
        "buy_ce": {"name": "Single Buy CE", "opt": "CE", "trigger": "cond", "basket": bk(), "legs": [L("BUY", "CE")]},
        "buy_pe": {"name": "Single Buy PE", "opt": "PE", "trigger": "cond", "basket": bk(), "legs": [L("BUY", "PE")]},
        "short_straddle": dict(tm, name="Short Straddle", basket=bk(on_leg_sl="cost"), legs=[sell("CE"), sell("PE")]),
        "short_strangle": dict(tm, name="Short Strangle", basket=bk(on_leg_sl="cost"), legs=[delta("CE", 0.20), delta("PE", 0.20)]),
        "iron_fly": dict(tm, name="Iron Fly", basket=bk(on_leg_sl="cost"), legs=[hedge("CE", 6), hedge("PE", 6), sell("CE"), sell("PE")]),
        "iron_condor": dict(tm, name="Iron Condor", basket=bk(on_leg_sl="cost"), legs=[hedge("CE", 8), hedge("PE", 8), delta("CE", 0.20), delta("PE", 0.20)]),
        "bull_put": dict(tm, name="Bull Put Spread", basket=bk(), legs=[hedge("PE", 6), sell("PE", 2, 35)]),
        "bear_call": dict(tm, name="Bear Call Spread", basket=bk(), legs=[hedge("CE", 6), sell("CE", 2, 35)]),
    }


def _norm_leg(lg, name="Case"):
    d = default_leg()
    lg = lg or {}
    out = deep_merge(d, {k: v for k, v in lg.items() if k not in ("strike",)})
    sk = deep_merge(d["strike"], lg.get("strike") or {})
    if sk.get("mode") not in ("offset", "prem", "delta"):
        sk["mode"] = "offset"
    for k in ("off", "prem", "delta", "band"):
        sk[k] = float(sk.get(k, 0) or 0)
    sk["off"] = int(sk["off"])
    out["strike"] = sk
    out["action"] = "SELL" if str(out.get("action", "BUY")).upper() == "SELL" else "BUY"
    out["opt"] = "PE" if str(out.get("opt", "CE")).upper() == "PE" else "CE"
    out["role"] = "hedge" if out.get("role") == "hedge" else "main"
    out["exp"] = "next" if out.get("exp") in ("next", 1) else "near"
    out["lots"] = max(1, int(float(out.get("lots", 1) or 1)))
    return out


def default_settings():
    return {
        "general": {
            "tf": (5 if 5 % BASE_TF == 0 else BASE_TF), "from": "", "to": "", "lots": 1, "capital": 100000,
            "win_from": "09:20", "win_to": "14:30", "sqoff": "15:15",
            "max_trades": 3, "day_loss": 0, "day_profit": 0,
            "fresh": True, "min_dte": 0, "skip_expiry_day": False,
            "brokerage": 20, "slip": 0.5, "charges_pct": 0.15,
            "sl_first": True, "split": 0, "chart": "spot",
            "size_mode": "fixed", "risk_pct": 1.0, "max_lots": 20, "delay": 0,
            "max_dte": 60, "dows": [0, 1, 2, 3, 4], "ivp_min": 0, "ivp_max": 100, "gap_max": 0,
            "margin_naked": 140000, "margin_hedged": 55000,
        },
        "ind": {
            "ma1": {"type": "ema", "len": 5, "tf": 0, "src": "close"},
            "ma2": {"type": "ema", "len": 20, "tf": 0, "src": "close"},
            "ma3": {"type": "ema", "len": 50, "tf": 0, "src": "close"},
            "rsi": {"len": 14, "tf": 0, "src": "close"},
            "adx": {"len": 14, "smooth": 14, "tf": 0},
            "atr": {"len": 14, "tf": 0},
            "st1": {"len": 10, "mult": 1.0, "tf": 0},
            "st2": {"len": 10, "mult": 3.0, "tf": 0},
            "macd": {"fast": 12, "slow": 26, "sig": 9, "tf": 0},
            "bb": {"len": 20, "mult": 2.0, "src": "close", "tf": 0},
            "vol": {"len": 20},
            "don": {"n": 20},
            "orb": {"mins": 15},
        },
        "cases": [default_case(1)],
    }


def deep_merge(base, inc):
    out = copy.deepcopy(base)
    if not isinstance(inc, dict):
        return out
    for k, v in inc.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def norm_settings(inp):
    d = default_settings()
    st = {"general": deep_merge(d["general"], (inp or {}).get("general", {})),
          "ind": deep_merge(d["ind"], (inp or {}).get("ind", {}))}
    cases = (inp or {}).get("cases")
    if cases is None:
        cases = d["cases"]
    st["cases"] = []
    for i, c in enumerate(cases):
        dc = default_case(i + 1)
        m = deep_merge({k: v for k, v in dc.items() if k not in ("entry", "exit")}, {k: v for k, v in c.items() if k not in ("entry", "exit")})
        for part in ("entry", "exit"):
            m[part] = [deep_merge(slot(), s) for s in c.get(part, dc[part])]
        # ---- Tier-3 লেগ: পুরনো Case-এ legs না থাকলে নিজে থেকে ১-লেগে মোড়ানো (অটো-মাইগ্রেশন) ----
        raw_legs = c.get("legs")
        if raw_legs and len(raw_legs) == 1 and any(k not in c for k in LEG_KEYS):
            lg1 = _norm_leg(raw_legs[0])            # শুধু legs দেওয়া একক-লেগ (যেমন LLM আউটপুট): লেগই প্রামাণিক
            for k in LEG_KEYS:
                m[k] = copy.deepcopy(lg1[k])
            m["legs"] = [lg1]
        elif raw_legs and len(raw_legs) > 1:
            m["legs"] = [_norm_leg(x) for x in raw_legs]
            m["action"], m["opt"] = m["legs"][0]["action"], m["legs"][0]["opt"]
        else:
            m["legs"] = [leg_from_case(m)]
        if m.get("trigger") not in ("cond", "time", "both"):
            m["trigger"] = "cond"
        if not isinstance(m.get("entry_time"), str) or hm(m["entry_time"]) is None:
            m["entry_time"] = "09:20"
        bk = deep_merge(dc["basket"], m.get("basket") or {})
        bk["mtm_sl"], bk["mtm_tp"] = max(0.0, float(bk.get("mtm_sl") or 0)), max(0.0, float(bk.get("mtm_tp") or 0))
        bk["on_leg_sl"] = bk.get("on_leg_sl") if bk.get("on_leg_sl") in ("none", "cost", "exit_all") else "none"
        bk["reentry"] = max(0, min(5, int(float(bk.get("reentry") or 0))))
        m["basket"] = bk
        st["cases"].append(m)
    G = st["general"]
    for k in ("tf", "lots", "max_trades", "min_dte", "split"):
        G[k] = int(float(G[k]))
    for k in ("capital", "day_loss", "day_profit", "brokerage", "slip", "charges_pct", "risk_pct"):
        G[k] = float(G[k])
    G["max_lots"] = max(1, int(float(G.get("max_lots", 20) or 20)))
    G["max_dte"] = max(0, int(float(G.get("max_dte", 60) or 0)))
    G["dows"] = sorted({int(x) for x in (G.get("dows") or []) if 0 <= int(x) <= 4}) or [0, 1, 2, 3, 4]
    for k in ("ivp_min", "ivp_max", "gap_max", "margin_naked", "margin_hedged"):
        G[k] = float(G.get(k, 0) or 0)
    if G["ivp_max"] <= 0:
        G["ivp_max"] = 100.0
    G["delay"] = max(0, min(5, int(float(G.get("delay", 0) or 0))))
    if G.get("size_mode") not in ("fixed", "compound", "risk"):
        G["size_mode"] = "fixed"
    if G["tf"] % BASE_TF != 0 or G["tf"] < BASE_TF:
        raise ValueError("চার্ট TF %d মিনিটের গুণিতক হতে হবে (ডেটার ক্যান্ডেল %d মিনিট)" % (BASE_TF, BASE_TF))
    for c in st["cases"]:
        for lg in c["legs"]:
            if lg["action"] == "SELL" and lg["tp"].get("mode") == "pct":
                lg["tp"]["val"] = min(max(float(lg["tp"].get("val", 50) or 50), 0.05), 95.0)
        if len(c["legs"]) == 1 and c["action"] == "SELL" and c["tp"].get("mode") == "pct":
            c["tp"]["val"] = min(max(float(c["tp"].get("val", 50) or 50), 0.05), 95.0)
        if len(c["legs"]) == 1:
            c["legs"] = [leg_from_case(c)]
        tg = c["tg"]
        tg["on"] = bool(tg.get("on"))
        if tg.get("unit") not in ("pct", "pts", "rr"):
            tg["unit"] = "pct"
        for k in ("t1", "t2"):
            tg[k]["val"] = float(tg[k].get("val", 0) or 0)
            tg[k]["qty"] = min(max(float(tg[k].get("qty", 0) or 0), 1.0), 99.0)
        tg["t2"]["on"] = bool(tg["t2"].get("on"))
        if tg["on"] and tg["t1"]["val"] <= 0:
            raise ValueError("%s: Target 1-এর মান ০-র বেশি হতে হবে" % c["name"])
        if tg["on"] and tg["t2"]["on"] and tg["t2"]["val"] <= tg["t1"]["val"]:
            raise ValueError("%s: Target 2 অবশ্যই Target 1-এর চেয়ে বড় হতে হবে" % c["name"])
        tg["a1"]["val"] = float(tg["a1"].get("val", 0) or 0)
        if tg["a1"].get("mode") not in ("none", "be", "lock"):
            tg["a1"]["mode"] = "be"
        if tg["a2"].get("mode") not in ("none", "t1", "be"):
            tg["a2"]["mode"] = "t1"
        for part in ("entry", "exit"):
            for s in c[part]:
                if s["l"] not in SRC_IDS or s["l"] == "number":
                    raise ValueError("%s: বাম সোর্স ঠিক নেই (%s)" % (c["name"], s["l"]))
                if s["r"] not in SRC_IDS:
                    raise ValueError("%s: ডান সোর্স ঠিক নেই (%s)" % (c["name"], s["r"]))
                for k in ("ls", "rs"):
                    s[k] = max(int(float(s.get(k, 0))), 0)
                s["mul"] = float(s["mul"])
                s["num"] = float(s["num"])
    return st


# =====================================================================
#  পরিসংখ্যান
# =====================================================================

def calc_stats(trs, capital):
    n = len(trs)
    z = dict(n=0, win=0.0, net=0.0, gross=0.0, costs=0.0, pf=0.0, exp=0.0, avg_w=0.0, avg_l=0.0,
             dd=0.0, dd_pct=0.0, mcl=0, mcw=0, best=0.0, worst=0.0, rr=0.0, rec=0.0, hold=0.0,
             avg_r=None, pm=0.0, nm=0, dd_len=0)
    if n == 0:
        return z
    pn = np.array([t["net"] for t in trs], float)
    wins, loss = pn[pn > 0], pn[pn <= 0]
    lsum = abs(loss.sum())
    pf = (wins.sum() / lsum) if lsum > 0 else (99.0 if wins.sum() > 0 else 0.0)
    eq = np.cumsum(pn)
    peaks = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    ddv = eq - peaks
    dd = float(ddv.min())
    mcl = mcw = cur = cw = 0
    for x in pn:
        cur = cur + 1 if x <= 0 else 0
        cw = cw + 1 if x > 0 else 0
        mcl, mcw = max(mcl, cur), max(mcw, cw)
    dl = best_dl = 0
    for x in ddv:
        dl = dl + 1 if x < 0 else 0
        best_dl = max(best_dl, dl)
    aw = float(wins.mean()) if len(wins) else 0.0
    al = float(loss.mean()) if len(loss) else 0.0
    rs = [t["r"] for t in trs if t.get("r") is not None]
    mon = {}
    for t in trs:
        mon[t["date"][:7]] = mon.get(t["date"][:7], 0.0) + t["net"]
    pm = 100.0 * sum(1 for v in mon.values() if v > 0) / len(mon)
    net = float(pn.sum())
    return dict(n=n, win=float(100 * (pn > 0).mean()), net=net,
                gross=float(sum(t["gross"] for t in trs)), costs=float(sum(t["costs"] for t in trs)),
                pf=float(min(pf, 99.0)), exp=float(pn.mean()), avg_w=aw, avg_l=al,
                dd=dd, dd_pct=float(100 * dd / capital) if capital else 0.0, mcl=int(mcl), mcw=int(mcw),
                best=float(pn.max()), worst=float(pn.min()),
                rr=float(aw / abs(al)) if al < 0 else 0.0, rec=float(net / abs(dd)) if dd < 0 else 0.0,
                hold=float(np.mean([t.get("hold", 0) for t in trs])),
                avg_r=float(np.mean(rs)) if rs else None, pm=float(pm), nm=len(mon), dd_len=int(best_dl))


def _pctl(a, q):
    return float(np.percentile(a, q)) if len(a) else 0.0


DOWN = ["সোম", "মঙ্গল", "বুধ", "বৃহ", "শুক্র", "শনি", "রবি"]


def analyze(trades, cap, base):
    """ট্রেড তালিকা থেকে বিস্তারিত বিশ্লেষণ: টাইমিং, DD, RR, MAE/MFE, SL/TP what-if"""
    if not trades:
        return {}
    out = {}

    def grp(keyf, order=None):
        g = {}
        for t in trades:
            g.setdefault(keyf(t), []).append(t)
        ks = order if order else sorted(g)
        return [dict(k=k, **calc_stats(g[k], cap)) for k in ks if k in g]

    def mins(t):
        return int(t["in"][:2]) * 60 + int(t["in"][3:5])

    def slotk(t):
        m = mins(t)
        b = (m - OPEN_MIN) // 30 * 30 + OPEN_MIN
        return "%s-%s" % (hm_str(b), hm_str(b + 30))

    def bucket(v, edges, labels):
        for e, l in zip(edges, labels):
            if v <= e:
                return l
        return labels[-1]

    out["by_slot"] = grp(slotk)
    out["by_dow"] = grp(lambda t: t["dow"], DOWN)
    out["by_reason"] = grp(lambda t: t["reason"])
    out["by_case"] = grp(lambda t: t["case"])
    out["by_type"] = grp(lambda t: t["side"].split()[1])
    dl = ["০ দিন (এক্সপায়ারি দিন)", "১ দিন", "২ দিন", "৩-৫ দিন", "৬-১০ দিন", "১১-২০ দিন", "২১+ দিন"]
    out["by_dte"] = grp(lambda t: bucket(t["dte"], [0, 1, 2, 5, 10, 20], dl), dl)
    hl = ["≤৯ মিনিট", "১০-১৯ মিনিট", "২০-৩৯ মিনিট", "৪০-৫৯ মিনিট", "১-২ ঘণ্টা", "২ ঘণ্টার বেশি"]
    out["by_hold"] = grp(lambda t: bucket(t["hold"], [9, 19, 39, 59, 120], hl), hl)
    pl = ["<১০০", "১০০-২৫০", "২৫০-৪০০", "৪০০-৭০০", "৭০০-১০০০", "১০০০+"]
    out["by_prem"] = grp(lambda t: bucket(t["entry"], [100, 250, 400, 700, 1000], pl), pl)

    # ড্রডাউন
    pn = np.array([t["net"] for t in trades], float)
    eq = np.cumsum(pn)
    pk = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    dd = eq - pk
    k = int(np.argmin(dd))
    pi = int(np.argmax(eq[:k + 1] == pk[k])) if dd[k] < 0 else 0
    rec = None
    for j in range(k + 1, len(eq)):
        if eq[j] >= pk[k]:
            rec = j
            break
    out["dd"] = [round(float(x), 1) for x in dd]
    out["dd_info"] = {"max": float(dd[k]), "pct": float(100 * dd[k] / cap) if cap else 0.0,
                      "peak_date": trades[pi]["date"] if dd[k] < 0 else None, "trough_date": trades[k]["date"],
                      "rec_date": trades[rec]["date"] if rec is not None else None,
                      "trades_in_dd": int(k - pi), "recovered": rec is not None}
    # দিন অনুযায়ী
    dm = {}
    for t in trades:
        dm[t["date"]] = dm.get(t["date"], 0.0) + t["net"]
    dv = [dm[d] for d in sorted(dm)]
    cl = mx = 0
    for x in dv:
        cl = cl + 1 if x <= 0 else 0
        mx = max(mx, cl)
    out["days"] = {"n": len(dv), "win": float(100 * np.mean([x > 0 for x in dv])), "best": float(max(dv)),
                   "worst": float(min(dv)), "avg": float(np.mean(dv)), "mcl": int(mx),
                   "tpd": float(len(trades) / len(dv))}
    # MAE / MFE
    mae = np.array([t["mae"] for t in trades], float)
    mfe = np.array([t["mfe"] for t in trades], float)
    ret = np.array([t["ret"] for t in trades], float)
    w = pn > 0
    rr_ = np.array([t.get("rret", t["ret"]) for t in trades], float)    # স্লিপেজ ছাড়া, MFE-র সাথে একই ভিত্তি
    gb = (mfe - rr_)[w]
    out["exc"] = {
        "mae_w": [_pctl(mae[w], q) for q in (50, 75, 90, 100)],
        "mae_l": [_pctl(mae[~w], q) for q in (50, 75, 90, 100)],
        "mfe_w": [_pctl(mfe[w], q) for q in (25, 50, 75, 90)],
        "mfe_l": [_pctl(mfe[~w], q) for q in (25, 50, 75, 90)],
        "give_med": _pctl(gb, 50), "give_avg": float(gb.mean()) if len(gb) else 0.0,
        "l_touch": {str(x): float(100 * np.mean(mfe[~w] >= x)) if (~w).any() else 0.0 for x in (5, 10, 20, 30)},
        "nw": int(w.sum()), "nl": int((~w).sum())}
    return out


# =====================================================================
#  ব্যাকটেস্ট ইঞ্জিন
# =====================================================================


def contract_view(D, ct):
    """একটা অপশন কন্ট্র্যাক্টের নিজের প্রিমিয়াম চার্টকে স্পটের মতো ডেটা-অবজেক্ট বানায়"""
    t, o, h, l, c = ct
    mod = t % 1440
    m = (mod >= OPEN_MIN) & (mod <= OPEN_MIN + 374)
    V = Data()
    V._bars, V._cache = {}, {}
    V.t, V.o, V.h, V.l, V.c = t[m], o[m], h[m], l[m], c[m]
    V.v = np.zeros(len(V.t))
    V.day, V.mod = V.t // 1440, V.t % 1440
    if len(V.t) == 0:
        return V
    V.du = np.unique(V.day)
    st = np.flatnonzero(np.r_[True, V.day[1:] != V.day[:-1]])
    en = np.r_[st[1:], len(V.day)]
    V.dO, V.dH = V.o[st], np.maximum.reduceat(V.h, st)
    V.dL, V.dC = np.minimum.reduceat(V.l, st), V.c[en - 1]
    return V


def prem_signals(D, st, exset):
    """প্রতিটা কন্ট্র্যাক্টের প্রিমিয়াম চার্টে সিগন্যাল/এক্সিট সময় বের করে (ছোট অ্যারে হিসেবে ক্যাশ হয়)"""
    G = st["general"]
    ck = json.dumps([G["tf"], G["fresh"], G["win_from"], G["win_to"], st["ind"],
                     [[c["opt"], c["on"], c["entry"], c["exit"]] for c in st["cases"]]], sort_keys=True)
    pc = D.__dict__.setdefault("_pc", {})
    store = pc.setdefault(ck, {})
    if len(pc) > 3:
        pc.pop(next(iter(pc)))
    w0, w1 = hm(G["win_from"]), hm(G["win_to"])
    for (ex, typ, stk), ct in D.opt.items():
        if ex not in exset or (ex, typ, stk) in store:
            continue
        res = {}
        V = contract_view(D, ct)
        if len(V.t) > 5:
            S, B = compute_sources(V, G["tf"], st["ind"])
            emod = B.e % 1440
            wm = (emod >= w0) & (emod <= w1)
            first = np.r_[True, B.day[1:] != B.day[:-1]]
            for ci, cs in enumerate(st["cases"]):
                if not cs["on"] or cs["opt"] != typ:
                    continue
                ent = eval_cond(S, cs["entry"], B.n)
                if ent is None:
                    continue
                if G["fresh"]:
                    prev = np.r_[False, ent[:-1]]
                    prev[first] = False
                    ent = ent & ~prev
                ent = ent & wm
                xx = eval_cond(S, cs["exit"], B.n)
                res[ci] = (B.e[ent], B.c[ent], B.e[xx] if xx is not None else np.zeros(0, "int64"))
        V._cache.clear()
        store[(ex, typ, stk)] = res
    return store


SRC_CACHE = {}
ADV_CACHE = {}


def backtest(D, raw, light=False, progress=None, now=None):
    st = norm_settings(raw)
    G = st["general"]
    PM = G.get("chart") == "prem"
    ck = (G["tf"], json.dumps(st["ind"], sort_keys=True))
    if SRC_CACHE.get("D") is D and SRC_CACHE.get("k") == ck:
        S, B = SRC_CACHE["v"]
    else:
        S, B = compute_sources(D, G["tf"], st["ind"])
        SRC_CACHE.update(D=D, k=ck, v=(S, B), cond={})
    n = B.n
    w0, w1, sq = hm(G["win_from"]), hm(G["win_to"]), hm(G["sqoff"])
    emod = B.e % 1440
    wmask = (emod >= w0) & (emod <= w1)
    first_of_day = np.r_[True, B.day[1:] != B.day[:-1]]

    cases, mcases = [], []
    et_cache = {}
    for ci, cs in enumerate(st["cases"]):
        if not cs["on"] or PM:
            continue
        cc = json.dumps([cs["entry"], cs["exit"]], sort_keys=True)
        hit = SRC_CACHE["cond"].get(cc)
        if hit is None:
            hit = (eval_cond(S, cs["entry"], n), eval_cond(S, cs["exit"], n))
            if len(SRC_CACHE["cond"]) > 6:
                SRC_CACHE["cond"].clear()
            SRC_CACHE["cond"][cc] = hit
        ent = hit[0]
        trig = cs["trigger"]
        et = hm(cs["entry_time"])
        if trig == "time":
            m_ = emod >= et
            prev = np.r_[False, m_[:-1]]
            prev[first_of_day] = False
            sg_ = m_ & ~prev & (emod < sq)
        else:
            if ent is None:
                continue
            if G["fresh"]:
                prev = np.r_[False, ent[:-1]]
                prev[first_of_day] = False
                sig = ent & ~prev
            else:
                sig = ent
            sg_ = sig & wmask
            if trig == "both":
                sg_ = sg_ & (emod >= et)
        ex = hit[1]
        xs = set(B.e[ex].tolist()) if ex is not None else set()
        (mcases if len(cs["legs"]) > 1 else cases).append((ci, cs, sg_, xs))

    d_from = day_int(G["from"]) if G["from"] else -10 ** 9
    d_to = day_int(G["to"]) if G["to"] else 10 ** 9
    exps = D.expiries
    eligible = []
    for d in D.du.tolist():
        if d < d_from or d > d_to:
            continue
        k = bisect.bisect_left(exps, d + G["min_dte"])
        if k >= len(exps):
            continue
        ex = exps[k]
        if G["skip_expiry_day"] and ex == d:
            continue
        if ((d + 3) % 7) not in G["dows"] or ex - d > G["max_dte"]:
            continue
        lo, hi = D.exp_range[ex]
        if lo <= d * 1440 + 1439 and hi >= d * 1440:
            eligible.append((d, ex))
    if G["ivp_min"] > 0 or G["ivp_max"] < 100 or G["gap_max"] > 0:
        ok_days, sk_f = day_filters(D, eligible, G, hm(G["win_from"]))
        eligible_all = eligible
        eligible = [x for x in eligible if x[0] in ok_days]
    else:
        sk_f = {}

    PS = prem_signals(D, st, {ex for _, ex in eligible}) if PM else None
    pcases = [(ci, cs) for ci, cs in enumerate(st["cases"]) if cs["on"]] if PM else []
    skipped = {"ডেটা নেই (কন্ট্র্যাক্টে বার নেই)": 0, "স্ট্রাইক পাওয়া যায়নি": 0}
    skipped.update(sk_f)
    trades = []
    slip = G["slip"]
    sl_first = bool(G["sl_first"])
    size_state = {"cum": 0.0}

    def locate(ex, typ, stk, te):
        ct = D.opt.get((ex, typ, float(stk)))
        if ct is None:
            return None
        j = int(np.searchsorted(ct[0], te))
        if j < len(ct[0]) and ct[0][j] == te:
            return ct, j
        return None

    def pick(cs, ex, te, spot_ref):
        typ = cs["opt"]
        stk = D.strikes.get((ex, typ))
        if stk is None:
            return None
        sm = cs["strike"]
        if sm["mode"] == "prem":
            X = float(sm["prem"])
            best = None
            for s_ in stk:
                r = locate(ex, typ, s_, te)
                if r is None:
                    continue
                pr = r[0][1][r[1]]
                if pr <= 0:
                    continue
                diff = abs(pr - X)
                if best is None or diff < best[0]:
                    best = (diff, r[0], r[1], float(s_))
            return None if best is None else (best[1], best[2], best[3])
        atm = int(np.argmin(np.abs(stk - spot_ref)))
        off = int(float(sm["off"]))
        k = atm + (off if typ == "CE" else -off)
        if k < 0 or k >= len(stk):
            return "nostrike"
        s_ = float(stk[k])
        r = locate(ex, typ, s_, te)
        if r is None:
            return None
        return (r[0], r[1], s_)

    def run_trade(cs, xs, ct, j, te, day_end, lot):
        t, o, h, l, c = ct
        side = 1 if cs["action"] == "BUY" else -1
        raw_e = float(o[j])
        sl = tp = None
        sm, sv = cs["sl"]["mode"], float(cs["sl"]["val"])
        if sm == "pct":
            sl = raw_e * (1 - side * sv / 100)
        elif sm == "pts":
            sl = raw_e - side * sv
        if sl is not None and side == 1 and sl < 0.05:
            sl = 0.05              # লং-এ SL ঋণাত্মক/শূন্য প্রিমিয়াম হতে পারে না
        sl0 = sl
        tm, tv = cs["tp"]["mode"], float(cs["tp"]["val"])
        if tm == "pct":
            if side == -1:
                tv = min(max(tv, 0.05), 95.0)      # সেল-লেগে TP ≤ ৯৫% (প্রিমিয়াম শূন্য ছোঁয়া অসম্ভব)
            tp = raw_e * (1 + side * tv / 100)
        elif tm == "pts":
            tp = raw_e + side * tv
            if side == -1:
                tp = max(tp, 0.05)
        elif tm == "rr" and sl is not None:
            tp = raw_e + side * tv * abs(raw_e - sl)
        # ---- আংশিক প্রফিট বুকিং (T1/T2) — লট পূর্ণসংখ্যায়, অন্তত ১ লট রানারের জন্য থাকে ----
        L = G["lots"]
        _cur = max(G["capital"] + size_state["cum"], 0.2 * G["capital"])
        if G["size_mode"] == "compound":
            L = max(1, min(G["max_lots"], int(G["lots"] * _cur / G["capital"])))
        elif G["size_mode"] == "risk" and sl0 is not None and abs(raw_e - sl0) * lot > 0:
            L = max(1, min(G["max_lots"], int(_cur * G["risk_pct"] / 100.0 // (abs(raw_e - sl0) * lot))))
        tg = cs.get("tg", {})
        books = []
        if tg.get("on") and L >= 2:
            unit = tg.get("unit", "pct")

            def tpx(v):
                if unit == "pct":
                    return raw_e * (1 + side * v / 100)
                if unit == "pts":
                    return raw_e + side * v
                if unit == "rr" and sl0 is not None:
                    return raw_e + side * v * abs(raw_e - sl0)
                return None
            spec = [("T1", float(tg["t1"]["val"]), float(tg["t1"]["qty"]))]
            if tg["t2"].get("on"):
                spec.append(("T2", float(tg["t2"]["val"]), float(tg["t2"]["qty"])))
            left = L - 1
            for tag, v, q in spec:
                if left <= 0:
                    break
                p = tpx(v)
                if p is None or p <= 0:
                    continue
                if books and (p - books[-1][0]) * side <= 0:
                    continue
                if tp is not None and (p - tp) * side >= 0:
                    continue
                n = max(1, min(int(L * q / 100.0 + 0.4999), left))     # ৩ লটের ৫০% = ১ লট
                books.append([p, n, tag])
                left -= n
        a1, a2 = tg.get("a1", {}), tg.get("a2", {})
        tr = cs["trail"]
        tmode = tr.get("mode", "none")
        trail_v = float(tr.get("val", 15))
        trail_act = float(tr.get("act", 0) or 0)
        t_pts = tr.get("unit", "pct") == "pts"
        t_trig = float(tr.get("trig", 10) or 0)
        t_move = float(tr.get("move", 5) or 0)
        trig_pts = t_trig if t_pts else raw_e * t_trig / 100.0
        move_pts = t_move if t_pts else raw_e * t_move / 100.0
        be_on = bool(cs["be"]["on"])
        be_v = float(cs["be"]["val"])
        tstop = int(float(cs.get("time_stop", 0) or 0))
        peak = raw_e
        mfe = mae = 0.0
        nb = len(t)
        jj = j
        rem = L
        bk = 0
        legs = []
        reason = px = None
        exit_idx = None

        def tighten(cur, new):
            if cur is None:
                return new
            return max(cur, new) if side == 1 else min(cur, new)
        slh = []
        last_sl = sl
        while jj < nb and t[jj] < day_end and (now is None or t[jj] <= now):
            s = int(t[jj])
            oo, hh, ll = float(o[jj]), float(h[jj]), float(l[jj])
            if now is not None and s == now:
                hh = ll = oo       # চলতি মিনিটের শুধু open জানা (লাইভে হাই/লো এখনো গঠনাধীন)
            full = None
            if jj > j:
                if s % 1440 >= sq:
                    full = ("Square-off", oo)
                elif s in xs:
                    full = ("Signal Exit", oo)
                elif tstop and s - te >= tstop:
                    full = ("Time Stop", oo)
            hits = []
            if full is None:
                if side == 1:
                    sl_hit = sl is not None and ll <= sl
                    tp_hit = tp is not None and hh >= tp
                    gap_sl = jj > j and sl is not None and oo <= sl
                    gap_tp = jj > j and tp is not None and oo >= tp
                else:
                    sl_hit = sl is not None and hh >= sl
                    tp_hit = tp is not None and ll <= tp
                    gap_sl = jj > j and sl is not None and oo >= sl
                    gap_tp = jj > j and tp is not None and oo <= tp
                kk = bk
                while kk < len(books):
                    p = books[kk][0]
                    g = jj > j and ((oo >= p) if side == 1 else (oo <= p))
                    hit = (hh >= p) if side == 1 else (ll <= p)
                    if hit or g:
                        hits.append((kk, oo if g else p))
                        kk += 1
                    else:
                        break
                if gap_sl:
                    full, hits = ("SL (gap)", oo), []
                elif gap_tp:
                    full, hits = ("Target (gap)", oo), []
                elif sl_hit and tp_hit:
                    full = ("SL", sl) if sl_first else ("Target", tp)
                    if sl_first:
                        hits = []
                elif sl_hit:
                    full = ("SL", sl)
                    if sl_first:
                        hits = []
                elif tp_hit:
                    full = ("Target", tp)
            # MAE/MFE: বারের ভেতরের ক্রম অজানা, তাই ইঞ্জিনের নিজের ধারণা (sl_first) মেনেই হিসাব।
            # ট্রেড বন্ধের পরের দাম ধরা হয় না; এক্সিট বারের খোলার দাম ধরা হয়।
            f_full, a_full = (hh, ll) if side == 1 else (ll, hh)
            if full is None:
                fav, adv = f_full, a_full
            elif full[0] == "SL":
                fav, adv = (oo if sl_first else f_full), sl
            elif full[0] == "Target":
                fav = tp
                adv = oo if (sl is not None and ((ll <= sl) if side == 1 else (hh >= sl))) else a_full
            else:
                fav = adv = oo
            mfe = max(mfe, (fav - raw_e) * side)
            mae = max(mae, (raw_e - adv) * side)
            for kk, fp in hits:
                legs.append((books[kk][1], fp, s, books[kk][2]))
                rem -= books[kk][1]
                bk = kk + 1
            if full is not None:
                legs.append((rem, full[1], s, full[0]))
                reason, px = full
                exit_idx = jj
                break
            # টার্গেট লাগার পর SL সরানো (পরের বার থেকে কার্যকর)
            for kk, _ in hits:
                tag = books[kk][2]
                if tag == "T1":
                    m1 = a1.get("mode", "be")
                    if m1 == "be":
                        sl = tighten(sl, raw_e)
                    elif m1 == "lock":
                        sl = tighten(sl, raw_e * (1 + side * float(a1.get("val", 5) or 0) / 100.0))
                elif tag == "T2":
                    m2 = a2.get("mode", "t1")
                    if m2 == "t1" and books:
                        sl = tighten(sl, books[0][0])
                    elif m2 == "be":
                        sl = tighten(sl, raw_e)
            # বারের শেষে ট্রেইলিং / ব্রেকইভেন আপডেট
            peak = max(peak, hh) if side == 1 else min(peak, ll)
            if be_on and (peak - raw_e) * side / raw_e * 100 >= be_v:
                sl = tighten(sl, raw_e)
            fav = (peak - raw_e) * side
            lvl = None
            if tmode == "pct" and fav / raw_e * 100 >= trail_act:
                lvl = peak * (1 - side * trail_v / 100)
            elif tmode == "step" and trig_pts > 0:
                k = int(fav // trig_pts)
                if k >= 1:
                    lvl = (sl0 if sl0 is not None else raw_e) + side * k * move_pts
            if lvl is not None:
                sl = tighten(sl, lvl)
            if sl is not None and sl != last_sl:
                slh.append((int(t[jj + 1]) if jj + 1 < nb else s, float(sl)))
                last_sl = sl
            jj += 1
        is_open = False
        if exit_idx is None:
            exit_idx = jj - 1
            if now is not None and (now % 1440) < sq:
                is_open = True       # ট্রেড এখনো চলছে (পেপার/লাইভ) — চলতি দামে MTM
                reason = "OPEN"
                px = float(o[exit_idx]) if int(t[exit_idx]) == now else float(c[exit_idx])
            else:
                reason, px = "Day End", float(c[exit_idx])
            legs.append((rem, px, int(t[exit_idx]), reason))
        entry_eff = raw_e + side * slip
        qty = L * lot
        gross = 0.0
        costs = G["brokerage"]
        sell_turn = 0.0
        wsum = 0.0
        ltxt = []
        raw_w = 0.0
        for (q_l, p_l, t_l, why) in legs:
            raw_w += p_l * q_l
            q_ = q_l * lot
            ex_eff = p_l - side * slip
            gross += (ex_eff - entry_eff) * side * q_
            costs += G["brokerage"]
            sell_turn += (ex_eff if side == 1 else entry_eff) * q_
            wsum += ex_eff * q_
            ltxt.append(dict(q=int(q_l), px=round(ex_eff, 2), t=hm_str(t_l), why=why))
        costs += G["charges_pct"] / 100.0 * sell_turn
        exit_eff = (legs[0][1] - side * slip) if len(legs) == 1 else (wsum / qty if qty else 0.0)
        return dict(exit_t=int(t[exit_idx]), exit_px=float(px), entry_eff=entry_eff, exit_eff=exit_eff,
                    reason=reason, qty=qty, gross=float(gross), costs=float(costs), net=float(gross - costs), is_open=is_open, rem=int(rem), sl_now=(float(sl) if sl is not None else None), slh=slh, sl_init=(float(sl0) if sl0 is not None else None), tp_now=(float(tp) if tp is not None else None),
                    bars=int(exit_idx - j + 1), mae=float(mae / raw_e * 100) if raw_e else 0.0,
                    mfe=float(mfe / raw_e * 100) if raw_e else 0.0,
                    rret=float((raw_w / L - raw_e) * side / raw_e * 100) if raw_e and L else 0.0, legs=ltxt if len(ltxt) > 1 else None,
                    risk=float(abs(raw_e - sl0) * qty) if sl0 is not None else None,
                    ret=float((exit_eff - entry_eff) * side / entry_eff * 100) if entry_eff else 0.0)

    total = max(len(eligible), 1)
    for di, (d, ex) in enumerate(eligible):
        if progress and di % 15 == 0:
            progress(di / total)
        i0 = int(np.searchsorted(B.day, d, "left"))
        i1 = int(np.searchsorted(B.day, d, "right"))
        if i1 <= i0 or not (cases or pcases):
            continue
        cand = [np.flatnonzero(sg[i0:i1]) + i0 for (_, _, sg, _) in cases]
        evs = []
        if PM:
            dpi = int(np.searchsorted(D.du, d))
            for ci, cs in pcases:
                typ, sm = cs["opt"], cs["strike"]
                stks = D.strikes.get((ex, typ))
                lst = []
                if stks is not None and len(stks):
                    if sm["mode"] == "prem":
                        X, bd = float(sm["prem"]), float(sm.get("band", 30)) / 100.0
                        pool = [float(x) for x in stks]
                    else:
                        atm = int(np.argmin(np.abs(stks - D.dO[dpi])))
                        kk = atm + (int(float(sm["off"])) if typ == "CE" else -int(float(sm["off"])))
                        pool = [float(stks[kk])] if 0 <= kk < len(stks) else []
                        X, bd = None, None
                    for sk in pool:
                        rr = PS.get((ex, typ, sk), {}).get(ci)
                        if rr is None:
                            continue
                        a = np.flatnonzero((rr[0] >= d * 1440) & (rr[0] < (d + 1) * 1440))
                        for q in a:
                            pr = float(rr[1][q])
                            if X is not None and (pr <= 0 or abs(pr - X) > X * bd):
                                continue
                            lst.append((int(rr[0][q]), abs(pr - X) if X is not None else 0.0, sk, ci, cs))
                lst.sort(key=lambda e: (e[0], e[1]))
                evs.append(lst)
        cursor = -1
        ntr = 0
        dpnl = 0.0
        day_end = (d + 1) * 1440
        lot = D.exp_lot.get(ex, 1)
        while ntr < G["max_trades"]:
            if PM:
                bestp = None
                for lst in evs:
                    for e in lst:
                        if e[0] > cursor:
                            if bestp is None or e[0] < bestp[0]:
                                bestp = e
                            break
                if bestp is None:
                    break
                te, _, sk, ci, cs = bestp
                r0 = locate(ex, cs["opt"], sk, te)
                if r0 is None:
                    skipped["ডেটা নেই (কন্ট্র্যাক্টে বার নেই)"] += 1
                    cursor = te
                    continue
                ct, j = r0
                if ct[1][j] <= 0:
                    cursor = te
                    continue
                xs = set(PS[(ex, cs["opt"], sk)][ci][2].tolist())
                sp_i = max(int(np.searchsorted(D.t, te)) - 1, 0)
                spot_px = float(D.c[sp_i])
                stk = sk
                ii = max(int(np.searchsorted(B.e, te, side="right")) - 1, 0)
            else:
                best = None
                for k in range(len(cases)):
                    idxs = cand[k]
                    if len(idxs) == 0:
                        continue
                    pos = int(np.searchsorted(B.e[idxs], cursor, side="right"))
                    if pos < len(idxs):
                        ii = int(idxs[pos])
                        if best is None or B.e[ii] < B.e[best[0]]:
                            best = (ii, k)
                if best is None:
                    break
                ii, k = best
                ci, cs, sg, xs = cases[k]
                te = int(B.e[ii]) + G["delay"] * int(D.base)          # delay>0: দেরিতে এন্ট্রি (স্ট্রেস টেস্ট)
                if now is not None and te > now:
                    break
                if te >= day_end:
                    break
                pk = pick(cs, ex, te, float(B.c[ii]))
                if pk is None or pk == "nostrike":
                    skipped["ডেটা নেই (কন্ট্র্যাক্টে বার নেই)" if pk is None else "স্ট্রাইক পাওয়া যায়নি"] += 1
                    cursor = te
                    continue
                ct, j, stk = pk
                if ct[1][j] <= 0:
                    cursor = te
                    continue
                spot_px = float(B.c[ii])
            r = run_trade(cs, xs, ct, j, te, day_end, lot)
            trades.append({
                "date": day_str(d), "case": cs["name"], "side": "%s %s %d" % (cs["action"], cs["opt"], stk),
                "expiry": day_str(ex), "in": hm_str(te), "out": hm_str(r["exit_t"]),
                "entry": round(r["entry_eff"], 2), "exit": round(r["exit_eff"], 2),
                "reason": r["reason"], "lots": int(r["qty"] // max(lot, 1)), "qty": r["qty"],
                "gross": round(r["gross"], 2), "costs": round(r["costs"], 2), "net": round(r["net"], 2),
                "ret": round(r["ret"], 2), "spot": round(spot_px, 2), "bars": r["bars"],
                "hold": max(int(D.base), int(r["exit_t"] - te)), "ib": int(ii), "mae": round(r["mae"], 2), "mfe": round(r["mfe"], 2),
                "rret": round(r["rret"], 2),
                "r": round(r["net"] / r["risk"], 2) if r["risk"] else None,
                "dte": int(ex - d), "dow": DOWN[(d + 3) % 7], "legs": r["legs"],
                "deployed": round((float(G["margin_naked"]) * (r["qty"] // max(lot, 1))) if cs["action"] == "SELL" else r["entry_eff"] * r["qty"], 0),
                "open": bool(r["is_open"]), "rem": r["rem"], "slx": r.get("sl_now"), "tpx": r.get("tp_now"),
                "slh": [[hm_str(a), round(b, 2)] for a, b in r.get("slh", [])], "sl0": r.get("sl_init")})
            ntr += 1
            dpnl += r["net"]
            cursor = r["exit_t"]
            size_state["cum"] += r["net"]
            if (G["day_loss"] > 0 and dpnl <= -G["day_loss"]) or (G["day_profit"] > 0 and dpnl >= G["day_profit"]):
                break

    if PM and any(c["on"] and len(c["legs"]) > 1 for c in st["cases"]):
        skipped["প্রিমিয়াম-চার্ট মোডে মাল্টি-লেগ বাদ"] = 1
    for (ci, cs, sg, xs) in mcases:
        etimes = {}
        for d, ex in eligible:
            i0, i1 = int(np.searchsorted(B.day, d, "left")), int(np.searchsorted(B.day, d, "right"))
            idx = np.flatnonzero(sg[i0:i1])
            if len(idx):
                te_ = int(B.e[i0 + int(idx[0])]) + G["delay"] * int(D.base)
                if te_ < (d + 1) * 1440:
                    etimes[d] = te_
        if not etimes:
            continue
        try:
            rb = sell_backtest(D, unified_to_sell_cfg(st, cs), etimes=etimes, xset=xs, time_stop=cs["time_stop"], now=now)
        except ValueError as e_:
            skipped["বাস্কেট: %s" % e_] = 1
            continue
        for k_, v_ in rb["meta"].get("skipped", {}).items():
            skipped["[%s] %s" % (cs["name"], k_)] = skipped.get("[%s] %s" % (cs["name"], k_), 0) + v_
        for t in rb["trades"]:
            te_ = t.pop("te_abs")
            sells = [x for x in t["legs"] if x["act"] == "SELL"] or t["legs"]
            qtot = max(1, sum(x["qty"] for x in sells))
            cred_in = sum((x["entry"] * x["qty"]) * (1 if x["act"] == "SELL" else -1) for x in t["legs"]) / qtot
            cred_out = sum((x["exit"] * x["qty"]) * (1 if x["act"] == "SELL" else -1) for x in t["legs"]) / qtot
            mg = t.get("margin") or 0.0
            t.update(case=cs["name"], side="BASKET %d লেগ" % len(cs["legs"]), entry=round(cred_in, 2), exit=round(cred_out, 2),
                     ret=round(100.0 * t["net"] / mg, 2) if mg else 0.0, bars=int(t["hold"] // max(int(D.base), 1)),
                     ib=max(int(np.searchsorted(B.e, te_, side="right")) - 1, 0), mae=round(abs(min(t.get("mtm_low") or 0, 0)) / mg * 100, 2) if mg else 0.0,
                     mfe=round(max(t.get("mtm_peak") or 0, 0) / mg * 100, 2) if mg else 0.0, rem=0, slx=None, tpx=None, slh=[], sl0=None, basket=True,
                     rret=round(100.0 * t["net"] / mg, 2) if mg else 0.0)
            trades.append(t)
    if mcases:
        trades.sort(key=lambda t: (t["date"], t["in"]))
    days_list = [day_str(d) for d, _ in eligible]
    cut = int(len(days_list) * G["split"] / 100.0)
    split_date = days_list[cut] if 0 < cut < len(days_list) else None
    tr_tr = [t for t in trades if split_date and t["date"] < split_date] if split_date else trades
    tr_te = [t for t in trades if split_date and t["date"] >= split_date] if split_date else []
    cap = G["capital"]
    out = {"stats": {"all": calc_stats(trades, cap), "train": calc_stats(tr_tr, cap), "test": calc_stats(tr_te, cap)},
           "meta": {"days": len(days_list), "from": days_list[0] if days_list else None,
                    "to": days_list[-1] if days_list else None, "split_date": split_date,
                    "skipped": skipped, "cases_active": (len(pcases) if PM else len(cases) + len(mcases)),
                    "warn": (["আংশিক প্রফিট বুকিং চালু, কিন্তু লট ১ — ভাগ করা যায় না। লট কমপক্ষে ২ দিন।"]
                             if G["lots"] < 2 and any(c["on"] and c["tg"]["on"] for c in st["cases"]) else [])}}
    if light == "trades":
        return {"trades": trades, "meta": out["meta"]}
    if light:
        return out
    out["trades"] = trades
    out["an"] = analyze(trades, cap, getattr(D, "base", BASE_TF))
    try:
        out["an"]["adv"] = advanced_stats(trades, cap, days_list, (SRC_CACHE.get("v") or (None,))[0] if SRC_CACHE.get("D") is D else None, D)
    except Exception as e:
        out["an"]["adv"] = {"err": str(e)}
    eq, cum = [], 0.0
    for t in trades:
        cum += t["net"]
        eq.append(round(cum, 2))
    out["equity"] = eq
    yr, mo = {}, {}
    for t in trades:
        yr.setdefault(t["date"][:4], []).append(t)
        mo.setdefault(t["date"][:7], []).append(t)
    out["yearly"] = [dict(k=k, **calc_stats(v, cap)) for k, v in sorted(yr.items())]
    out["monthly"] = [dict(k=k, **calc_stats(v, cap)) for k, v in sorted(mo.items())]
    return out



def advanced_stats(trades, cap, days_list, Sx=None, D=None):
    """Sharpe/Sortino/Calmar/SQN, E-ratio, আন্ডারওয়াটার, রেজিম, মার্জিন-ROI"""
    if not trades:
        return {}
    by = {}
    for t in trades:
        by[t["date"]] = by.get(t["date"], 0.0) + t["net"]
    days = list(days_list) if days_list else sorted(by)
    dp = np.array([by.get(d, 0.0) for d in days], float)
    nd = len(dp)
    mu, sd = float(dp.mean()), float(dp.std(ddof=1)) if nd > 1 else 0.0
    dn = dp[dp < 0]
    dsd = float(np.sqrt((np.minimum(dp, 0) ** 2).mean())) if nd else 0.0
    sharpe = mu / sd * np.sqrt(252) if sd > 0 else 0.0
    sortino = mu / dsd * np.sqrt(252) if dsd > 0 else 0.0
    eq = np.cumsum(dp)
    pk = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    ddv = eq - pk
    mdd = float(ddv.min())
    yrs = max(nd / 252.0, 1e-9)
    ann = float(eq[-1]) / yrs
    calmar = ann / abs(mdd) if mdd < 0 else 0.0
    # আন্ডারওয়াটার
    uw = best = 0
    for x in ddv:
        uw = uw + 1 if x < 0 else 0
        best = max(best, uw)
    # SQN (R না থাকলে নেট ব্যবহার)
    rs = np.array([t["r"] for t in trades if t.get("r") is not None], float)
    base_r = rs if len(rs) >= max(10, 0.8 * len(trades)) else np.array([t["net"] for t in trades], float)
    sqn = float(np.sqrt(len(base_r)) * base_r.mean() / base_r.std(ddof=1)) if len(base_r) > 1 and base_r.std(ddof=1) > 0 else 0.0
    # E-ratio = গড় MFE ÷ গড় MAE (শতাংশে, দুটোই ধনাত্মক ধরে)
    mfe = np.array([abs(t["mfe"]) for t in trades], float)
    mae = np.array([abs(t["mae"]) for t in trades], float)
    eratio = float(mfe.mean() / mae.mean()) if mae.mean() > 0 else 0.0
    dep = np.array([(t.get("deployed") or t["entry"] * t["qty"]) for t in trades], float)
    out = {"sharpe": float(sharpe), "sortino": float(sortino), "calmar": float(calmar), "sqn": sqn, "eratio": eratio,
           "ann_net": ann, "ann_pct": 100.0 * ann / cap if cap else 0.0, "uw_max": int(best), "uw_now": int(uw), "days": nd,
           "avg_deployed": float(dep.mean()), "roi_deployed": float(100.0 * sum(t["net"] for t in trades) / dep.sum()) if dep.sum() > 0 else 0.0,
           "daily_win": float(100.0 * (dp > 0).sum() / max(1, (dp != 0).sum()))}
    # রেজিম
    reg = {}
    if Sx is not None:
        def bucket(name, cuts, labels):
            a = Sx.get(name)
            if a is None:
                return None
            g = {}
            for t in trades:
                try:
                    v = float(a[t["ib"]])
                except Exception:
                    continue
                if not np.isfinite(v):
                    continue
                k = labels[int(np.searchsorted(cuts, v, side="right"))]
                g.setdefault(k, []).append(t)
            rows = []
            for k in labels:
                if k in g:
                    st = calc_stats(g[k], cap)
                    rows.append({"k": k, "n": st["n"], "win": st["win"], "net": st["net"], "pf": st["pf"], "exp": st["exp"]})
            return rows
        try:
            reg["adx"] = bucket("adx", [20, 30], ["ADX<20 (রেঞ্জ)", "ADX 20-30", "ADX>30 (ট্রেন্ড)"])
            a = Sx.get("atr")
            if a is not None:
                vv = np.array([a[t["ib"]] for t in trades], float)
                ok = vv[np.isfinite(vv)]
                if len(ok) >= 9:
                    q1, q2 = np.percentile(ok, [33.3, 66.7])
                    reg["atr"] = bucket("atr", [q1, q2], ["কম অস্থিরতা (ATR)", "মাঝারি অস্থিরতা", "বেশি অস্থিরতা"])
            reg["rsi"] = bucket("rsi", [40, 60], ["RSI<40", "RSI 40-60", "RSI>60"])
        except Exception:
            pass
    # গ্যাপ রেজিম ও টাইম-ডিকে E-ratio ও টপ-৫ DD (স্পট ডেটা D লাগে)
    try:
        if D is not None:
            gg = {}
            for t in trades:
                j = int(np.searchsorted(D.du, day_int(t["date"])))
                if j <= 0 or j >= len(D.du):
                    continue
                gp = (D.dO[j] / D.dC[j - 1] - 1) * 100
                k = "Gap-Up (>0.3%)" if gp > 0.3 else ("Gap-Down (<-0.3%)" if gp < -0.3 else "Flat গ্যাপ")
                gg.setdefault(k, []).append(t)
            rows = []
            for k in ("Gap-Up (>0.3%)", "Flat গ্যাপ", "Gap-Down (<-0.3%)"):
                if k in gg:
                    st_ = calc_stats(gg[k], cap)
                    rows.append({"k": k, "n": st_["n"], "win": st_["win"], "net": st_["net"], "pf": st_["pf"], "exp": st_["exp"]})
            reg["gap"] = rows
            ed = []
            for h_ in (5, 15, 30, 60):
                fav, adv, n_ = [], [], 0
                for t in trades:
                    sp_ = t["side"].split()
                    if len(sp_) < 3:
                        continue
                    ct = D.opt.get((day_int(t["expiry"]), sp_[1], float(sp_[2])))
                    if ct is None:
                        continue
                    te = day_int(t["date"]) * 1440 + hm(t["in"])
                    j0 = int(np.searchsorted(ct[0], te))
                    if j0 >= len(ct[0]) or ct[0][j0] != te:
                        continue
                    j1 = int(np.searchsorted(ct[0], te + h_, "right"))
                    e0 = float(ct[1][j0])
                    if e0 <= 0 or j1 <= j0:
                        continue
                    hh, ll = float(ct[2][j0:j1].max()), float(ct[3][j0:j1].min())
                    sd = 1 if sp_[0] == "BUY" else -1
                    f_, a_ = ((hh - e0), (e0 - ll)) if sd == 1 else ((e0 - ll), (hh - e0))
                    fav.append(100 * max(f_, 0) / e0)
                    adv.append(100 * max(a_, 0) / e0)
                if fav:
                    ed.append({"min": h_, "n": len(fav), "mfe": float(np.mean(fav)), "mae": float(np.mean(adv)), "ratio": float(np.mean(fav) / np.mean(adv)) if np.mean(adv) > 0 else 0.0})
            out["eratio_decay"] = ed
            # টপ-৫ ড্রডাউন + স্থবিরতা + সিঙ্কড চার্ট
            dts = list(days_list) if days_list else sorted(by)
            eqd = np.cumsum(dp)
            pk = np.maximum.accumulate(np.r_[0.0, eqd])[1:]
            ddd = eqd - pk
            per, i = [], 0
            while i < len(ddd):
                if ddd[i] < 0:
                    j = i
                    while j < len(ddd) and ddd[j] < 0:
                        j += 1
                    seg = ddd[i:j]
                    k_ = int(np.argmin(seg)) + i
                    per.append({"from": dts[i - 1] if i > 0 else dts[0], "trough": dts[k_], "to": dts[j] if j < len(dts) else None, "dd": float(seg.min()), "days": int(j - i + 1)})
                    i = j
                else:
                    i += 1
            per.sort(key=lambda x: x["dd"])
            out["top_dd"] = per[:5]
            last_pk = 0
            stag = 0
            for i in range(len(eqd)):
                if eqd[i] >= pk[i] - 1e-9 and eqd[i] > (eqd[last_pk] if last_pk < len(eqd) else -1e18) - 1e-9:
                    stag = max(stag, (day_int(dts[i]) - day_int(dts[last_pk])))
                    last_pk = i
            stag = max(stag, day_int(dts[-1]) - day_int(dts[last_pk]))
            out["stagnation_days"] = int(stag)
            sp0 = None
            spot_b = []
            for dd_ in dts:
                j = int(np.searchsorted(D.du, day_int(dd_)))
                v = float(D.dC[min(j, len(D.dC) - 1)])
                sp0 = v if sp0 is None else sp0
                spot_b.append(round(cap * (v / sp0 - 1), 0))
            step = max(1, len(dts) // 400)
            out["sync"] = {"dates": dts[::step], "eq": [round(float(x), 0) for x in eqd[::step]], "dd": [round(float(x), 0) for x in ddd[::step]], "spot": spot_b[::step]}
    except Exception as e:
        out["adv_err"] = str(e)
    out["regime"] = {k: v for k, v in reg.items() if v}
    # হিটম্যাপ: সময়-স্লট × বার, মাস × বছর
    hmap = {}
    for t in trades:
        _m = int(t["in"][:2]) * 60 + int(t["in"][3:5])
        _b = (_m - OPEN_MIN) // 30 * 30 + OPEN_MIN
        k = (t["dow"], hm_str(_b))
        hmap[k] = hmap.get(k, 0.0) + t["net"]
    out["heat_slot"] = [{"dow": k[0], "slot": k[1], "net": v} for k, v in hmap.items()]
    mh = {}
    for t in trades:
        mh[(t["date"][:4], int(t["date"][5:7]))] = mh.get((t["date"][:4], int(t["date"][5:7])), 0.0) + t["net"]
    out["heat_month"] = [{"y": k[0], "m": k[1], "net": v} for k, v in sorted(mh.items())]
    out["scatter"] = [[round(abs(t["mae"]), 1), round(abs(t["mfe"]), 1), 1 if t["net"] > 0 else 0] for t in trades][:1500]
    return out


def stress_test(D, raw):
    """স্লিপেজ/খরচ/দেরিতে-এন্ট্রি স্ট্রেস: আসল ইঞ্জিনে বাড়িয়ে আবার চালানো"""
    base = norm_settings(raw)
    rows = []
    for lab, ms, mb, dl in (("এখনকার খরচ", 1, 1, 0), ("স্লিপেজ ×2", 2, 1, 0), ("স্লিপেজ ×3", 3, 1, 0), ("স্লিপেজ ×3 + ব্রোকারেজ ×1.5", 3, 1.5, 0),
                            ("+১ ক্যান্ডেল দেরিতে এন্ট্রি", 1, 1, 1), ("+২ ক্যান্ডেল দেরি + স্লিপেজ ×2", 2, 1, 2)):
        s = copy.deepcopy(base)
        s["general"]["slip"] = float(base["general"]["slip"]) * ms
        s["general"]["brokerage"] = float(base["general"]["brokerage"]) * mb
        s["general"]["delay"] = dl
        r = backtest(D, s, light=True)
        a = r["stats"]["all"]
        rows.append({"k": lab, "n": a["n"], "net": a["net"], "pf": a["pf"], "win": a["win"], "dd": a["dd"], "exp": a["exp"]})
    return {"rows": rows}



# =====================================================================
#  অপশন সেলিং ল্যাব: Black-Scholes Greeks/IV, মাল্টি-লেগ বাস্কেট ইঞ্জিন, টেমপ্লেট, মার্জিন
# =====================================================================
_RF = 0.07


def _ncdf(x):
    x = np.asarray(x, float)
    t = 1.0 / (1.0 + 0.2316419 * np.abs(x))
    poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))))
    pdf = np.exp(-0.5 * x * x) / np.sqrt(2 * np.pi)
    c = 1.0 - pdf * poly
    return np.where(x >= 0, c, 1.0 - c)


def _npdf(x):
    return np.exp(-0.5 * np.asarray(x, float) ** 2) / np.sqrt(2 * np.pi)


def bs_price(S, K, T, sig, typ, r=_RF):
    S, K, T, sig = (np.asarray(a, float) for a in (S, K, T, sig))
    T = np.maximum(T, 1e-8)
    sig = np.maximum(sig, 1e-6)
    sq = sig * np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / sq
    d2 = d1 - sq
    if typ == "CE":
        return S * _ncdf(d1) - K * np.exp(-r * T) * _ncdf(d2)
    return K * np.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


def bs_iv(price, S, K, T, typ, r=_RF):
    """ভেক্টরাইজড বাইসেকশন IV (বার্ষিক, দশমিকে, যেমন 0.14). অসম্ভব দাম হলে nan"""
    price, S, K, T = (np.asarray(a, float) for a in (price, S, K, T))
    price, S, K, T = np.broadcast_arrays(price, S, K, T)
    lo = np.full(price.shape, 0.005)
    hi = np.full(price.shape, 4.0)
    for _ in range(46):
        mid = 0.5 * (lo + hi)
        p = bs_price(S, K, T, mid, typ, r)
        up = p < price
        lo = np.where(up, mid, lo)
        hi = np.where(up, hi, mid)
    iv = 0.5 * (lo + hi)
    intr = np.maximum((S - K) if typ == "CE" else (K - S), 0.0)
    bad = (price <= 0) | (price < intr * 0.999) | (iv > 3.99) | (iv < 0.0051)
    return np.where(bad, np.nan, iv)


def bs_greeks(S, K, T, sig, typ, r=_RF):
    S, K, T, sig = (np.asarray(a, float) for a in (S, K, T, sig))
    T = np.maximum(T, 1e-8)
    sig = np.maximum(sig, 1e-6)
    sq = sig * np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / sq
    d2 = d1 - sq
    pdf = _npdf(d1)
    delta = _ncdf(d1) if typ == "CE" else _ncdf(d1) - 1.0
    gamma = pdf / (S * sq)
    vega = S * pdf * np.sqrt(T) / 100.0                    # প্রতি ১ ভোল-পয়েন্টে
    th = -S * pdf * sig / (2 * np.sqrt(T))
    th = th - r * K * np.exp(-r * T) * _ncdf(d2) if typ == "CE" else th + r * K * np.exp(-r * T) * _ncdf(-d2)
    return dict(delta=delta, gamma=gamma, vega=vega, theta=th / 365.0)      # theta: প্রতি ক্যালেন্ডার-দিন


def _T_years(ex, t):
    return max(ex * 1440 + 930 - int(t), 1) / 525600.0


def sell_templates():
    S = lambda a, o, m, v, lots=1, sl=0, role="core", exp=0: {"act": a, "opt": o, "strike": {"mode": m, "val": v}, "lots": lots, "sl": sl, "tp": 0, "role": role, "exp": exp}
    return {
        "short_straddle": {"name": "Short Straddle", "view": "নিউট্রাল / রেঞ্জ", "desc": "ATM CE + ATM PE বিক্রি। সর্বোচ্চ থিটা, তাই লেগ-SL ও SL-to-Cost জরুরি।",
                           "legs": [S("SELL", "CE", "atm", 0, sl=30), S("SELL", "PE", "atm", 0, sl=30)]},
        "short_strangle": {"name": "Short Strangle", "view": "নিউট্রাল (চওড়া রেঞ্জ)", "desc": "OTM CE + OTM PE বিক্রি (≈0.20Δ)। উচ্চ Win-rate, চওড়া ব্রেকইভেন।",
                           "legs": [S("SELL", "CE", "delta", 0.20, sl=30), S("SELL", "PE", "delta", 0.20, sl=30)]},
        "iron_condor": {"name": "Iron Condor", "view": "সীমিত ঝুঁকি, নিউট্রাল", "desc": "Short Strangle + দূরের বাই CE/PE হেজ। সর্বোচ্চ লস নির্দিষ্ট, মার্জিন কম।",
                        "legs": [S("BUY", "CE", "prem", 10, role="hedge"), S("BUY", "PE", "prem", 10, role="hedge"), S("SELL", "CE", "delta", 0.20, sl=30), S("SELL", "PE", "delta", 0.20, sl=30)]},
        "iron_butterfly": {"name": "Iron Butterfly", "view": "টাইট রেঞ্জ / এক্সপায়ারি", "desc": "ATM Straddle বিক্রি + ±৪ স্ট্রাইকে বাই উইং।",
                           "legs": [S("BUY", "CE", "atm", 6, role="hedge"), S("BUY", "PE", "atm", 6, role="hedge"), S("SELL", "CE", "atm", 0, sl=30), S("SELL", "PE", "atm", 0, sl=30)]},
        "bull_put": {"name": "Bull Put Spread", "view": "মৃদু বুলিশ", "desc": "OTM PE বিক্রি + আরও দূরের PE কেনা (ক্রেডিট স্প্রেড)।",
                     "legs": [S("BUY", "PE", "atm", 6, role="hedge"), S("SELL", "PE", "atm", 2, sl=35)]},
        "bear_call": {"name": "Bear Call Spread", "view": "মৃদু বেয়ারিশ", "desc": "OTM CE বিক্রি + আরও দূরের CE কেনা (ক্রেডিট স্প্রেড)।",
                      "legs": [S("BUY", "CE", "atm", 6, role="hedge"), S("SELL", "CE", "atm", 2, sl=35)]},
        "ratio_spread": {"name": "Call Ratio Spread (1×2)", "view": "আংশিক বুলিশ", "desc": "১× ATM CE কেনা + ২× OTM CE বিক্রি। ওপরে অসীম ঝুঁকি — সতর্ক।",
                         "legs": [S("BUY", "CE", "atm", 0, 1, role="hedge"), S("SELL", "CE", "atm", 3, 2, sl=40)]},
        "jade_lizard": {"name": "Jade Lizard", "view": "আংশিক বুলিশ", "desc": "OTM PE বিক্রি + (OTM CE বিক্রি + আরও দূরের CE কেনা) বেয়ার কল স্প্রেড।",
                        "legs": [S("BUY", "CE", "atm", 8, role="hedge"), S("SELL", "CE", "atm", 3, sl=35), S("SELL", "PE", "atm", 3, sl=35)]},
        "calendar": {"name": "Calendar Spread (CE)", "view": "লো IV / সময়-ভিত্তিক", "desc": "কাছের এক্সপায়ারিতে ATM CE বিক্রি + পরের এক্সপায়ারিতে ATM CE কেনা (ইন্ট্রাডে)।",
                     "legs": [S("BUY", "CE", "atm", 0, role="hedge", exp=1), S("SELL", "CE", "atm", 0, sl=35)]},
    }


def sell_defaults():
    return {
        "name": "Short Straddle 09:20", "template": "short_straddle",
        "legs": copy.deepcopy(sell_templates()["short_straddle"]["legs"]),
        "entry": {"time": "09:20", "min_dte": 0, "max_dte": 7, "dows": [0, 1, 2, 3, 4], "ivp_min": 0, "ivp_max": 100, "gap_max": 0},
        "exit": {"time": "15:15", "basket_sl": 0, "basket_tp": 0, "lock_at": 0, "lock_to": 0, "trail_step": 0, "trail_lock": 0},
        "rules": {"sl_to_cost": True, "reentry_max": 0, "reentry_mode": "asap", "adjust": False, "adj_ratio": 2.0, "adj_delta": 0.0, "adj_max": 2,
                  "auto_hedge": False, "hedge_prem": 10},
        "size": {"mode": "fixed", "lots": 1, "risk_pct": 1.0},
        "margin": {"pct": 13.0, "hedge_benefit": 1.0},
        "general": {"capital": 500000, "from": "", "to": "", "slip": 0.5, "brokerage": 20, "charges_pct": 0.15, "split": 70},
    }


def sell_norm(raw):
    d = sell_defaults()
    raw = raw or {}
    for k in ("entry", "exit", "rules", "size", "margin", "general"):
        d[k].update(raw.get(k) or {})
    for k in ("name", "template"):
        if raw.get(k):
            d[k] = str(raw[k])
    if raw.get("legs"):
        d["legs"] = []
        for lg in raw["legs"]:
            s = lg.get("strike") or {}
            d["legs"].append({"act": "SELL" if str(lg.get("act", "SELL")).upper() == "SELL" else "BUY",
                              "opt": "PE" if str(lg.get("opt", "CE")).upper() == "PE" else "CE",
                              "strike": {"mode": s.get("mode", "atm") if s.get("mode") in ("atm", "pts", "prem", "delta") else "atm", "val": float(s.get("val", 0) or 0)},
                              "lots": max(1, int(lg.get("lots", 1) or 1)), "sl": float(lg.get("sl", 0) or 0), "tp": float(lg.get("tp", 0) or 0),
                              "role": "hedge" if lg.get("role") == "hedge" else "core", "exp": int(lg.get("exp", 0) or 0),
                              "be": lg.get("be"), "trail": lg.get("trail")})
    if not d["legs"]:
        raise ValueError("কমপক্ষে একটি লেগ দিন")
    for k in ("min_dte", "max_dte", "ivp_min", "ivp_max", "gap_max"):
        d["entry"][k] = float(d["entry"][k])
    for k in ("basket_sl", "basket_tp", "lock_at", "lock_to", "trail_step", "trail_lock"):
        d["exit"][k] = float(d["exit"][k] or 0)
    if hm(d["entry"]["time"]) >= hm(d["exit"]["time"]):
        raise ValueError("এন্ট্রির সময় স্কোয়ার-অফের আগে হতে হবে")
    for k in ("capital", "slip", "brokerage", "charges_pct", "split"):
        d["general"][k] = float(d["general"][k])
    return d


def _bar_at(ct, t):
    """(o,h,l,c) বা None — ঠিক t সময়ের বার"""
    tt = ct[0]
    j = int(np.searchsorted(tt, t))
    if j < len(tt) and tt[j] == t:
        return float(ct[1][j]), float(ct[2][j]), float(ct[3][j]), float(ct[4][j])
    return None


def _spot_at(D, t):
    i = int(np.searchsorted(D.t, t, "right")) - 1
    return float(D.o[i]) if i >= 0 and D.t[i] == t else (float(D.c[i]) if i >= 0 else None)


def _find_ct(D, ex, typ, stk, te):
    ct = D.opt.get((ex, typ, float(stk)))
    if ct is None:
        return None
    j = int(np.searchsorted(ct[0], te))
    if j >= len(ct[0]) or ct[0][j] - te > 10:
        return None
    return ct, j


def _pick_strike(D, ex, typ, spec, te, spot, avoid_beyond=None):
    stk = D.strikes.get((ex, typ))
    if stk is None or not len(stk):
        return None
    mode, val = spec["mode"], float(spec["val"])
    atm = int(np.argmin(np.abs(stk - spot)))
    if mode == "atm":
        k = atm + (int(val) if typ == "CE" else -int(val))
        return float(stk[k]) if 0 <= k < len(stk) else None
    if mode == "pts":
        tgt = float(stk[atm]) + (val if typ == "CE" else -val)
        return float(stk[int(np.argmin(np.abs(stk - tgt)))])
    cand = []
    T = _T_years(ex, te)
    for s_ in stk[max(0, atm - 45): atm + 46]:
        r = _find_ct(D, ex, typ, s_, te)
        if r is None:
            continue
        pr = float(r[0][1][r[1]])
        if pr <= 0:
            continue
        cand.append((float(s_), pr))
    if not cand:
        return None
    if mode == "prem":
        return min(cand, key=lambda x: abs(x[1] - val))[0]
    # delta
    ks = np.array([c[0] for c in cand])
    ps = np.array([c[1] for c in cand])
    iv = bs_iv(ps, spot, ks, T, typ)
    dl = np.abs(bs_greeks(spot, ks, T, np.where(np.isfinite(iv), iv, 0.2), typ)["delta"])
    dl = np.where(np.isfinite(iv), dl, 9.0)
    return float(ks[int(np.argmin(np.abs(dl - val)))])


def sell_margin(legs, spot, cfg, lot):
    """আনুমানিক মার্জিন: নেকেড সেলিং = pct% × নোশনাল; হেজড হলে স্প্রেডের সর্বোচ্চ-লসে সীমাবদ্ধ।"""
    pct = float(cfg["margin"]["pct"]) / 100.0
    side = {}
    for lg in legs:
        q = lg["qty"] * (1 if lg["act"] == "BUY" else -1)
        side.setdefault(lg["opt"], []).append((lg["strike"], q, lg["entry"]))
    m = {}
    prem = 0.0
    for typ, ls in side.items():
        shorts = [(s, -q) for s, q, e in ls if q < 0]
        longs = [(s, q) for s, q, e in ls if q > 0]
        sq = sum(q for s, q in shorts)
        if sq <= 0:
            continue
        naked = pct * spot * sq
        lq = sum(q for s, q in longs)
        if lq >= sq and longs:
            # প্রতিটি শর্টের সাথে সবচেয়ে কাছের লং জোড়া; সর্বোচ্চ লস = Σ |স্ট্রাইক-ব্যবধান| × qty
            width = 0.0
            lst = sorted(longs)
            rem = [list(x) for x in lst]
            for s, q in sorted(shorts):
                need = q
                for r_ in sorted(rem, key=lambda z: abs(z[0] - s)):
                    take = min(need, r_[1])
                    if take > 0:
                        # CE: লং স্ট্রাইক ওপরে থাকলে সীমিত ঝুঁকি; নিচে থাকলে (ITM-বাই) ঝুঁকি নেই
                        w = (r_[0] - s) if typ == "CE" else (s - r_[0])
                        width += max(w, 0.0) * take
                        r_[1] -= take
                        need -= take
                    if need <= 0:
                        break
                if need > 0:
                    width += pct * spot * need
            m[typ] = min(naked, width + 0.01 * spot * sq) * float(cfg["margin"].get("hedge_benefit", 1.0))
        else:
            m[typ] = naked
    if not m:
        return 0.0
    v = sorted(m.values(), reverse=True)
    return float(v[0] + (0.3 * v[1] if len(v) > 1 else 0.0))


def _sell_day_setup(D, cfg, d, ex, te, auto_hedge=True):
    """এন্ট্রি-মুহূর্তে লেগগুলো বেছে নেয়। ফেরত: (legs, spot) বা (None, কারণ)"""
    spot = _spot_at(D, te)
    if spot is None:
        return None, "স্পট বার নেই"
    exps = D.expiries
    k0 = bisect.bisect_left(exps, ex)
    out = []
    core_short = []
    for lg in cfg["legs"]:
        k = k0 + int(lg["exp"])
        if k >= len(exps):
            return None, "পরের এক্সপায়ারি নেই"
        e2 = exps[k]
        stk = _pick_strike(D, e2, lg["opt"], lg["strike"], te, spot)
        if stk is None:
            return None, "স্ট্রাইক পাওয়া যায়নি"
        r = _find_ct(D, e2, lg["opt"], stk, te)
        if r is None:
            return None, "কন্ট্র্যাক্টে বার নেই"
        out.append({"act": lg["act"], "opt": lg["opt"], "strike": float(stk), "ex": e2, "lots": lg["lots"], "sl": lg["sl"], "tp": lg["tp"], "role": lg["role"], "ct": r[0],
                    "j0": r[1], "spec": lg["strike"], "be": lg.get("be"), "trail": lg.get("trail")})
    rules = cfg["rules"]
    if rules.get("auto_hedge"):
        for typ in ("CE", "PE"):
            sh = [x for x in out if x["opt"] == typ and x["act"] == "SELL"]
            lo = [x for x in out if x["opt"] == typ and x["act"] == "BUY"]
            if sh and not lo:
                far = max(sh, key=lambda x: x["strike"]) if typ == "CE" else min(sh, key=lambda x: x["strike"])
                stks = D.strikes.get((far["ex"], typ))
                best = None
                for s_ in stks:
                    if (typ == "CE" and s_ <= far["strike"]) or (typ == "PE" and s_ >= far["strike"]):
                        continue
                    r = _find_ct(D, far["ex"], typ, s_, te)
                    if r is None:
                        continue
                    pr = float(r[0][1][r[1]])
                    if pr <= 0:
                        continue
                    df = abs(pr - float(rules["hedge_prem"]))
                    if best is None or df < best[0]:
                        best = (df, float(s_), r)
                if best:
                    out.append({"act": "BUY", "opt": typ, "strike": best[1], "ex": far["ex"], "lots": max(x["lots"] for x in sh), "sl": 0, "tp": 0, "role": "hedge",
                                "ct": best[2][0], "j0": best[2][1], "spec": {"mode": "prem", "val": float(rules["hedge_prem"])}})
    out.sort(key=lambda x: 0 if x["act"] == "BUY" else 1)       # হেজ আগে
    return out, spot


def unified_to_sell_cfg(st, cs):
    """একীভূত Case(legs[]) → সেলিং-ইঞ্জিনের কনফিগ"""
    G = st["general"]
    legs = []
    for lg in cs["legs"]:
        sk = lg["strike"]
        spec = {"mode": "atm", "val": sk["off"]} if sk["mode"] == "offset" else ({"mode": "prem", "val": sk["prem"]} if sk["mode"] == "prem" else {"mode": "delta", "val": sk["delta"]})
        sl = float(lg["sl"]["val"]) if lg["sl"]["mode"] == "pct" else 0.0
        tp = float(lg["tp"]["val"]) if lg["tp"]["mode"] == "pct" else 0.0
        if lg["action"] == "SELL" and tp > 0:
            tp = min(max(tp, 0.05), 95.0)
        legs.append({"act": lg["action"], "opt": lg["opt"], "strike": spec, "lots": lg["lots"], "sl": sl, "tp": tp,
                     "role": "core" if lg["role"] == "main" else "hedge", "exp": 1 if lg["exp"] == "next" else 0,
                     "be": lg["be"] if lg["be"].get("on") else None, "trail": lg["trail"] if lg["trail"].get("mode") == "pct" else None})
    bk = cs["basket"]
    return {"name": cs["name"], "template": cs["name"], "legs": legs,
            "entry": {"time": G["win_from"], "min_dte": G["min_dte"], "max_dte": G["max_dte"], "dows": G["dows"], "ivp_min": G["ivp_min"], "ivp_max": G["ivp_max"], "gap_max": G["gap_max"]},
            "exit": {"time": G["sqoff"], "basket_sl": bk["mtm_sl"], "basket_tp": bk["mtm_tp"], "lock_at": 0, "lock_to": 0, "trail_step": 0, "trail_lock": 0},
            "rules": {"sl_to_cost": bk["on_leg_sl"] == "cost", "exit_all_on_sl": bk["on_leg_sl"] == "exit_all", "reentry_max": bk["reentry"], "reentry_mode": "asap",
                      "adjust": False, "adj_ratio": 2.0, "adj_delta": 0.0, "adj_max": 2, "auto_hedge": False, "hedge_prem": 10},
            "size": {"mode": "fixed", "lots": G["lots"], "risk_pct": G["risk_pct"]},
            "margin": {"pct": 13.0, "hedge_benefit": 1.0, "flat_naked": G["margin_naked"], "flat_hedged": G["margin_hedged"]},
            "general": {"capital": G["capital"], "from": G["from"], "to": G["to"], "slip": G["slip"], "brokerage": G["brokerage"], "charges_pct": G["charges_pct"], "split": G["split"]}}


def day_filters(D, eligible, G, te_m):
    """IVP ও গ্যাপ ফিল্টার (একক-লেগ পথের জন্য)। ফেরত: অনুমোদিত দিনের সেট ও বাদের কারণ"""
    ok, skipped = set(), {}
    need_iv = G["ivp_min"] > 0 or G["ivp_max"] < 100
    ivh = {}
    if need_iv:
        for d, ex in eligible:
            te = d * 1440 + te_m
            spot = _spot_at(D, te)
            stk = D.strikes.get((ex, "CE"))
            if spot is None or stk is None:
                continue
            s_ = float(stk[int(np.argmin(np.abs(stk - spot)))])
            r, rp = _find_ct(D, ex, "CE", s_, te), _find_ct(D, ex, "PE", s_, te)
            if r is None:
                continue
            T = _T_years(ex, te)
            v = bs_iv(float(r[0][1][r[1]]), spot, s_, T, "CE")
            if rp is not None:
                v2 = bs_iv(float(rp[0][1][rp[1]]), spot, s_, T, "PE")
                v = np.nanmean([v, v2]) if np.isfinite(v2) or np.isfinite(v) else v
            if np.isfinite(v):
                ivh[d] = float(v)
    ivd = sorted(ivh)
    for d, ex in eligible:
        if need_iv:
            iv_now = ivh.get(d)
            past = [ivh[x] for x in ivd if x < d][-60:]
            ivp = None
            if iv_now is not None and len(past) >= 10:
                ivp = 100.0 * sum(1 for x in past if x <= iv_now) / len(past)
            if ivp is None or ivp < G["ivp_min"] or ivp > G["ivp_max"]:
                skipped["IV ফিল্টার"] = skipped.get("IV ফিল্টার", 0) + 1
                continue
        if G["gap_max"] > 0:
            i0 = int(np.searchsorted(D.day, d))
            j0 = int(np.searchsorted(D.du, d))
            if j0 > 0 and i0 < len(D.o) and abs(D.o[i0] / D.dC[j0 - 1] - 1) * 100 > G["gap_max"]:
                skipped["গ্যাপ ফিল্টার"] = skipped.get("গ্যাপ ফিল্টার", 0) + 1
                continue
        ok.add(d)
    return ok, skipped


def sell_backtest(D, raw, progress=None, only_day=None, etimes=None, xset=None, time_stop=0, now=None):
    cfg = sell_norm(raw)
    G = cfg["general"]
    E, X, R = cfg["entry"], cfg["exit"], cfg["rules"]
    te_m, sq_m = hm(E["time"]), hm(X["time"])
    slip, brk, chg = G["slip"], G["brokerage"], G["charges_pct"]
    d_from = day_int(G["from"]) if G["from"] else -10 ** 9
    d_to = day_int(G["to"]) if G["to"] else 10 ** 9
    exps = D.expiries
    eligible = []
    for d in D.du.tolist():
        if d < d_from or d > d_to:
            continue
        if ((d + 3) % 7) not in [int(x) for x in E["dows"]]:
            continue
        k = bisect.bisect_left(exps, d + int(E["min_dte"]))
        if k >= len(exps):
            continue
        ex = exps[k]
        if ex - d > E["max_dte"]:
            continue
        lo, hi = D.exp_range[ex]
        if lo <= d * 1440 + 1439 and hi >= d * 1440:
            eligible.append((d, ex))
    if only_day is not None:
        eligible = [x for x in eligible if x[0] == only_day]
    if etimes is not None:
        eligible = [x for x in eligible if x[0] in etimes]
    # IV ইতিহাস (IVP ফিল্টার ও রিপোর্টের জন্য): প্রতিদিন এন্ট্রি-সময়ে ATM IV
    ivh = {}
    for d, ex in eligible:
        te = d * 1440 + te_m
        spot = _spot_at(D, te)
        stk = D.strikes.get((ex, "CE"))
        if spot is None or stk is None:
            continue
        s_ = float(stk[int(np.argmin(np.abs(stk - spot)))])
        r = _find_ct(D, ex, "CE", s_, te)
        rp = _find_ct(D, ex, "PE", s_, te)
        if r is None:
            continue
        T = _T_years(ex, te)
        v = bs_iv(float(r[0][1][r[1]]), spot, s_, T, "CE")
        if rp is not None:
            v2 = bs_iv(float(rp[0][1][rp[1]]), spot, s_, T, "PE")
            v = np.nanmean([v, v2]) if np.isfinite(v2) or np.isfinite(v) else v
        if np.isfinite(v):
            ivh[d] = float(v)
    ivd = sorted(ivh)
    trades = []
    skipped = {}
    sk = lambda w: skipped.__setitem__(w, skipped.get(w, 0) + 1)
    total = max(len(eligible), 1)
    prev_close = {}
    for di, (d, ex) in enumerate(eligible):
        if progress and di % 10 == 0:
            progress(di / total)
        te = int(etimes[d]) if etimes is not None else d * 1440 + te_m
        sqt = d * 1440 + sq_m
        if time_stop and time_stop > 0:
            sqt = min(sqt, te + int(time_stop))
        if now is not None and te > now:
            continue
        # IV-ফিল্টার
        iv_now = ivh.get(d)
        ivp = None
        if iv_now is not None:
            past = [ivh[x] for x in ivd if x < d][-60:]
            if len(past) >= 10:
                ivp = 100.0 * sum(1 for x in past if x <= iv_now) / len(past)
        if (E["ivp_min"] > 0 or E["ivp_max"] < 100) and (ivp is None or ivp < E["ivp_min"] or ivp > E["ivp_max"]):
            sk("IV ফিল্টার")
            continue
        if E["gap_max"] > 0:
            i0 = int(np.searchsorted(D.day, d))
            j0 = int(np.searchsorted(D.du, d))
            if j0 > 0 and i0 < len(D.o):
                gp = abs(D.o[i0] / D.dC[j0 - 1] - 1) * 100
                if gp > E["gap_max"]:
                    sk("গ্যাপ ফিল্টার")
                    continue
        legs0, spot = _sell_day_setup(D, cfg, d, ex, te)
        if legs0 is None:
            sk(spot)
            continue
        lot = D.exp_lot.get(ex, 1)
        # লট-সাইজিং
        lots = int(cfg["size"]["lots"])
        if cfg["size"]["mode"] == "risk" and X["basket_sl"] > 0:
            lots = max(1, int(G["capital"] * float(cfg["size"]["risk_pct"]) / 100.0 // X["basket_sl"]))
        mult = lots
        legs = []
        for i, lg in enumerate(legs0):
            side = -1 if lg["act"] == "SELL" else 1
            raw_e = float(lg["ct"][1][lg["j0"]])
            legs.append(dict(lg, side=side, qty=lg["lots"] * mult * lot, entry_raw=raw_e, entry=raw_e + side * slip, open=True, exit=None, exit_raw=None,
                             t_in=int(lg["ct"][0][lg["j0"]]), t_out=None, why=None, last=raw_e, sl_px=None, tp_px=None, orig=raw_e, re_left=int(R["reentry_max"])))
            L = legs[-1]
            if L["sl"] > 0:
                L["sl_px"] = raw_e * (1 + L["sl"] / 100.0) if L["act"] == "SELL" else max(raw_e * (1 - L["sl"] / 100.0), 0.05)
            if L["tp"] > 0:
                L["tp_px"] = raw_e * (1 - L["tp"] / 100.0) if L["act"] == "SELL" else raw_e * (1 + L["tp"] / 100.0)
        margin = sell_margin([dict(act=x["act"], opt=x["opt"], strike=x["strike"], qty=x["qty"], entry=x["entry_raw"]) for x in legs], spot, cfg, lot)
        if cfg["margin"].get("flat_naked"):
            has_h = any(x["act"] == "BUY" for x in legs)
            margin = float(cfg["margin"]["flat_hedged"] if has_h else cfg["margin"]["flat_naked"]) * mult * max(1, max(x["lots"] for x in legs if x["act"] == "SELL") if any(x["act"] == "SELL" for x in legs) else 1)
        sl_b, tp_b = X["basket_sl"] * mult, X["basket_tp"] * mult
        lock_at, lock_to = X["lock_at"] * mult, X["lock_to"] * mult
        tr_step, tr_lock = X["trail_step"] * mult, X["trail_lock"] * mult
        allt = np.unique(np.concatenate([x["ct"][0][(x["ct"][0] >= te) & (x["ct"][0] <= sqt)] for x in legs]))
        if now is not None:
            allt = allt[allt <= now]
        is_open_now = False
        peak = -1e18
        low = 1e18
        pend = []
        nadj = 0
        done_reason = None
        events = []
        all_legs = list(legs)
        t_end = te
        for t in allt.tolist():
            t_end = t
            bars = {}
            for x in all_legs:
                if x["open"]:
                    b = _bar_at(x["ct"], t)
                    if b is not None:
                        bars[id(x)] = b
            stopped = []
            # পেন্ডিং রি-এন্ট্রি
            for pr in list(pend):
                x0 = pr["leg"]
                b = _bar_at(x0["ct"], t)
                if b is None or t <= pr["after"]:
                    continue
                go = pr["mode"] == "asap" or (pr["mode"] == "recost" and ((b[3] <= pr["cost"]) if x0["act"] == "SELL" else (b[3] >= pr["cost"])))
                if go:
                    side = x0["side"]
                    nl = dict(x0, entry_raw=b[0], entry=b[0] + side * slip, open=True, exit=None, exit_raw=None, t_in=t, t_out=None, why=None, last=b[0], re_left=pr["left"] - 1, reent=True)
                    if nl["sl"] > 0:
                        nl["sl_px"] = b[0] * (1 + nl["sl"] / 100.0) if nl["act"] == "SELL" else max(b[0] * (1 - nl["sl"] / 100.0), 0.05)
                    all_legs.append(nl)
                    bars[id(nl)] = b
                    pend.remove(pr)
                    events.append("%s রি-এন্ট্রি %s %s" % (hm_str(t % 1440), nl["opt"], int(nl["strike"])))
            # লেগ SL / TP
            for x in all_legs:
                if not x["open"] or id(x) not in bars:
                    continue
                o_, h_, l_, c_ = bars[id(x)]
                x["last"] = c_
                hit = None
                if x["act"] == "SELL":
                    if x["sl_px"] is not None and h_ >= x["sl_px"]:
                        hit = ("SL", max(x["sl_px"], o_))
                    elif x["tp_px"] is not None and l_ <= x["tp_px"]:
                        hit = ("TP", min(x["tp_px"], o_))
                else:
                    if x["sl_px"] is not None and l_ <= x["sl_px"]:
                        hit = ("SL", min(x["sl_px"], o_))
                    elif x["tp_px"] is not None and h_ >= x["tp_px"]:
                        hit = ("TP", max(x["tp_px"], o_))
                if hit:
                    x["open"] = False
                    x["exit_raw"] = hit[1]
                    x["exit"] = hit[1] - x["side"] * slip
                    x["t_out"] = t
                    x["why"] = "Leg " + hit[0]
                    stopped.append((x, hit[0]))
            # লেগ-লেভেল ব্রেকইভেন / ট্রেইলিং (শুধু % মোড)
            for x in all_legs:
                if not x["open"] or id(x) not in bars:
                    continue
                o_, h_, l_, c_ = bars[id(x)]
                e0 = x["entry_raw"]
                if x["act"] == "SELL":
                    x["best"] = min(x.get("best", e0), l_)
                    fav = (e0 - x["best"]) / e0 * 100.0
                else:
                    x["best"] = max(x.get("best", e0), h_)
                    fav = (x["best"] - e0) / e0 * 100.0
                be_, tr_ = x.get("be") or {}, x.get("trail") or {}
                if be_.get("on") and fav >= float(be_.get("val", 0) or 0):
                    x["sl_px"] = e0 if x["sl_px"] is None else (min(x["sl_px"], e0) if x["act"] == "SELL" else max(x["sl_px"], e0))
                if tr_.get("mode") == "pct" and float(tr_.get("val", 0) or 0) > 0 and fav >= float(tr_.get("act", 0) or 0):
                    dist = float(tr_["val"]) / 100.0
                    if x["act"] == "SELL":
                        ns = x["best"] * (1 + dist)
                        x["sl_px"] = ns if x["sl_px"] is None else min(x["sl_px"], ns)
                    else:
                        ns = max(x["best"] * (1 - dist), 0.05)
                        x["sl_px"] = ns if x["sl_px"] is None else max(x["sl_px"], ns)
            for x, kind in stopped:
                events.append("%s %s %s %s" % (hm_str(t % 1440), x["opt"], int(x["strike"]), x["why"]))
                if kind == "SL" and x["role"] == "core" and R.get("exit_all_on_sl") and done_reason is None:
                    done_reason = "Leg SL → সব বন্ধ"
                if kind == "SL":
                    if R["sl_to_cost"]:
                        for y in all_legs:
                            if y["open"] and y["role"] == "core" and y["act"] == "SELL" and y is not x:
                                y["sl_px"] = y["entry_raw"] if y["sl_px"] is None else min(y["sl_px"], y["entry_raw"])
                    if x["re_left"] > 0:
                        pend.append({"leg": x, "mode": R["reentry_mode"], "after": t, "left": x["re_left"], "cost": x["orig"]})
            # MTM
            open_l = [x for x in all_legs if x["open"]]
            mtm = 0.0
            for x in all_legs:
                px = x["exit"] if not x["open"] else x["last"]
                if not x["open"]:
                    mtm += (x["exit"] - x["entry"]) * x["side"] * x["qty"] * (-1 if False else 1)
                else:
                    mtm += (px - x["entry"]) * x["side"] * x["qty"]
            # side: SELL=-1 → (px-entry)*(-1) = entry-px  ✓.  BUY=+1 ✓
            peak, low = max(peak, mtm), min(low, mtm)
            if not open_l and not pend:
                done_reason = "সব লেগ SL/TP-তে"
                break
            if sl_b > 0 and mtm <= -sl_b:
                done_reason = "Basket SL"
            elif tp_b > 0 and mtm >= tp_b:
                done_reason = "Basket TP"
            else:
                lk = None
                if lock_at > 0 and peak >= lock_at:
                    lk = lock_to
                if tr_step > 0 and tr_lock > 0 and lock_at > 0 and peak >= lock_at:
                    lk = lock_to + int((peak - lock_at) // tr_step) * tr_lock
                if lk is not None and mtm <= lk:
                    done_reason = "Lock/Trail Profit"
            # অটো-অ্যাডজাস্টমেন্ট
            if done_reason is None and R["adjust"] and nadj < int(R["adj_max"]):
                sh = [x for x in open_l if x["act"] == "SELL" and x["role"] == "core"]
                ce = [x for x in sh if x["opt"] == "CE"]
                pe = [x for x in sh if x["opt"] == "PE"]
                if ce and pe:
                    pc, pp = ce[0]["last"], pe[0]["last"]
                    trig = False
                    if R["adj_ratio"] > 1 and (pc >= R["adj_ratio"] * pp or pp >= R["adj_ratio"] * pc):
                        trig = True
                    if R["adj_delta"] > 0 and not trig:
                        sp_ = _spot_at(D, t) or spot
                        nd = 0.0
                        for x in open_l:
                            T = _T_years(x["ex"], t)
                            iv = bs_iv(x["last"], sp_, x["strike"], T, x["opt"])
                            if np.isfinite(iv):
                                nd += float(bs_greeks(sp_, x["strike"], T, iv, x["opt"])["delta"]) * x["side"] * -1 * -1 * x["qty"] / lot / max(mult, 1)
                        trig = abs(nd) > R["adj_delta"]
                    if trig:
                        win = ce[0] if pc < pp else pe[0]            # লাভজনক (কম প্রিমিয়াম) লেগ
                        tgt = max(pc, pp)
                        sp_ = _spot_at(D, t) or spot
                        stk = D.strikes.get((win["ex"], win["opt"]))
                        best = None
                        for s_ in stk[max(0, int(np.argmin(np.abs(stk - sp_))) - 40): int(np.argmin(np.abs(stk - sp_))) + 41]:
                            r = _find_ct(D, win["ex"], win["opt"], s_, t)
                            if r is None or r[0][0][r[1]] != t:
                                continue
                            pr_ = float(r[0][1][r[1]])
                            if best is None or abs(pr_ - tgt) < best[0]:
                                best = (abs(pr_ - tgt), float(s_), r, pr_)
                        if best and best[1] != win["strike"]:
                            side = win["side"]
                            win["open"] = False
                            win["exit_raw"] = win["last"]
                            win["exit"] = win["last"] - side * slip
                            win["t_out"] = t
                            win["why"] = "Adjust (roll)"
                            nl = dict(win, strike=best[1], ct=best[2][0], entry_raw=best[3], entry=best[3] + side * slip, open=True, exit=None, exit_raw=None,
                                      t_in=t, t_out=None, why=None, last=best[3], reent=False, adj=True)
                            nl["sl_px"] = best[3] * (1 + nl["sl"] / 100.0) if nl["sl"] > 0 else None
                            all_legs.append(nl)
                            nadj += 1
                            events.append("%s অ্যাডজাস্ট: %s %d → %d" % (hm_str(t % 1440), win["opt"], int(win["strike"]), int(best[1])))
            if xset and t > te and t in xset and not done_reason:
                done_reason = "Signal Exit"
            if done_reason:
                break
        if now is not None and not done_reason and t_end < sqt:
            is_open_now = True
        # শেষ: সেল লেগ আগে, হেজ পরে ক্লোজ (খরচের হিসাবে একই)
        for x in sorted([y for y in all_legs if y["open"]], key=lambda y: 0 if y["act"] == "SELL" else 1):
            x["open"] = False
            x["exit_raw"] = x["last"]
            x["exit"] = x["last"] - x["side"] * slip
            x["t_out"] = t_end
            x["why"] = done_reason or "Square-off"
        gross = costs = turn = 0.0
        ltxt = []
        for x in all_legs:
            g = (x["exit"] - x["entry"]) * x["side"] * x["qty"]
            gross += g
            costs += 2 * brk
            turn += (x["entry"] if x["act"] == "SELL" else x["exit"]) * x["qty"]
            ltxt.append({"act": x["act"], "opt": x["opt"], "strike": int(x["strike"]), "qty": int(x["qty"]), "in": hm_str(x["t_in"] % 1440), "out": hm_str(x["t_out"] % 1440),
                         "entry": round(x["entry"], 2), "exit": round(x["exit"], 2), "pnl": round(g, 2), "why": x["why"], "role": x["role"]})
        costs += chg / 100.0 * turn
        net = gross - costs
        reason = done_reason or "Square-off"
        trades.append({"date": day_str(d), "case": cfg["name"], "side": cfg["template"], "expiry": day_str(ex), "in": hm_str(te % 1440), "out": hm_str(t_end % 1440),
                       "reason": reason, "lots": mult, "qty": int(sum(x["qty"] for x in legs if x["act"] == "SELL")), "gross": round(gross, 2), "costs": round(costs, 2),
                       "net": round(net, 2), "legs": ltxt, "events": events, "spot": round(spot, 2), "dte": int(ex - d), "dow": DOWN[(d + 3) % 7],
                       "margin": round(margin, 0), "rom": round(100.0 * net / margin, 2) if margin else None, "mtm_peak": round(peak, 0), "mtm_low": round(low, 0),
                       "iv": round(iv_now * 100, 2) if iv_now else None, "ivp": round(ivp, 0) if ivp is not None else None,
                       "hold": int(t_end - te), "r": round(net / sl_b, 2) if sl_b else None, "ret": 0.0, "entry": 0.0, "exit": 0.0, "bars": 0,
                       "te_abs": int(te), "open": bool(is_open_now), "deployed": round(margin, 0)})
    cap = G["capital"]
    days_list = [day_str(d) for d, _ in eligible]
    cut = int(len(days_list) * G["split"] / 100.0)
    sd = days_list[cut] if 0 < cut < len(days_list) else None
    tr_tr = [t for t in trades if sd and t["date"] < sd] if sd else trades
    tr_te = [t for t in trades if sd and t["date"] >= sd] if sd else []
    out = {"stats": {"all": calc_stats(trades, cap), "train": calc_stats(tr_tr, cap), "test": calc_stats(tr_te, cap)},
           "meta": {"days": len(days_list), "from": days_list[0] if days_list else None, "to": days_list[-1] if days_list else None, "split_date": sd, "skipped": skipped,
                    "template": cfg["template"]},
           "trades": trades}
    if trades:
        eq, c_ = [], 0.0
        for t in trades:
            c_ += t["net"]
            eq.append(round(c_, 2))
        out["equity"] = eq
        mg = [t["margin"] for t in trades if t["margin"]]
        avg_m = float(np.mean(mg)) if mg else 0.0
        net = out["stats"]["all"]["net"]
        out["margin"] = {"avg": avg_m, "max": float(max(mg)) if mg else 0.0, "rom_total": float(100 * net / avg_m) if avg_m else 0.0,
                         "dd_pct_margin": float(100 * out["stats"]["all"]["dd"] / avg_m) if avg_m else 0.0}
        yr = max(len(days_list) / 252.0, 1e-9)
        out["margin"]["rom_annual"] = out["margin"]["rom_total"] / yr
        for kk, keyf in (("by_reason", lambda t: t["reason"]), ("by_dow", lambda t: t["dow"]), ("by_dte", lambda t: str(t["dte"]))):
            g = {}
            for t in trades:
                g.setdefault(keyf(t), []).append(t)
            out[kk] = [dict(k=k, **{a: b for a, b in calc_stats(v, cap).items() if a in ("n", "win", "net", "pf", "exp")}) for k, v in sorted(g.items())]
        mo = {}
        for t in trades:
            mo.setdefault(t["date"][:7], []).append(t)
        out["monthly"] = [dict(k=k, **calc_stats(v, cap)) for k, v in sorted(mo.items())]
        by = {}
        for t in trades:
            by[t["date"]] = by.get(t["date"], 0.0) + t["net"]
        dp = np.array([by.get(x, 0.0) for x in days_list], float)
        if len(dp) > 2 and dp.std(ddof=1) > 0:
            out["sharpe"] = float(dp.mean() / dp.std(ddof=1) * np.sqrt(252))
            dsd = float(np.sqrt((np.minimum(dp, 0) ** 2).mean()))
            out["sortino"] = float(dp.mean() / dsd * np.sqrt(252)) if dsd > 0 else 0.0
    return out


def sell_chain(D, raw, body):
    """একটি দিন-সময়ে স্ট্রাইকওয়ার্ক প্রিমিয়াম, IV (স্কিউ) ও ডেল্টা (OI ডেটা আমাদের ডেটাবেসে নেই)"""
    d = day_int(body["date"])
    tm = hm(body.get("time", "09:20"))
    exps = D.expiries
    k = bisect.bisect_left(exps, d)
    if k >= len(exps):
        raise ValueError("এক্সপায়ারি পাওয়া যায়নি")
    ex = exps[k]
    a = int(np.searchsorted(D.day, d, "left"))
    b = int(np.searchsorted(D.day, d, "right"))
    if b <= a:
        raise ValueError("এই দিনের স্পট নেই")
    T = D.t[a:b]
    i = min(int(np.searchsorted(T % 1440, tm)), len(T) - 1)
    te = int(T[i])
    spot = float(D.o[a + i])
    Ty = _T_years(ex, te)
    rows = []
    for typ in ("CE", "PE"):
        for s_ in D.strikes.get((ex, typ), []):
            if abs(s_ - spot) > 0.08 * spot:
                continue
            ct = D.opt.get((ex, typ, float(s_)))
            if ct is None:
                continue
            j = int(np.searchsorted(ct[0], te))
            if j >= len(ct[0]) or ct[0][j] != te:
                continue
            pr = float(ct[4][j])
            iv = float(bs_iv(pr, spot, float(s_), Ty, typ))
            dl = float(bs_greeks(spot, float(s_), Ty, iv, typ)["delta"]) if np.isfinite(iv) else None
            rows.append({"strike": float(s_), "opt": typ, "price": round(pr, 2), "iv": round(iv * 100, 2) if np.isfinite(iv) else None,
                         "delta": None if dl is None else round(dl, 3)})
    return {"spot": spot, "time": hm_str(te % 1440), "expiry": day_str(ex), "rows": rows}



def sell_preview(D, raw, date_str=None):
    """একটি দিনের এন্ট্রি-মুহূর্তের বাস্কেট (পে-অফ চার্টের জন্য): লেগ, প্রিমিয়াম, IV, গ্রিকস"""
    cfg = sell_norm(raw)
    E = cfg["entry"]
    exps = D.expiries
    days = [d for d in D.du.tolist()]
    if date_str:
        d = day_int(date_str)
    else:
        d = days[-1]
    if d not in set(days):
        d = max([x for x in days if x <= d] or [days[-1]])
    k = bisect.bisect_left(exps, d + int(E["min_dte"]))
    if k >= len(exps):
        raise ValueError("এই তারিখে এক্সপায়ারি পাওয়া গেল না")
    ex = exps[k]
    te = d * 1440 + hm(E["time"])
    _i = int(np.searchsorted(D.t, te))
    if _i < len(D.t) and D.t[_i] < (d + 1) * 1440:
        te = int(D.t[_i])                       # সঠিক সময়ে বার না থাকলে পরের প্রথম বার
    legs, spot = _sell_day_setup(D, cfg, d, ex, te)
    if legs is None and not date_str:                 # তারিখ না দিলে পেছনের দিকে প্রথম কাজের দিন
        for d2 in sorted([x for x in days if x < d], reverse=True)[:25]:
            k2 = bisect.bisect_left(exps, d2 + int(E["min_dte"]))
            if k2 >= len(exps):
                continue
            te2 = d2 * 1440 + hm(E["time"])
            _j = int(np.searchsorted(D.t, te2))
            if _j < len(D.t) and D.t[_j] < (d2 + 1) * 1440:
                te2 = int(D.t[_j])
            l2, sp2 = _sell_day_setup(D, cfg, d2, exps[k2], te2)
            if l2 is not None:
                d, ex, te, legs, spot = d2, exps[k2], te2, l2, sp2
                break
    if legs is None:
        raise ValueError("এই দিনে বাস্কেট বানানো যায়নি: %s" % spot)
    lot = D.exp_lot.get(ex, 1)
    res = []
    ivs = []
    for lg in legs:
        px = float(lg["ct"][1][lg["j0"]])
        T = _T_years(lg["ex"], te)
        iv = float(bs_iv(px, spot, lg["strike"], T, lg["opt"]))
        g = bs_greeks(spot, lg["strike"], T, iv if np.isfinite(iv) else 0.2, lg["opt"])
        res.append({"act": lg["act"], "opt": lg["opt"], "strike": lg["strike"], "lots": lg["lots"], "qty": lg["lots"] * lot, "premium": round(px, 2),
                    "iv": round(iv * 100, 2) if np.isfinite(iv) else None, "delta": round(float(g["delta"]), 3), "theta": round(float(max(g["theta"], -px)), 2),
                    "vega": round(float(g["vega"]), 2), "gamma": round(float(g["gamma"]), 5), "T_days": round(T * 365, 2), "role": lg["role"], "ex": day_str(lg["ex"])})
        ivs.append(iv)
    atm_iv = float(np.nanmean([v for v in ivs if np.isfinite(v)])) if any(np.isfinite(v) for v in ivs) else 0.2
    m = sell_margin([dict(act=x["act"], opt=x["opt"], strike=x["strike"], qty=x["qty"], entry=x["premium"]) for x in res], spot, cfg, lot)
    stk = D.strikes.get((ex, "CE"))
    return {"date": day_str(d), "expiry": day_str(ex), "spot": round(spot, 2), "lot": lot, "legs": res, "atm_iv": round(atm_iv * 100, 2), "margin": round(m, 0),
            "T_days": round(_T_years(ex, te) * 365, 2), "rf": _RF, "strike_step": float(np.median(np.diff(stk))) if stk is not None and len(stk) > 1 else 100.0}



# =====================================================================
#  হাইব্রিড LLM কো-পাইলট (ঐচ্ছিক)। LLM কোনো গণিত করে না — শুধু (ক) আইডিয়া → Case JSON, (খ) ফলাফলের ভাষ্য।
#  সব সংখ্যা ও যাচাই আমাদের ইঞ্জিনেই হয়; কী না থাকলে এই অংশ নিষ্ক্রিয়।
# =====================================================================
LLM_MODEL = "claude-sonnet-5-5"


LLM_OPTS = {"model": None, "json": False}
GEMINI_DEFAULT = "gemini-3.5-flash-lite"


def llm_key(given=None):
    if given:
        return str(given).strip()
    try:
        if STORE is not None:
            L = STORE.get_profile_secret(get_current_user())["llm"]
            pv = L.get("provider", "auto")
            k = (L.get("gemini_key") if pv == "gemini" else L.get("anthropic_key") if pv == "anthropic" else (L.get("gemini_key") or L.get("anthropic_key")))
            if k:
                return k.strip()
    except Exception:
        pass
    for pth in (os.environ.get("GEMINI_API_KEY"), os.environ.get("ANTHROPIC_API_KEY")):
        if pth:
            return pth.strip()
    try:
        d = (DATA.get("src") or {}).get("db_dir")
        if d and os.path.exists(os.path.join(d, "llm_key.txt")):
            return open(os.path.join(d, "llm_key.txt")).read().strip()
    except Exception:
        pass
    return ""


def profile_model(key):
    """প্রোফাইলের মডেল-নাম, শুধু কী-এর প্রোভাইডারের সাথে মিললে"""
    try:
        m = (STORE.get_profile_secret(get_current_user())["llm"].get("model") or "").strip()
    except Exception:
        return None
    k = (key or "")
    if (m.startswith("gemini") and k.startswith("AIza")) or (m.startswith("claude") and k.startswith("sk-ant-")):
        return m
    return None


def llm_provider(key):
    k = (key or "").strip()
    if k.startswith("AIza"):
        return "gemini"
    if k.startswith("sk-ant-"):
        return "anthropic"
    raise ValueError("API Key চেনা যায়নি — Gemini Key 'AIza' দিয়ে, Anthropic Key 'sk-ant-' দিয়ে শুরু হয়")


def llm_call(system, user, key, max_tokens=1600):
    import requests
    prov = llm_provider(key)
    model = (LLM_OPTS.get("model") or "").strip()
    if prov == "gemini":
        model = model or GEMINI_DEFAULT
        gc = {"maxOutputTokens": max_tokens}
        if LLM_OPTS.get("json"):
            gc["responseMimeType"] = "application/json"
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                          headers={"x-goog-api-key": key, "content-type": "application/json"},
                          json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                                "generationConfig": gc}, timeout=60)
        if r.status_code != 200:
            raise ValueError("Gemini ত্রুটি %d: %s" % (r.status_code, r.text[:160]))
        j = r.json()
        parts = (((j.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
        txt = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not txt:
            raise ValueError("Gemini খালি উত্তর দিয়েছে")
        return txt
    r = requests.post("https://api.anthropic.com/v1/messages",
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                      json={"model": model or LLM_MODEL, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]}, timeout=60)
    if r.status_code != 200:
        raise ValueError("Anthropic ত্রুটি %d: %s" % (r.status_code, r.text[:160]))
    j = r.json()
    return "".join(b.get("text", "") for b in j.get("content", []))


def _extract_json(txt):
    i = txt.find("{")
    if i < 0:
        raise ValueError("LLM JSON ফেরত দেয়নি")
    depth = 0
    for k in range(i, len(txt)):
        if txt[k] == "{":
            depth += 1
        elif txt[k] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(txt[i:k + 1])
    raise ValueError("LLM-এর JSON অসম্পূর্ণ")


def copilot_idea(text, key, caller=None):
    caller = caller or llm_call
    src = ", ".join(sorted(SRC_IDS - {"number"}))
    ops = ", ".join(o[0] for o in OPS)
    system = ("তুমি Green Bull Algo Builder-এর জন্য ট্রেডিং-আইডিয়াকে সেটিংস JSON-এ রূপান্তর করো। শুধু একটি JSON অবজেক্ট ফেরত দাও, অন্য কিছু নয়।\n"
              "স্কিমা: {\"name\":str,\"action\":\"BUY\"|\"SELL\",\"opt\":\"CE\"|\"PE\",\"strike\":{\"mode\":\"offset\",\"off\":int}, "
              "\"entry\":[{\"l\":src,\"op\":op,\"r\":src|\"number\",\"num\":float,\"join\":\"AND\"|\"OR\"}], \"exit\":[same],"
              "\"sl\":{\"mode\":\"pct\"|\"pts\"|\"none\",\"val\":float},\"tp\":{...},\"trail\":{\"mode\":\"none\"|\"pct\",\"val\":float,\"act\":float},\"time_stop\":int}\n"
              "অনুমোদিত src: %s\nঅনুমোদিত op: %s\nঅজানা কিছু বানাবে না; আইডিয়া বোঝা না গেলে {\"error\":\"কারণ\"} দাও। কোনো গাণিতিক ফলাফল দাবি করবে না।" % (src, ops))
    LLM_OPTS["json"] = True
    try:
        out = _extract_json(caller(system, text, key))
    finally:
        LLM_OPTS["json"] = False
    if out.get("error"):
        raise ValueError("আইডিয়া বোঝা যায়নি: %s" % out["error"])
    c = default_case(1)
    for k in ("name", "action", "opt"):
        if out.get(k):
            c[k] = out[k]
    if isinstance(out.get("strike"), dict) and out["strike"].get("mode") == "offset":
        c["strike"]["off"] = int(float(out["strike"].get("off", 0)))
    for part in ("entry", "exit"):
        if part in out:
            lst = []
            for x in out[part] or []:
                if x.get("l") not in SRC_IDS or x.get("l") == "number" or x.get("op") not in {o[0] for o in OPS}:
                    raise ValueError("LLM অবৈধ শর্ত দিয়েছে: %s" % json.dumps(x, ensure_ascii=False)[:100])
                r = x.get("r", "number")
                if r not in SRC_IDS:
                    r = "number"
                lst.append(slot(x["l"], x["op"], r, float(x.get("num", 0) or 0), join=("OR" if str(x.get("join", "AND")).upper() == "OR" else "AND")))
            c[part] = lst
    for k in ("sl", "tp", "trail"):
        if isinstance(out.get(k), dict):
            c[k].update({a: b for a, b in out[k].items() if a in c[k]})
    if out.get("time_stop") is not None:
        c["time_stop"] = int(float(out["time_stop"]))
    chk = norm_settings({"cases": [c]})            # অবৈধ হলে এখানেই ValueError
    return chk["cases"][0]


def copilot_explain(payload, key, caller=None):
    caller = caller or llm_call
    system = ("তুমি একজন কোয়ান্ট-রিসার্চ সহকারী। নিচের JSON ফলাফল সহজ বাংলায় ব্যাখ্যা করো: কী ভালো, কী ঝুঁকিপূর্ণ, কোন সাজেশন বিশ্বাসযোগ্য এবং কেন। "
              "শুধু দেওয়া সংখ্যা ব্যবহার করো, নিজে কোনো গণনা বা নতুন সংখ্যা বানাবে না, ভবিষ্যৎ-প্রতিশ্রুতি দেবে না। ৮–১২ লাইনের মধ্যে রাখো।")
    return caller(system, json.dumps(payload, ensure_ascii=False)[:9000], key)



# =====================================================================
#  পোর্টফোলিও ব্যাকটেস্টার: একাধিক স্ট্র্যাটেজি একসাথে + কোরিলেশন ম্যাট্রিক্স
# =====================================================================
def portfolio_run(D, payload, progress=None):
    items = payload.get("items") or []
    if len(items) < 2:
        raise ValueError("পোর্টফোলিওতে কমপক্ষে ২টি স্ট্র্যাটেজি দিন")
    cap = float(payload.get("capital") or 0)
    d_from, d_to = payload.get("from") or "", payload.get("to") or ""
    runs = []
    for k, it in enumerate(items):
        w = float(it.get("weight") or 1.0)
        if it.get("id") and not it.get("settings"):
            it = dict(it, settings=vault_backend().get(it["id"])["settings"])
        raw = copy.deepcopy(it["settings"])
        if d_from:
            raw.setdefault("general", {})["from"] = d_from
        if d_to:
            raw.setdefault("general", {})["to"] = d_to
        if it.get("type") == "sell":
            r = sell_backtest(D, raw)
        else:
            r = backtest(D, raw, light="trades")
        trs = r["trades"]
        runs.append({"name": str(it.get("name") or "S%d" % (k + 1)), "w": w, "trades": trs,
                     "cap": float((raw.get("general") or {}).get("capital") or 100000)})
        if progress:
            progress((k + 1) / (len(items) + 0.3))
    if cap <= 0:
        cap = sum(r["cap"] for r in runs)
    days = sorted({t["date"] for r in runs for t in r["trades"]})
    if len(days) < 5:
        raise ValueError("যৌথ ট্রেডিং-দিন খুব কম (%d)। তারিখ-সীমা বাড়ান।" % len(days))
    idx = {d: i for i, d in enumerate(days)}
    M = np.zeros((len(runs), len(days)))
    merged = []
    for a, r in enumerate(runs):
        for t in r["trades"]:
            M[a, idx[t["date"]]] += t["net"] * r["w"]
            u = dict(t)
            u["net"] = t["net"] * r["w"]
            u["gross"] = t.get("gross", t["net"]) * r["w"]
            u["costs"] = t.get("costs", 0.0) * r["w"]
            u["strat"] = r["name"]
            merged.append(u)
    merged.sort(key=lambda t: (t["date"], t.get("in", "")))
    comb = M.sum(axis=0)

    def dd_of(x):
        e = np.cumsum(x)
        return float((e - np.maximum.accumulate(np.r_[0.0, e])[1:]).min())

    def sh(x):
        sd = x.std(ddof=1) if len(x) > 1 else 0.0
        return float(x.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0
    rows = []
    for a, r in enumerate(runs):
        x = M[a]
        yrs = max(len(days) / 252.0, 1e-9)
        dd = dd_of(x)
        rows.append({"name": r["name"], "w": r["w"], "n": len(r["trades"]), "net": float(x.sum()), "dd": dd, "sharpe": sh(x),
                     "calmar": float(x.sum() / yrs / abs(dd)) if dd < 0 else 0.0})
    # কোরিলেশন (দৈনিক P&L)
    C = np.corrcoef(M) if M.shape[0] > 1 else np.ones((1, 1))
    C = np.nan_to_num(C, nan=0.0)
    yrs = max(len(days) / 252.0, 1e-9)
    cdd = dd_of(comb)
    st = calc_stats(merged, cap)
    sum_dd = float(sum(r["dd"] for r in rows))
    out = {"days": days, "names": [r["name"] for r in runs], "rows": rows, "corr": [[round(float(v), 3) for v in row] for row in C],
           "equity": [round(float(v), 2) for v in np.cumsum(comb)],
           "series": [[round(float(v), 2) for v in np.cumsum(M[a])] for a in range(len(runs))],
           "combined": {"n": st["n"], "net": st["net"], "win": st["win"], "pf": st["pf"], "dd": cdd, "sharpe": sh(comb),
                        "calmar": float(comb.sum() / yrs / abs(cdd)) if cdd < 0 else 0.0, "sum_dd": sum_dd,
                        "dd_benefit_pct": float(100 * (1 - cdd / sum_dd)) if sum_dd < 0 else 0.0, "cap": cap},
           "note": "ওজন = লট-গুণক ধরে নেট রৈখিকভাবে বাড়ানো (আনুমানিক)। কোরিলেশন দৈনিক P&L-এর পিয়ার্সন।"}
    return out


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

    def daily(self, sym, rng="1y"):
        t = _http("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=1d" % (_ysym(sym), rng))
        j = json.loads(t)["chart"]["result"][0]
        q = j["indicators"]["quote"][0]
        rows = []
        for i, ts in enumerate(j["timestamp"]):
            if q["close"][i] is None or q["open"][i] is None:
                continue
            rows.append((int(ts) + 19800, q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i] or 0))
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

    def daily(self, sym, rng="1y"):
        seed = sum(ord(c) * (i + 3) for i, c in enumerate(sym)) % 100000
        rs = np.random.RandomState(seed)
        n = 260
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


def md_get(kind, key, fn_name, *args):
    """ক্যাশসহ আনা; পছন্দের উৎস ব্যর্থ হলে DEMO তে নামে — (value, demo_flag, err)"""
    ck = (kind, key, MD_SRC["pref"])
    now = time.time()
    with MD_LOCK:
        c = MD_CACHE.get(ck)
        if c and now - c[0] < MD_TTL.get(kind, 600):
            return c[1], c[2], c[3]
    src = MDATA[MD_SRC["pref"]]
    err = None
    try:
        ft = MD_SRC.setdefault("fail_ts", {}).get(kind, 0)
        if now - ft < 90 and not src.demo:      # সার্কিট-ব্রেকার: সাম্প্রতিক ব্যর্থতার পর ৯০ সেকেন্ড সরাসরি DEMO
            raise RuntimeError(MD_SRC["fail"].get(kind, "উৎস সাময়িক বন্ধ"))
        val = getattr(src, fn_name)(*args)
        demo = bool(src.demo)
    except Exception as e:
        err = "%s: %s" % (src.name, str(e)[:120])
        MD_SRC["fail"][kind] = err
        if now - MD_SRC["fail_ts"].get(kind, 0) >= 90:
            MD_SRC["fail_ts"][kind] = now
        val = getattr(MDATA["demo"], fn_name)(*args)
        demo = True
    with MD_LOCK:
        MD_CACHE[ck] = (now, val, demo, err)
        if len(MD_CACHE) > 600:
            MD_CACHE.pop(next(iter(MD_CACHE)))
    return val, demo, err


def md_daily(sym):
    return md_get("daily", sym, "daily", sym)


def md_daily_many(syms, workers=6):
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda s: md_daily(s), syms))
    return dict(zip(syms, res))


def mdata_status():
    return {"pref": MD_SRC["pref"], "sources": list(MDATA), "last_errors": MD_SRC["fail"]}
# ============================================================
# স্ক্যানার + ইন্ডিকেটর + ডায়াগনসিস (শুধু numpy/pandas; কোনো look-ahead নেই — সব মান বন্ধ বারের)
# ============================================================
def _ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def macd_calc(c, f=12, s=26, g=9):
    m = _ema(c, f) - _ema(c, s)
    sg = pd.Series(m).ewm(span=g, adjust=False, min_periods=g).mean().to_numpy()
    return m, sg, m - sg


def bb_calc(c, n=20, k=2.0):
    s = pd.Series(c)
    mid = s.rolling(n).mean()
    sd = s.rolling(n).std(ddof=0)
    return (mid + k * sd).to_numpy(), mid.to_numpy(), (mid - k * sd).to_numpy()


def _arr(rows):
    a = np.array(rows, dtype=float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]


def _last(a):
    v = a[-1]
    return None if v != v else float(v)


def analyze_rows(rows):
    t, o, h, l, c, v = _arr(rows)
    e20, e50 = _ema(c, 20), _ema(c, 50)
    rsi = rsi_calc(c, 14)
    m, sg, hist = macd_calc(c)
    adx = dmi_calc(h, l, c, 14, 14)[0]
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": v, "e20": e20, "e50": e50, "rsi": rsi, "macd": m, "sig": sg, "hist": hist, "adx": adx}


def signal_of(a):
    """BUY: EMA20>EMA50 + RSI>50 + MACD হিস্টোগ্রাম>0 ; SELL: তিনটিই উল্টো ; নইলে NEUTRAL"""
    i = len(a["c"]) - 1
    e20, e50, r, hh = a["e20"][i], a["e50"][i], a["rsi"][i], a["hist"][i]
    if any(x != x for x in (e20, e50, r, hh)):
        return "NA"
    if e20 > e50 and r > 50 and hh > 0:
        return "BUY"
    if e20 < e50 and r < 50 and hh < 0:
        return "SELL"
    return "NEUTRAL"


def scan(p):
    """p: {syms?, sector?, signal?, rsi_min, rsi_max, adx_min, above_ema(0/20/50), q?}"""
    syms = [s for s, sec in UNIVERSE if (not p.get("sector") or p["sector"] == "All" or sec == p["sector"])]
    data = md_daily_many(syms)
    rows, demo, errs = [], False, []
    for s in syms:
        rr, dm, er = data[s]
        demo = demo or dm
        if er:
            errs.append(er)
        if len(rr) < 60:
            continue
        a = analyze_rows(rr)
        c = a["c"]
        sg = signal_of(a)
        adx = a["adx"]
        row = {"sym": s, "sector": SECTOR_OF.get(s, "—"), "ltp": float(c[-1]), "chg": float(c[-1] - c[-2]), "pct": float((c[-1] / c[-2] - 1) * 100),
               "vol": float(a["v"][-1]), "vol_ratio": (float(a["v"][-1] / a["v"][-21:-1].mean()) if a["v"][-21:-1].mean() else None), "rsi": _last(a["rsi"]), "macd_h": _last(a["hist"]), "adx": _last(adx) if adx is not None else None,
               "ema20": _last(a["e20"]), "ema50": _last(a["e50"]), "signal": sg, "trend": "UP" if (a["e20"][-1] > a["e50"][-1]) else "DOWN",
               "spark": [round(float(x), 2) for x in c[-30:]]}
        rows.append(row)

    def ok(r):
        if p.get("signal") and p["signal"] != "ALL" and r["signal"] != p["signal"]:
            return False
        if p.get("q") and p["q"].upper() not in r["sym"]:
            return False
        if r["rsi"] is not None:
            if p.get("rsi_min") not in (None, "") and r["rsi"] < float(p["rsi_min"]):
                return False
            if p.get("rsi_max") not in (None, "") and r["rsi"] > float(p["rsi_max"]):
                return False
        if p.get("adx_min") not in (None, "") and (r["adx"] is None or r["adx"] < float(p["adx_min"])):
            return False
        ae = int(p.get("above_ema") or 0)
        if ae and (r.get("ema%d" % ae) is None or r["ltp"] <= r["ema%d" % ae]):
            return False
        return True
    res = [r for r in rows if ok(r)]
    sec = {}
    for r in rows:
        sec.setdefault(r["sector"], []).append(r["pct"])
    srt = sorted(rows, key=lambda r: r["pct"])
    nb = sum(1 for r in rows if r["signal"] == "BUY")
    ns = sum(1 for r in rows if r["signal"] == "SELL")
    return {"rows": res, "total": len(rows), "demo": demo, "errors": errs[:3],
            "sectors": [{"name": k, "pct": float(np.mean(v)), "n": len(v)} for k, v in sorted(sec.items(), key=lambda kv: -np.mean(kv[1]))],
            "gainers": srt[::-1][:5], "losers": srt[:5], "breadth": {"adv": sum(1 for r in rows if r["pct"] > 0), "dec": sum(1 for r in rows if r["pct"] < 0), "buy": nb, "sell": ns},
            "insight": scan_insight(rows, nb, ns)}


def scan_insight(rows, nb, ns):
    if not rows:
        return []
    n = len(rows)
    out = []
    up = sum(1 for r in rows if r["pct"] > 0)
    out.append("%d/%d স্টকে আজ বাড়তি (%.0f%%)" % (up, n, up * 100.0 / n))
    out.append("BUY সিগন্যাল %d টি, SELL %d টি (EMA20/50 + RSI + MACD)" % (nb, ns))
    ob = [r["sym"] for r in rows if r["rsi"] is not None and r["rsi"] > 70]
    os_ = [r["sym"] for r in rows if r["rsi"] is not None and r["rsi"] < 30]
    if ob:
        out.append("RSI>70 (ওভারবট): " + ", ".join(ob[:6]))
    if os_:
        out.append("RSI<30 (ওভারসোল্ড): " + ", ".join(os_[:6]))
    return out


DIAG_T = {
    "bn": {"say": "এটি কী বলছে", "good": "ভালো সংকেত", "bad": "খারাপ সংকেত"},
    "en": {"say": "What it says", "good": "Good signals", "bad": "Bad signals"},
    "hi": {"say": "यह क्या कहता है", "good": "अच्छे संकेत", "bad": "बुरे संकेत"},
}


def diagnose(a, lang="bn"):
    """নিয়ম-ভিত্তিক ব্যাখ্যা (LLM নয়) — প্রতিটি লাইনের পেছনে গণনা-করা মান আছে"""
    i = len(a["c"]) - 1
    c, e20, e50, r, hh, ad = a["c"][i], a["e20"][i], a["e50"][i], a["rsi"][i], a["hist"][i], (a["adx"][i] if a["adx"] is not None else float("nan"))
    L = {
        "bn": {"up": "ট্রেন্ড ঊর্ধ্বমুখী: EMA20 > EMA50", "dn": "ট্রেন্ড নিম্নমুখী: EMA20 < EMA50", "pa": "দাম EMA20 এর %s", "ab": "উপরে", "be": "নিচে",
               "rs_hi": "RSI %.0f — ওভারবট এলাকা, পুলব্যাকের ঝুঁকি", "rs_lo": "RSI %.0f — ওভারসোল্ড, বাউন্সের সম্ভাবনা", "rs_mid": "RSI %.0f — স্বাভাবিক এলাকা",
               "mc_up": "MACD হিস্টোগ্রাম ধনাত্মক — মোমেন্টাম বুলিশ", "mc_dn": "MACD হিস্টোগ্রাম ঋণাত্মক — মোমেন্টাম বেয়ারিশ",
               "ad_hi": "ADX %.0f — ট্রেন্ড শক্তিশালী", "ad_lo": "ADX %.0f — ট্রেন্ড দুর্বল/সাইডওয়েজ"},
        "en": {"up": "Uptrend: EMA20 above EMA50", "dn": "Downtrend: EMA20 below EMA50", "pa": "Price %s EMA20", "ab": "above", "be": "below",
               "rs_hi": "RSI %.0f — overbought, pullback risk", "rs_lo": "RSI %.0f — oversold, bounce possible", "rs_mid": "RSI %.0f — neutral zone",
               "mc_up": "MACD histogram positive — bullish momentum", "mc_dn": "MACD histogram negative — bearish momentum",
               "ad_hi": "ADX %.0f — strong trend", "ad_lo": "ADX %.0f — weak / sideways"},
        "hi": {"up": "ट्रेंड ऊपर: EMA20 > EMA50", "dn": "ट्रेंड नीचे: EMA20 < EMA50", "pa": "कीमत EMA20 से %s", "ab": "ऊपर", "be": "नीचे",
               "rs_hi": "RSI %.0f — ओवरबॉट, गिरावट का जोखिम", "rs_lo": "RSI %.0f — ओवरसोल्ड, उछाल संभव", "rs_mid": "RSI %.0f — सामान्य क्षेत्र",
               "mc_up": "MACD हिस्टोग्राम सकारात्मक — बुलिश", "mc_dn": "MACD हिस्टोग्राम नकारात्मक — बेयरिश",
               "ad_hi": "ADX %.0f — मजबूत ट्रेंड", "ad_lo": "ADX %.0f — कमजोर/साइडवेज"},
    }[lang if lang in DIAG_T else "bn"]
    good, bad, say = [], [], []
    if e20 == e20 and e50 == e50:
        (good if e20 > e50 else bad).append(L["up"] if e20 > e50 else L["dn"])
    if e20 == e20:
        (good if c > e20 else bad).append(L["pa"] % (L["ab"] if c > e20 else L["be"]))
    if r == r:
        if r > 70:
            bad.append(L["rs_hi"] % r)
        elif r < 30:
            good.append(L["rs_lo"] % r)
        else:
            say.append(L["rs_mid"] % r)
    if hh == hh:
        (good if hh > 0 else bad).append(L["mc_up"] if hh > 0 else L["mc_dn"])
    if ad == ad:
        say.append((L["ad_hi"] if ad >= 25 else L["ad_lo"]) % ad)
    sg = signal_of(a)
    return {"labels": DIAG_T.get(lang, DIAG_T["bn"]), "signal": sg, "say": say, "good": good, "bad": bad}


def mkt_chart_data(sym, lang="bn", last=160):
    rr, demo, err = md_daily(sym)
    a = analyze_rows(rr)
    bu, bm, bl = bb_calc(a["c"])
    n = len(a["c"])
    s0 = max(0, n - last)
    sl = lambda x: [None if v != v else round(float(v), 4) for v in x[s0:]]
    sma50 = pd.Series(a["c"]).rolling(50).mean().to_numpy()
    candles = [{"t": int(a["t"][i]), "o": float(a["o"][i]), "h": float(a["h"][i]), "l": float(a["l"][i]), "c": float(a["c"][i]), "v": float(a["v"][i])} for i in range(s0, n)]
    return {"sym": sym, "demo": demo, "error": err, "candles": candles,
            "ind": {"ema20": sl(a["e20"]), "ema50": sl(a["e50"]), "sma50": sl(sma50), "bb_u": sl(bu), "bb_l": sl(bl), "rsi": sl(a["rsi"]),
                    "macd": sl(a["macd"]), "sig": sl(a["sig"]), "hist": sl(a["hist"]), "adx": sl(a["adx"]) if a["adx"] is not None else []},
            "diag": diagnose(a, lang), "sector": SECTOR_OF.get(sym, "—"), "smc": smc_zones(a), "stats": stock_stats(a)}


def smc_zones(a, keep=3):
    """FVG (3-কান্ডেল ইমব্যালান্স, অপূর্ণ) + সুইং সাপোর্ট/রেজিস্ট্যান্স (৫-বার পিভট) — শুধু বন্ধ বার"""
    h, l, c, n = a["h"], a["l"], a["c"], len(a["c"])
    fv = []
    for i in range(2, n):
        if l[i] > h[i - 2]:
            lo_, hi_, d = h[i - 2], l[i], "bull"
        elif h[i] < l[i - 2]:
            lo_, hi_, d = h[i], l[i - 2], "bear"
        else:
            continue
        if (c[i + 1:] < lo_).any() if d == "bull" else (c[i + 1:] > hi_).any():     # মিটিগেটেড (পূরণ)
            continue
        fv.append({"dir": d, "lo": float(lo_), "hi": float(hi_), "t": int(a["t"][i])})
    sw_h, sw_l = [], []
    for i in range(5, n - 5):
        if h[i] == h[i - 5:i + 6].max():
            sw_h.append({"p": float(h[i]), "t": int(a["t"][i])})
        if l[i] == l[i - 5:i + 6].min():
            sw_l.append({"p": float(l[i]), "t": int(a["t"][i])})
    px = float(c[-1])
    res = sorted([x for x in sw_h if x["p"] > px], key=lambda x: x["p"])[:3]
    sup = sorted([x for x in sw_l if x["p"] < px], key=lambda x: -x["p"])[:3]
    return {"fvg": fv[-keep * 2:], "resistance": res, "support": sup}


def stock_stats(a):
    c, h, l, v = a["c"], a["h"], a["l"], a["v"]
    n = len(c)
    ret = lambda k: float((c[-1] / c[-1 - k] - 1) * 100) if n > k else None
    atr = float(tr_calc(h, l, c)[-14:].mean())
    return {"ltp": float(c[-1]), "hi52": float(h[-250:].max()), "lo52": float(l[-250:].min()), "atr": atr, "atr_pct": atr / float(c[-1]) * 100, "avg_vol": float(v[-20:].mean()),
            "vol_ratio": float(v[-1] / v[-21:-1].mean()) if v[-21:-1].mean() else None, "r1w": ret(5), "r1m": ret(21), "r3m": ret(63), "r6m": ret(126),
            "vol_ann": float(np.std(np.diff(c[-120:]) / c[-120:-1]) * np.sqrt(252) * 100)}
# ============================================================
# মার্কেট API: Intelligence / Fundamental / Portfolio Analytics / Screen AI + /api/mkt/* ডিসপ্যাচ
# ============================================================
def mkt_global():
    out, demo = [], False
    def one(x):
        try:
            rr, dm, er = md_daily(x[0])
            c = [r[4] for r in rr]
            return {"sym": x[0], "name": x[1], "ltp": c[-1], "pct": (c[-1] / c[-2] - 1) * 100, "spark": [round(v, 2) for v in c[-30:]], "demo": dm}
        except Exception as e:
            return {"sym": x[0], "name": x[1], "ltp": None, "pct": 0, "spark": [], "demo": True}
    with ThreadPoolExecutor(5) as ex:
        out = list(ex.map(one, GLOBAL_IDX))
    demo = any(o["demo"] for o in out)
    return {"items": out, "demo": demo}


def mkt_news(q):
    v, demo, err = md_get("news", q or "Indian stock market", "news", q or "Indian stock market")
    return {"items": v, "demo": demo, "error": err}


def mkt_fund(sym):
    v, demo, err = md_get("info", sym, "quote_info", sym)
    return {"sym": sym, "info": v, "demo": demo, "error": err}


def mkt_portfolio_analytics(uid):
    """হোল্ডিং × ডেইলি ক্লোজ → মূল্য, P&L, অ্যালোকেশন; ইকুইটি-কার্ভ = বর্তমান পজিশন ধরে পেছনের ১ বছর (আনুমানিক, লেবেলসহ)"""
    hs = [h for h in STORE.list_holdings(uid) if (h.get("status") or "OPEN") == "OPEN" and (h.get("qty") or 0) > 0]
    if not hs:
        return {"empty": True}
    syms = sorted({h["symbol"] for h in hs})
    data = md_daily_many(syms)
    demo = any(data[s][1] for s in syms)
    rows, tot_v, tot_c, sec = [], 0.0, 0.0, {}
    series = None
    for h in hs:
        rr = data[h["symbol"]][0]
        c = np.array([r[4] for r in rr], dtype=float)
        ltp = float(c[-1])
        val, cost = ltp * h["qty"], h["avg_price"] * h["qty"]
        tot_v += val
        tot_c += cost
        sc = SECTOR_OF.get(h["symbol"], "Other")
        sec[sc] = sec.get(sc, 0) + val
        rows.append({"sym": h["symbol"], "qty": h["qty"], "avg": h["avg_price"], "ltp": ltp, "value": val, "pnl": val - cost, "pnl_pct": (val / cost - 1) * 100 if cost else 0,
                     "day_pct": float((c[-1] / c[-2] - 1) * 100), "sector": sc, "target": h.get("target"), "sl": h.get("sl")})
        s = c[-250:] * h["qty"]
        series = s if series is None else (series[-len(s):] + s[-len(series):] if len(s) != len(series) else series + s)
    n = min(len(series), 250)
    series = np.asarray(series[-n:], dtype=float)
    ret = np.diff(series) / series[:-1]
    cagr = (series[-1] / series[0]) ** (252.0 / max(len(series) - 1, 1)) - 1 if series[0] > 0 else 0
    sharpe = float(ret.mean() / ret.std() * np.sqrt(252)) if ret.std() > 0 else 0
    pk = np.maximum.accumulate(series)
    dd = float(((series - pk) / pk).min() * 100)
    day = sum(r["value"] * r["day_pct"] / (100 + r["day_pct"]) for r in rows)
    bench = None
    try:
        br, bdm, _be = md_daily("^NSEI")
        bc = np.array([r[4] for r in br], dtype=float)[-n:]
        if len(bc) == n:
            bret = np.diff(bc) / bc[:-1]
            var = float(np.var(bret))
            beta = float(np.cov(ret, bret)[0, 1] / var) if var > 0 else 0.0
            alpha = float((ret.mean() - beta * bret.mean()) * 252 * 100)
            bench = {"curve": [round(float(x / bc[0] * series[0]), 2) for x in bc[::max(1, len(bc) // 120)]], "ret_pct": float((bc[-1] / bc[0] - 1) * 100), "beta": beta, "alpha": alpha, "demo": bool(bdm),
                     "corr": float(np.corrcoef(ret, bret)[0, 1])}
    except Exception:
        bench = None
    for r in rows:
        r["weight"] = r["value"] / tot_v * 100
    return {"demo": demo, "value": tot_v, "cost": tot_c, "pnl": tot_v - tot_c, "pnl_pct": (tot_v / tot_c - 1) * 100 if tot_c else 0, "day": day,
            "cagr": cagr * 100, "sharpe": sharpe, "maxdd": dd, "win_days": float((ret > 0).mean() * 100),
            "holdings": sorted(rows, key=lambda r: -r["value"]), "alloc": [{"name": k, "value": v, "pct": v / tot_v * 100} for k, v in sorted(sec.items(), key=lambda kv: -kv[1])],
            "curve": [round(float(x), 2) for x in series[::max(1, len(series) // 120)]],
            "bench": bench, "vol_ann": float(ret.std() * np.sqrt(252) * 100), "total_ret_1y": float((series[-1] / series[0] - 1) * 100), "curve_note": "বর্তমান হোল্ডিং পেছনের ১ বছরে ধরে রাখলে কেমন হতো (আনুমানিক; আসল ট্রেড-ইতিহাস নয়)"}


def mkt_ai(b, key):
    """Screen AI — গণনা-করা ডেটা প্রসঙ্গ হিসেবে দিয়ে LLM; Key না থাকলে নিয়ম-ভিত্তিক উত্তর"""
    mode, q, sym, lang = b.get("mode") or "ask", str(b.get("q") or "")[:600], (b.get("sym") or "").upper(), b.get("lang") or "bn"
    ctx = []
    if sym:
        cd = mkt_chart_data(sym, lang)
        d = cd["diag"]
        ctx.append("%s সিগন্যাল=%s | বলছে: %s | ভালো: %s | খারাপ: %s" % (sym, d["signal"], "; ".join(d["say"]), "; ".join(d["good"]), "; ".join(d["bad"])))
    else:
        sc = scan({})
        ctx.append("বাজার: " + " | ".join(sc["insight"]))
        ctx.append("টপ গেইনার: " + ", ".join("%s %+.1f%%" % (r["sym"], r["pct"]) for r in sc["gainers"]))
        ctx.append("টপ লুজার: " + ", ".join("%s %+.1f%%" % (r["sym"], r["pct"]) for r in sc["losers"]))
    role = {"ask": "প্রশ্নের উত্তর দাও", "chart": "চার্টটি ব্যাখ্যা করো", "ideas": "২-৩টি ট্রেডিং আইডিয়া দাও (এন্ট্রি/স্টপ/লক্ষ্য শর্তসহ)", "doctor": "স্ট্র্যাটেজির দুর্বলতা খুঁজে সংশোধন প্রস্তাব করো"}.get(mode, "উত্তর দাও")
    if mode == "doctor" and LAST_RUN_SUMMARY.get("txt"):
        ctx.append("শেষ ব্যাকটেস্ট: " + LAST_RUN_SUMMARY["txt"])
    if not key:
        return {"text": "(Key নেই — নিয়ম-ভিত্তিক সারাংশ)\n" + "\n".join(ctx), "rule_based": True}
    sys_ = "তুমি বাংলায় সংক্ষিপ্ত মার্কেট অ্যানালিস্ট। শুধু দেওয়া ডেটা ব্যবহার করো, সংখ্যা বানাবে না, এটি বিনিয়োগ পরামর্শ নয় — কাজ: " + role
    return {"text": llm_call(sys_, "ডেটা:\n" + "\n".join(ctx) + "\n\nব্যবহারকারী: " + q, key, 900), "rule_based": False}


LAST_RUN_SUMMARY = {"txt": ""}


def mkt_api(path, b, uid):
    if path == "scan":
        return scan(b)
    if path == "chart":
        return mkt_chart_data((b.get("sym") or "RELIANCE").upper(), b.get("lang") or "bn")
    if path == "global":
        return mkt_global()
    if path == "news":
        return mkt_news(b.get("q"))
    if path == "fund":
        return mkt_fund((b.get("sym") or "RELIANCE").upper())
    if path == "portfolio":
        return mkt_portfolio_analytics(uid)
    if path == "source":
        if b.get("pref"):
            md_set_pref(b["pref"])
            MD_CACHE.clear()
        return mdata_status()
    if path == "universe":
        return {"items": [{"sym": s, "sector": c} for s, c in UNIVERSE], "sectors": sorted(set(c for _, c in UNIVERSE))}
    if path == "ai":
        key = llm_key(b.get("key"))
        LLM_OPTS["model"] = (b.get("model") or "").strip() or profile_model(key)
        return mkt_ai(b, key)
    raise ValueError("অজানা API: mkt/" + path)
# ============================================================
# Alerts Center ইঞ্জিন: নিয়ম (rules) + ইভেন্ট-লগ (SQLite: gb_alerts.db) + ব্যাকগ্রাউন্ড মূল্যায়ক
# * DEMO ডেটায় কখনো ট্রিগার হয় না (নকল দামে অ্যালার্ট বিপজ্জনক) — নিয়ম "paused_demo" দেখায়
# * শর্ত ঠিক false→true হওয়ার মুহূর্তে একবার ফায়ার করে (কুলডাউনসহ), 'once' হলে ফায়ারের পর বন্ধ
# ============================================================
import sqlite3 as _sq3

ALERTS = {"db": None, "lock": threading.Lock(), "thread": None, "last_run": None, "last_err": None}
ALERT_KINDS = {
    "price": "দাম", "ema_cross": "EMA ক্রসওভার", "rsi": "RSI", "macd": "MACD ক্রস", "breakout": "ব্রেকআউট/ব্রেকডাউন",
    "volume": "ভলিউম স্পাইক", "portfolio": "পোর্টফোলিও", "sl_target": "স্টপ-লস / টার্গেট", "algo": "অ্যালগো", "data": "ডেটা সংযোগ", "system": "সিস্টেম"}
_RULE_KINDS = ("price", "ema_cross", "rsi", "macd", "breakout", "volume", "portfolio", "sl_target")


def init_alerts(app_dir):
    os.makedirs(app_dir, exist_ok=True)
    p = os.path.join(app_dir, "gb_alerts.db")
    db = _sq3.connect(p, check_same_thread=False, timeout=15)
    db.row_factory = _sq3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS alert_rules(id TEXT PRIMARY KEY, user_id TEXT, name TEXT, kind TEXT, symbol TEXT, tf TEXT, cond TEXT, severity TEXT,
        enabled INTEGER, notify INTEGER, once INTEGER, created TEXT, last_fired TEXT, state TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS alert_events(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, rule_id TEXT, ts TEXT, kind TEXT, severity TEXT, title TEXT, body TEXT, read INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS ix_ev ON alert_events(user_id, ts);
    """)
    db.commit()
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass
    ALERTS["db"] = db
    if ALERTS["thread"] is None:
        t = threading.Thread(target=_alert_loop, daemon=True)
        ALERTS["thread"] = t
        t.start()


def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def log_event(uid, kind, severity, title, body="", rule_id=""):
    if not ALERTS["db"]:
        return
    with ALERTS["lock"]:
        ALERTS["db"].execute("INSERT INTO alert_events(user_id,rule_id,ts,kind,severity,title,body,read) VALUES(?,?,?,?,?,?,?,0)", (uid, rule_id, _now(), kind, severity, title, body))
        ALERTS["db"].execute("DELETE FROM alert_events WHERE user_id=? AND id NOT IN (SELECT id FROM alert_events WHERE user_id=? ORDER BY id DESC LIMIT 1000)", (uid, uid))
        ALERTS["db"].commit()


def _rows(q, a=()):
    with ALERTS["lock"]:
        return [dict(r) for r in ALERTS["db"].execute(q, a)]


def _weekly(rows):
    out, cur = [], None
    for r in rows:
        wk = dt.datetime.fromtimestamp(r[0], dt.timezone.utc).isocalendar()[:2]
        if cur is None or cur[0] != wk:
            if cur:
                out.append(cur[1])
            cur = [wk, list(r)]
        else:
            b = cur[1]
            b[2] = max(b[2], r[2]); b[3] = min(b[3], r[3]); b[4] = r[4]; b[5] += r[5]
    if cur:
        out.append(cur[1])
    return out


def _cmp(op, a, b):
    return a > b if op == ">" else a < b if op == "<" else a >= b if op == ">=" else a <= b


def eval_rule(rule, uid):
    """→ (state: True/False/None, msg, demo). state=None = मूल्यায়ন সম্ভব নয়"""
    k, c, sym = rule["kind"], rule["cond"], rule.get("symbol") or ""
    if k == "portfolio":
        pa = mkt_portfolio_analytics(uid)
        if pa.get("empty"):
            return None, "হোল্ডিং নেই", False
        v = pa["pnl_pct"] if c.get("metric", "pnl_pct") == "pnl_pct" else (pa["day"] / pa["value"] * 100 if pa["value"] else 0)
        return _cmp(c.get("op", "<"), v, float(c.get("value", 0))), "পোর্টফোলিও %s = %.2f%%" % ("P&L" if c.get("metric", "pnl_pct") == "pnl_pct" else "আজকের পরিবর্তন", v), pa["demo"]
    if k == "sl_target":
        hs = [h_ for h_ in STORE.list_holdings(uid) if (h_.get("status") or "OPEN") == "OPEN" and (not sym or h_["symbol"] == sym)]
        for h_ in hs:
            rr, dm, _e = md_daily(h_["symbol"])
            ltp = rr[-1][4]
            if h_.get("sl") and ltp <= h_["sl"]:
                return True, "%s স্টপ-লস ছুঁয়েছে: %.2f ≤ %.2f" % (h_["symbol"], ltp, h_["sl"]), dm
            if h_.get("target") and ltp >= h_["target"]:
                return True, "%s টার্গেট ছুঁয়েছে: %.2f ≥ %.2f" % (h_["symbol"], ltp, h_["target"]), dm
        return False, "SL/টার্গেট ছোঁয়নি", False
    rr, demo, _e = md_daily(sym)
    if rule.get("tf") == "W":
        rr = _weekly(rr)
    t, o, h, l, cl, v = _arr(rr)
    if len(cl) < (30 if rule.get("tf") == "W" else 60):
        return None, "ডেটা কম", demo
    if k == "price":
        return _cmp(c.get("op", ">"), cl[-1], float(c["value"])), "%s = %.2f (%s %s)" % (sym, cl[-1], c.get("op", ">"), c["value"]), demo
    if k == "rsi":
        r = rsi_calc(cl, int(c.get("n", 14)))[-1]
        return _cmp(c.get("op", ">"), r, float(c["value"])), "%s RSI = %.1f" % (sym, r), demo
    if k == "ema_cross":
        f, s_ = _ema(cl, int(c.get("fast", 20))), _ema(cl, int(c.get("slow", 50)))
        up = f[-2] <= s_[-2] and f[-1] > s_[-1]
        dn = f[-2] >= s_[-2] and f[-1] < s_[-1]
        d = c.get("dir", "up")
        return (up if d == "up" else dn), "%s EMA%s/%s %s-ক্রস" % (sym, c.get("fast", 20), c.get("slow", 50), "ঊর্ধ্বমুখী" if d == "up" else "নিম্নমুখী"), demo
    if k == "macd":
        m, sg, _h = macd_calc(cl)
        up = m[-2] <= sg[-2] and m[-1] > sg[-1]
        dn = m[-2] >= sg[-2] and m[-1] < sg[-1]
        d = c.get("dir", "bull")
        return (up if d == "bull" else dn), "%s MACD %s ক্রস" % (sym, "বুলিশ" if d == "bull" else "বেয়ারিশ"), demo
    if k == "breakout":
        n = int(c.get("lookback", 20))
        hi, lo = h[-n - 1:-1].max(), l[-n - 1:-1].min()
        d = c.get("dir", "up")
        return (cl[-1] > hi if d == "up" else cl[-1] < lo), "%s %d-দিনের %s %s" % (sym, n, "হাই" if d == "up" else "লো", "ভেঙেছে" if True else ""), demo
    if k == "volume":
        avg = v[-21:-1].mean()
        return (avg > 0 and v[-1] > float(c.get("mult", 2)) * avg), "%s ভলিউম %.1f× গড়" % (sym, v[-1] / avg if avg else 0), demo
    return None, "অজানা ধরন", demo


def run_rules(uid=None):
    """সব চালু নিয়ম মূল্যায়ন; ফায়ার হলে ইভেন্ট + (ঐচ্ছিক) Telegram/WhatsApp"""
    q = "SELECT * FROM alert_rules WHERE enabled=1" + (" AND user_id=?" if uid else "")
    res = []
    for r in _rows(q, (uid,) if uid else ()):
        r["cond"] = json.loads(r["cond"] or "{}")
        try:
            st, msg, demo = eval_rule(r, r["user_id"])
        except Exception as e:
            st, msg, demo = None, "ত্রুটি: %s" % str(e)[:80], False
        status = "paused_demo" if demo else ("error" if st is None else "watching")
        fire = False
        if not demo and st is not None:
            prev = r.get("state") == "1"
            fire = bool(st) and not prev
        with ALERTS["lock"]:
            ALERTS["db"].execute("UPDATE alert_rules SET state=?, status=? WHERE id=?", (("1" if (st and not demo) else "0"), status, r["id"]))
            ALERTS["db"].commit()
        if fire:
            title = "%s — %s" % (r["name"] or ALERT_KINDS.get(r["kind"], r["kind"]), msg)
            log_event(r["user_id"], r["kind"], r["severity"], title, "শর্ত পূর্ণ হয়েছে (দৈনিক ডেটা)", r["id"])
            with ALERTS["lock"]:
                ALERTS["db"].execute("UPDATE alert_rules SET last_fired=?, enabled=? WHERE id=?", (_now(), 0 if r["once"] else 1, r["id"]))
                ALERTS["db"].commit()
            if r["notify"]:
                try:
                    send_alert(r["user_id"], "alert_rule", "🔔 " + title)
                except Exception:
                    pass
        res.append({"id": r["id"], "status": status, "state": st, "msg": msg, "fired": fire})
    ALERTS["last_run"] = _now()
    return res


def _alert_loop():
    time.sleep(20)
    while True:
        try:
            run_rules()
            for r_ in _q_pm_users():
                pm_tick(r_)
        except Exception as e:
            ALERTS["last_err"] = str(e)[:150]
        time.sleep(120)


def alerts_api(path, b, uid):
    if not ALERTS["db"]:
        raise ValueError("অ্যালার্ট স্টোর চালু নেই")
    if path == "rules":
        rs = _rows("SELECT * FROM alert_rules WHERE user_id=? ORDER BY created DESC", (uid,))
        for r in rs:
            r["cond"] = json.loads(r["cond"] or "{}")
        return {"items": rs, "kinds": ALERT_KINDS, "last_run": ALERTS["last_run"], "last_err": ALERTS["last_err"], "source": mdata_status()}
    if path == "save":
        k = b.get("kind")
        if k not in _RULE_KINDS:
            raise ValueError("অজানা ধরন")
        sym = str(b.get("symbol", "")).upper().strip()
        if k not in ("portfolio", "sl_target") and sym not in SECTOR_OF:
            raise ValueError("সিম্বল NIFTY-50 ইউনিভার্সে নেই")
        c = b.get("cond") or {}
        if k in ("price", "rsi") and c.get("value") in (None, ""):
            raise ValueError("মান দিন")
        rid = b.get("id") or ("al_" + uuid.uuid4().hex[:8])
        sev = b.get("severity") if b.get("severity") in ("info", "warning", "critical") else "info"
        with ALERTS["lock"]:
            ex = ALERTS["db"].execute("SELECT 1 FROM alert_rules WHERE id=? AND user_id=?", (rid, uid)).fetchone()
            vals = (b.get("name") or "", k, sym, b.get("tf") if b.get("tf") in ("D", "W") else "D", json.dumps(c), sev, 1 if b.get("enabled", True) else 0, 1 if b.get("notify") else 0, 1 if b.get("once") else 0)
            if ex:
                ALERTS["db"].execute("UPDATE alert_rules SET name=?,kind=?,symbol=?,tf=?,cond=?,severity=?,enabled=?,notify=?,once=?,state='0' WHERE id=? AND user_id=?", vals + (rid, uid))
            else:
                ALERTS["db"].execute("INSERT INTO alert_rules VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, uid) + vals + (_now(), "", "0", "new"))
            ALERTS["db"].commit()
        return {"ok": True, "id": rid}
    if path == "delete":
        with ALERTS["lock"]:
            ALERTS["db"].execute("DELETE FROM alert_rules WHERE id=? AND user_id=?", (b.get("id"), uid)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "toggle":
        with ALERTS["lock"]:
            ALERTS["db"].execute("UPDATE alert_rules SET enabled=?, state='0' WHERE id=? AND user_id=?", (1 if b.get("enabled") else 0, b.get("id"), uid)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "events":
        lim = max(1, min(int(b.get("limit") or 50), 500))
        q, a = "SELECT * FROM alert_events WHERE user_id=?", [uid]
        if b.get("kind"):
            q += " AND kind=?"; a.append(b["kind"])
        items = _rows(q + " ORDER BY id DESC LIMIT ?", tuple(a) + (lim,))
        un = _rows("SELECT COUNT(*) n FROM alert_events WHERE user_id=? AND read=0", (uid,))[0]["n"]
        return {"items": items, "unread": un}
    if path == "ack":
        with ALERTS["lock"]:
            ALERTS["db"].execute("UPDATE alert_events SET read=1 WHERE user_id=?", (uid,)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "clear":
        with ALERTS["lock"]:
            ALERTS["db"].execute("DELETE FROM alert_events WHERE user_id=?", (uid,)); ALERTS["db"].commit()
        return {"ok": True}
    if path == "run":
        return {"results": run_rules(uid)}
    raise ValueError("অজানা API: alerts/" + path)


def _q_pm_users():
    try:
        return [r["user_id"] for r in _q_pm("SELECT user_id FROM mp_account")]
    except Exception:
        return []


def _q_pm(q):
    with PM["lock"]:
        return [dict(r) for r in PM["db"].execute(q)]
# ============================================================
# Paper Trading (ম্যানুয়াল ভার্চুয়াল অ্যাকাউন্ট) — সম্পূর্ণ সিমুলেটেড, কোনো ব্রোকার-কল নেই
# * MARKET / LIMIT / SL / SL-M, ইকুইটি (CNC) ও ইন্ট্রাডে (MIS, ২০% মার্জিন, শর্টসহ)
# * দাম: দৈনিক বন্ধ-দাম (Yahoo বিলম্বিত); পরের দিনের বার এলে তার হাই/লো দিয়ে পেন্ডিং অর্ডার/SL/টার্গেট ট্রিগার
# * DEMO দামে ফিল ডিফল্টে বন্ধ — "প্র্যাকটিস মোড" চালু করলে চলে, ট্রেডে demo=1 চিহ্ন থাকে
# ============================================================
PM = {"db": None, "lock": threading.RLock()}
PM_MARGIN = {"CNC": 1.0, "MIS": 0.2}


def init_manual_paper(app_dir):
    db = _sq3.connect(os.path.join(app_dir, "gb_paper.db"), check_same_thread=False, timeout=15)
    db.row_factory = _sq3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS mp_account(user_id TEXT PRIMARY KEY, cash REAL, capital REAL, allow_demo INTEGER DEFAULT 0, created TEXT);
    CREATE TABLE IF NOT EXISTS mp_orders(id TEXT PRIMARY KEY, user_id TEXT, ts TEXT, sym TEXT, side TEXT, otype TEXT, product TEXT, qty INTEGER, price REAL, trigger_p REAL, sl REAL, target REAL,
        status TEXT, fill_price REAL, fill_ts TEXT, note TEXT, demo INTEGER);
    CREATE TABLE IF NOT EXISTS mp_positions(user_id TEXT, sym TEXT, product TEXT, qty INTEGER, avg REAL, sl REAL, target REAL, opened TEXT, demo INTEGER, PRIMARY KEY(user_id,sym,product));
    CREATE TABLE IF NOT EXISTS mp_trades(id TEXT PRIMARY KEY, user_id TEXT, sym TEXT, side TEXT, qty INTEGER, entry REAL, exit_p REAL, entry_ts TEXT, exit_ts TEXT, pnl REAL, charges REAL, reason TEXT,
        product TEXT, note TEXT, tags TEXT, rating INTEGER, demo INTEGER);
    """)
    db.commit()
    PM["db"] = db


def _q(q, a=()):
    with PM["lock"]:
        return [dict(r) for r in PM["db"].execute(q, a)]


def _x(q, a=()):
    with PM["lock"]:
        PM["db"].execute(q, a)
        PM["db"].commit()


def _pm_acct(uid):
    r = _q("SELECT * FROM mp_account WHERE user_id=?", (uid,))
    if r:
        return r[0]
    cap = float(STORE.get_profile_secret(uid)["prefs"].get("default_capital") or 100000)
    _x("INSERT INTO mp_account VALUES(?,?,?,0,?)", (uid, cap, cap, _now()))
    return _pm_acct(uid)


def pm_last(sym):
    rr, demo, err = md_daily(sym)
    b = rr[-1]
    return {"ltp": float(b[4]), "hi": float(b[2]), "lo": float(b[3]), "day": dt.datetime.fromtimestamp(b[0], dt.timezone.utc).date().isoformat(), "demo": demo}


def _charges(uid, turnover):
    p = STORE.get_profile_secret(uid)["prefs"]
    return float(p.get("default_brokerage") or 0) + turnover * float(p.get("default_charges_pct") or 0) / 100.0


def _slip(uid):
    return float(STORE.get_profile_secret(uid)["prefs"].get("default_slip") or 0)


def _margin_used(uid):
    return sum(abs(p["qty"]) * p["avg"] * PM_MARGIN.get(p["product"], 1) for p in _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,)))


def _close_part(uid, pos, qty, px, reason, order_note=""):
    """পজিশনের qty অংশ px-এ বন্ধ → ট্রেড রেকর্ড + ক্যাশ"""
    long = pos["qty"] > 0
    pnl = (px - pos["avg"]) * qty if long else (pos["avg"] - px) * qty
    ch = _charges(uid, qty * px)
    _x("INSERT INTO mp_trades VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("tr_" + uuid.uuid4().hex[:8], uid, pos["sym"], "LONG" if long else "SHORT", qty, pos["avg"], px, pos["opened"], _now(), pnl - ch, ch, reason, pos["product"], order_note, "", 0, pos["demo"]))
    _x("UPDATE mp_account SET cash=cash+? WHERE user_id=?", (pnl - ch, uid))
    nq = pos["qty"] - qty if long else pos["qty"] + qty
    if nq == 0:
        _x("DELETE FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, pos["sym"], pos["product"]))
    else:
        _x("UPDATE mp_positions SET qty=? WHERE user_id=? AND sym=? AND product=?", (nq, uid, pos["sym"], pos["product"]))


def _fill(uid, o, px, demo):
    """অর্ডার px-এ ফিল; নেটিং + মার্জিন-চেক। ব্যর্থ হলে REJECTED"""
    sym, prod, qty = o["sym"], o["product"], int(o["qty"])
    sgn = 1 if o["side"] == "BUY" else -1
    pos = (_q("SELECT * FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, sym, prod)) or [None])[0]
    acct = _pm_acct(uid)
    if pos and (pos["qty"] > 0) != (sgn > 0):
        cq = min(qty, abs(pos["qty"]))
        _close_part(uid, pos, cq, px, "ORDER")
        rest = qty - cq
        if rest <= 0:
            _x("UPDATE mp_orders SET status='FILLED', fill_price=?, fill_ts=? WHERE id=?", (px, _now(), o["id"]))
            return
        qty = rest
        pos = None
    if sgn < 0 and prod == "CNC":
        _x("UPDATE mp_orders SET status='REJECTED', note=? WHERE id=?", ("CNC-তে শর্ট সেল নেই — MIS ব্যবহার করুন", o["id"]))
        return
    need = qty * px * PM_MARGIN.get(prod, 1)
    avail = acct["cash"] - _margin_used(uid)
    if need > avail + 1e-6:
        _x("UPDATE mp_orders SET status='REJECTED', note=? WHERE id=?", ("মার্জিন অপর্যাপ্ত: দরকার %.0f, আছে %.0f" % (need, avail), o["id"]))
        return
    ch = _charges(uid, qty * px)
    _x("UPDATE mp_account SET cash=cash-? WHERE user_id=?", (ch, uid))
    if pos:
        nq = pos["qty"] + sgn * qty
        avg = (abs(pos["qty"]) * pos["avg"] + qty * px) / abs(nq)
        _x("UPDATE mp_positions SET qty=?, avg=? WHERE user_id=? AND sym=? AND product=?", (nq, avg, uid, sym, prod))
    else:
        _x("INSERT INTO mp_positions VALUES(?,?,?,?,?,?,?,?,?)", (uid, sym, prod, sgn * qty, px, o["sl"], o["target"], _now(), 1 if demo else 0))
    if o["sl"] or o["target"]:
        _x("UPDATE mp_positions SET sl=COALESCE(?,sl), target=COALESCE(?,target) WHERE user_id=? AND sym=? AND product=?", (o["sl"], o["target"], uid, sym, prod))
    _x("UPDATE mp_orders SET status='FILLED', fill_price=?, fill_ts=? WHERE id=?", (px, _now(), o["id"]))


def pm_tick(uid):
    """পেন্ডিং অর্ডার + পজিশনের SL/টার্গেট মূল্যায়ন (পরের দিনের বারের হাই/লো, নইলে শুধু LTP)"""
    for o in _q("SELECT * FROM mp_orders WHERE user_id=? AND status='OPEN'", (uid,)):
        try:
            L = pm_last(o["sym"])
        except Exception:
            continue
        newbar = L["day"] > o["ts"][:10]
        hi, lo = (L["hi"], L["lo"]) if newbar else (L["ltp"], L["ltp"])
        buy, px_ = o["side"] == "BUY", o["price"]
        trg = o["trigger_p"]
        hit = None
        if o["otype"] == "LIMIT":
            if buy and lo <= px_:
                hit = min(px_, L["ltp"]) if not newbar else px_
            if not buy and hi >= px_:
                hit = max(px_, L["ltp"]) if not newbar else px_
        elif o["otype"] in ("SL", "SL-M"):
            if buy and hi >= trg:
                hit = max(trg, px_ or trg) if o["otype"] == "SL" else trg
            if not buy and lo <= trg:
                hit = min(trg, px_ or trg) if o["otype"] == "SL" else trg
        if hit is not None and (not L["demo"] or _pm_acct(uid)["allow_demo"]):
            _fill(uid, o, hit, L["demo"])
    for p in _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,)):
        try:
            L = pm_last(p["sym"])
        except Exception:
            continue
        if L["demo"] and not _pm_acct(uid)["allow_demo"]:
            continue
        newbar = L["day"] > p["opened"][:10]
        hi, lo = (L["hi"], L["lo"]) if newbar else (L["ltp"], L["ltp"])
        long = p["qty"] > 0
        sl_hit = p["sl"] and ((lo <= p["sl"]) if long else (hi >= p["sl"]))
        tg_hit = p["target"] and ((hi >= p["target"]) if long else (lo <= p["target"]))
        if sl_hit:
            _close_part(uid, p, abs(p["qty"]), p["sl"], "STOP-LOSS")
        elif tg_hit:
            _close_part(uid, p, abs(p["qty"]), p["target"], "TARGET")


def pm_perf(trs):
    if not trs:
        return {"n": 0}
    pn = np.array([t["pnl"] for t in trs], dtype=float)
    eq = np.cumsum(pn)
    pk = np.maximum.accumulate(np.concatenate([[0], eq]))[1:]
    w, l_ = pn[pn > 0], pn[pn <= 0]
    return {"n": len(pn), "win": float((pn > 0).mean() * 100), "net": float(pn.sum()), "avg_win": float(w.mean()) if len(w) else 0, "avg_loss": float(l_.mean()) if len(l_) else 0,
            "pf": float(w.sum() / abs(l_.sum())) if len(l_) and l_.sum() != 0 else None, "maxdd": float((eq - pk).min()), "curve": [round(float(x), 2) for x in eq], "best": float(pn.max()), "worst": float(pn.min())}


def pm_status(uid):
    pm_tick(uid)
    a = _pm_acct(uid)
    pos = _q("SELECT * FROM mp_positions WHERE user_id=?", (uid,))
    unreal, exp = 0.0, {}
    for p in pos:
        try:
            L = pm_last(p["sym"])
            p["ltp"], p["demo_px"] = L["ltp"], L["demo"]
        except Exception:
            p["ltp"], p["demo_px"] = p["avg"], True
        p["upnl"] = (p["ltp"] - p["avg"]) * p["qty"]
        p["value"] = abs(p["qty"]) * p["ltp"]
        unreal += p["upnl"]
        sec = SECTOR_OF.get(p["sym"], "Other")
        exp[sec] = exp.get(sec, 0) + p["value"]
    trs = _q("SELECT * FROM mp_trades WHERE user_id=? ORDER BY exit_ts DESC", (uid,))
    mu = _margin_used(uid)
    return {"account": {"capital": a["capital"], "cash": a["cash"], "margin_used": mu, "available": a["cash"] - mu, "unrealized": unreal, "equity": a["cash"] + unreal, "realized": sum(t["pnl"] for t in trs), "allow_demo": bool(a["allow_demo"])},
            "positions": pos, "orders": _q("SELECT * FROM mp_orders WHERE user_id=? ORDER BY ts DESC LIMIT 60", (uid,)), "trades": trs[:200], "perf": pm_perf(list(reversed(trs))),
            "exposure": [{"name": k, "value": v, "pct": v / (sum(exp.values()) or 1) * 100} for k, v in sorted(exp.items(), key=lambda kv: -kv[1])], "src": mdata_status()}


def pm_api(path, b, uid):
    if not PM["db"]:
        raise ValueError("পেপার-স্টোর চালু নেই")
    if path == "status":
        return pm_status(uid)
    a = _pm_acct(uid)
    if path == "order":
        sym, side, ot, prod = str(b.get("sym", "")).upper(), b.get("side"), b.get("otype", "MARKET"), b.get("product", "MIS")
        if sym not in SECTOR_OF:
            raise ValueError("সিম্বল NIFTY-50 ইউনিভার্সে নেই")
        if side not in ("BUY", "SELL") or ot not in ("MARKET", "LIMIT", "SL", "SL-M") or prod not in PM_MARGIN:
            raise ValueError("অবৈধ অর্ডার-প্যারামিটার")
        qty = int(b.get("qty") or 0)
        if qty <= 0:
            raise ValueError("পরিমাণ ১ বা বেশি দিন")
        px = float(b["price"]) if b.get("price") not in (None, "") else None
        tr = float(b["trigger"]) if b.get("trigger") not in (None, "") else None
        if ot in ("LIMIT", "SL") and not px:
            raise ValueError("লিমিট দাম দিন")
        if ot in ("SL", "SL-M") and not tr:
            raise ValueError("ট্রিগার দাম দিন")
        sl = float(b["sl"]) if b.get("sl") not in (None, "", 0) else None
        tg = float(b["target"]) if b.get("target") not in (None, "", 0) else None
        L = pm_last(sym)
        if L["demo"] and not a["allow_demo"]:
            raise ValueError("বাজার-ডেটা DEMO — আসল দামে অর্ডার হয় না। Yahoo চালু করুন, নয়তো 'প্র্যাকটিস মোড' অন করুন।")
        oid = "od_" + uuid.uuid4().hex[:8]
        _x("INSERT INTO mp_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (oid, uid, _now(), sym, side, ot, prod, qty, px, tr, sl, tg, "OPEN", None, None, b.get("note") or "", 1 if L["demo"] else 0))
        o = _q("SELECT * FROM mp_orders WHERE id=?", (oid,))[0]
        if ot == "MARKET":
            sp = _slip(uid) / 100.0
            _fill(uid, o, L["ltp"] * (1 + sp if side == "BUY" else 1 - sp), L["demo"])
        return {"ok": True, "order": _q("SELECT * FROM mp_orders WHERE id=?", (oid,))[0]}
    if path == "cancel":
        _x("UPDATE mp_orders SET status='CANCELLED' WHERE id=? AND user_id=? AND status='OPEN'", (b.get("id"), uid))
        return {"ok": True}
    if path == "close":
        p = (_q("SELECT * FROM mp_positions WHERE user_id=? AND sym=? AND product=?", (uid, b.get("sym"), b.get("product", "MIS"))) or [None])[0]
        if not p:
            raise ValueError("পজিশন নেই")
        L = pm_last(p["sym"])
        sp = _slip(uid) / 100.0
        _close_part(uid, p, abs(p["qty"]), L["ltp"] * (1 - sp if p["qty"] > 0 else 1 + sp), "MANUAL")
        return {"ok": True}
    if path == "setrisk":
        _x("UPDATE mp_positions SET sl=?, target=? WHERE user_id=? AND sym=? AND product=?", (float(b["sl"]) if b.get("sl") else None, float(b["target"]) if b.get("target") else None, uid, b.get("sym"), b.get("product", "MIS")))
        return {"ok": True}
    if path == "journal":
        _x("UPDATE mp_trades SET note=?, tags=?, rating=? WHERE id=? AND user_id=?", (str(b.get("note", ""))[:1000], str(b.get("tags", ""))[:200], int(b.get("rating") or 0), b.get("id"), uid))
        return {"ok": True}
    if path == "settings":
        _x("UPDATE mp_account SET allow_demo=? WHERE user_id=?", (1 if b.get("allow_demo") else 0, uid))
        return {"ok": True}
    if path == "reset":
        cap = float(b.get("capital") or a["capital"])
        for t in ("mp_orders", "mp_positions", "mp_trades"):
            _x("DELETE FROM %s WHERE user_id=?" % t, (uid,))
        _x("UPDATE mp_account SET cash=?, capital=? WHERE user_id=?", (cap, cap, uid))
        return {"ok": True}
    if path == "quote":
        return pm_last(str(b.get("sym", "")).upper())
    raise ValueError("অজানা API: pm/" + path)
# ============================================================
# Data Manager: ডেটা-স্বাস্থ্য (মিসিং/ডুপ্লিকেট/অবৈধ ক্যান্ডেল), স্টোরেজ, প্রোভাইডার স্ট্যাটাস, CSV যাচাই/এক্সপোর্ট
# শুধু পড়ে — লোড-করা ডেটা বদলায় না।
# ============================================================
import shutil as _sh


def _hl(cnt, exp):
    return 100.0 * cnt / exp if exp else 0.0


def dm_health():
    D = DATA.get("D")
    if D is None:
        return {"loaded": False}
    t, day, mod = D.t, D.day, D.mod
    n = len(t)
    exp = max(1, int(round(375.0 / max(BASE_TF, 1))))
    du, first, cnt = np.unique(day, return_index=True, return_counts=True)
    dups = int((np.diff(t) == 0).sum())
    same = np.diff(day) == 0
    gaps_arr = np.diff(mod)[same]
    gap_n = int((gaps_arr > BASE_TF).sum())
    missing_c = int(np.maximum(0, (gaps_arr[gaps_arr > BASE_TF] // BASE_TF) - 1).sum())
    bad = int(((D.h < D.l) | (D.o <= 0) | (D.c <= 0) | (D.h < np.maximum(D.o, D.c) - 1e-9) | (D.l > np.minimum(D.o, D.c) + 1e-9)).sum())
    ret = np.abs(np.diff(D.c) / D.c[:-1])[same]
    jumps = int((ret > 0.05).sum())
    short = [{"day": day_str(du[i]), "n": int(cnt[i]), "exp": exp} for i in np.argsort(cnt)[:8] if cnt[i] < exp * 0.95]
    wk = int(sum(1 for d_ in du if dt.date.fromordinal(int(d_) + 719163).weekday() >= 5))
    score = max(0.0, 100.0 - min(40, dups * 0.5) - min(30, _hl(missing_c, n + missing_c) * 3) - min(20, bad * 2) - min(10, jumps * 2) - min(10, wk * 2))
    return {"loaded": True, "candles": n, "days": int(len(du)), "base_tf": int(BASE_TF), "expected_per_day": exp, "from": day_str(du[0]), "to": day_str(du[-1]),
            "duplicates": dups, "gap_events": gap_n, "missing_candles": missing_c, "invalid_ohlc": bad, "jumps_5pct": jumps, "weekend_days": wk, "short_days": short,
            "has_volume": bool(np.any(D.v > 0)), "score": round(score, 1)}


def _fsize(p):
    try:
        return os.path.getsize(p)
    except Exception:
        return 0


def dm_storage():
    src = DATA.get("src") or {}
    files = []
    roots = [src.get("db_dir")] if src.get("db_dir") else []
    roots.append(app_data_dir_cached())
    for r in roots:
        if r and os.path.isdir(r):
            for f in sorted(os.listdir(r)):
                p = os.path.join(r, f)
                if os.path.isfile(p) and f.endswith((".db", ".json", ".csv", ".pkl")):
                    files.append({"name": f, "dir": os.path.basename(r.rstrip("/")) or r, "bytes": _fsize(p)})
    try:
        du = _sh.disk_usage(roots[-1] or ".")
        disk = {"total": du.total, "free": du.free}
    except Exception:
        disk = None
    return {"files": files, "total_bytes": sum(f["bytes"] for f in files), "disk": disk}


def app_data_dir_cached():
    try:
        return os.path.dirname(STORE.path)
    except Exception:
        return os.environ.get("GB_DATA_DIR") or os.path.expanduser("~/.greenbull_data")


def dm_providers(uid):
    md = mdata_status()
    tok = bool(profile_token(uid))
    ent = [{"name": "Yahoo Finance (দৈনিক OHLCV, গ্লোবাল ইনডেক্স)", "id": "yahoo", "state": ("down" if md["last_errors"].get("daily") and md["pref"] == "yahoo" else ("active" if md["pref"] == "yahoo" else "idle")), "detail": md["last_errors"].get("daily") or "শেষ অনুরোধে ত্রুটি নেই / এখনও অনুরোধ হয়নি", "live": False},
           {"name": "Google News RSS", "id": "news", "state": "down" if md["last_errors"].get("news") else "idle", "detail": md["last_errors"].get("news") or "—", "live": False},
           {"name": "Upstox (লাইভ + হিস্ট্রি)", "id": "upstox", "state": "token" if tok else "none", "detail": "টোকেন প্রোফাইলে সংরক্ষিত — কাজ করছে কি না /api/live/test দিয়ে যাচাই" if tok else "টোকেন নেই — লাইভ ডেটা বন্ধ", "live": tok},
           {"name": "DEMO জেনারেটর", "id": "demo", "state": "active" if md["pref"] == "demo" else "fallback", "detail": "নকল ডেটা — ফলব্যাক/টেস্ট; কখনও LIVE নয়", "live": False}]
    return {"items": ent, "pref": md["pref"], "cache_entries": len(MD_CACHE), "mode": (DATA.get("src") or {}).get("mode"), "store": STORE.__class__.__name__}


def dm_validate_csv(text):
    lines = [l for l in text.replace("\r", "").split("\n") if l.strip()]
    if len(lines) < 2:
        return {"ok": False, "error": "ফাইল ফাঁকা বা এক লাইন"}
    hd = [x.strip().lower() for x in lines[0].split(",")]
    need = ["datetime", "open", "high", "low", "close"]
    miss = [c for c in need if c not in hd]
    if miss:
        return {"ok": False, "error": "কলাম নেই: " + ", ".join(miss), "header": hd}
    ix = {c: hd.index(c) for c in need}
    seen, dup, bad, nan, prev, unsorted = set(), 0, 0, 0, None, 0
    for ln in lines[1:]:
        p = ln.split(",")
        try:
            ts = p[ix["datetime"]].strip()
            o, h_, l_, c_ = (float(p[ix[k]]) for k in ("open", "high", "low", "close"))
        except Exception:
            nan += 1
            continue
        if ts in seen:
            dup += 1
        seen.add(ts)
        if prev and ts < prev:
            unsorted += 1
        prev = ts
        if h_ < l_ or min(o, h_, l_, c_) <= 0 or h_ < max(o, c_) or l_ > min(o, c_):
            bad += 1
    return {"ok": dup == 0 and bad == 0 and nan == 0, "rows": len(lines) - 1, "duplicates": dup, "invalid_ohlc": bad, "unparsable": nan, "out_of_order": unsorted, "has_volume": "volume" in hd, "first": lines[1].split(",")[0], "last": lines[-1].split(",")[0]}


def dm_export_csv():
    D = DATA.get("D")
    if D is None:
        raise ValueError("ডেটা লোড নেই")
    out = ["datetime,open,high,low,close,volume"]
    for i in range(len(D.t)):
        tm = int(D.t[i])
        d_ = dt.date.fromordinal(tm // 1440 + 719163)
        out.append("%s %02d:%02d:00,%.2f,%.2f,%.2f,%.2f,%d" % (d_.isoformat(), (tm % 1440) // 60, tm % 60, D.o[i], D.h[i], D.l[i], D.c[i], D.v[i]))
    return "\n".join(out)


def dm_api(path, b, uid):
    if path == "health":
        return dm_health()
    if path == "storage":
        return dm_storage()
    if path == "providers":
        return dm_providers(uid)
    if path == "validate":
        return dm_validate_csv(str(b.get("text", ""))[:20_000_000])
    if path == "logs":
        return {"update": UPD["log"][-80:], "market": mdata_status()["last_errors"]}
    raise ValueError("অজানা API: dm/" + path)
# =====================================================================
#  টিউনিং (প্যারামিটার সুইপ)
# =====================================================================

def set_path(obj, path, val):
    ks = path.split(".")
    o = obj
    for k in ks[:-1]:
        o = o[int(k)] if isinstance(o, list) else o[k]
    last = ks[-1]
    if isinstance(o, list):
        o[int(last)] = val
    else:
        o[last] = val


def run_sweep(D, base, params, progress=None):
    base = norm_settings(base)
    combos = list(itertools.product(*[p["values"] for p in params]))
    if len(combos) > 150:
        raise ValueError("সর্বোচ্চ ১৫০টি কম্বিনেশন চলে (এখন %d)। মান কমান।" % len(combos))
    rows = []
    for i, cmb in enumerate(combos):
        s = copy.deepcopy(base)
        for p, v in zip(params, cmb):
            set_path(s, p["path"], v)
        r = backtest(D, s, light=True)
        rows.append({"vals": list(cmb), "all": r["stats"]["all"], "train": r["stats"]["train"], "test": r["stats"]["test"]})
        if progress:
            progress((i + 1) / len(combos))
    return {"rows": rows, "labels": [p.get("label", p["path"]) for p in params], "paths": [p["path"] for p in params]}



# =====================================================================
#  AI Advisor — গণিত-ভিত্তিক সাজেশন ইঞ্জিন
#  কোনো অনুমান-সূত্র নয়: প্রতিটি প্রার্থী মান আসল ব্যাকটেস্ট ইঞ্জিনে চালিয়ে মাপা হয় (ট্রেইলিং, ব্রেকইভেন,
#  আংশিক বুকিং, খরচ, স্লিপেজ সহ)। বাছাই হয় শুধু TRAIN অংশে, TEST অংশ আলাদা রেখে যাচাই হয়।
# =====================================================================

def inr_(x):
    return "₹{:,}".format(int(round(x)))


def _canon(o):
    """৩.০ ও ৩ একই ধরতে: পূর্ণসংখ্যার মতো ফ্লোট → int (তুলনার চাবির জন্য)"""
    if isinstance(o, dict):
        return {k: _canon(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_canon(v) for v in o]
    if isinstance(o, float) and o == int(o):
        return int(o)
    return o


def _ck(s):
    return json.dumps(_canon(s), sort_keys=True)


_BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def parse_request(text):
    """ইউজারের লেখা অনুরোধ (বাংলা/English/Banglish) → লক্ষ্য ও শর্ত। কীওয়ার্ড-নিয়মভিত্তিক, কোনো LLM নয়।
    ফেরত: dict(goal, cut, dd_cap_pct, dd_cap_abs, freeze, disable, sl_max, sl_min, strike_rule, keep_trades,
              understood[], ignored[])"""
    import re
    R = {"goal": "balanced", "cut": None, "dd_cap_pct": None, "dd_cap_abs": None, "freeze": set(), "disable": set(),
         "sl_max": None, "sl_min": None, "strike_rule": None, "keep_trades": None, "understood": [], "ignored": []}
    raw = (text or "").translate(_BN).lower()
    clauses = [c.strip() for c in re.split(r"[।\.\n;]+|\s+আর\s+|\s+and\s+|,", raw) if c.strip()]
    P = {"sl": ["stop loss", "stoploss", " sl", "sl ", "এসএল", "স্টপ"], "tp": ["target", "টার্গেট", " tp", "ফাইনাল"],
         "trail": ["trail", "ট্রেইল", "ট্রেল", "ট্রেলিং"], "be": ["breakeven", "break even", "ব্রেকইভেন", "ব্রেক ইভেন"],
         "tg": ["t1", "t2", "tg", "partial", "আংশিক", "প্রফিট বুক"], "strike": ["strike", "স্ট্রাইক"],
         "ts": ["time stop", "timestop", "টাইম স্টপ", "টাইম-স্টপ", "টাইমস্টপ"],
         "window": ["entry time", "এন্ট্রি সময়", "এন্ট্রির সময়", "window", "উইন্ডো"],
         "mt": ["max trade", "দিনে ট্রেড", "ডেইলি ট্রেড"]}
    NAME = {"sl": "SL", "tp": "টার্গেট", "trail": "ট্রেইলিং", "be": "ব্রেকইভেন", "tg": "T1/T2", "strike": "স্ট্রাইক",
            "ts": "টাইম-স্টপ", "window": "এন্ট্রি সময়", "mt": "দিনে ট্রেড-সংখ্যা"}
    NEG = ["বদলিও না", "বদলাবি না", "বদলাবে না", "বদলাস না", "ছুঁস না", "ছুঁয়ো না", "ছুয়ো না", "বদল করো না", "বদল করিস না", "ফিক্সড",
           "fixed", "যেমন আছে", "don't change", "dont change", "do not change", "unchanged", "keep as", "থাকুক", "লক"]
    OFF = ["চাই না", "চাই-না", "লাগবে না", "লাগবেনা", "বাদ", "নেই", "বন্ধ", "off", "remove", "disable", "without", "ছাড়া"]
    DDW = ["drawdown", "ড্রডাউন", "ড্র-ডাউন", "dd", "ঝুঁকি", "risk", "লস কম", "ক্ষতি কম"]
    LESS = ["কম", "reduce", "lower", "less", "ছোট", "নামা", "কমা", "কমিয়ে", "decrease", "minimi"]
    for c in clauses:
        hit = False
        num = re.findall(r"(\d+(?:\.\d+)?)\s*(%|শতাংশ|percent|টাকা|rs|₹)?", c)
        nums = [(float(a), b) for a, b in num]
        # --- ট্রেড সংখ্যা কমিও না ---
        if ("ট্রেড" in c or "trade" in c) and any(k in c for k in ["কমিও না", "কমাস না", "কমাবি না", "কমাবে না", "কম করো না", "কম করিস না", "don't reduce", "not reduce", "same number"]):
            R["keep_trades"] = 0.9
            R["understood"].append("ট্রেড সংখ্যা প্রায় একই রাখা (অন্তত ৯০%)")
            continue
        # --- লক্ষ্য ---
        if any(k in c for k in DDW) and any(k in c for k in LESS + ["মধ্যে", "within", "under", "limit", "সীমা", "max", "বেশি না", "নিচে"]):
            R["goal"] = "dd"
            capw = any(k in c for k in ["মধ্যে", "within", "under", "limit", "সীমা", "max", "বেশি না", "নিচে", "এর বেশি", "cap"])
            if nums:
                v, u = nums[0]
                if u in ("টাকা", "rs", "₹") or v > 100:
                    R["dd_cap_abs"] = v
                    R["understood"].append("ড্রডাউন ₹%d-এর মধ্যে রাখার চেষ্টা" % v)
                elif capw:
                    R["dd_cap_pct"] = v
                    R["understood"].append("ড্রডাউন মূলধনের %g%%-এর মধ্যে রাখার চেষ্টা" % v)
                else:
                    R["cut"] = min(v, 90.0)
                    R["understood"].append("ড্রডাউন প্রায় %g%% কমানো" % R["cut"])
            else:
                R["cut"] = 15.0 if any(k in c for k in ["একটু", "slightly", "little", "bit"]) else 40.0 if any(k in c for k in ["অনেক", "much", "significant", "বেশ"]) else 25.0
                R["understood"].append("ড্রডাউন কমানো (প্রায় %g%%, আপনি সংখ্যা দেননি)" % R["cut"])
            hit = True
        elif any(k in c for k in ["win rate", "winrate", "উইন রেট", "জেতার হার", "win%", "win %", "উইনরেট", "জেতা ট্রেড"]):
            R["goal"] = "win"; R["understood"].append("Win% বাড়ানো (প্রফিট-ফ্যাক্টর ১-এর ওপরে রেখে)"); hit = True
        elif any(k in c for k in ["profit factor", "প্রফিট ফ্যাক্টর", " pf", "pf "]):
            R["goal"] = "pf"; R["understood"].append("Profit Factor বাড়ানো"); hit = True
        elif any(k in c for k in ["লাভ বাড়", "profit বাড়", "বেশি লাভ", "more profit", "increase profit", "maximize", "মুনাফা", "net বাড়", "রিটার্ন বাড়", "return", "বেশি আয়"]):
            R["goal"] = "profit"; R["understood"].append("নেট লাভ বাড়ানো (ড্রডাউন বর্তমানের ~১.৩ গুণের মধ্যে রেখে)"); hit = True
        # --- SL সীমা ---
        if any(k in c for k in P["sl"]) and nums and not any(k in c for k in P["tp"]):
            v = nums[0][0]
            if any(k in c for k in ["বেশি না", "বেশি হবে না", "এর নিচে", "max", "maximum", "সর্বোচ্চ", "মধ্যে", "within", "under", "above না"]):
                R["sl_max"] = v; R["understood"].append("SL ≤ %g%%" % v); hit = True
            elif any(k in c for k in ["কম না", "কম হবে না", "min", "minimum", "অন্তত", "কমপক্ষে", "at least"]):
                R["sl_min"] = v; R["understood"].append("SL ≥ %g%%" % v); hit = True
        # --- স্ট্রাইক নিয়ম ---
        if any(k in c for k in P["strike"]) or "itm" in c or "otm" in c or "atm" in c:
            if "itm" in c and any(k in c for k in OFF):
                R["strike_rule"] = "no_itm"; R["understood"].append("ITM স্ট্রাইক বাদ"); hit = True
            elif "otm" in c and any(k in c for k in OFF):
                R["strike_rule"] = "no_otm"; R["understood"].append("OTM স্ট্রাইক বাদ"); hit = True
            elif ("atm" in c and any(k in c for k in ["only", "শুধু", "ই রাখ", "fixed", "ফিক্সড"])):
                R["strike_rule"] = "atm"; R["understood"].append("স্ট্রাইক শুধু ATM"); hit = True
        # --- বদলিও না / চাই না (প্যারামিটার ধরে) ---
        _hw = lambda w, t: (re.search(r"(?<![a-z0-9])" + re.escape(w.strip()) + r"(?![a-z0-9])", t) is not None) if (w.strip().isascii() and len(w.strip()) <= 3) else (w in t)
        for k, words in P.items():
            if any(_hw(w, c) for w in words):
                if any(n in c for n in NEG) and k not in R["freeze"]:
                    R["freeze"].add(k); R["understood"].append("%s যেমন আছে তেমনই থাকবে" % NAME[k]); hit = True
                elif any(o in c for o in OFF) and k in ("trail", "tp", "be", "tg", "ts"):
                    R["disable"].add(k); R["freeze"].add(k); R["understood"].append("%s ব্যবহার হবে না" % NAME[k]); hit = True
        if not hit:
            R["ignored"].append(c)
    return R


def _goal_score(R, a, cap, min_n, base_dd, base_win):
    """লক্ষ্য অনুযায়ী স্কোর। ড্রডাউন লক্ষ্য/সীমা থাকলে সীমা ছাড়ালে শাস্তি।"""
    if a["n"] < min_n:
        return None
    dd = abs(a["dd"])
    net = a["net"]
    g = R["goal"]
    if g == "dd":
        sc = net / (dd * 3.0 + 0.02 * cap)
    elif g == "profit":
        sc = net / (dd * 0.5 + 0.02 * cap)
    elif g == "win":
        sc = (net / (dd + 0.02 * cap)) * (a["win"] / 50.0) if a["pf"] >= 1 else (net / (dd + 0.02 * cap)) - 1
    elif g == "pf":
        sc = (a["pf"] - 1.0) * math.sqrt(a["n"]) / 10.0
    else:
        sc = net / (dd + 0.02 * cap)
    lim = None
    if R.get("dd_cap_abs"):
        lim = R["dd_cap_abs"]
    elif R.get("dd_cap_pct"):
        lim = cap * R["dd_cap_pct"] / 100.0
    elif g == "dd" and R.get("cut") and base_dd:
        lim = base_dd * (1 - R["cut"] / 100.0)
    elif g == "profit" and base_dd:
        lim = base_dd * 1.3
    if lim and dd > lim:
        f = (lim / dd) ** 2
        sc = sc * f if sc > 0 else sc / f
    return float(sc)


def _tr(a):
    return {k: float(a[k]) for k in ("n", "net", "pf", "dd", "win", "exp", "rec")}


def _score(a, cap, min_n):
    """লাভ ÷ (সর্বোচ্চ ড্রডাউন + ২% মূলধন)। ট্রেড খুব কম হলে বাতিল।"""
    if a["n"] < min_n:
        return None
    return float(a["net"] / (abs(a["dd"]) + 0.02 * cap))


def _smooth(sc):
    out = []
    for i, x in enumerate(sc):
        if x is None:
            out.append(None)
            continue
        l = sc[i - 1] if i > 0 and sc[i - 1] is not None else x
        r = sc[i + 1] if i + 1 < len(sc) and sc[i + 1] is not None else x
        out.append((l + 2 * x + r) / 4.0)
    return out


def _boot(nets, cap, seed=7):
    n = len(nets)
    if n < 8:
        return None
    rng = np.random.default_rng(seed)
    N = int(max(300, min(3000, 4_000_000 // n)))
    idx = rng.integers(0, n, (N, n))
    M = nets[idx]
    exp = M.mean(axis=1)
    tot = M.sum(axis=1)
    eq = np.cumsum(M, axis=1)
    pk = np.maximum.accumulate(np.maximum(eq, 0.0), axis=1)
    dd = (eq - pk).min(axis=1)
    sd = float(nets.std(ddof=1)) if n > 1 else 0.0
    return {"n": n, "N": N, "exp": float(nets.mean()), "exp_lo": float(np.percentile(exp, 2.5)),
            "exp_hi": float(np.percentile(exp, 97.5)), "p_pos": float((exp > 0).mean() * 100),
            "tot_lo": float(np.percentile(tot, 2.5)), "tot_hi": float(np.percentile(tot, 97.5)),
            "dd_p50": float(np.percentile(dd, 50)), "dd_p95": float(np.percentile(dd, 5)),
            "dd_worst": float(dd.min()), "t": float(nets.mean() / (sd / math.sqrt(n))) if sd > 0 else 0.0,
            "cap20": float(abs(np.percentile(dd, 5)) / 0.20)}


def _bucket_diag(trades):
    """সময়/দিন/DTE ভেদে ট্রেডের গড়-নেটের t-স্ট্যাট। শুধু জানানো হয়, নিজে থেকে প্রয়োগ হয় না।"""
    out = []
    def mins(t):
        return int(t["in"][:2]) * 60 + int(t["in"][3:5])
    groups = {
        "এন্ট্রির সময় (৩০ মিনিট)": lambda t: "%s-%s" % (hm_str(mins(t) // 30 * 30), hm_str(mins(t) // 30 * 30 + 30)),
        "সপ্তাহের দিন": lambda t: t["dow"],
        "DTE (এক্সপায়ারি পর্যন্ত দিন)": lambda t: ("০-১" if t["dte"] <= 1 else "২-৩" if t["dte"] <= 3 else "৪-৭" if t["dte"] <= 7 else "৮+"),
        "CE/PE": lambda t: t["side"].split()[1],
    }
    for gname, fn in groups.items():
        g = {}
        for t in trades:
            g.setdefault(fn(t), []).append(t["net"])
        for k, v in sorted(g.items()):
            v = np.array(v, float)
            if len(v) < 20:
                continue
            sd = float(v.std(ddof=1))
            tt = float(v.mean() / (sd / math.sqrt(len(v)))) if sd > 0 else 0.0
            out.append({"g": gname, "k": k, "n": int(len(v)), "net": float(v.sum()), "avg": float(v.mean()), "t": tt,
                        "win": float(100 * (v > 0).mean())})
    return out


def advise(D, raw, opts, progress=None):
    t0 = time.time()
    base = norm_settings(raw)
    G = base["general"]
    quick = (opts or {}).get("mode") == "quick"
    on_cases = [i for i, c in enumerate(base["cases"]) if c["on"]]
    if not on_cases:
        raise ValueError("কোনো Case চালু নেই")
    ci = int((opts or {}).get("case", on_cases[0]))
    if ci not in on_cases:
        ci = on_cases[0]
    cp = "cases.%d." % ci
    cap = G["capital"]
    if G["split"] <= 0:
        G["split"] = 70
    max_runs = 70 if quick else 170
    est = 38 if quick else 110
    runs = [0]
    R = parse_request((opts or {}).get("req", ""))
    _chk = (opts or {}).get("last") or (opts or {}).get("req", "")
    if _chk.strip() and not parse_request(_chk)["understood"]:
        raise ValueError("অনুরোধটা বুঝতে পারিনি: \"%s\"। যেমন লিখতে পারেন: \"ড্রডাউন ৩০%% কমাও\", \"লাভ বাড়াও\", \"win rate বাড়াও, SL ২৫%% এর বেশি না\", \"ট্রেইল চাই না\", \"স্ট্রাইক বদলিও না\", \"ITM চাই না\", \"ড্রডাউন ১০%% এর মধ্যে রাখো\"।" % _chk.strip()[:80])
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("c", {})
    if len(cache) > 3000:
        cache.clear()

    def ev(s):
        k = _ck(s)
        if k not in cache:
            cache[k] = backtest(D, s, light=True)
            runs[0] += 1
            if progress:
                progress(min(0.96, runs[0] / est))
        return cache[k]["stats"]

    b_st = ev(base)
    if b_st["train"]["n"] < 10:
        raise ValueError("TRAIN অংশে ট্রেড মাত্র %d টি — অ্যাডভাইজারের জন্য অন্তত ১০০+ ট্রেড দরকার। তারিখ-সীমা বাড়ান বা এন্ট্রি শিথিল করুন।" % b_st["train"]["n"])
    min_n = max(15, int((R["keep_trades"] or 0.5) * b_st["train"]["n"]))
    meta0 = cache[_ck(base)]["meta"]
    bdd, bwin = abs(b_st["train"]["dd"]), b_st["train"]["win"]
    scoref = lambda a, mn: _goal_score(R, a, cap, mn, bdd, bwin)
    cur = copy.deepcopy(base)
    changes, stages = [], []
    fz = set(R["freeze"])
    ALIAS = {"t1": "tg", "t2": "tg", "a1": "tg", "wf": "window", "wt": "window"}

    # অনুরোধে "চাই না" বলা প্যারামিটার আগে বন্ধ করা (পরিবর্তন হিসেবে দেখানো হবে)
    def force(key, label, muts, frm, to):
        nonlocal cur
        before = ev(cur)
        nxt = copy.deepcopy(cur)
        for pth, v in muts:
            set_path(nxt, pth, v)
        if _ck(nxt) == _ck(cur):
            return
        after = ev(nxt)
        changes.append({"key": key, "label": label, "from": frm, "to": to, "muts": muts,
                        "d_train": float(after["train"]["net"] - before["train"]["net"]),
                        "d_test": float(after["test"]["net"] - before["test"]["net"]), "plateau": "আপনার অনুরোধে",
                        "dd_from": float(before["train"]["dd"]), "dd_to": float(after["train"]["dd"])})
        cur = nxt
    cpf = "cases.%d." % ci
    c0 = base["cases"][ci]
    if "trail" in R["disable"] and c0["trail"]["mode"] != "none":
        force("trail", "ট্রেইলিং SL", [(cpf + "trail.mode", "none")], c0["trail"]["mode"], "বন্ধ")
    if "tp" in R["disable"] and c0["tp"]["mode"] != "none":
        force("tp", "ফাইনাল টার্গেট", [(cpf + "tp.mode", "none")], "%s %s" % (c0["tp"]["mode"], c0["tp"]["val"]), "নেই")
    if "be" in R["disable"] and c0["be"]["on"]:
        force("be", "ব্রেকইভেন", [(cpf + "be.on", False)], "চালু", "বন্ধ")
    if "tg" in R["disable"] and c0["tg"]["on"]:
        force("tg", "T1/T2 বুকিং", [(cpf + "tg.on", False)], "চালু", "বন্ধ")
    if "ts" in R["disable"] and c0.get("time_stop"):
        force("ts", "টাইম-স্টপ", [(cpf + "time_stop", 0)], str(c0.get("time_stop")), "বন্ধ")
    if R["strike_rule"] == "atm" and c0["strike"]["mode"] == "offset":
        force("strike", "স্ট্রাইক", [(cpf + "strike.off", 0)], "%+d" % int(float(c0["strike"]["off"])), "ATM")
        fz.add("strike")

    def get(path, s=None):
        o = s if s is not None else cur
        for k in path.split("."):
            o = o[int(k)] if isinstance(o, list) else o[k]
        return o

    def run_stage(key, label, cands, note=None, state=None, lots_override=None):
        """cands: [(disp, [(path, val)...], ordered)]। state: যে সেটিংসের ওপর চালাবে (default cur)"""
        nonlocal cur
        basis = state if state is not None else cur
        rows, ckey = [], _ck(basis)
        if runs[0] >= max_runs:
            return None
        if ALIAS.get(key, key) in fz:
            return basis if state is not None else None
        seen = set()
        for disp, muts, ordd in cands:
            s = copy.deepcopy(basis)
            for p, v in muts:
                set_path(s, p, v)
            kk = _ck(s)
            if kk in seen:
                continue
            seen.add(kk)
            st = ev(s)
            rows.append({"v": disp, "ord": ordd, "cur": kk == ckey, "muts": muts, "st": st})
        if not any(r["cur"] for r in rows):
            rows.insert(0, {"v": "বর্তমান", "ord": False, "cur": True, "muts": [], "st": ev(basis)})
        for r in rows:
            r["sc"] = scoref(r["st"]["train"], min_n)
            r["sc_te"] = scoref(r["st"]["test"], 3) if r["st"]["test"]["n"] else None
        ords = [r for r in rows if r["ord"]]
        sm = _smooth([r["sc"] for r in ords])
        for r, v in zip(ords, sm):
            r["sm"] = v
        for r in rows:
            r.setdefault("sm", r["sc"])
        cr = next(r for r in rows if r["cur"])
        valid = [r for r in rows if r["sm"] is not None]
        best = max(valid, key=lambda r: r["sm"]) if valid else cr
        cs_ = cr["sm"] if cr["sm"] is not None else -1e9
        picked = False
        if best is not cr and best["sm"] is not None and best["sm"] - cs_ >= max(0.03, 0.05 * abs(cs_)) and best["muts"]:
            picked = True
        plateau = "–"
        if picked and best["ord"]:
            i = ords.index(best)
            nb = [ords[j]["sc"] for j in (i - 1, i + 1) if 0 <= j < len(ords)]
            if len(nb) < 2:
                plateau = "প্রান্তে (রেঞ্জের বাইরেও ভালো হতে পারে)"
            elif best["sc"] and best["sc"] > 0 and all(x is not None and x >= 0.6 * best["sc"] for x in nb):
                plateau = "স্থিতিশীল ✓"
            else:
                plateau = "স্পাইক ⚠ (আশপাশের মান খারাপ — ওভারফিট ঝুঁকি)"
        out = {"key": key, "label": label, "note": note, "picked": picked, "plateau": plateau,
               "rows": [{"v": r["v"], "cur": r["cur"], "pick": bool(picked and r is best),
                         "sc": r["sc"], "tr": _tr(r["st"]["train"]), "te": _tr(r["st"]["test"])} for r in rows]}
        stages.append(out)
        if picked:
            gain = best["st"]["train"]["net"] - cr["st"]["train"]["net"]
            gain_te = best["st"]["test"]["net"] - cr["st"]["test"]["net"]
            changes.append({"key": key, "label": label, "from": cr["v"], "to": best["v"], "muts": best["muts"],
                            "d_train": float(gain), "d_test": float(gain_te), "plateau": plateau,
                            "dd_from": float(cr["st"]["train"]["dd"]), "dd_to": float(best["st"]["train"]["dd"])})
            nxt = copy.deepcopy(basis)
            for p, v in best["muts"]:
                set_path(nxt, p, v)
            if state is None:
                cur = nxt
            return nxt
        return basis if state is not None else None

    mode_s = cur["cases"][ci]["strike"]["mode"]
    # ---- স্ট্রাইক ----
    if mode_s == "offset":
        rng_ = (-2, -1, 0, 1, 2) if quick else (-3, -2, -1, 0, 1, 2, 3)
        if R["strike_rule"] == "no_itm":
            rng_ = tuple(v for v in rng_ if v >= 0)
        elif R["strike_rule"] == "no_otm":
            rng_ = tuple(v for v in rng_ if v <= 0)
        run_stage("strike", "স্ট্রাইক (ATM থেকে ধাপ; − = ITM, + = OTM)",
                  [("%+d" % v if v else "ATM", [(cp + "strike.off", v)], True) for v in rng_])
    else:
        run_stage("strike", "স্ট্রাইক (লক্ষ্য প্রিমিয়াম ₹)",
                  [("₹%d" % v, [(cp + "strike.prem", v)], True) for v in (100, 150, 200, 300, 400, 500)])

    def sl_stage():
        vals = (10, 15, 20, 25, 30, 40) if quick else (8, 10, 12, 15, 18, 20, 25, 30, 35, 40, 50)
        if R["sl_max"]:
            vals = tuple(v for v in vals if v <= R["sl_max"])
        if R["sl_min"]:
            vals = tuple(v for v in vals if v >= R["sl_min"])
        c = [("%d%%" % v, [(cp + "sl.mode", "pct"), (cp + "sl.val", float(v))], True) for v in vals]
        if not (R["sl_max"] or R["sl_min"]):
            c.append(("SL নেই", [(cp + "sl.mode", "none")], False))
        run_stage("sl", "স্টপ লস (এন্ট্রি প্রিমিয়ামের %)", c)

    def tp_stage():
        vals = (30, 50, 80, 120) if quick else (20, 30, 40, 50, 60, 80, 100, 150)
        c = [("%d%%" % v, [(cp + "tp.mode", "pct"), (cp + "tp.val", float(v))], True) for v in vals]
        c.append(("টার্গেট নেই", [(cp + "tp.mode", "none")], False))
        if cur["cases"][ci]["sl"]["mode"] != "none" and not quick:
            c += [("RR %.1f×" % v, [(cp + "tp.mode", "rr"), (cp + "tp.val", v)], False) for v in (1.5, 2.0, 3.0)]
        run_stage("tp", "ফাইনাল টার্গেট", c)

    def trail_stage():
        c = [("ট্রেইল নেই", [(cp + "trail.mode", "none")], False)]
        vs, acts = ((10, 15, 20), (0, 10)) if quick else ((8, 10, 15, 20, 25), (0, 10, 20))
        for v in vs:
            for a in acts:
                c.append(("পিক থেকে %d%% পিছনে (চালু +%d%% থেকে)" % (v, a),
                          [(cp + "trail.mode", "pct"), (cp + "trail.val", float(v)), (cp + "trail.act", float(a))], False))
        for tg_, mv in ((10, 5), (15, 10), (20, 10), (30, 15)):
            c.append(("স্টেপ: +%d%% সরলে SL +%d%%" % (tg_, mv),
                      [(cp + "trail.mode", "step"), (cp + "trail.unit", "pct"), (cp + "trail.trig", float(tg_)),
                       (cp + "trail.move", float(mv))], False))
        run_stage("trail", "ট্রেইলিং SL", c)

    def be_stage():
        c = [("ব্রেকইভেন বন্ধ", [(cp + "be.on", False)], False)]
        for v in (10, 15, 20, 30):
            c.append(("+%d%% হলে SL = এন্ট্রি" % v, [(cp + "be.on", True), (cp + "be.val", float(v))], False))
        run_stage("be", "ব্রেকইভেন", c)

    sl_stage()
    tp_stage()
    trail_stage()
    be_stage()

    # ---- আংশিক বুকিং T1/T2 ----
    tg_block = None
    if not quick and "tg" not in fz:
        L0 = cur["general"]["lots"]
        lots_eff = L0 if L0 >= 2 else 4
        st_t = copy.deepcopy(cur)
        st_t["general"]["lots"] = lots_eff
        state0 = copy.deepcopy(st_t)
        pre_n = len(changes)
        pre_st = len(stages)
        stT = copy.deepcopy(state0)
        cands = [("T1 বন্ধ", [(cp + "tg.on", False)], False)]
        for v in (15, 20, 25, 30, 40, 50):
            for q in (33, 50):
                cands.append(("T1 +%d%%-এ %d%% বুক" % (v, q),
                              [(cp + "tg.on", True), (cp + "tg.unit", "pct"), (cp + "tg.t1.val", float(v)),
                               (cp + "tg.t1.qty", float(q)), (cp + "tg.t2.on", False)], False))
        s1 = run_stage("t1", "Target 1 (আংশিক বুকিং)", cands, "লট ≥ ২ লাগে; এখানে %d লটে মাপা" % lots_eff, state=stT)
        s2 = s1
        if s1 is not None and s1["cases"][ci]["tg"]["on"]:
            t1v = s1["cases"][ci]["tg"]["t1"]["val"]
            c2 = [("T2 বন্ধ", [(cp + "tg.t2.on", False)], False)]
            for m_ in (1.5, 2.0, 3.0):
                for q in (25, 50):
                    c2.append(("T2 +%d%%-এ %d%% বুক" % (round(t1v * m_), q),
                               [(cp + "tg.t2.on", True), (cp + "tg.t2.val", float(round(t1v * m_))),
                                (cp + "tg.t2.qty", float(q)), (cp + "tg.a2.mode", "t1")], False))
            s2 = run_stage("t2", "Target 2 (আংশিক বুকিং)", c2, state=s1) or s1
            c3 = [("T1-এর পর SL সরবে না", [(cp + "tg.a1.mode", "none")], False),
                  ("T1-এর পর SL = এন্ট্রি", [(cp + "tg.a1.mode", "be")], False),
                  ("T1-এর পর SL = এন্ট্রি +৫% লক", [(cp + "tg.a1.mode", "lock"), (cp + "tg.a1.val", 5.0)], False)]
            s3 = run_stage("a1", "T1-এর পর SL কোথায়", c3, state=s2) or s2
            tg_final = s3
        else:
            tg_final = s1
        t_changes = changes[pre_n:]
        if L0 >= 2:
            cur = tg_final if tg_final is not None else cur
        else:
            cur_tg = cur   # লট ১ হলে মূল সাজেশনে T-সেটিং ঢোকে না
        tg_block = {"lots_used": lots_eff, "applied_in_main": L0 >= 2,
                    "changes": [c["label"] + ": " + str(c["to"]) for c in t_changes],
                    "d_train": float(sum(c["d_train"] for c in t_changes)),
                    "d_test": float(sum(c["d_test"] for c in t_changes)),
                    "settings": {k: tg_final["cases"][ci]["tg"][k] for k in ("on", "unit", "t1", "t2", "a1", "a2")} if tg_final else None,
                    "base_test": _tr(ev(state0)["test"]), "base_train": _tr(ev(state0)["train"]),
                    "new_test": _tr(ev(tg_final)["test"]) if tg_final else None,
                    "new_train": _tr(ev(tg_final)["train"]) if tg_final else None}
        if L0 < 2:
            # মূল সাজেশনের changes থেকে T-ধাপ সরানো (লট ১-এ প্রযোজ্য নয়), আলাদা ব্লকে দেখানো হবে
            del changes[pre_n:]
        for st_ in stages[pre_st:]:
            st_["sub"] = True

    # ---- সময়, ট্রেড-সংখ্যা ----
    if not quick:
        w1 = ("09:20", "09:30", "09:45", "10:00", "10:30")
        w2 = ("11:00", "12:00", "13:00", "14:00", "14:30")
        run_stage("ts", "টাইম-স্টপ (মিনিট, ০ = বন্ধ)",
                  [("বন্ধ" if v == 0 else "%d মিনিট" % v, [(cp + "time_stop", v)], False) for v in (0, 15, 30, 45, 60, 90)])
        run_stage("wf", "এন্ট্রি শুরু", [(v, [("general.win_from", v)], True) for v in w1])
        run_stage("wt", "এন্ট্রি শেষ", [(v, [("general.win_to", v)], True) for v in w2])
        run_stage("mt", "দিনে সর্বোচ্চ ট্রেড", [(str(v), [("general.max_trades", v)], True) for v in (1, 2, 3, 4, 5)])
        # দ্বিতীয় পাস: বদলানো ভিত্তিতে SL/TP/ট্রেইল আবার (পরস্পরের প্রভাব)
        if changes:
            p2 = len(stages)
            sl_stage(); tp_stage(); trail_stage()
            for st_ in stages[p2:]:
                st_["label"] += " — ২য় পাস (বদলানো ভিত্তিতে)"

    # ---- একই প্যারামিটার দুই পাসে বদলালে একত্র করা ----
    merged = {}
    for c in changes:
        m = merged.get(c["key"])
        if m is None:
            merged[c["key"]] = dict(c)
        else:
            m["to"], m["muts"], m["plateau"] = c["to"], c["muts"], c["plateau"]
            m["d_train"] += c["d_train"]
            m["d_test"] += c["d_test"]
            m["dd_to"] = c["dd_to"]
    changes[:] = [c for c in merged.values() if not (c["from"] == c["to"])]

    # ---- যাচাই ----
    fin = ev(cur)
    f_tr, f_te, f_all = fin["train"], fin["test"], fin["all"]
    b_tr, b_te, b_all = b_st["train"], b_st["test"], b_st["all"]
    msgs, level = [], "pass"
    sb_tr, sf_tr = scoref(b_tr, 1), scoref(f_tr, 1)
    sb_te, sf_te = scoref(b_te, 1), scoref(f_te, 1)
    if not changes:
        level = "keep"
        msgs.append("বর্তমান সেটিং ইতিমধ্যেই এই ডেটায় প্রায় সেরা — বদলানোর মতো স্পষ্ট উন্নতি পাওয়া যায়নি।")
    else:
        if f_te["n"] < 10:
            level = "warn"
            msgs.append("TEST অংশে ট্রেড মাত্র %d টি — যাচাই দুর্বল।" % f_te["n"])
        elif f_te["net"] <= 0:
            level = "fail"
            msgs.append("TEST অংশে সাজেশনের নেট ঋণাত্মক (%s ₹) — সম্ভবত ওভারফিট।" % round(f_te["net"]))
        elif sb_te is not None and sf_te is not None and sb_te > 0 and sf_te < 0.8 * sb_te:
            level = "fail"
            msgs.append("TEST-এ সাজেশন বর্তমানের চেয়ে খারাপ (স্কোর %.2f বনাম %.2f) — ওভারফিট সম্ভাবনা।" % (sf_te, sb_te))
        elif f_te["net"] < b_te["net"] and R["goal"] in ("balanced", "profit"):
            level = "warn"
            msgs.append("TEST-এ নেট কিছুটা কমেছে (%s → %s ₹) কিন্তু ড্রডাউন/স্কোর মিলিয়ে দেখুন।" % (round(b_te["net"]), round(f_te["net"])))
        else:
            msgs.append("TEST অংশে (যেখানে বাছাই করা হয়নি) সাজেশন বর্তমানের চেয়ে ভালো বা সমান — ইতিবাচক লক্ষণ।")
        bad = [c["label"] for c in changes if c["d_test"] < 0]
        for c in changes:
            c["test_ok"] = bool(c["d_test"] >= 0)
        if bad:
            level = "warn" if level == "pass" else level
            msgs.append("এই পরিবর্তনগুলো TEST অংশে উল্টো ফল দিয়েছে (শুধু TRAIN-এ ভালো): %s — এগুলো প্রয়োগে সতর্ক থাকুন, বা বাদ দিন।" % "; ".join(bad))
        if any("স্পাইক" in c["plateau"] for c in changes):
            level = "warn" if level == "pass" else level
            msgs.append("কিছু সাজেশন 'স্পাইক' — আশপাশের মান খারাপ, তাই ওই মান ভাগ্যের ফল হতে পারে।")

    # ---- অনুরোধ অনুযায়ী ফলাফলের রিপোর্ট (সৎভাবে: লক্ষ্য পূরণ হলো কি না) ----
    def pc(a, b):
        return (100.0 * (a - b) / abs(b)) if b else 0.0
    goal_rep = None
    if R["goal"] != "balanced" or R["understood"]:
        d_tr = pc(abs(f_tr["dd"]), abs(b_tr["dd"]))
        d_te = pc(abs(f_te["dd"]), abs(b_te["dd"])) if b_te["n"] and f_te["n"] else None
        goal_rep = {"goal": R["goal"], "dd_change_train": d_tr, "dd_change_test": d_te,
                    "net_change_train": pc(f_tr["net"], b_tr["net"]),
                    "net_change_test": pc(f_te["net"], b_te["net"]) if b_te["n"] else None,
                    "win_from": b_all["win"], "win_to": f_all["win"], "pf_from": b_all["pf"], "pf_to": f_all["pf"],
                    "trades_from": b_all["n"], "trades_to": f_all["n"]}
        if R["goal"] == "dd":
            tgt = None
            if R.get("dd_cap_abs"):
                tgt = R["dd_cap_abs"]
            elif R.get("dd_cap_pct"):
                tgt = cap * R["dd_cap_pct"] / 100.0
            elif R.get("cut"):
                tgt = abs(b_tr["dd"]) * (1 - R["cut"] / 100.0)
            if tgt is not None:
                ok_ = abs(f_tr["dd"]) <= tgt * 1.001
                goal_rep["target"] = float(tgt)
                goal_rep["target_met"] = bool(ok_)
                msgs.append(("✓ ড্রডাউন লক্ষ্য (%s) পূরণ হয়েছে (TRAIN: %s)।" if ok_ else
                             "✗ ড্রডাউন লক্ষ্য (%s) পূরণ করা গেল না — এই স্ট্র্যাটেজি ও পরীক্ষিত মানের মধ্যে সবচেয়ে কাছেরটা দেওয়া হলো (TRAIN: %s)।") % (inr_(tgt), inr_(abs(f_tr["dd"]))))
            if d_te is not None and d_te > 0:
                level = "warn" if level in ("pass", "keep") else level
                msgs.append("TEST অংশে ড্রডাউন কমেনি, বরং %.0f%% বেড়েছে — কমানোটা শুধু TRAIN-এ কাজ করেছে।" % d_te)
    res_fin = backtest(D, cur, light=False)
    res_base = backtest(D, base, light=False)
    tf_, tb_ = res_fin["trades"], res_base["trades"]
    mc_f = _boot(np.array([t["net"] for t in tf_], float), cap)
    mc_b = _boot(np.array([t["net"] for t in tb_], float), cap)
    an = res_fin.get("an", {})
    ex_ = an.get("exc", {})
    reach = {}
    if tf_:
        mf = np.array([t["mfe"] for t in tf_], float)
        reach = {str(x): float(100 * np.mean(mf >= x)) for x in (10, 15, 20, 30, 40, 50, 75, 100)}
    warns = []
    if f_all["n"] < 100:
        warns.append("মোট ট্রেড %d — ১০০-র কম সংখ্যায় যেকোনো সাজেশন ভরসাযোগ্য নয়।" % f_all["n"])
    nwin = int(round(f_all["n"] * f_all["win"] / 100.0))
    if nwin < 40:
        warns.append("জেতা ট্রেড মাত্র ~%d টি — লাভের গড়/ট্রেইল-টার্গেটের হিসাব অস্থির হবে।" % nwin)
    warns.append("সবকিছু ঐতিহাসিক ডেটার ওপর; লট সাইজ বদল, স্লিপেজ, লাইভ ফিল আর বাজার-চরিত্র বদলে ফল আলাদা হতে পারে। চালু করার আগে পেপার ট্রেড করুন।")
    if meta0.get("split_date"):
        warns.append("TRAIN/TEST ভাগ: %s তারিখের আগে TRAIN (বাছাই), পরে TEST (যাচাই)।" % meta0["split_date"])
    secs = time.time() - t0
    return {"case": cur["cases"][ci]["name"], "case_idx": ci, "quick": quick, "runs": runs[0], "secs": secs,
            "split_date": meta0.get("split_date"), "split": G["split"],
            "base": {"train": _tr(b_tr), "test": _tr(b_te), "all": _tr(b_all)},
            "final": {"train": _tr(f_tr), "test": _tr(f_te), "all": _tr(f_all)},
            "changes": changes, "stages": stages, "tg": tg_block,
            "req": {"text": (opts or {}).get("req", ""), "goal": R["goal"], "understood": R["understood"],
                    "ignored": R["ignored"]},
            "goal_rep": goal_rep,
            "validation": {"level": level, "msgs": msgs},
            "mc": {"final": mc_f, "base": mc_b},
            "diag": {"buckets": _bucket_diag(tf_), "reach": reach,
                     "mae_w": ex_.get("mae_w"), "mfe_w": ex_.get("mfe_w"), "give_med": ex_.get("give_med"),
                     "by_reason": an.get("by_reason", [])},
            "warnings": warns,
            "apply": [{"path": p, "value": v} for c in changes for p, v in c["muts"]],
            "score_note": "স্কোর = নেট লাভ ÷ (সর্বোচ্চ ড্রডাউন + ২% মূলধন); বাছাইয়ে পাশের মানের সাথে মসৃণ করা হয় যাতে একক 'ভাগ্যবান' মান না জেতে।"}



# =====================================================================
#  Advisor v2 — রুল অ্যাব্লেশন, ফিল্টার মাইনিং, স্মার্ট সার্চ, রোলিং Walk-Forward
# =====================================================================
def _seg_edges(dates, k):
    """তারিখ-তালিকা (সাজানো, ইউনিক) → k টি প্রায় সমান ক্যালেন্ডার-ভাগের সীমা"""
    if not dates:
        return []
    n = len(dates)
    return [dates[min(n - 1, (n * i) // k)] for i in range(k)] + ["9999-12-31"]


def _slice(trades, lo, hi):
    return [t for t in trades if lo <= t["date"] < hi]


def _sc_basic(trs, cap, min_n=1):
    if len(trs) < min_n:
        return None
    st = calc_stats(trs, cap)
    return float(st["net"] / (abs(st["dd"]) + 0.02 * cap)), st



def mc_fan(trades, cap, n=500, seed=7):
    """বুটস্ট্র্যাপ Monte Carlo: ট্রেডের ক্রম ওলট-পালট করে ইকুইটির P5/P25/P50/P75/P95 ফ্যান ও DD বণ্টন"""
    if len(trades) < 10:
        return None
    a = np.array([t["net"] for t in trades], float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(n, len(a)))
    paths = np.cumsum(a[idx], axis=1)
    pk = np.maximum.accumulate(np.concatenate([np.zeros((n, 1)), paths], axis=1), axis=1)[:, 1:]
    mdd = (paths - pk).min(axis=1)
    q = np.percentile(paths, [5, 25, 50, 75, 95], axis=0)
    step = max(1, paths.shape[1] // 120)
    return {"p5": q[0][::step].round(0).tolist(), "p25": q[1][::step].round(0).tolist(), "p50": q[2][::step].round(0).tolist(),
            "p75": q[3][::step].round(0).tolist(), "p95": q[4][::step].round(0).tolist(),
            "dd_p50": float(np.percentile(mdd, 50)), "dd_p95": float(np.percentile(mdd, 5)),
            "end_p5": float(q[0][-1]), "end_p50": float(q[2][-1]), "end_p95": float(q[4][-1]),
            "p_profit": float(100 * (paths[:, -1] > 0).mean()), "p_ruin": float(100 * (paths.min(axis=1) < -0.5 * cap).mean()), "n": len(a), "step": step}


def _daily_curve(trades, dates):
    by = {}
    for t in trades:
        by[t["date"]] = by.get(t["date"], 0.0) + t["net"]
    c, out = 0.0, []
    for d in dates:
        c += by.get(d, 0.0)
        out.append(round(c, 0))
    return out


def advise2(D, raw, opts, progress=None):
    t0 = time.time()
    base = norm_settings(raw)
    G = base["general"]
    cap = G["capital"]
    on_cases = [i for i, c in enumerate(base["cases"]) if c["on"]]
    if not on_cases:
        raise ValueError("কোনো Case চালু নেই")
    ci = int((opts or {}).get("case", on_cases[0]))
    if ci not in on_cases:
        ci = on_cases[0]
    for i, c in enumerate(base["cases"]):
        c["on"] = (i == ci)               # শুধু নির্বাচিত Case বিশ্লেষণ
    if G["split"] <= 0:
        G["split"] = 70
    cp = "cases.%d." % ci
    runs = [0]
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("t", {})
    if len(cache) > 1500:
        cache.clear()
    est = 260

    def run(s):
        k = _ck(s)
        if k not in cache:
            cache[k] = backtest(D, s, light="trades")
            runs[0] += 1
            if progress:
                progress(min(0.96, runs[0] / est))
        return cache[k]

    b = run(base)
    bt = b["trades"]
    if len(bt) < 25:
        raise ValueError("মোট ট্রেড মাত্র %d — v2 বিশ্লেষণের জন্য অন্তত ৫০+ ট্রেড দরকার। তারিখ-সীমা বাড়ান।" % len(bt))
    split_date = b["meta"].get("split_date")
    dates = sorted({t["date"] for t in bt})
    K = int(min(8, max(3, len(bt) // 25)))
    edges = _seg_edges(sorted({day_str(d) for d in D.du.tolist() if day_str(d) >= (b["meta"].get("from") or "")
                               and day_str(d) <= (b["meta"].get("to") or "9999")}), K)
    min_split = lambda trs: (_slice(trs, "0000", split_date), _slice(trs, split_date, "9999")) if split_date else (trs, [])

    def ssc(trs):
        r = _sc_basic(trs, cap)
        return (r[0] if r else None), (r[1] if r else calc_stats([], cap))

    def seg_pos(trs):
        pos = 0
        for i in range(K):
            sl_ = _slice(trs, edges[i], edges[i + 1])
            if sl_ and sum(t["net"] for t in sl_) > 0:
                pos += 1
        return pos / float(K)

    def robust(trs):
        """पूरा-সময়ের স্কোর × (০.৫ + ০.৫ × কতগুলো সময়-ভাগে লাভ)"""
        r = _sc_basic(trs, cap, 10)
        if r is None:
            return None
        return r[0] * (0.5 + 0.5 * seg_pos(trs))

    base_rob = robust(bt)
    out = {"case": base["cases"][ci]["name"], "case_idx": ci, "K": K, "n_base": len(bt), "split_date": split_date}

    # ---------------- ১) Rule Ablation ----------------
    abl = []
    ents = base["cases"][ci]["entry"]
    live_idx = [i for i, sl_ in enumerate(ents) if sl_.get("on", True)]
    if len(live_idx) > 1:
        for i in live_idx:
            s = copy.deepcopy(base)
            s["cases"][ci]["entry"][i]["on"] = False
            r = run(s)["trades"]
            tr_a, te_a = min_split(r)
            tr_b, te_b = min_split(bt)
            sa, sta = ssc(tr_a); sb_, stb = ssc(tr_b)
            ta, stte = ssc(te_a); tb, stteb = ssc(te_b)
            l, op, rr_ = ents[i]["l"], ents[i]["op"], ents[i]["r"]
            abl.append({"idx": i, "rule": "%s %s %s%s" % (l, op, rr_, (" " + str(ents[i].get("num"))) if rr_ == "number" else ""),
                        "n": len(r), "d_net": float(sum(t["net"] for t in r) - sum(t["net"] for t in bt)),
                        "d_train": float(sta["net"] - stb["net"]), "d_test": float(stte["net"] - stteb["net"]),
                        "pf": float(calc_stats(r, cap)["pf"]), "dd": float(calc_stats(r, cap)["dd"]),
                        "dd_base": float(calc_stats(bt, cap)["dd"]), "rob": robust(r)})
    out["ablation"] = abl

    # ---------------- ২) Filter Mining ----------------
    filt = []
    try:
        Sx = SRC_CACHE["v"][0] if SRC_CACHE.get("D") is D else None
        if Sx is None or SRC_CACHE.get("k") is None:
            backtest(D, base, light="trades")
            Sx = SRC_CACHE["v"][0]
    except Exception:
        Sx = None
    mined = []
    if Sx is not None and len(bt) >= 40:
        tr_b, te_b = min_split(bt)
        def val(name, t):
            a = Sx.get(name)
            if a is None:
                return None
            v = a[t["ib"]]
            return None if v is None or not np.isfinite(v) else float(v)
        feats = ["adx", "rsi", "bodyatr", "cprw", "gap", "bbw", "minsopen", "atr"]
        cands = []
        for f in feats:
            vals = np.array([val(f, t) if val(f, t) is not None else np.nan for t in tr_b], float)
            ok = np.isfinite(vals)
            if ok.sum() < 30:
                continue
            for q in (20, 30, 40, 50, 60, 70, 80):
                thr = float(np.round(np.percentile(vals[ok], q), 2))
                for op in ("above", "below"):
                    keep = ok & ((vals > thr) if op == "above" else (vals < thr))
                    if keep.sum() < max(20, 0.4 * len(tr_b)):
                        continue
                    kt = [t for t, k in zip(tr_b, keep) if k]
                    r_ = _sc_basic(kt, cap, 20)
                    if r_:
                        cands.append((r_[0], {"l": f, "op": op, "r": "number", "num": thr}))
        # তুলনামূলক: ভলিউম, DI, VWAP
        for desc, l_, op_, r_, mul in (("volume > volsma", "volume", "above", "volsma", 1.0), ("volume > 1.5×volsma", "volume", "above", "volsma", 1.5),
                                       ("DI+ > DI-", "dip", "above", "dim", 1.0), ("DI- > DI+", "dim", "above", "dip", 1.0),
                                       ("close > vwap", "close", "above", "vwap", 1.0), ("close < vwap", "close", "below", "vwap", 1.0)):
            keep, kt = [], []
            for t in tr_b:
                a, c_ = val(l_, t), val(r_, t)
                if a is None or c_ is None:
                    continue
                if (a > c_ * mul) if op_ == "above" else (a < c_ * mul):
                    kt.append(t)
            if len(kt) >= max(20, 0.4 * len(tr_b)):
                r2 = _sc_basic(kt, cap, 20)
                if r2:
                    cands.append((r2[0], {"l": l_, "op": op_, "r": r_, "mul": mul, "num": 0.0}))
        cands.sort(key=lambda x: -x[0])
        base_sc = _sc_basic(tr_b, cap)[0]
        seen = set()
        cur_s = copy.deepcopy(base)
        cur_trades = bt
        for rnd in range(2):          # সর্বোচ্চ ২টি ফিল্টার (লোভী পদ্ধতি), প্রতিটি আসল ইঞ্জিনে যাচাই
            best = None
            for sc0, sl_ in cands[:10]:
                key = json.dumps(sl_, sort_keys=True)
                if key in seen:
                    continue
                s = copy.deepcopy(cur_s)
                ns = slot(sl_["l"], sl_["op"], sl_["r"], sl_.get("num", 0.0), mul=sl_.get("mul", 1.0), join="AND")
                s["cases"][ci]["entry"].append(ns)
                r = run(s)["trades"]
                a_tr, a_te = min_split(r)
                p_tr, p_te = min_split(cur_trades)
                sa, sta = ssc(a_tr); sp_, stp = ssc(p_tr)
                ta_, stta = ssc(a_te); tp_, sttp = ssc(p_te)
                if sa is None or sp_ is None:
                    continue
                rec = {"rule": "%s %s %s" % (sl_["l"], sl_["op"], (sl_["r"] if sl_["r"] != "number" else sl_["num"]) if sl_.get("mul", 1.0) == 1.0 else "%s×%s" % (sl_["mul"], sl_["r"])),
                       "n": len(r), "d_train": float(sta["net"] - stp["net"]), "d_test": float(stta["net"] - sttp["net"]),
                       "dd_tr": float(sta["dd"]), "dd_tr_prev": float(stp["dd"]), "dd_te": float(stta["dd"]), "dd_te_prev": float(sttp["dd"]),
                       "n_tr": len(a_tr), "n_te": len(a_te), "pf_te": float(stta["pf"]), "slot": sl_, "round": rnd + 1,
                       "rob": robust(r), "rob_prev": robust(cur_trades)}
                rec["ok"] = bool(rec["d_test"] >= 0 and stta["net"] > 0 and (rec["rob"] or -9) > (rec["rob_prev"] or -9) * 1.03)
                seen.add(key)
                filt.append(rec)
                if rec["ok"] and (best is None or (sa > best[0])):
                    best = (sa, rec, s, r)
            if best is None:
                break
            cur_s, cur_trades = best[2], best[3]
            best[1]["chosen"] = True
        out["filter_settings_entry"] = cur_s["cases"][ci]["entry"]
    out["filters"] = filt

    # ---------------- ৩) স্মার্ট সার্চ (Stage A random + Stage B hill-climb) ----------------
    c0 = base["cases"][ci]
    L0 = G["lots"]
    grid = {
        "strike": [-2, -1, 0, 1, 2] if c0["strike"]["mode"] == "offset" else [100, 150, 200, 300, 400],
        "sl": [None, 8, 10, 12, 15, 20, 25, 30, 40],
        "tp": [None, 30, 50, 80, 120, ("rr", 1.5), ("rr", 2.0), ("rr", 3.0)],
        "trail": [None] + [("pct", v, a) for v in (8, 10, 15, 20) for a in (0, 10, 20)] + [("step", 10, 5), ("step", 15, 10), ("step", 20, 10), ("step", 30, 15)],
        "be": [None, 10, 15, 20],
        "ts": [0, 15, 30, 45, 60, 90],
    }
    order = list(grid)
    cur_i = {}
    def to_idx(k):
        c = c0
        if k == "strike":
            v = c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"]
        elif k == "sl":
            v = None if c["sl"]["mode"] == "none" else (c["sl"]["val"] if c["sl"]["mode"] == "pct" else "x")
        elif k == "tp":
            v = None if c["tp"]["mode"] == "none" else (c["tp"]["val"] if c["tp"]["mode"] == "pct" else (("rr", c["tp"]["val"]) if c["tp"]["mode"] == "rr" else "x"))
        elif k == "trail":
            m = c["trail"]["mode"]
            v = None if m == "none" else (("pct", c["trail"]["val"], c["trail"]["act"]) if m == "pct" else ("step", c["trail"]["trig"], c["trail"]["move"]) if c["trail"].get("unit", "pct") == "pct" else "x")
        elif k == "be":
            v = (c["be"]["val"] if c["be"]["on"] else None)
        else:
            v = c.get("time_stop", 0) or 0
        for i, g in enumerate(grid[k]):
            if (isinstance(g, tuple) or g is None) and g == v:
                return i
            if not isinstance(g, tuple) and g is not None and v is not None and not isinstance(v, tuple) and v != "x" and abs(float(g) - float(v)) < 1e-9:
                return i
        return None
    for k in order:
        cur_i[k] = to_idx(k)

    def build(idx):
        s = copy.deepcopy(base)
        c = s["cases"][ci]
        k = idx["strike"]; g = grid["strike"][k] if k is not None else None
        if g is not None:
            if c["strike"]["mode"] == "offset":
                c["strike"]["off"] = g
            else:
                c["strike"]["prem"] = g
        k = idx["sl"]
        if k is not None:
            g = grid["sl"][k]
            c["sl"] = {"mode": "none", "val": c["sl"]["val"]} if g is None else {"mode": "pct", "val": float(g)}
        k = idx["tp"]
        if k is not None:
            g = grid["tp"][k]
            c["tp"] = {"mode": "none", "val": c["tp"]["val"]} if g is None else ({"mode": "rr", "val": g[1]} if isinstance(g, tuple) else {"mode": "pct", "val": float(g)})
        k = idx["trail"]
        if k is not None:
            g = grid["trail"][k]
            if g is None:
                c["trail"]["mode"] = "none"
            elif g[0] == "pct":
                c["trail"].update(mode="pct", val=float(g[1]), act=float(g[2]))
            else:
                c["trail"].update(mode="step", unit="pct", trig=float(g[1]), move=float(g[2]))
        k = idx["be"]
        if k is not None:
            g = grid["be"][k]
            c["be"]["on"] = g is not None
            if g is not None:
                c["be"]["val"] = float(g)
        k = idx["ts"]
        if k is not None:
            c["time_stop"] = grid["ts"][k]
        return s

    pool = {}           # json(idx) -> (idx, trades)
    def ev_idx(idx):
        kk = json.dumps(idx, sort_keys=True)
        if kk not in pool:
            pool[kk] = (dict(idx), run(build(idx))["trades"])
        return pool[kk]
    rng = np.random.default_rng(11)
    ev_idx(dict(cur_i))
    nA = 40
    for _ in range(nA):
        idx = {k: int(rng.integers(0, len(grid[k]))) for k in order}
        for k in order:                      # স্ট্রাইক মোড prem হলে বর্তমান-ভিত্তিক থাকুক
            pass
        ev_idx(idx)
    def top(n):
        sc = [(robust(tr) , kk) for kk, (ix, tr) in pool.items()]
        sc = [(a, kk) for a, kk in sc if a is not None]
        sc.sort(reverse=True)
        return [kk for a, kk in sc[:n]]
    for rnd in range(3):
        for kk in top(5):
            ix = dict(pool[kk][0])
            for k in order:
                for dlt in (-1, 1):
                    j = (ix[k] if ix[k] is not None else 0) + dlt
                    if 0 <= j < len(grid[k]):
                        ni = dict(ix)
                        ni[k] = j
                        ev_idx(ni)
        if runs[0] > 230:
            break

    # ---------------- ৪) Walk-Forward (পুল থেকে নির্বাচন, শুধু ট্রেন-অংশে) ----------------
    items = list(pool.items())
    base_kk = json.dumps(dict(cur_i), sort_keys=True)
    wfo = []
    oos_all, oos_base, is_sc = [], [], []
    tr_len = max(2, K - 2)
    for w in range(0, K - tr_len):
        lo, mid, hi = edges[w], edges[w + tr_len], edges[w + tr_len + 1]
        best_kk, best_sc = None, None
        for kk, (ix, tr) in items:
            r = _sc_basic(_slice(tr, lo, mid), cap, 8)
            if r and (best_sc is None or r[0] > best_sc):
                best_kk, best_sc = kk, r[0]
        if best_kk is None:
            continue
        o = _slice(pool[best_kk][1], mid, hi)
        ob = _slice(pool[base_kk][1], mid, hi)
        oos_all += o
        oos_base += ob
        wfo.append({"train": "%s→%s" % (lo[:7], mid[:7]), "test": "%s→%s" % (mid[:7], hi[:7] if hi != "9999-12-31" else "শেষ"),
                    "net_oos": float(sum(t["net"] for t in o)), "net_base": float(sum(t["net"] for t in ob)), "n_oos": len(o),
                    "net_is": float(sum(t["net"] for t in _slice(pool[best_kk][1], lo, mid)))})
    so, sb_ = calc_stats(oos_all, cap), calc_stats(oos_base, cap)
    is_net = sum(w["net_is"] for w in wfo)
    oos_net = sum(w["net_oos"] for w in wfo)
    wfe = (oos_net / (is_net * (1.0))) * (tr_len / 1.0) if is_net > 0 else 0.0     # প্রতি-সময়-ভাগে OOS ÷ IS
    out["wfo"] = {"windows": wfo, "oos": {"n": so["n"], "net": so["net"], "pf": so["pf"], "dd": so["dd"], "win": so["win"]},
                  "base": {"n": sb_["n"], "net": sb_["net"], "pf": sb_["pf"], "dd": sb_["dd"], "win": sb_["win"]},
                  "wfe": float(wfe), "tr_len": tr_len}

    # ---------------- ৫) চূড়ান্ত সাজেশন ----------------
    ranked = sorted([(robust(tr), kk) for kk, (ix, tr) in items if robust(tr) is not None], reverse=True)
    best_kk = ranked[0][1] if ranked else base_kk
    bix, btr = pool[best_kk]
    bs = build(bix)
    if out.get("filter_settings_entry"):
        pass
    # ফিল্টার + সেরা এক্সিট একসাথে চালিয়ে যাচাই
    comb = copy.deepcopy(bs)
    if out.get("filter_settings_entry"):
        comb["cases"][ci]["entry"] = out["filter_settings_entry"]
    comb_tr = run(comb)["trades"]

    # ---------------- ৩ক) ইন্ডিকেটর-প্যারামিটার ও এন্ট্রি-থ্রেশহোল্ড সার্চ (প্রতিবেশী-যাচাইসহ) ----------------
    IND_MAP = {"ma1": [("ind.ma1.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma2": [("ind.ma2.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma3": [("ind.ma3.len", [10, 20, 21, 34, 50, 100])],
               "rsi": [("ind.rsi.len", [7, 9, 14, 21])], "adx": [("ind.adx.len", [7, 10, 14, 20])], "dip": [("ind.adx.len", [7, 10, 14, 20])], "dim": [("ind.adx.len", [7, 10, 14, 20])],
               "atr": [("ind.atr.len", [7, 10, 14, 20])], "bodyatr": [("ind.atr.len", [7, 10, 14, 20])],
               "st1": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])], "st1dir": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])],
               "st2": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])], "st2dir": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])],
               "bbup": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])], "bblow": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
               "bbmid": [("ind.bb.len", [14, 20, 30])], "bbw": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
               "donhi": [("ind.don.n", [10, 15, 20, 30])], "donlo": [("ind.don.n", [10, 15, 20, 30])], "orbh": [("ind.orb.mins", [5, 15, 30])], "orbl": [("ind.orb.mins", [5, 15, 30])]}
    cands_i = []
    seen_p = set()
    for sl_i, sl_ in enumerate(comb["cases"][ci]["entry"]):
        if not sl_.get("on", True):
            continue
        for k_ in ("l", "r"):
            for pth, gv in IND_MAP.get(sl_[k_], []):
                if pth not in seen_p:
                    seen_p.add(pth)
                    cands_i.append(("ind", pth, gv))
        if sl_["r"] == "number":
            v0 = float(sl_.get("num", 0))
            if sl_["l"] in ("rsi",):
                gv = [round(v0 + d, 2) for d in (-10, -5, 5, 10)]
            elif v0 != 0:
                gv = [round(v0 * f, 2) for f in (0.7, 0.85, 1.15, 1.3)]
            else:
                gv = []
            if gv:
                cands_i.append(("slot", "cases.%d.entry.%d.num" % (ci, sl_i), gv))
    ind_rows = []
    cur_s, cur_tr = comb, comb_tr
    n_ind = 0
    for kind_, pth, gv in cands_i:
        if n_ind >= 30:
            break
        base_v = None
        try:
            o_ = cur_s
            for kk in pth.split("."):
                o_ = o_[int(kk)] if isinstance(o_, list) else o_[kk]
            base_v = o_
        except Exception:
            continue
        r0 = robust(cur_tr)
        best = None
        for v in gv:
            if v == base_v:
                continue
            s2 = copy.deepcopy(cur_s)
            set_path(s2, pth, v)
            try:
                tr2 = run(s2)["trades"]
            except Exception:
                continue
            n_ind += 1
            rb = robust(tr2)
            if rb is None or r0 is None:
                continue
            a_tr, a_te = min_split(tr2)
            p_tr, p_te = min_split(cur_tr)
            _, sta = ssc(a_tr); _, stp = ssc(p_tr); _, stta = ssc(a_te); _, sttp = ssc(p_te)
            rec = {"param": pth, "from": base_v, "to": v, "d_train": float(sta["net"] - stp["net"]), "d_test": float(stta["net"] - sttp["net"]), "n": len(tr2), "rob": rb, "rob_prev": r0}
            rec["ok"] = bool(rb > r0 * 1.05 and rec["d_test"] >= 0 and len(tr2) >= 0.6 * len(cur_tr))
            ind_rows.append(rec)
            if rec["ok"] and (best is None or rb > best[0]):
                best = (rb, v, s2, tr2, rec)
        if best:
            # প্ল্যাটো-যাচাই: নির্বাচিত মানের দুই পাশের মান অন্তত ৮৫% স্কোর ধরে রাখতে হবে
            gl = sorted(set([x for x in gv] + [base_v]), key=lambda z: float(z))
            ix = gl.index(best[1])
            nb = [gl[j] for j in (ix - 1, ix + 1) if 0 <= j < len(gl)]
            okp = True
            for v in nb:
                s3 = copy.deepcopy(cur_s)
                set_path(s3, pth, v)
                try:
                    r3 = robust(run(s3)["trades"])
                except Exception:
                    r3 = None
                if r3 is None or r3 < best[0] * 0.85:
                    okp = False
            best[4]["plateau"] = bool(okp)
            if okp:
                best[4]["chosen"] = True
                cur_s, cur_tr = best[2], best[3]
    out["ind_search"] = ind_rows
    if cur_s is not comb:
        comb, comb_tr = cur_s, cur_tr
    def pack(trs):
        a, b2 = min_split(trs)
        return {"all": _tr(calc_stats(trs, cap)), "train": _tr(calc_stats(a, cap)), "test": _tr(calc_stats(b2, cap)),
                "seg_pos": seg_pos(trs), "rob": robust(trs)}
    out["base"] = pack(bt)
    out["exit_best"] = pack(btr)
    out["final"] = pack(comb_tr)
    alld = sorted({t["date"] for t in bt} | {t["date"] for t in comb_tr})
    out["curves"] = {"dates": alld, "base": _daily_curve(bt, alld), "final": _daily_curve(comb_tr, alld), "split": split_date}
    out["mc"] = {"base": mc_fan(bt, cap), "final": mc_fan(comb_tr, cap)}
    # পরিবর্তনের তালিকা (settings diff)
    chg = []
    def addc(label, a, b2, muts):
        if a != b2:
            chg.append({"label": label, "from": a, "to": b2, "muts": muts})
    cb, cn = base["cases"][ci], comb["cases"][ci]
    addc("স্ট্রাইক", cb["strike"]["off"] if cb["strike"]["mode"] == "offset" else cb["strike"]["prem"],
         cn["strike"]["off"] if cn["strike"]["mode"] == "offset" else cn["strike"]["prem"],
         [(cp + "strike.off", cn["strike"]["off"])] if cn["strike"]["mode"] == "offset" else [(cp + "strike.prem", cn["strike"]["prem"])])
    addc("SL", (cb["sl"]["mode"], cb["sl"]["val"]), (cn["sl"]["mode"], cn["sl"]["val"]), [(cp + "sl.mode", cn["sl"]["mode"]), (cp + "sl.val", cn["sl"]["val"])])
    addc("টার্গেট", (cb["tp"]["mode"], cb["tp"]["val"]), (cn["tp"]["mode"], cn["tp"]["val"]), [(cp + "tp.mode", cn["tp"]["mode"]), (cp + "tp.val", cn["tp"]["val"])])
    tk = lambda c: (c["trail"]["mode"], c["trail"].get("val"), c["trail"].get("act"), c["trail"].get("trig"), c["trail"].get("move"))
    addc("ট্রেইলিং", tk(cb), tk(cn), [(cp + "trail.mode", cn["trail"]["mode"]), (cp + "trail.val", cn["trail"].get("val")), (cp + "trail.act", cn["trail"].get("act")),
                                    (cp + "trail.unit", cn["trail"].get("unit", "pct")), (cp + "trail.trig", cn["trail"].get("trig")), (cp + "trail.move", cn["trail"].get("move"))])
    addc("ব্রেকইভেন", (cb["be"]["on"], cb["be"]["val"]), (cn["be"]["on"], cn["be"]["val"]), [(cp + "be.on", cn["be"]["on"]), (cp + "be.val", cn["be"]["val"])])
    addc("টাইম-স্টপ", cb.get("time_stop", 0), cn.get("time_stop", 0), [(cp + "time_stop", cn.get("time_stop", 0))])
    for r_ in out["ind_search"]:
        if r_.get("chosen"):
            addc("ইন্ডিকেটর/থ্রেশহোল্ড " + r_["param"], r_["from"], r_["to"], [(r_["param"], r_["to"])])
    if out.get("filter_settings_entry") and len(out["filter_settings_entry"]) != len(cb["entry"]):
        addc("এন্ট্রি ফিল্টার", len(cb["entry"]), len(out["filter_settings_entry"]), [(cp + "entry", out["filter_settings_entry"])])
    out["changes"] = chg
    out["apply"] = [{"path": p, "value": v} for c in chg for p, v in c["muts"]]
    # রায়
    msgs, level = [], "pass"
    w = out["wfo"]
    if len(wfo) == 0:
        level = "warn"
        msgs.append("Walk-Forward চালানোর মতো পর্যাপ্ত সময়-ভাগ নেই — যাচাই দুর্বল।")
    else:
        if w["oos"]["net"] <= 0:
            level = "fail"
            msgs.append("Walk-Forward: অদেখা সময়ে (OOS) প্রক্রিয়াটির মোট নেট ঋণাত্মক — এই স্ট্র্যাটেজিতে টিউনিং ভরসাযোগ্য নয়।")
        elif w["oos"]["net"] < w["base"]["net"]:
            level = "warn"
            msgs.append("Walk-Forward: টিউনিং করা সেটিং অদেখা সময়ে বর্তমান সেটিংয়ের চেয়ে ভালো করেনি (OOS %s ₹ বনাম %s ₹)।" % (round(w["oos"]["net"]), round(w["base"]["net"])))
        else:
            msgs.append("Walk-Forward: অদেখা সময়ে টিউনিং বর্তমানের চেয়ে ভালো (OOS %s ₹ বনাম %s ₹)।" % (round(w["oos"]["net"]), round(w["base"]["net"])))
        if w["wfe"] < 0.5 and w["wfe"] != 0:
            level = "warn" if level == "pass" else level
            msgs.append("WFE %.0f%% (৫০%%-এর নিচে): ইন-স্যাম্পলের লাভ অদেখা সময়ে অর্ধেকের কম টিকেছে।" % (w["wfe"] * 100))
    fa, ba = out["final"], out["base"]
    if fa["seg_pos"] < 0.6:
        level = "warn" if level == "pass" else level
        msgs.append("সাজেশনে মাত্র %.0f%% সময়-ভাগে লাভ — ধারাবাহিকতা কম।" % (fa["seg_pos"] * 100))
    if fa["test"]["net"] < ba["test"]["net"]:
        level = "warn" if level == "pass" else level
        msgs.append("চূড়ান্ত সাজেশন TEST-অংশে (%s ₹) বর্তমানের (%s ₹) চেয়ে খারাপ।" % (round(fa["test"]["net"]), round(ba["test"]["net"])))
    if not chg:
        level = "keep"
        msgs.append("বর্তমান সেটিংই সার্চে সেরা — বদলানোর স্পষ্ট কারণ পাওয়া যায়নি।")
    out["validation"] = {"level": level, "msgs": msgs}
    out["runs"] = runs[0]
    out["secs"] = time.time() - t0
    out["pool"] = len(pool)
    out["warnings"] = ["সব ফল ঐতিহাসিক ডেটার ওপর; ট্রেড-সংখ্যা কম হলে (১০০-র নিচে) যেকোনো সাজেশন অস্থির।",
                       "সার্চে ~%d সেটিং-সংযোগ চালানো হয়েছে; বেশি চেষ্টা = বেশি ভাগ্যের ঝুঁকি, তাই রায় Walk-Forward-এর অদেখা অংশ দেখে নিন।" % len(pool)]
    return out


# =====================================================================
#  Advisor v3 — জিরো-লিকেজ কোয়ান্ট বিশেষজ্ঞ (BUY/SELL সচেতন)
#   * সব বাছাই/র‍্যাংকিং শুধু TRAIN-এ; TEST কেবল শেষে রিপোর্টে
#   * Walk-Forward-এর পুল অনির্দেশিত (র‍্যান্ডম + বর্তমানের প্রতিবেশী) — ভবিষ্যৎ দেখে বাছা নয়
#   * এন্ট্রি + এক্সিট রুল অ্যাব্লেশন, ফিল্টার মাইনিং (বৈচিত্র্যসহ), ইন্ডিকেটর/থ্রেশহোল্ড সার্চ
#   * ডায়াগনসিস, পারটারবেশন টেস্ট, ৩ প্রোফাইল (Safe/Balanced/Aggressive), হেলথ স্কোর
# =====================================================================
ADV3_IND_MAP = {"ma1": [("ind.ma1.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma2": [("ind.ma2.len", [5, 8, 9, 10, 13, 20, 21, 34, 50])], "ma3": [("ind.ma3.len", [10, 20, 21, 34, 50, 100])],
                "rsi": [("ind.rsi.len", [7, 9, 14, 21])], "adx": [("ind.adx.len", [7, 10, 14, 20])], "dip": [("ind.adx.len", [7, 10, 14, 20])], "dim": [("ind.adx.len", [7, 10, 14, 20])],
                "atr": [("ind.atr.len", [7, 10, 14, 20])], "bodyatr": [("ind.atr.len", [7, 10, 14, 20])],
                "st1": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])], "st1dir": [("ind.st1.len", [7, 10, 14]), ("ind.st1.mult", [1.0, 1.5, 2.0, 2.5, 3.0])],
                "st2": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])], "st2dir": [("ind.st2.len", [7, 10, 14]), ("ind.st2.mult", [2.0, 2.5, 3.0, 4.0])],
                "bbup": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])], "bblow": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
                "bbmid": [("ind.bb.len", [14, 20, 30])], "bbw": [("ind.bb.len", [14, 20, 30]), ("ind.bb.mult", [1.5, 2.0, 2.5])],
                "donhi": [("ind.don.n", [10, 15, 20, 30])], "donlo": [("ind.don.n", [10, 15, 20, 30])], "orbh": [("ind.orb.mins", [5, 15, 30])], "orbl": [("ind.orb.mins", [5, 15, 30])]}


def _fmt_leg_val(v):
    if v is None:
        return "নেই"
    if isinstance(v, tuple):
        return "RR %g" % v[1] if v[0] == "rr" else ("ট্রেইল %g%% (চালু %g%%)" % (v[1], v[2]) if v[0] == "pct" else "স্টেপ %g%% → %g%%" % (v[1], v[2]))
    return "%g" % v if isinstance(v, (int, float)) else str(v)


def advise3(D, raw, opts, progress=None):
    t0 = time.time()
    base = norm_settings(raw)
    G = base["general"]
    cap = float(G["capital"])
    on_cases = [i for i, c in enumerate(base["cases"]) if c["on"]]
    if not on_cases:
        raise ValueError("কোনো Case চালু নেই")
    ci = int((opts or {}).get("case", on_cases[0]))
    if ci not in on_cases:
        ci = on_cases[0]
    for i, c in enumerate(base["cases"]):
        c["on"] = (i == ci)
    if G["split"] <= 0:
        G["split"] = 70
    cp = "cases.%d." % ci
    c0 = base["cases"][ci]
    multi = len(c0["legs"]) > 1
    sell_side = (c0["legs"][0]["action"] == "SELL") if not multi else any(l["action"] == "SELL" and l["role"] == "main" for l in c0["legs"])
    runs = [0]
    if ADV_CACHE.get("D") is not D:
        ADV_CACHE.clear()
        ADV_CACHE["D"] = D
    cache = ADV_CACHE.setdefault("t3", {})
    if len(cache) > 1800:
        cache.clear()
    lite = multi                       # মাল্টি-লেগ ব্যাকটেস্ট ভারী — সার্চের বাজেট ছোট
    EST = 150 if lite else 300

    def run(s):
        k = _ck(s)
        if k not in cache:
            cache[k] = backtest(D, s, light="trades")
            runs[0] += 1
            if progress:
                progress(min(0.97, runs[0] / EST))
        return cache[k]

    b = run(base)
    bt = b["trades"]
    if len(bt) < 40:
        raise ValueError("মোট ট্রেড মাত্র %d — Advisor-এর জন্য অন্তত ৫০+ ট্রেড দরকার। তারিখ-সীমা বাড়ান বা শর্ত শিথিল করুন।" % len(bt))
    split_date = b["meta"].get("split_date") or "9999-12-31"
    lo_d, hi_d = (b["meta"].get("from") or ""), (b["meta"].get("to") or "9999")
    all_days = sorted({day_str(d) for d in D.du.tolist() if lo_d <= day_str(d) <= hi_d})
    train_days = [d for d in all_days if d < split_date]
    TR = lambda trs: [t for t in trs if t["date"] < split_date]
    TE = lambda trs: [t for t in trs if t["date"] >= split_date]
    bt_tr = TR(bt)
    if len(bt_tr) < 25:
        raise ValueError("TRAIN অংশে মাত্র %d ট্রেড — Train/Test স্প্লিট বদলান বা ডেটা বাড়ান।" % len(bt_tr))
    Ktr = int(min(6, max(3, len(bt_tr) // 20)))
    ed_tr = _seg_edges(train_days, Ktr)
    K = int(min(8, max(4, len(bt) // 25)))
    ed_all = _seg_edges(all_days, K)

    def seg_pos_tr(trs):
        pos = 0
        for i in range(Ktr):
            sl_ = _slice(trs, ed_tr[i], ed_tr[i + 1])
            if sl_ and sum(t["net"] for t in sl_) > 0:
                pos += 1
        return pos / float(Ktr)

    def seg_pos_all(trs):
        pos = 0
        for i in range(K):
            sl_ = _slice(trs, ed_all[i], ed_all[i + 1])
            if sl_ and sum(t["net"] for t in sl_) > 0:
                pos += 1
        return pos / float(K)

    def tscore(trs):
        """শুধু TRAIN-ভিত্তিক স্কোর: নেট÷(DD+২%মূলধন) × (০.৫+০.৫×ট্রেন-সাব-সেগমেন্টে লাভের হার)"""
        tr = TR(trs)
        if len(tr) < max(10, int(0.55 * len(bt_tr))):
            return None
        st = calc_stats(tr, cap)
        return float(st["net"] / (abs(st["dd"]) + 0.02 * cap)) * (0.5 + 0.5 * seg_pos_tr(tr))

    st_b = lambda trs: calc_stats(trs, cap)
    base_ts = tscore(bt)
    out = {"case": c0["name"], "case_idx": ci, "K": K, "n_base": len(bt), "split_date": split_date, "multi": multi,
           "side": "SELL" if sell_side else "BUY", "n_train": len(bt_tr), "n_test": len(TE(bt))}

    # ============ নব (knob) সংজ্ঞা — BUY/SELL সচেতন ============
    knobs = []

    def knob(key, label, vals, setter, getter):
        knobs.append({"key": key, "label": label, "vals": vals, "set": setter, "get": getter})

    if not multi:
        def g_strike(s):
            c = s["cases"][ci]
            return c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"] if c["strike"]["mode"] == "prem" else None

        def s_strike(s, v):
            c = s["cases"][ci]
            if c["strike"]["mode"] == "offset":
                c["strike"]["off"] = int(v)
            elif c["strike"]["mode"] == "prem":
                c["strike"]["prem"] = float(v)
        if c0["strike"]["mode"] == "offset":
            knob("strike", "স্ট্রাইক (ATM-অফসেট)", list(range(0, 11)) if sell_side else list(range(-2, 4)), s_strike, g_strike)
        elif c0["strike"]["mode"] == "prem":
            knob("strike", "প্রিমিয়াম-স্ট্রাইক ₹", [20, 40, 60, 90, 130, 180, 250] if sell_side else [100, 150, 200, 300, 400, 500], s_strike, g_strike)

        def s_sl(s, v):
            c = s["cases"][ci]
            c["sl"] = {"mode": "none", "val": c["sl"]["val"]} if v is None else {"mode": "pct", "val": float(v)}
        knob("sl", "স্টপ-লস %", [None, 15, 25, 35, 50, 70, 100] if sell_side else [None, 8, 10, 12, 15, 20, 25, 30, 40], s_sl,
             lambda s: None if s["cases"][ci]["sl"]["mode"] == "none" else (s["cases"][ci]["sl"]["val"] if s["cases"][ci]["sl"]["mode"] == "pct" else "x"))

        def s_tp(s, v):
            c = s["cases"][ci]
            if v is None:
                c["tp"] = {"mode": "none", "val": c["tp"]["val"]}
            elif isinstance(v, tuple):
                c["tp"] = {"mode": "rr", "val": float(v[1])}
            else:
                c["tp"] = {"mode": "pct", "val": float(v)}

        def g_tp(s):
            t = s["cases"][ci]["tp"]
            return None if t["mode"] == "none" else (t["val"] if t["mode"] == "pct" else ("rr", t["val"]) if t["mode"] == "rr" else "x")
        knob("tp", "টার্গেট", [None, 20, 30, 40, 50, 65, 85] if sell_side else [None, 20, 30, 50, 80, 120, 150, ("rr", 1.5), ("rr", 2.0), ("rr", 3.0)], s_tp, g_tp)

        def s_trail(s, v):
            c = s["cases"][ci]
            if v is None:
                c["trail"]["mode"] = "none"
            elif v[0] == "pct":
                c["trail"].update(mode="pct", val=float(v[1]), act=float(v[2]))
            else:
                c["trail"].update(mode="step", unit="pct", trig=float(v[1]), move=float(v[2]))

        def g_trail(s):
            t = s["cases"][ci]["trail"]
            return None if t["mode"] == "none" else (("pct", t["val"], t["act"]) if t["mode"] == "pct" else ("step", t["trig"], t["move"]) if t.get("unit", "pct") == "pct" else "x")
        knob("trail", "ট্রেইলিং", [None] + [("pct", v, a) for v in (8, 10, 15, 20) for a in (0, 10, 20)] + [("step", 10, 5), ("step", 15, 10), ("step", 20, 10), ("step", 30, 15)], s_trail, g_trail)

        def s_be(s, v):
            c = s["cases"][ci]
            c["be"]["on"] = v is not None
            if v is not None:
                c["be"]["val"] = float(v)
        knob("be", "ব্রেকইভেন", [None, 10, 15, 20, 30], s_be, lambda s: s["cases"][ci]["be"]["val"] if s["cases"][ci]["be"]["on"] else None)
    else:
        mains = [k for k, l in enumerate(c0["legs"]) if l["role"] == "main"]
        lp = lambda k: "legs"

        def s_lsl(s, v):
            for k in mains:
                l = s["cases"][ci]["legs"][k]
                l["sl"] = {"mode": "none", "val": l["sl"]["val"]} if v is None else {"mode": "pct", "val": float(v)}
        knob("sl", "মেইন-লেগ SL %", [None, 25, 35, 50, 70, 100] if sell_side else [None, 10, 15, 20, 30, 40], s_lsl,
             lambda s: None if s["cases"][ci]["legs"][mains[0]]["sl"]["mode"] == "none" else s["cases"][ci]["legs"][mains[0]]["sl"]["val"])

        def s_ltp(s, v):
            for k in mains:
                l = s["cases"][ci]["legs"][k]
                l["tp"] = {"mode": "none", "val": l["tp"]["val"]} if v is None else {"mode": "pct", "val": float(v)}
        knob("tp", "মেইন-লেগ TP %", [None, 20, 35, 50, 70, 85] if sell_side else [None, 30, 50, 80, 120], s_ltp,
             lambda s: None if s["cases"][ci]["legs"][mains[0]]["tp"]["mode"] == "none" else s["cases"][ci]["legs"][mains[0]]["tp"]["val"])

        def s_ols(s, v):
            s["cases"][ci]["basket"]["on_leg_sl"] = v
        knob("ols", "লেগ-SL হলে", ["none", "cost", "exit_all"], s_ols, lambda s: s["cases"][ci]["basket"]["on_leg_sl"])

        def s_msl(s, v):
            s["cases"][ci]["basket"]["mtm_sl"] = float(v) * cap / 100.0
        knob("msl", "বাস্কেট MTM-SL (মূলধনের %)", [0, 1, 2, 3, 5], s_msl, lambda s: round(100.0 * s["cases"][ci]["basket"]["mtm_sl"] / cap, 2))

        def s_mtp(s, v):
            s["cases"][ci]["basket"]["mtm_tp"] = float(v) * cap / 100.0
        knob("mtp", "বাস্কেট MTM-TP (মূলধনের %)", [0, 1, 2, 3, 5], s_mtp, lambda s: round(100.0 * s["cases"][ci]["basket"]["mtm_tp"] / cap, 2))
        m0 = c0["legs"][mains[0]]["strike"]
        if m0["mode"] == "delta":
            def s_d(s, v):
                for k in mains:
                    s["cases"][ci]["legs"][k]["strike"]["delta"] = float(v)
            knob("strike", "মেইন-লেগ ডেল্টা", [0.12, 0.16, 0.20, 0.25, 0.30, 0.35], s_d, lambda s: s["cases"][ci]["legs"][mains[0]]["strike"]["delta"])
        elif m0["mode"] == "offset":
            offs0 = {k: c0["legs"][k]["strike"]["off"] for k in mains}

            def s_o(s, v):
                for k in mains:
                    s["cases"][ci]["legs"][k]["strike"]["off"] = int(offs0[k] + v)
            knob("strike", "মেইন-লেগ স্ট্রাইক-শিফট", [-2, -1, 0, 1, 2, 3, 4], s_o, lambda s: 0)

    def s_ts(s, v):
        s["cases"][ci]["time_stop"] = int(v)
    knob("ts", "টাইম-স্টপ (মিনিট)", [0, 15, 30, 45, 60, 90, 120], s_ts, lambda s: int(s["cases"][ci].get("time_stop", 0) or 0))

    order = [k["key"] for k in knobs]
    kmap = {k["key"]: k for k in knobs}

    def cur_idx_for(settings):
        ix = {}
        for k in knobs:
            v = k["get"](settings)
            j = None
            for i, g in enumerate(k["vals"]):
                if g == v or (isinstance(g, (int, float)) and isinstance(v, (int, float)) and not isinstance(g, bool) and abs(float(g) - float(v)) < 1e-9):
                    j = i
                    break
            ix[k["key"]] = j
        return ix

    def build(ix, from_s=None):
        s = copy.deepcopy(from_s or base)
        for k in knobs:
            j = ix.get(k["key"])
            if j is not None:
                k["set"](s, k["vals"][j])
        return s

    cur_ix = cur_idx_for(base)

    # ============ ১) পুল ০: অনির্দেশিত (Walk-Forward-এর জন্য) ============
    pool = {}
    unguided = set()

    def ev(ix, tag=None):
        kk = json.dumps({k: ix.get(k) for k in order}, sort_keys=True)
        if kk not in pool:
            pool[kk] = (dict(ix), run(build(ix))["trades"])
        if tag == "u":
            unguided.add(kk)
        return kk

    ev(dict(cur_ix), "u")
    for k in order:                       # বর্তমানের এক-ধাপ প্রতিবেশী (কোনো স্কোর না দেখে)
        j0 = cur_ix[k] if cur_ix[k] is not None else 0
        for dl in (-1, 1):
            j = j0 + dl
            if 0 <= j < len(kmap[k]["vals"]):
                ni = dict(cur_ix)
                ni[k] = j
                ev(ni, "u")
    rng = np.random.default_rng(11)
    for _ in range(16 if lite else 42):
        ev({k: int(rng.integers(0, len(kmap[k]["vals"]))) for k in order}, "u")

    # ============ ২) নির্দেশিত হিল-ক্লাইম্ব (শুধু TRAIN স্কোর) ============
    def top_train(n):
        sc = [(tscore(tr), kk) for kk, (ix, tr) in pool.items()]
        sc = [(a, kk) for a, kk in sc if a is not None]
        sc.sort(reverse=True)
        return [kk for a, kk in sc[:n]]
    for rnd in range(2):
        for kk in top_train(2 if lite else 4):
            ix = dict(pool[kk][0])
            for k in order:
                for dl in (-1, 1):
                    j = (ix[k] if ix[k] is not None else 0) + dl
                    if 0 <= j < len(kmap[k]["vals"]):
                        ni = dict(ix)
                        ni[k] = j
                        ev(ni)
        if runs[0] > (80 if lite else 190):
            break

    # ============ ৩) এন্ট্রি + এক্সিট রুল অ্যাব্লেশন (সিদ্ধান্ত TRAIN-এ, TEST শুধু দেখানো) ============
    def slot_name(sl_):
        return "%s %s %s" % (sl_["l"], sl_["op"], (sl_.get("num") if sl_["r"] == "number" else sl_["r"]))

    def ablate(kind):
        rows = []
        sl_list = c0[kind]
        live = [i for i, x in enumerate(sl_list) if x.get("on", True)]
        if kind == "entry" and len(live) < 2:
            return rows
        for i in live:
            s = copy.deepcopy(base)
            s["cases"][ci][kind][i]["on"] = False
            try:
                r = run(s)["trades"]
            except Exception:
                continue
            a_tr, a_te, b_tr, b_te = TR(r), TE(r), TR(bt), TE(bt)
            sa, sb = tscore(r), base_ts
            rows.append({"kind": kind, "idx": i, "rule": slot_name(sl_list[i]), "n": len(r),
                         "d_net": float(sum(t["net"] for t in r) - sum(t["net"] for t in bt)),
                         "d_train": float(st_b(a_tr)["net"] - st_b(b_tr)["net"]), "d_test": float(st_b(a_te)["net"] - st_b(b_te)["net"]),
                         "pf": float(st_b(r)["pf"]), "pf_base": float(st_b(bt)["pf"]), "dd": float(st_b(r)["dd"]), "dd_base": float(st_b(bt)["dd"]),
                         "pick": bool(sa is not None and sb is not None and sa > sb * 1.08 and len(a_tr) >= 0.55 * len(b_tr)), "sc": sa})
        return rows
    abl_e, abl_x = ablate("entry"), ablate("exit")
    out["ablation"] = abl_e
    out["ablation_exit"] = abl_x

    # ============ ৪) ফিল্টার মাইনিং (বৈচিত্র্য: ফিচার-প্রতি শীর্ষ ২; শুধু TRAIN) ============
    Sx = None
    try:
        if SRC_CACHE.get("D") is not D:
            backtest(D, base, light="trades")
        Sx = SRC_CACHE["v"][0]
    except Exception:
        Sx = None
    filt = []
    entry_set = copy.deepcopy(c0["entry"])
    if Sx is not None:
        tr_b = bt_tr

        def val(name, t):
            a = Sx.get(name)
            if a is None:
                return None
            try:
                v = a[t["ib"]]
            except Exception:
                return None
            return None if v is None or not np.isfinite(v) else float(v)
        per_feat = {}
        for f in ("adx", "rsi", "bodyatr", "cprw", "gap", "bbw", "minsopen", "atr"):
            vals = np.array([val(f, t) if val(f, t) is not None else np.nan for t in tr_b], float)
            ok = np.isfinite(vals)
            if ok.sum() < 30:
                continue
            lst = []
            for q in (20, 30, 40, 50, 60, 70, 80):
                thr = float(np.round(np.percentile(vals[ok], q), 2))
                for op in ("above", "below"):
                    keep = ok & ((vals > thr) if op == "above" else (vals < thr))
                    if keep.sum() < max(20, 0.4 * len(tr_b)):
                        continue
                    kt = [t for t, k in zip(tr_b, keep) if k]
                    st = calc_stats(kt, cap)
                    lst.append((float(st["net"] / (abs(st["dd"]) + 0.02 * cap)), {"l": f, "op": op, "r": "number", "num": thr}))
            lst.sort(key=lambda x: -x[0])
            per_feat[f] = lst[:2]
        for desc, l_, op_, r_, mul in (("vol>volsma", "volume", "above", "volsma", 1.0), ("vol>1.5volsma", "volume", "above", "volsma", 1.5),
                                       ("DI+>DI-", "dip", "above", "dim", 1.0), ("DI->DI+", "dim", "above", "dip", 1.0),
                                       ("close>vwap", "close", "above", "vwap", 1.0), ("close<vwap", "close", "below", "vwap", 1.0)):
            kt = []
            for t in tr_b:
                a, c_ = val(l_, t), val(r_, t)
                if a is None or c_ is None:
                    continue
                if (a > c_ * mul) if op_ == "above" else (a < c_ * mul):
                    kt.append(t)
            if len(kt) >= max(20, 0.4 * len(tr_b)):
                st = calc_stats(kt, cap)
                per_feat.setdefault(l_ + ":" + r_, []).append((float(st["net"] / (abs(st["dd"]) + 0.02 * cap)), {"l": l_, "op": op_, "r": r_, "mul": mul, "num": 0.0}))
        for k_ in per_feat:
            per_feat[k_] = sorted(per_feat[k_], key=lambda x: -x[0])[:2]
        cands = sorted([x for v in per_feat.values() for x in v], key=lambda x: -x[0])[:12]
        cur_s, cur_trades, seen = copy.deepcopy(base), bt, set()
        for rnd in range(2):
            best = None
            cur_sc = tscore(cur_trades)
            for sc0, sl_ in cands:
                key = json.dumps(sl_, sort_keys=True)
                if key in seen:
                    continue
                s = copy.deepcopy(cur_s)
                s["cases"][ci]["entry"].append(slot(sl_["l"], sl_["op"], sl_["r"], sl_.get("num", 0.0), mul=sl_.get("mul", 1.0), join="AND"))
                try:
                    r = run(s)["trades"]
                except Exception:
                    continue
                sa = tscore(r)
                a_te, p_te = TE(r), TE(cur_trades)
                rec = {"rule": "%s %s %s" % (sl_["l"], sl_["op"], sl_["num"] if sl_["r"] == "number" else (sl_["r"] if sl_.get("mul", 1.0) == 1.0 else "%s×%s" % (sl_["mul"], sl_["r"]))),
                       "n": len(r), "n_tr": len(TR(r)), "d_train": float(st_b(TR(r))["net"] - st_b(TR(cur_trades))["net"]),
                       "d_test": float(st_b(a_te)["net"] - st_b(p_te)["net"]), "round": rnd + 1, "slot": sl_, "sc": sa, "sc_prev": cur_sc}
                rec["ok"] = bool(sa is not None and cur_sc is not None and sa > cur_sc * 1.03 and rec["d_train"] > 0)     # TEST ব্যবহৃত নয়
                seen.add(key)
                filt.append(rec)
                if rec["ok"] and (best is None or sa > best[0]):
                    best = (sa, rec, s, r)
            if best is None:
                break
            cur_s, cur_trades = best[2], best[3]
            best[1]["chosen"] = True
        entry_set = cur_s["cases"][ci]["entry"]
    out["filters"] = filt

    # ============ ৫) এন্ট্রি/এক্সিট থ্রেশহোল্ড ও ইন্ডিকেটর-প্যারামিটার (শুধু TRAIN) ============
    # অ্যাব্লেশন-পিক এবং ফিল্টার প্রয়োগ করে "এন্ট্রি-বেস" তৈরি
    ent_base = copy.deepcopy(base)
    ent_base["cases"][ci]["entry"] = copy.deepcopy(entry_set)
    for rr in abl_x + abl_e:
        if rr["pick"] and rr["kind"] == "exit":
            ent_base["cases"][ci]["exit"][rr["idx"]]["on"] = False
    ent_tr = run(ent_base)["trades"]
    cands_i, seen_p = [], set()
    for kind in ("entry", "exit"):
        for si, sl_ in enumerate(ent_base["cases"][ci][kind]):
            if not sl_.get("on", True):
                continue
            for k_ in ("l", "r"):
                for pth, gv in ADV3_IND_MAP.get(sl_[k_], []):
                    if pth not in seen_p:
                        seen_p.add(pth)
                        cands_i.append(("ind", pth, gv))
            if sl_["r"] == "number":
                v0 = float(sl_.get("num", 0))
                if sl_["l"] == "rsi":
                    gv = [round(v0 + d, 2) for d in (-10, -5, 5, 10)]
                elif v0 != 0:
                    gv = [round(v0 * f, 2) for f in (0.7, 0.85, 1.15, 1.3)]
                else:
                    gv = []
                if gv:
                    cands_i.append(("slot", "cases.%d.%s.%d.num" % (ci, kind, si), gv))
    ind_rows = []
    cur_s, cur_tr = ent_base, ent_tr
    n_ind = 0
    for kind_, pth, gv in cands_i:
        if n_ind >= (10 if lite else 30):
            break
        try:
            o_ = cur_s
            for kk in pth.split("."):
                o_ = o_[int(kk)] if isinstance(o_, list) else o_[kk]
            base_v = o_
        except Exception:
            continue
        r0 = tscore(cur_tr)
        best = None
        for v in gv:
            if v == base_v:
                continue
            s2 = copy.deepcopy(cur_s)
            set_path(s2, pth, v)
            try:
                tr2 = run(s2)["trades"]
            except Exception:
                continue
            n_ind += 1
            rb = tscore(tr2)
            if rb is None or r0 is None:
                continue
            rec = {"param": pth, "from": base_v, "to": v, "d_train": float(st_b(TR(tr2))["net"] - st_b(TR(cur_tr))["net"]),
                   "d_test": float(st_b(TE(tr2))["net"] - st_b(TE(cur_tr))["net"]), "n": len(tr2), "sc": rb, "sc_prev": r0}
            rec["ok"] = bool(rb > r0 * 1.05 and len(TR(tr2)) >= 0.6 * len(TR(cur_tr)))       # TEST ব্যবহৃত নয়
            ind_rows.append(rec)
            if rec["ok"] and (best is None or rb > best[0]):
                best = (rb, v, s2, tr2, rec)
        if best:
            gl = sorted(set(list(gv) + [base_v]), key=lambda z: float(z))
            ix = gl.index(best[1])
            okp = True
            for v in [gl[j] for j in (ix - 1, ix + 1) if 0 <= j < len(gl)]:
                s3 = copy.deepcopy(cur_s)
                set_path(s3, pth, v)
                try:
                    r3 = tscore(run(s3)["trades"])
                except Exception:
                    r3 = None
                if r3 is None or r3 < best[0] * 0.85:
                    okp = False
            best[4]["plateau"] = bool(okp)
            if okp:
                best[4]["chosen"] = True
                cur_s, cur_tr = best[2], best[3]
    out["ind_search"] = ind_rows
    entry_final_s = cur_s            # এন্ট্রি/এক্সিট-রুল/ইন্ডিকেটর বদলানো সেটিং (এক্সিট-নব এখনও বেস)

    # ============ ৬) ৩ প্রোফাইল (TRAIN-ভিত্তিক Pareto) ============
    elig = []
    for kk, (ix, tr) in pool.items():
        s_ = tscore(tr)
        if s_ is None:
            continue
        a_tr = TR(tr)
        st = calc_stats(a_tr, cap)
        elig.append({"kk": kk, "ix": ix, "sc": s_, "net": st["net"], "dd": st["dd"], "pf": st["pf"], "n": len(a_tr)})
    if not elig:
        raise ValueError("কোনো বৈধ সেটিং-সংযোগ পাওয়া যায়নি (ট্রেড খুব কমে যাচ্ছে)")
    elig.sort(key=lambda x: -x["sc"])
    top_q = elig[:max(5, len(elig) // 4)]
    bal = elig[0]
    safe_pool = [e for e in top_q if e["net"] > 0] or top_q
    safe = max(safe_pool, key=lambda e: (e["dd"], e["sc"]))                   # dd ঋণাত্মক: বড় = ছোট ড্রডাউন
    agg_pool = [e for e in elig if e["pf"] >= 1.1 and e["net"] > 0] or elig
    agg = max(agg_pool, key=lambda e: e["net"])

    def apply_entry_to(s_exit):
        """বাছাইকৃত এক্সিট-নব + এন্ট্রি-স্তরের পরিবর্তন একত্র"""
        s = copy.deepcopy(entry_final_s)
        for k in knobs:
            j = s_exit.get(k["key"])
            if j is not None:
                k["set"](s, k["vals"][j])
        return s

    def pack(trs):
        a, b2 = TR(trs), TE(trs)
        return {"all": _tr(calc_stats(trs, cap)), "train": _tr(calc_stats(a, cap)), "test": _tr(calc_stats(b2, cap)), "seg_pos": seg_pos_all(trs), "sc": tscore(trs)}

    def diff_vs_base(s_new):
        chg = []

        def add(label, a, b2, muts):
            if a != b2:
                chg.append({"label": label, "from": a, "to": b2, "muts": muts})
        cb, cn = c0, s_new["cases"][ci]
        if not multi:
            def sk(c):
                return c["strike"]["off"] if c["strike"]["mode"] == "offset" else c["strike"]["prem"]
            skp = "strike.off" if cb["strike"]["mode"] == "offset" else "strike.prem"
            add("স্ট্রাইক", sk(cb), sk(cn), [(cp + skp, sk(cn))])
            add("স্টপ-লস", ("pct", cb["sl"]["val"]) if cb["sl"]["mode"] == "pct" else None, ("pct", cn["sl"]["val"]) if cn["sl"]["mode"] == "pct" else None, [(cp + "sl.mode", cn["sl"]["mode"]), (cp + "sl.val", cn["sl"]["val"])])
            tpv = lambda c: None if c["tp"]["mode"] == "none" else (("rr", c["tp"]["val"]) if c["tp"]["mode"] == "rr" else c["tp"]["val"])
            add("টার্গেট", tpv(cb), tpv(cn), [(cp + "tp.mode", cn["tp"]["mode"]), (cp + "tp.val", cn["tp"]["val"])])
            tk = lambda c: None if c["trail"]["mode"] == "none" else (("pct", c["trail"].get("val"), c["trail"].get("act")) if c["trail"]["mode"] == "pct" else ("step", c["trail"].get("trig"), c["trail"].get("move")))
            add("ট্রেইলিং", tk(cb), tk(cn), [(cp + "trail." + k_, cn["trail"].get(k_)) for k_ in ("mode", "val", "act", "unit", "trig", "move") if k_ in cn["trail"]])
            add("ব্রেকইভেন", cb["be"]["val"] if cb["be"]["on"] else None, cn["be"]["val"] if cn["be"]["on"] else None, [(cp + "be.on", cn["be"]["on"]), (cp + "be.val", cn["be"]["val"])])
        else:
            for k in knobs:
                if k["key"] in ("ts",):
                    continue
                a_, b_ = k["get"](base), k["get"](s_new)
                if a_ != b_:
                    muts = []
                    for li, (lo_, ln_) in enumerate(zip(cb["legs"], cn["legs"])):
                        if lo_ != ln_:
                            muts.append((cp + "legs.%d" % li, ln_))
                    if k["key"] in ("ols", "msl", "mtp"):
                        muts = [(cp + "basket", cn["basket"])]
                    add(k["label"], a_, b_, muts)
        add("টাইম-স্টপ (মিনিট)", cb.get("time_stop", 0), cn.get("time_stop", 0), [(cp + "time_stop", cn.get("time_stop", 0))])
        for kind in ("entry", "exit"):
            for i, (xo, xn) in enumerate(zip(cb[kind], cn[kind][:len(cb[kind])])):
                if xo.get("on", True) and not xn.get("on", True):
                    add(("এন্ট্রি" if kind == "entry" else "এক্সিট") + "-রুল বন্ধ: " + slot_name(xo), "চালু", "বন্ধ", [(cp + "%s.%d.on" % (kind, i), False)])
                elif xo.get("num") != xn.get("num") and xn["r"] == "number":
                    add(("এন্ট্রি" if kind == "entry" else "এক্সিট") + "-থ্রেশহোল্ড: " + str(xo["l"]), xo.get("num"), xn.get("num"), [(cp + "%s.%d.num" % (kind, i), xn.get("num"))])
        if len(cn["entry"]) > len(cb["entry"]):
            add("অতিরিক্ত এন্ট্রি-ফিল্টার", len(cb["entry"]), len(cn["entry"]), [(cp + "entry", cn["entry"])])
        for kk_ in ("len", "mult", "n", "mins"):
            pass
        for grp in ("ma1", "ma2", "ma3", "rsi", "adx", "atr", "st1", "st2", "bb", "don", "orb"):
            for pr in ("len", "mult", "n", "mins"):
                try:
                    a_, b_ = base["ind"][grp][pr], s_new["ind"][grp][pr]
                except Exception:
                    continue
                if a_ != b_:
                    add("ইন্ডিকেটর %s.%s" % (grp.upper(), pr), a_, b_, [("ind.%s.%s" % (grp, pr), b_)])
        return chg

    profiles = []
    for key, label, e in (("safe", "🛡️ Safe (কম DD)", safe), ("bal", "⚖️ Balanced (এক্সপার্ট পিক)", bal), ("agg", "🚀 Aggressive (সর্বোচ্চ রিটার্ন)", agg)):
        s_ = apply_entry_to(e["ix"])
        tr_ = run(s_)["trades"]
        ch = diff_vs_base(s_)
        profiles.append({"key": key, "label": label, "pack": pack(tr_), "changes": ch,
                         "apply": [{"path": p, "value": v} for c in ch for p, v in c["muts"]], "_s": s_, "_tr": tr_})
    out["base"] = pack(bt)
    P_bal = profiles[1]
    out["final"] = P_bal["pack"]
    out["changes"] = P_bal["changes"]
    out["apply"] = P_bal["apply"]
    alld = sorted({t["date"] for t in bt} | {t["date"] for t in P_bal["_tr"]})
    out["curves"] = {"dates": alld, "base": _daily_curve(bt, alld), "final": _daily_curve(P_bal["_tr"], alld), "split": split_date if split_date != "9999-12-31" else None}
    out["mc"] = {"base": mc_fan(bt, cap), "final": mc_fan(P_bal["_tr"], cap)}

    # ============ ৭) Rolling Walk-Forward (অনির্দেশিত পুল; প্রতিটি উইন্ডোর [lo,mid] দেখেই বাছাই) ============
    items = [(kk, pool[kk]) for kk in unguided]
    base_kk = json.dumps({k: cur_ix.get(k) for k in order}, sort_keys=True)
    wfo, oos_all, oos_base = [], [], []
    tr_len = max(2, K - 2)
    for w in range(0, K - tr_len):
        lo, mid, hi = ed_all[w], ed_all[w + tr_len], ed_all[w + tr_len + 1]
        best_kk, best_sc = None, None
        for kk, (ix, tr) in items:
            r_ = _sc_basic(_slice(tr, lo, mid), cap, 8)
            if r_ and (best_sc is None or r_[0] > best_sc):
                best_kk, best_sc = kk, r_[0]
        if best_kk is None:
            continue
        o, ob = _slice(pool[best_kk][1], mid, hi), _slice(pool[base_kk][1], mid, hi)
        oos_all += o
        oos_base += ob
        wfo.append({"train": "%s→%s" % (lo[:7], mid[:7]), "test": "%s→%s" % (mid[:7], hi[:7] if hi != "9999-12-31" else "শেষ"),
                    "net_oos": float(sum(t["net"] for t in o)), "net_base": float(sum(t["net"] for t in ob)), "n_oos": len(o),
                    "net_is": float(sum(t["net"] for t in _slice(pool[best_kk][1], lo, mid)))})
    so, sb2 = calc_stats(oos_all, cap), calc_stats(oos_base, cap)
    is_net = sum(w["net_is"] for w in wfo)
    oos_net = sum(w["net_oos"] for w in wfo)
    wfe = (oos_net / is_net) * float(tr_len) if is_net > 0 else 0.0
    out["wfo"] = {"windows": wfo, "oos": {k: so[k] for k in ("n", "net", "pf", "dd", "win")}, "base": {k: sb2[k] for k in ("n", "net", "pf", "dd", "win")},
                  "wfe": float(wfe), "tr_len": tr_len}

    # ============ ৮) Quant Doctor ডায়াগনসিস (বর্তমান সেটিংয়ের) ============
    diag = []
    mfe = np.array([abs(t["mfe"]) for t in bt], float)
    mae = np.array([abs(t["mae"]) for t in bt], float)
    er = float(mfe.mean() / mae.mean()) if mae.mean() > 0 else 0.0
    diag.append({"k": "এন্ট্রি এজ (E-ratio)", "val": round(er, 2), "flag": "good" if er >= 1.3 else ("warn" if er >= 1.0 else "bad"),
                 "txt": "গড় MFE ÷ গড় MAE। ১-এর নিচে মানে এন্ট্রিতে নিজস্ব ধার নেই — লাভ কেবল এক্সিট-কৌশল থেকে আসছে।"})
    gb = [max(0.0, (t["mfe"] - t["ret"]) / t["mfe"]) for t in bt if t["mfe"] > 1]
    gbp = float(100 * np.mean(gb)) if gb else 0.0
    diag.append({"k": "প্রফিট গিভব্যাক", "val": "%.0f%%" % gbp, "flag": "good" if gbp < 40 else ("warn" if gbp < 65 else "bad"),
                 "txt": "ট্রেডে পাওয়া সর্বোচ্চ লাভের কত অংশ ফেরত গেছে। বেশি হলে ট্রেইলিং/টার্গেট/BE শক্ত করার জায়গা আছে।"})
    nets = np.array(sorted([t["net"] for t in bt], reverse=True), float)
    k5 = max(1, int(round(0.05 * len(nets))))
    tot = float(nets.sum())
    ex_top = float(nets[k5:].sum())
    diag.append({"k": "আউটলায়ার নির্ভরতা", "val": "%s → %s" % (inr_(tot), inr_(ex_top)), "flag": "good" if ex_top > 0.5 * tot > 0 else ("warn" if ex_top > 0 else "bad"),
                 "txt": "সেরা ৫%% (%d) ট্রেড বাদ দিলে নেট ₹%s হয়। ঋণাত্মক হলে পুরো লাভ কয়েকটা ভাগ্যের ট্রেডে।" % (k5, "{:,.0f}".format(ex_top))})
    dts = sorted({t["date"] for t in bt})
    cutd = dts[int(len(dts) * 0.7)] if len(dts) > 5 else dts[-1]
    old, new = [t for t in bt if t["date"] < cutd], [t for t in bt if t["date"] >= cutd]
    e_old = float(np.mean([t["net"] for t in old])) if old else 0.0
    e_new = float(np.mean([t["net"] for t in new])) if new else 0.0
    decay = (e_new / e_old) if e_old > 0 else (0.0 if e_new <= 0 else 1.0)
    diag.append({"k": "অ্যালফা ডিকে (শেষ ৩০% বনাম আগের ৭০%)", "val": "%s → %s /ট্রেড" % (inr_(e_old), inr_(e_new)), "flag": "good" if decay >= 0.8 else ("warn" if decay >= 0.3 else "bad"),
                 "txt": "সাম্প্রতিক সময়ে ট্রেড-প্রতি গড় লাভ আগের তুলনায় কত টিকেছে। কমে যাওয়া মানে এজ ক্ষয়ে যাচ্ছে।"})
    sl2 = copy.deepcopy(base)
    sl2["general"]["slip"] = float(G["slip"]) * 2
    n2 = float(sum(t["net"] for t in run(sl2)["trades"]))
    diag.append({"k": "২× স্লিপেজে ভঙ্গুরতা", "val": "%s → %s" % (inr_(tot), inr_(n2)), "flag": "good" if n2 > 0.6 * tot > 0 else ("warn" if n2 > 0 else "bad"),
                 "txt": "স্লিপেজ দ্বিগুণ হলে নেট কতটা থাকে। বাস্তব ফিল খারাপ হলে স্ট্র্যাটেজি টিকবে কি না তার ইঙ্গিত।"})
    out["diagnosis"] = diag

    # ============ ৯) Perturbation Acid Test (Balanced-এর ওপর) ============
    s_fin = P_bal["_s"]
    num_paths = []
    cf = s_fin["cases"][ci]
    if not multi:
        for key_ in ("sl", "tp"):
            if cf[key_]["mode"] in ("pct", "pts", "rr"):
                num_paths.append(cp + key_ + ".val")
        if cf["trail"]["mode"] == "pct":
            num_paths += [cp + "trail.val", cp + "trail.act"]
        elif cf["trail"]["mode"] == "step":
            num_paths += [cp + "trail.trig", cp + "trail.move"]
        if cf["be"]["on"]:
            num_paths.append(cp + "be.val")
        if cf["strike"]["mode"] == "prem":
            num_paths.append(cp + "strike.prem")
    else:
        for li in range(len(cf["legs"])):
            for key_ in ("sl", "tp"):
                if cf["legs"][li][key_]["mode"] == "pct":
                    num_paths.append(cp + "legs.%d.%s.val" % (li, key_))
    for kind in ("entry", "exit"):
        for i, x in enumerate(cf[kind]):
            if x.get("on", True) and x["r"] == "number" and float(x.get("num", 0)) != 0:
                num_paths.append(cp + "%s.%d.num" % (kind, i))
    if cf.get("time_stop"):
        num_paths.append(cp + "time_stop")
    pr_rows, rng2 = [], np.random.default_rng(23)
    fin_net = float(sum(t["net"] for t in P_bal["_tr"]))
    if num_paths:
        for _ in range(8 if lite else 14):
            s = copy.deepcopy(s_fin)
            for pth in num_paths:
                o_ = s
                ks = pth.split(".")
                for kk in ks[:-1]:
                    o_ = o_[int(kk)] if isinstance(o_, list) else o_[kk]
                v0 = o_[int(ks[-1])] if isinstance(o_, list) else o_[ks[-1]]
                if not isinstance(v0, (int, float)) or v0 == 0:
                    continue
                f = float(rng2.uniform(0.10, 0.15)) * (1 if rng2.random() < 0.5 else -1)
                v1 = v0 * (1 + f)
                v1 = int(max(1, round(v1))) if isinstance(v0, int) else round(v1, 2)
                set_path(s, pth, v1)
            try:
                tr_ = run(s)["trades"]
            except Exception:
                continue
            pr_rows.append(float(sum(t["net"] for t in tr_)))
    if pr_rows:
        prof = 100.0 * sum(1 for x in pr_rows if x > 0) / len(pr_rows)
        keep50 = 100.0 * sum(1 for x in pr_rows if x >= 0.5 * fin_net > 0) / len(pr_rows)
        out["perturb"] = {"runs": len(pr_rows), "profitable_pct": prof, "keep50_pct": keep50, "median": float(np.median(pr_rows)), "worst": float(min(pr_rows)),
                          "verdict": "rock" if prof >= 85 and keep50 >= 60 else ("ok" if prof >= 65 else "fragile"), "params": len(num_paths)}
    else:
        out["perturb"] = {"runs": 0, "profitable_pct": 0.0, "keep50_pct": 0.0, "median": 0.0, "worst": 0.0, "verdict": "na", "params": 0}

    # ============ ১০) হেলথ স্কোরকার্ড (০–১০০) ============
    fin = P_bal["pack"]
    cl = lambda x: float(max(0.0, min(100.0, x)))
    n_all = len(P_bal["_tr"])
    c_sample = cl(100.0 * n_all / 300.0)
    te_ok = fin["test"]["net"] > 0 and fin["test"]["pf"] > 1.0
    c_oos = cl((50 if te_ok else 10) + (30 if out["wfo"]["oos"]["net"] > 0 else 0) + (20 if out["wfo"]["oos"]["net"] >= out["wfo"]["base"]["net"] else 0))
    dp = {}
    for t in P_bal["_tr"]:
        dp[t["date"]] = dp.get(t["date"], 0.0) + t["net"]
    dpa = np.array([dp.get(d, 0.0) for d in all_days], float)
    shp = float(dpa.mean() / dpa.std(ddof=1) * np.sqrt(252)) if len(dpa) > 2 and dpa.std(ddof=1) > 0 else 0.0
    c_risk = cl(100.0 * shp / 2.5)
    pv = out["perturb"]
    c_pert = cl(pv["profitable_pct"]) if pv["runs"] else 40.0
    s2x = copy.deepcopy(s_fin)
    s2x["general"]["slip"] = float(G["slip"]) * 2
    n2f = float(sum(t["net"] for t in run(s2x)["trades"]))
    c_cost = cl(100.0 * n2f / fin_net) if fin_net > 0 else 0.0
    nf = np.array(sorted([t["net"] for t in P_bal["_tr"]], reverse=True), float)
    kf = max(1, int(round(0.05 * len(nf))))
    c_out = cl(100.0 * float(nf[kf:].sum()) / fin_net) if fin_net > 0 else 0.0
    comps = [("নমুনার আকার", c_sample, 15), ("OOS / Walk-Forward টিকে থাকা", c_oos, 25), ("ঝুঁকি-সমন্বিত রিটার্ন (Sharpe)", c_risk, 20),
             ("প্যারামিটার স্থিতিশীলতা", c_pert, 20), ("খরচ-সহনশীলতা (২× স্লিপেজ)", c_cost, 10), ("আউটলায়ার-মুক্ততা", c_out, 10)]
    score = sum(v * w for _, v, w in comps) / 100.0
    out["health"] = {"score": round(score, 1), "grade": "A" if score >= 75 else "B" if score >= 60 else "C" if score >= 45 else "D",
                     "parts": [{"k": k, "v": round(v, 0), "w": w} for k, v, w in comps]}

    # ============ ১১) রায় ============
    msgs, level = [], "pass"
    w = out["wfo"]
    if not wfo:
        level = "warn"
        msgs.append("Walk-Forward চালানোর মতো পর্যাপ্ত সময়-ভাগ নেই — যাচাই দুর্বল।")
    elif w["oos"]["net"] <= 0:
        level = "fail"
        msgs.append("Walk-Forward: অদেখা সময়ে (OOS) টিউনিং-প্রক্রিয়ার মোট নেট ঋণাত্মক — এই স্ট্র্যাটেজিতে টিউনিং ভরসাযোগ্য নয়।")
    elif w["oos"]["net"] < w["base"]["net"]:
        level = "warn"
        msgs.append("Walk-Forward: টিউনিং অদেখা সময়ে বর্তমানের চেয়ে ভালো করেনি (OOS ₹%s বনাম ₹%s)।" % ("{:,.0f}".format(w["oos"]["net"]), "{:,.0f}".format(w["base"]["net"])))
    else:
        msgs.append("Walk-Forward: অদেখা সময়ে টিউনিং বর্তমানের চেয়ে ভালো (OOS ₹%s বনাম ₹%s)।" % ("{:,.0f}".format(w["oos"]["net"]), "{:,.0f}".format(w["base"]["net"])))
    if fin["test"]["net"] < out["base"]["test"]["net"]:
        level = "warn" if level == "pass" else level
        msgs.append("Balanced সাজেশন TEST-অংশে (₹%s) বর্তমানের (₹%s) চেয়ে খারাপ — TEST বাছাইয়ে ব্যবহৃত হয়নি, তাই এটা সৎ সতর্কবার্তা।" % ("{:,.0f}".format(fin["test"]["net"]), "{:,.0f}".format(out["base"]["test"]["net"])))
    if pv["verdict"] == "fragile":
        level = "warn" if level == "pass" else level
        msgs.append("প্যারামিটার ±১০–১৫%% নাড়ালে মাত্র %.0f%% রান লাভে — ওভারফিট/ভঙ্গুর হওয়ার ঝুঁকি।" % pv["profitable_pct"])
    if not P_bal["changes"]:
        level = "keep"
        msgs.append("বর্তমান সেটিংই TRAIN-এ সেরা — বদলানোর স্পষ্ট কারণ পাওয়া যায়নি।")
    out["validation"] = {"level": level, "msgs": msgs}
    out["profiles"] = [{k: v for k, v in p.items() if not k.startswith("_")} for p in profiles]
    out["runs"] = runs[0]
    out["secs"] = time.time() - t0
    out["pool"] = len(pool)
    out["leakage_note"] = "সব বাছাই (সার্চ, ফিল্টার, থ্রেশহোল্ড, প্রোফাইল) কেবল TRAIN (%s-এর আগে) ডেটায়; TEST শুধু শেষে রিপোর্টে।" % split_date
    out["warnings"] = ["সব ফল ঐতিহাসিক ডেটার ওপর; ট্রেড-সংখ্যা কম হলে (১০০-র নিচে) যেকোনো সাজেশন অস্থির।",
                       "সার্চে ~%d সেটিং-সংযোগ চালানো হয়েছে; বেশি চেষ্টা = বেশি ভাগ্যের ঝুঁকি — রায় Walk-Forward, TEST ও পারটারবেশন দেখে নিন।" % len(pool)]
    return out

# =====================================================================
#  একটি ট্রেডের চার্ট ডেটা (স্পট + প্রিমিয়াম)
# =====================================================================

PRICE_OVERLAY = {"ma1", "ma2", "ma3", "st1", "st2", "vwap", "bbup", "bbmid", "bblow", "donhi", "donlo", "orbh", "orbl",
                 "orbm", "dayo", "dayh", "dayl", "pdh", "pdl", "pdc", "pivp", "r1", "r2", "r3", "s1", "s2", "s3",
                 "cprt", "cprb", "swh", "swl"}
PLAIN_PRICE = {"close", "open", "high", "low", "hl2", "hlc3", "ohlc4"}


def chart_data(D, raw, body):
    st = norm_settings(raw)
    G = st["general"]
    S, B = compute_sources(D, G["tf"], st["ind"])
    d = day_int(body["date"])
    i0 = int(np.searchsorted(B.day, d, "left"))
    i1 = int(np.searchsorted(B.day, d, "right"))
    if i1 <= i0:
        raise ValueError("এই দিনের স্পট ডেটা নেই")
    labels = {x[0]: x[1] for x in SOURCES}
    cs = None
    for c in st["cases"]:
        if c["name"] == body.get("case"):
            cs = c
    cases = [cs] if cs else [c for c in st["cases"] if c["on"]]
    ids, hl = [], {}
    for c in cases:
        for part in ("entry", "exit"):
            for sl_ in c[part]:
                if not sl_["on"]:
                    continue
                for k in ("l", "r"):
                    v = sl_[k]
                    if v != "number" and v in S and v not in PLAIN_PRICE and v not in ids:
                        ids.append(v)
                if sl_["r"] == "number" and sl_["l"] not in PRICE_OVERLAY and sl_["l"] not in PLAIN_PRICE:
                    hl.setdefault(sl_["l"], [])
                    if float(sl_["num"]) not in hl[sl_["l"]]:
                        hl[sl_["l"]].append(float(sl_["num"]))
    PMC = G.get("chart") == "prem"
    pov, ppan = [], []
    if PMC:
        sd_ = body["side"].split()
        ct_ = D.opt.get((day_int(body["expiry"]), sd_[1], float(sd_[2])))
        if ct_ is not None:
            V = contract_view(D, ct_)
            S2, B2 = compute_sources(V, G["tf"], st["ind"])
            j0 = int(np.searchsorted(B2.day, d, "left"))
            j1 = int(np.searchsorted(B2.day, d, "right"))
            T2 = B2.t[j0:j1] * 60

            def series2(arr):
                a = arr[j0:j1]
                return [dict(t=int(T2[k]), v=float(a[k])) for k in range(len(a)) if np.isfinite(a[k])]
            pov = [dict(id=v, name=labels.get(v, v), data=series2(S2[v])) for v in ids if v in PRICE_OVERLAY]
            ppan = [dict(id=v, name=labels.get(v, v), data=series2(S2[v]), hl=hl.get(v, []))
                    for v in ids if v not in PRICE_OVERLAY][:4]
            V._cache.clear()
    T = B.t[i0:i1] * 60
    spot = [dict(t=int(T[k]), o=float(B.o[i0 + k]), h=float(B.h[i0 + k]), l=float(B.l[i0 + k]), c=float(B.c[i0 + k]))
            for k in range(i1 - i0)]

    def series(arr):
        a = arr[i0:i1]
        return [dict(t=int(T[k]), v=float(a[k])) for k in range(len(a)) if np.isfinite(a[k])]
    overlays = [dict(id=v, name=labels.get(v, v), data=series(S[v])) for v in ids if v in PRICE_OVERLAY]
    panes = [dict(id=v, name=labels.get(v, v), data=series(S[v]), hl=hl.get(v, []))
             for v in ids if v not in PRICE_OVERLAY][:4]
    if PMC:
        overlays, panes = [], []
    # প্রিমিয়াম
    side = body["side"].split()
    typ, stk = side[1], float(side[2])
    ex = day_int(body["expiry"])
    ct = D.opt.get((ex, typ, stk))
    prem, lines = [], []
    te = d * 1440 + hm(body["in"])
    tx = d * 1440 + hm(body["out"])
    if ct is not None:
        m = (ct[0] >= d * 1440) & (ct[0] < (d + 1) * 1440)
        idx = np.flatnonzero(m)
        prem = [dict(t=int(ct[0][k]) * 60, o=float(ct[1][k]), h=float(ct[2][k]), l=float(ct[3][k]), c=float(ct[4][k])) for k in idx]
        j = np.flatnonzero(ct[0] == te)
        if len(j) and cs:
            raw_e = float(ct[1][j[0]])
            sd = 1 if cs["action"] == "BUY" else -1
            sm, sv = cs["sl"]["mode"], float(cs["sl"]["val"])
            tm, tv = cs["tp"]["mode"], float(cs["tp"]["val"])
            slv = tpv = None
            if sm == "pct":
                slv = raw_e * (1 - sd * sv / 100)
            elif sm == "pts":
                slv = raw_e - sd * sv
            if tm == "pct":
                tpv = raw_e * (1 + sd * tv / 100)
            elif tm == "pts":
                tpv = raw_e + sd * tv
            elif tm == "rr" and slv is not None:
                tpv = raw_e + sd * tv * abs(raw_e - slv)
            lines.append(dict(v=raw_e, name="এন্ট্রি", color="#4f9cff"))
            if slv is not None:
                lines.append(dict(v=slv, name="SL", color="#ff6161"))
            tgc = cs.get("tg", {})
            if tgc.get("on") and G["lots"] >= 2:
                u_ = tgc.get("unit", "pct")

                def tgp(v_):
                    if u_ == "pct":
                        return raw_e * (1 + sd * v_ / 100)
                    if u_ == "pts":
                        return raw_e + sd * v_
                    return raw_e + sd * v_ * abs(raw_e - slv) if slv is not None else None
                p1 = tgp(float(tgc["t1"]["val"]))
                if p1 is not None:
                    lines.append(dict(v=p1, name="T1", color="#f5c542"))
                if tgc["t2"].get("on"):
                    p2 = tgp(float(tgc["t2"]["val"]))
                    if p2 is not None:
                        lines.append(dict(v=p2, name="T2", color="#f59e42"))
            if tpv is not None:
                lines.append(dict(v=tpv, name="টার্গেট", color="#2ecc71"))
    # স্পটে মার্কার: যে বারে সিগন্যাল শেষ / যে বারে এক্সিট
    def spot_idx(tm_):
        k = int(np.searchsorted(B.e[i0:i1], tm_, side="left"))
        return min(k, len(spot) - 1)
    ke = spot_idx(te)
    kx = min(int(np.searchsorted(B.t[i0:i1], tx, side="right")) - 1, len(spot) - 1)
    kx = max(kx, 0)
    marks = {"spot": [dict(t=spot[ke]["t"], p=spot[ke]["c"], k="in"), dict(t=spot[kx]["t"], p=spot[kx]["c"], k="out")],
             "prem": [dict(t=te * 60, p=float(body.get("entry", 0)), k="in"), dict(t=tx * 60, p=float(body.get("exit", 0)), k="out")]}
    for lg in (body.get("legs") or [])[:-1]:       # শেষ লেগ = মূল এক্সিট; বাকিগুলো আংশিক বুকিং
        try:
            marks["prem"].append(dict(t=(d * 1440 + hm(lg["t"])) * 60, p=float(lg["px"]), k="part", q=int(lg["q"]), why=lg["why"]))
        except (KeyError, ValueError, TypeError):
            pass
    marks["slh"] = [dict(t=(d * 1440 + hm(a)) * 60, p=float(b)) for a, b in (body.get("slh") or []) if isinstance(a, str)]
    if body.get("sl0") is not None:
        marks["sl0"] = float(body["sl0"])
    # --- ভলিউম, FVG বক্স, মাল্টি-ডে প্রেক্ষাপট ---
    vol = []
    if float(np.nansum(B.v[i0:i1])) > 0:
        vol = [dict(t=int(T[k]), v=float(B.v[i0 + k]), up=bool(B.c[i0 + k] >= B.o[i0 + k])) for k in range(i1 - i0)]
    fvg = []
    for k in range(2, i1 - i0):
        a_, b_, c_ = i0 + k - 2, i0 + k - 1, i0 + k
        if B.l[c_] > B.h[a_]:
            lo_, hi_, kind = B.h[a_], B.l[c_], "bull"
        elif B.h[c_] < B.l[a_]:
            lo_, hi_, kind = B.h[c_], B.l[a_], "bear"
        else:
            continue
        end = i1 - i0 - 1
        for m_ in range(k + 1, i1 - i0):           # গ্যাপ ভরাট হলে বক্স সেখানেই শেষ
            if (kind == "bull" and B.l[i0 + m_] <= lo_) or (kind == "bear" and B.h[i0 + m_] >= hi_):
                end = m_
                break
        if (hi_ - lo_) / max(B.c[c_], 1e-9) * 100 >= 0.05:
            fvg.append(dict(a=int(T[k - 2]), b=int(T[end]), lo=float(lo_), hi=float(hi_), k=kind))
    ctx = []
    days_prev = [x for x in np.unique(B.day[:i0])][-2:] if i0 > 0 else []
    for dd_ in days_prev:
        p0 = int(np.searchsorted(B.day, dd_, "left")); p1 = int(np.searchsorted(B.day, dd_, "right"))
        ctx.append(dict(date=day_str(int(dd_)), bars=[[float(B.o[q]), float(B.h[q]), float(B.l[q]), float(B.c[q])] for q in range(p0, p1)]))
    ctx.append(dict(date=day_str(d), bars=[[float(B.o[q]), float(B.h[q]), float(B.l[q]), float(B.c[q])] for q in range(i0, i1)], today=True))
    pd_ = ctx[-2]["bars"] if len(ctx) >= 2 else None
    pdh = max(b_[1] for b_ in pd_) if pd_ else None
    pdl = min(b_[2] for b_ in pd_) if pd_ else None
    return {"spot": spot, "overlays": overlays, "panes": panes, "prem": prem, "lines": lines, "marks": marks,
            "vol": vol, "fvg": fvg[-12:], "ctx": ctx, "pdh": pdh, "pdl": pdl,
            "pov": pov, "ppan": ppan, "pmode": PMC,
            "tf": int(G["tf"]), "base": getattr(D, "base", BASE_TF), "open": OPEN_MIN * 60 + d * 86400}

# =====================================================================
#  প্রিসেট
# =====================================================================

def builtin_presets():
    P = {}
    c = default_case(1)
    c["name"] = "ORB Breakout (Buy CE)"
    P["ORB Breakout → Buy CE"] = {"cases": [c]}
    c = default_case(1)
    c["name"] = "ORB Breakdown (Buy PE)"
    c["opt"] = "PE"
    c["entry"] = [slot("close", "cross_below", "orbl"), slot("rsi", "below", "number", 45), slot("close", "below", "vwap")]
    c["exit"] = [slot("close", "cross_above", "orbm", join="OR")]
    P["ORB Breakdown → Buy PE"] = {"cases": [c]}
    c = default_case(1)
    c["name"] = "Prev Day High Break (Buy CE)"
    c["entry"] = [slot("close", "cross_above", "pdh"), slot("adx", "above", "number", 20), slot("close", "above", "ma3")]
    c["exit"] = [slot("close", "cross_below", "st1", join="OR")]
    P["Prev Day High Break → Buy CE"] = {"cases": [c]}
    c = default_case(1)
    c["name"] = "5 EMA Alert Candle (Buy PE)"
    c["opt"] = "PE"
    c["entry"] = [slot("low", "above", "ma1", ls=1, rs=1), slot("close", "below", "low", rs=1)]
    c["exit"] = [slot("close", "cross_above", "ma1", join="OR")]
    c["tp"] = {"mode": "rr", "val": 2}
    P["5 EMA Alert Candle → Buy PE"] = {"cases": [c]}
    c = default_case(1)
    c["name"] = "BB Breakout + RSI + ADX (Buy CE)"
    c["entry"] = [slot("close", "cross_above", "bbup"), slot("rsi", "above", "number", 65),
                  slot("volume", "above", "number", 10000, on=False), slot("adx", "rising", "number", 20)]
    c["exit"] = [slot("close", "cross_below", "st1", join="OR"), slot("close", "cross_below", "bbmid", join="OR")]
    c["sl"] = {"mode": "pct", "val": 20}
    c["tp"] = {"mode": "none", "val": 40}
    P["BB Breakout + RSI + ADX → Buy CE"] = {"cases": [c]}
    return P


PRESET_FILE = "presets.json"


def load_user_presets():
    try:
        with open(PRESET_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_user_presets(p):
    with open(PRESET_FILE, "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)


# =====================================================================
#  সার্ভার
# =====================================================================

RUN_LOCK = threading.Lock()
JOBS = {}
JOB_N = [0]
DATA = {"D": None, "src": None}


def clean(o):
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def run_multi(payload, prog):
    """একই স্ট্র্যাটেজি একাধিক ইনডেক্সে পালা করে চালায় (প্রতিটির ডেটা লোড করে, চালিয়ে, ছেড়ে দেয়)"""
    global BASE_TF
    src = DATA.get("src")
    if not src or src.get("mode") != "db":
        raise ValueError("মাল্টি-ইনডেক্সের জন্য --db (SQLite) মোডে চালাতে হবে")
    insts = [str(x).upper() for x in payload.get("insts", [])]
    if not insts:
        raise ValueError("অন্তত একটা ইনডেক্স বাছুন")
    keep_base = BASE_TF
    rows = []
    try:
        for k, inst in enumerate(insts):
            row = {"inst": inst, "name": INSTR_NAMES.get(inst, inst)}
            try:
                D = load_db(src["db_dir"], inst, payload.get("from") or None, payload.get("to") or None, log=lambda *a: None)
                if not D.expiries:
                    row["note"] = "অপশন ডেটা নেই"
                else:
                    res = backtest(D, copy.deepcopy(payload["settings"]))
                    a = res["stats"]["all"]
                    row.update(n=a["n"], net=a["net"], pf=a["pf"], win=a["win"], dd=a["dd"], dd_pct=a["dd_pct"],
                               rec=a["rec"], exp=a["exp"], pm=a["pm"],
                               span="%s → %s" % (day_str(D.du[0]), day_str(D.du[-1])))
                del D
            except Exception as e:
                traceback.print_exc()
                row["note"] = "%s: %s" % (type(e).__name__, str(e)[:100])
            rows.append(row)
            prog((k + 1) / len(insts))
    finally:
        BASE_TF = keep_base
    return {"rows": rows}


# =====================================================================
#  StrategyVault — আপডেট-নিরাপদ স্থায়ী স্ট্র্যাটেজি-ভল্ট (কোড-ফোল্ডারের বাইরে)
#  অবস্থান: $GB_VAULT_DIR → <db_dir>/vault → ~/.greenbull_vault
#  গঠন: folders.json, strategies/st_<uuid>.json, trash/st_<uuid>.json
# =====================================================================
VAULT_SCHEMA = 2
GENERAL_FOLDER = "সাধারণ"
LEGACY_FOLDER = "পুরনো প্রিসেট"
DEFAULT_FOLDERS = [GENERAL_FOLDER, "Option Buying", "Option Selling", "Live Ready"]


def _atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        try:
            os.fsync(f.fileno())
        except Exception:
            pass
    os.replace(tmp, path)


class StrategyVault:
    def __init__(self, root=None):
        self.lock = threading.RLock()
        self._root = root

    # ---- অবস্থান ----
    def root(self):
        if self._root:
            r = self._root
        elif os.environ.get("GB_VAULT_DIR"):
            r = os.environ["GB_VAULT_DIR"]
        else:
            d = (DATA.get("src") or {}).get("db_dir")
            r = os.path.join(d, "vault") if d else os.path.join(os.path.expanduser("~"), ".greenbull_vault")
        try:
            os.makedirs(os.path.join(r, "strategies"), exist_ok=True)
            os.makedirs(os.path.join(r, "trash"), exist_ok=True)
        except Exception:
            r = os.path.join(os.path.expanduser("~"), ".greenbull_vault")
            os.makedirs(os.path.join(r, "strategies"), exist_ok=True)
            os.makedirs(os.path.join(r, "trash"), exist_ok=True)
        return r

    def _p(self, *a):
        return os.path.join(self.root(), *a)

    # ---- ফোল্ডার ----
    def _folders_raw(self):
        fp = self._p("folders.json")
        seeded = False
        try:
            with open(fp, "r", encoding="utf-8") as f:
                d = json.load(f)
            fl = [str(x) for x in d.get("folders", [])]
            seeded = True
        except Exception:
            fl = []
        if not seeded:                     # ডিফল্ট ফোল্ডার শুধু প্রথমবার বসে (পরে নাম বদলালে/মুছলে ফিরে আসে না)
            for n in DEFAULT_FOLDERS:
                if n not in fl:
                    fl.append(n)
        if GENERAL_FOLDER in fl:
            fl.remove(GENERAL_FOLDER)
        fl.insert(0, GENERAL_FOLDER)
        return fl

    def _save_folders(self, fl):
        _atomic_write(self._p("folders.json"), {"schema_ver": VAULT_SCHEMA, "folders": fl})

    def folders(self):
        with self.lock:
            self._legacy_import()
            return self._folders_raw()

    def folder_create(self, name):
        name = str(name or "").strip()
        if not name:
            raise ValueError("ফোল্ডারের নাম দিন")
        with self.lock:
            fl = self._folders_raw()
            if name in fl:
                raise ValueError("এই নামে ফোল্ডার আছে")
            fl.append(name)
            self._save_folders(fl)
        return fl

    def folder_rename(self, old, new):
        new = str(new or "").strip()
        with self.lock:
            fl = self._folders_raw()
            if old == GENERAL_FOLDER:
                raise ValueError("'সাধারণ' ফোল্ডারের নাম বদলানো যায় না")
            if old not in fl or not new or (new in fl and new != old):
                raise ValueError("নাম বদলানো গেল না")
            fl[fl.index(old)] = new
            self._save_folders(fl)
            for sub in ("strategies", "trash"):
                for fn in os.listdir(self._p(sub)):
                    if fn.endswith(".json"):
                        rec = self._read(os.path.join(self._p(sub), fn))
                        if rec and rec.get("folder") == old:
                            rec["folder"] = new
                            _atomic_write(os.path.join(self._p(sub), fn), rec)
        return fl

    def folder_delete(self, name):
        with self.lock:
            fl = self._folders_raw()
            if name == GENERAL_FOLDER:
                raise ValueError("'সাধারণ' ফোল্ডার মোছা যায় না")
            if name not in fl:
                raise ValueError("ফোল্ডার নেই")
            moved = 0
            for sub in ("strategies", "trash"):
                for fn in os.listdir(self._p(sub)):
                    if fn.endswith(".json"):
                        rec = self._read(os.path.join(self._p(sub), fn))
                        if rec and rec.get("folder") == name:
                            rec["folder"] = GENERAL_FOLDER          # কখনো স্ট্র্যাটেজি মোছা হয় না
                            _atomic_write(os.path.join(self._p(sub), fn), rec)
                            moved += 1
            fl.remove(name)
            self._save_folders(fl)
        return {"folders": fl, "moved": moved}

    # ---- স্ট্র্যাটেজি ----
    def _read(self, fp):
        try:
            with open(fp, "r", encoding="utf-8") as f:
                rec = json.load(f)
        except Exception:
            return None
        return self._migrate(rec)

    def _migrate(self, rec):
        if not isinstance(rec, dict) or "settings" not in rec:
            return None
        if int(rec.get("schema_ver", 1)) < VAULT_SCHEMA:
            try:
                rec["settings"] = norm_settings(rec["settings"]) if rec["settings"].get("cases") else rec["settings"]
            except Exception:
                pass
            rec["schema_ver"] = VAULT_SCHEMA
        rec.setdefault("folder", GENERAL_FOLDER)
        rec.setdefault("pinned", False)
        rec.setdefault("note", "")
        return rec

    def _path(self, sid, trash=False):
        sid = os.path.basename(str(sid))
        if not sid.startswith("st_"):
            sid = "st_" + sid
        return os.path.join(self._p("trash" if trash else "strategies"), sid + ".json")

    def _new_rec(self, name, settings, folder, summary, note):
        now = dt.datetime.now().isoformat(timespec="seconds")
        fl = self._folders_raw()
        return {"schema_ver": VAULT_SCHEMA, "id": uuid.uuid4().hex[:12], "name": str(name).strip(), "folder": folder if folder in fl else GENERAL_FOLDER,
                "pinned": False, "note": str(note or ""), "created": now, "updated": now, "settings": settings, "summary": summary or None}

    def save_new(self, name, settings, folder=None, summary=None, note=""):
        if not str(name or "").strip():
            raise ValueError("স্ট্র্যাটেজির নাম দিন")
        with self.lock:
            self._legacy_import()
            rec = self._new_rec(name, settings, folder or GENERAL_FOLDER, summary, note)
            _atomic_write(self._path(rec["id"]), rec)
        return rec["id"]

    def get(self, sid, trash=False):
        with self.lock:
            rec = self._read(self._path(sid, trash))
        if not rec:
            raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
        return rec

    def update(self, sid, settings=None, summary=None, name=None, note=None):
        with self.lock:
            rec = self.get(sid)
            if settings is not None:
                rec["settings"] = settings
            if summary is not None:
                rec["summary"] = summary
            if name:
                rec["name"] = str(name).strip()
            if note is not None:
                rec["note"] = str(note)
            rec["updated"] = dt.datetime.now().isoformat(timespec="seconds")
            _atomic_write(self._path(sid), rec)
        return rec["id"]

    def duplicate(self, sid):
        with self.lock:
            rec = self.get(sid)
            new = self._new_rec(rec["name"] + " (কপি)", copy.deepcopy(rec["settings"]), rec["folder"], copy.deepcopy(rec.get("summary")), rec.get("note"))
            _atomic_write(self._path(new["id"]), new)
        return new["id"]

    def move(self, sid, folder):
        with self.lock:
            if folder not in self._folders_raw():
                raise ValueError("ফোল্ডার নেই")
            rec = self.get(sid)
            rec["folder"] = folder
            _atomic_write(self._path(sid), rec)

    def pin(self, sid, on):
        with self.lock:
            rec = self.get(sid)
            rec["pinned"] = bool(on)
            _atomic_write(self._path(sid), rec)

    def delete(self, sid):
        """সফট ডিলিট: trash/-এ সরানো"""
        with self.lock:
            rec = self.get(sid)
            rec["deleted"] = dt.datetime.now().isoformat(timespec="seconds")
            _atomic_write(self._path(sid, True), rec)
            os.remove(self._path(sid))

    def restore(self, sid):
        with self.lock:
            rec = self.get(sid, True)
            rec.pop("deleted", None)
            if rec.get("folder") not in self._folders_raw():
                rec["folder"] = GENERAL_FOLDER
            _atomic_write(self._path(sid), rec)
            os.remove(self._path(sid, True))

    def purge(self, sid):
        """স্থায়ী মোছা — শুধু ট্র্যাশ থেকে"""
        with self.lock:
            fp = self._path(sid, True)
            if not os.path.exists(fp):
                raise ValueError("শুধু ট্র্যাশের স্ট্র্যাটেজি স্থায়ীভাবে মোছা যায়")
            os.remove(fp)

    def list(self, trash=False, with_settings=False):
        out = []
        with self.lock:
            self._legacy_import()
            d = self._p("trash" if trash else "strategies")
            for fn in sorted(os.listdir(d)):
                if not fn.endswith(".json"):
                    continue
                rec = self._read(os.path.join(d, fn))
                if rec:
                    if not with_settings:
                        rec = {k: v for k, v in rec.items() if k != "settings"}
                        rec["legs"] = None
                    out.append(rec)
        return out

    # ---- পুরনো presets.json আমদানি (একবার, মূল ফাইল না মুছে) ----
    def _legacy_import(self):
        mk = self._p(".presets_migrated")
        if os.path.exists(mk) or getattr(self, "_importing", False):
            return
        self._importing = True
        try:
            legacy = load_user_presets()
            n = 0
            if legacy:
                fl = self._folders_raw()
                if LEGACY_FOLDER not in fl:
                    fl.append(LEGACY_FOLDER)
                    self._save_folders(fl)
                for name, st in legacy.items():
                    meta = (st or {}).get("_meta") or {}
                    rec = self._new_rec(name, st, LEGACY_FOLDER, meta.get("stats"), meta.get("note", ""))
                    _atomic_write(self._path(rec["id"]), rec)
                    n += 1
            _atomic_write(mk, {"migrated": n, "at": dt.datetime.now().isoformat(timespec="seconds")})
        except Exception:
            traceback.print_exc()
        finally:
            self._importing = False


VAULT = StrategyVault()


class DBVault:
    """StrategyVault-এর হুবহু ইন্টারফেস, কিন্তু ডেটা AppStore (SQLite/Mongo)-এ — ইউজার-স্কোপড"""

    def __init__(self, store):
        self.S = store

    def _u(self):
        return get_current_user()

    def root(self):
        return getattr(self.S, "path", "AppStore")

    def folders(self):
        return [f["name"] for f in self.S.list_folders(self._u())]

    def _fid(self, name):
        for f in self.S.list_folders(self._u()):
            if f["name"] == name:
                return f["folder_id"]
        raise ValueError("ফোল্ডার নেই")

    def folder_create(self, name):
        self.S.create_folder(self._u(), name)

    def folder_rename(self, old, new):
        self.S.rename_folder(self._u(), self._fid(old), new)

    def folder_delete(self, name):
        u = self._u()
        n = len(self.S.list_strategies(u, name)) + len(self.S.list_strategies(u, name, trash=True))
        self.S.delete_folder(u, self._fid(name))
        return {"folders": self.folders(), "moved": n}

    def _rec(self, r, trash=None):
        d = {"schema_ver": r.get("schema_ver"), "id": r["id"], "name": r["name"], "folder": r.get("folder") or GENERAL_FOLDER, "pinned": r["pinned"], "note": r["note"],
             "created": r["created_at"], "updated": r["updated_at"], "summary": r["stats"]}
        if r.get("deleted_at"):
            d["deleted"] = r["deleted_at"]
        if "settings" in r:
            d["settings"] = r["settings"]
        return d

    def get(self, sid, trash=False):
        r = self.S.get_strategy(self._u(), sid)
        if not r or bool(r["deleted_at"]) != bool(trash):
            raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
        return self._rec(r)

    def save_new(self, name, settings, folder=None, summary=None, note=""):
        fl = self.folders()
        return self.S.save_strategy(self._u(), name, settings, folder if folder in fl else GENERAL_FOLDER, note or "", summary)

    def update(self, sid, settings=None, summary=None, name=None, note=None):
        self.get(sid)
        self.S.update_strategy(self._u(), sid, name=(str(name).strip() if name else None), note=note, stats=summary, settings=settings)

    def duplicate(self, sid):
        self.get(sid)
        return self.S.dup_strategy(self._u(), sid)

    def move(self, sid, folder):
        if folder not in self.folders():
            raise ValueError("ফোল্ডার নেই")
        self.get(sid)
        self.S.update_strategy(self._u(), sid, folder=folder)

    def pin(self, sid, on):
        self.get(sid)
        self.S.update_strategy(self._u(), sid, pinned=bool(on))

    def delete(self, sid):
        self.get(sid)
        self.S.delete_strategy(self._u(), sid)

    def restore(self, sid):
        self.S.restore_strategy(self._u(), sid)

    def purge(self, sid):
        self.S.delete_strategy(self._u(), sid, permanent=True)

    def list(self, trash=False, with_settings=False):
        u = self._u()
        out = []
        for r in self.S.list_strategies(u, "ALL", trash):
            if with_settings:
                r = self.S.get_strategy(u, r["id"])
            rec = self._rec(r)
            if not with_settings:
                rec["legs"] = None
            out.append(rec)
        return out


def vault_backend():
    return DBVault(STORE) if STORE is not None else VAULT


def vault_api(op, b):
    V = vault_backend()
    if op == "list":
        return {"folders": V.folders(), "items": V.list(), "trash": len(V.list(trash=True)), "dir": V.root()}
    if op == "trash_list":
        return {"items": V.list(trash=True)}
    if op == "get":
        return V.get(b["id"], bool(b.get("trash")))
    if op == "save":
        sid = V.save_new(b.get("name"), b["settings"], b.get("folder"), b.get("summary"), b.get("note", ""))
        return {"id": sid, **vault_api("list", {})}
    if op == "update":
        V.update(b["id"], b.get("settings"), b.get("summary"), b.get("name"), b.get("note"))
    elif op == "duplicate":
        return {"id": V.duplicate(b["id"]), **vault_api("list", {})}
    elif op == "move":
        V.move(b["id"], b.get("folder"))
    elif op == "pin":
        V.pin(b["id"], b.get("on", True))
    elif op == "delete":
        V.delete(b["id"])
    elif op == "restore":
        V.restore(b["id"])
    elif op == "purge":
        V.purge(b["id"])
    elif op == "folder_create":
        V.folder_create(b.get("name"))
    elif op == "folder_rename":
        V.folder_rename(b.get("old"), b.get("new"))
    elif op == "folder_delete":
        V.folder_delete(b.get("name"))
    else:
        raise ValueError("অজানা ভল্ট-অপারেশন")
    return vault_api("list", {})
# =====================================================================
#  লাইভ চার্ট: ফিড-অ্যাডাপ্টার + Server-Sent Events (SSE)
#   * চার্ট-কোড (UI) শুধু এই ইভেন্ট-ফরম্যাট চেনে — ফিড বদলালে (Flattrade/Kotak/Dhan/WebSocket) UI বদলাতে হয় না
#   * নতুন ফিড যোগ: register_chart_feed("নাম", factory)   factory(symbol, ctx) -> ChartFeed-সদৃশ অবজেক্ট
#   * সময় IST-শিফট করা সেকেন্ডে পাঠানো হয় (D.t = IST-মিনিট), তাই চার্ট-অক্ষে সরাসরি IST দেখায়
# =====================================================================
import select
import socket

CHART_FEEDS = {}
CHART_CFG = {}                      # cfg-id -> settings (UI-র বর্তমান স্ট্র্যাটেজি; সিগন্যাল/ইন্ডিকেটরের জন্য)
CHART_SIG_CACHE = {}
STREAM_SEM = threading.BoundedSemaphore(4)
STREAM_STATS = {"open": 0, "total": 0}
CHART_MAX_SECS = 8 * 3600
OV_COLORS = ["#f5c542", "#4f9cff", "#c77dff", "#ff9f43"]


def register_chart_feed(name, factory):
    CHART_FEEDS[name] = factory


def _symbol_inst(sym):
    s = str(sym or "").upper().replace(" ", "")
    alias = {"BANKNIFTY": "BN", "NIFTYBANK": "BN", "NIFTY": "N50", "NIFTY50": "N50", "FINNIFTY": "FIN", "SENSEX": "SEN"}
    return alias.get(s, s)


class ChartFeed:
    """অ্যাডাপ্টার ইন্টারফেস।  history(days) → বেস-রেজোলিউশনের সারি (t_min, o, h, l, c, v);
    poll() → আজকের সারির পুরো তালিকা (বদলায়নি হলে None); interval = পোল-ব্যবধান (সেকেন্ড); note = UI-তে দেখানোর বার্তা"""
    name = "base"
    interval = 5.0
    note = ""

    def __init__(self, symbol, ctx):
        self.symbol, self.ctx = symbol, ctx

    def history(self, days):
        return []

    def poll(self):
        return None


def _d_rows(D, lo_day, hi_day):
    m = (D.day >= lo_day) & (D.day <= hi_day)
    return list(zip(D.t[m].tolist(), D.o[m].tolist(), D.h[m].tolist(), D.l[m].tolist(), D.c[m].tolist(), D.v[m].tolist()))


class DBChartFeed(ChartFeed):
    name = "db"

    def _ok(self):
        D = DATA.get("D")
        inst = (DATA.get("src") or {}).get("inst")
        return D is not None and (not inst or _symbol_inst(self.symbol) == inst)

    def _last_days(self, n):
        D = DATA["D"]
        du = [int(x) for x in D.du]
        return du[-max(1, n):]

    def history(self, days):
        if not self._ok():
            self.note = "এই সিম্বলের ইতিহাস ডেটাবেসে নেই (লোড করা: %s)" % (DATA.get("src") or {}).get("inst")
            return []
        ds = self._last_days(days)
        return _d_rows(DATA["D"], ds[0], ds[-1])


class ReplayChartFeed(DBChartFeed):
    """বাজার বন্ধ/ডেমো: শেষ দিনের বার একটা একটা করে 'লাইভ'-এর মতো আসে (speed = সারি/সেকেন্ড)"""
    name = "replay"
    interval = 1.0

    def __init__(self, symbol, ctx):
        super().__init__(symbol, ctx)
        self.speed = float(ctx.get("speed") or 1)
        self.t0 = time.time()
        self.day_rows = []

    def history(self, days):
        if not self._ok():
            self.note = "এই সিম্বলের ইতিহাস ডেটাবেসে নেই"
            return []
        ds = self._last_days(days)
        D = DATA["D"]
        self.day_rows = _d_rows(D, ds[-1], ds[-1])
        self.note = "রিপ্লে মোড (ডেমো): %s-এর বার একটা একটা করে আসছে" % day_str(ds[-1])
        return _d_rows(D, ds[0], ds[-2]) if len(ds) > 1 else []

    def poll(self):
        n = min(len(self.day_rows), int((time.time() - self.t0) * self.speed) + 1)
        return self.day_rows[:n]


class UpstoxChartFeed(DBChartFeed):
    """ইতিহাস ডেটাবেস থেকে + আজকের ১-মিনিট ক্যান্ডেল Upstox পোলিংয়ে (ব্রোকার-WebSocket বসালে শুধু এই ক্লাস বদলায়)"""
    name = "upstox"
    interval = 4.0

    def __init__(self, symbol, ctx):
        super().__init__(symbol, ctx)
        self.feed = make_feed("upstox")
        self.key = LIVE_KEYS.get(_symbol_inst(symbol))
        self.err = ""
        self.sig = None
        if not self.key:
            raise ValueError("লাইভের জন্য সিম্বল অজানা: %s (BN, N50, FIN, SEN)" % symbol)

    def history(self, days):
        if not self._ok():
            return []
        ds = self._last_days(days)
        today = day_int(dt.datetime.now().date().isoformat())
        hi = ds[-1] if ds[-1] < today else (ds[-2] if len(ds) > 1 else ds[-1])
        return _d_rows(DATA["D"], ds[0], hi)

    def poll(self):
        try:
            st, rows = self.feed.spot_today(self.key)
        except ValueError as e:
            self.err = str(e)
            self.note = "⚠ " + self.err
            return None
        if st != 200:
            self.note = "⚠ Upstox status %s %s" % (st, UpstoxFeed.why(self.feed.last_body))
            return None
        self.note = ""
        sig = (len(rows), rows[-1] if rows else None)
        if sig == self.sig:
            return None
        self.sig = sig
        return rows


register_chart_feed("db", DBChartFeed)
register_chart_feed("replay", ReplayChartFeed)
register_chart_feed("upstox", UpstoxChartFeed)


# ---------------- বার-সংযোজন ও ইন্ডিকেটর ----------------
def _bucket(tmin, tf):
    day, m = divmod(int(tmin), 1440)
    return day * 1440 + OPEN_MIN + max(0, (m - OPEN_MIN) // tf) * tf


def _agg(rows, tf, into=None):
    """বেস-সারি → tf-মিনিটের বার; ফেরত: {bucket: [o,h,l,c,v]}"""
    out = {} if into is None else into
    for t, o, h_, l, c, v in rows:
        b = _bucket(t, tf)
        x = out.get(b)
        if x is None:
            out[b] = [o, h_, l, c, v]
        else:
            x[1] = max(x[1], h_)
            x[2] = min(x[2], l)
            x[3] = c
            x[4] += v
    return out


def parse_overlays(spec):
    res = []
    for p in str(spec or "ema:20,ema:50,st:10:3").split(","):
        a = p.strip().lower().split(":")
        try:
            if a[0] in ("ema", "sma") and len(a) >= 2:
                res.append((a[0], int(a[1])))
            elif a[0] == "st":
                res.append(("st", int(a[1]) if len(a) > 1 else 10, float(a[2]) if len(a) > 2 else 3.0))
        except Exception:
            pass
    return res[:5]


def calc_overlays(ts, o, h_, l, c, ovs):
    """ফেরত: [(id, color, {t: value|None})]  — ts বারের সময়-তালিকা"""
    out = []
    cs = pd.Series(c)
    for i, ov in enumerate(ovs):
        col = OV_COLORS[i % len(OV_COLORS)]
        if ov[0] == "ema":
            v = cs.ewm(span=ov[1], adjust=False).mean().to_numpy().copy()
            v[:ov[1] - 1] = np.nan
            out.append(("ema%d" % ov[1], col, v))
        elif ov[0] == "sma":
            out.append(("sma%d" % ov[1], col, cs.rolling(ov[1]).mean().to_numpy()))
        elif ov[0] == "st" and len(c) > ov[1] + 1:
            st, di = supertrend_calc(np.asarray(h_, float), np.asarray(l, float), np.asarray(c, float), ov[1], ov[2])
            out.append(("st_up", "#2ee27d", np.where(di == 1, st, np.nan)))
            out.append(("st_dn", "#ff5a67", np.where(di == -1, st, np.nan)))
    res = []
    for oid, col, v in out:
        res.append((oid, col, {int(t): (None if (x != x) else round(float(x), 2)) for t, x in zip(ts, v)}))
    return res


def _ist_sec(tmin):
    return int(tmin) * 60


def _marker(tmin, tf, kind, text, net=None):
    b = _bucket(tmin, tf)
    if kind == "BUY":
        return {"time": _ist_sec(b), "position": "belowBar", "color": "#2ee27d", "shape": "arrowUp", "text": text}
    if kind == "SELL":
        return {"time": _ist_sec(b), "position": "aboveBar", "color": "#ff5a67", "shape": "arrowDown", "text": text}
    col = "#7f948a" if net is None else ("#2ee27d" if net >= 0 else "#ff5a67")
    return {"time": _ist_sec(b), "position": "inBar", "color": col, "shape": "circle", "text": text}


def backtest_markers(D, settings, tf, lo_day, hi_day):
    """ব্যাকটেস্ট ইঞ্জিন থেকে এন্ট্রি/এক্সিট মার্কার (জানালার দিনগুলোর জন্য); ফলাফল ক্যাশড"""
    st = norm_settings(settings)
    ck = (id(D), json.dumps(st, sort_keys=True, default=str), lo_day, hi_day, tf)
    if ck in CHART_SIG_CACHE:
        return CHART_SIG_CACHE[ck]
    with RUN_LOCK:
        res = backtest(D, st, light="trades")
    mk = []
    for t in res.get("trades", []):
        d = day_int(t["date"])
        if d < lo_day or d > hi_day:
            continue
        side = str(t["side"]).split()
        act = side[0] if side else "BUY"
        te = d * 1440 + hm(t["in"])
        tx = d * 1440 + hm(t["out"])
        mk.append(_marker(te, tf, "BUY" if act == "BUY" else "SELL", "%s %s" % (act, " ".join(side[1:])) if len(side) > 1 else act))
        mk.append(_marker(tx, tf, "EXIT", "%+.0f" % t["net"], t["net"]))
    CHART_SIG_CACHE.clear()
    CHART_SIG_CACHE[ck] = mk
    return mk


def session_markers(sess, tf, seen):
    """চলমান পেপার/লাইভ সেশনের নতুন ইভেন্ট → মার্কার (seen = ইতিমধ্যে পাঠানো ইভেন্টের কী)"""
    out = []
    if not sess:
        return out
    with PLOCK:
        evs = list(sess.get("events") or [])
    for e in evs:
        key = (e.get("day"), e.get("t"), e.get("k"), e.get("msg"))
        if key in seen or e.get("k") not in ("ENTRY", "EXIT", "KILL"):
            continue
        seen.add(key)
        try:
            tm = day_int(e["day"]) * 1440 + hm(e["t"])
        except Exception:
            continue
        msg = str(e.get("msg", ""))
        if e["k"] == "ENTRY":
            import re as _re
            m = _re.search(r"\b(BUY|SELL)\b", msg)
            act = m.group(1) if m else "BUY"
            out.append(_marker(tm, tf, act, msg.split("|")[0].strip()[:24]))
        elif e["k"] == "EXIT":
            import re as _re
            m = _re.search(r"নেট\s*([+-]?\d+)", msg)
            net = float(m.group(1)) if m else None
            out.append(_marker(tm, tf, "EXIT", ("%+.0f" % net) if net is not None else "EXIT", net))
        else:
            out.append(_marker(tm, tf, "EXIT", "⛔", -1))
    return out


# ---------------- SSE ----------------
def _sse(wf, event, data):
    wf.write(("event: %s\ndata: %s\n\n" % (event, json.dumps(clean(data), ensure_ascii=False, separators=(",", ":")))).encode("utf-8"))
    wf.flush()


def _peer_closed(conn):
    try:
        r, _, _ = select.select([conn], [], [], 0)
        if r:
            return conn.recv(1, socket.MSG_PEEK) == b""
    except Exception:
        return True
    return False


def _pick_feed(name):
    if name in ("", "auto", None):
        try:
            if profile_token(get_current_user(), "upstox"):
                return "upstox"
        except Exception:
            pass
        return "replay"
    return name


def chart_stream(h, q):
    """GET /api/chart/stream?symbol=BN&tf=5&feed=auto|upstox|replay|db&ov=ema:20,st:10:3&days=5&cfg=<id>&signals=1"""
    g = lambda k, d="": (q.get(k) or [d])[0]
    D = DATA.get("D")
    if D is None:
        return h._json({"error": "ডেটা লোড হয়নি"}, 400)
    if not STREAM_SEM.acquire(blocking=False):
        return h._json({"error": "একসাথে সর্বোচ্চ ৪টি চার্ট-স্ট্রিম চলে — আগেরটা বন্ধ করুন"}, 429)
    STREAM_STATS["open"] += 1
    STREAM_STATS["total"] += 1
    wf = h.wfile
    try:
        base = int(BASE_TF or 5)
        tf = int(g("tf", "5") or 5)
        if tf % base:
            tf = base * max(1, round(tf / base))
        days = max(1, min(30, int(g("days", "5") or 5)))
        symbol = g("symbol", (DATA.get("src") or {}).get("inst", "BN"))
        fname = _pick_feed(g("feed", "auto"))
        fac = CHART_FEEDS.get(fname)
        if fac is None:
            return h._json({"error": "অজানা ফিড: %s (আছে: %s)" % (fname, ", ".join(CHART_FEEDS))}, 400)
        ctx = {"speed": g("speed", "1")}
        try:
            feed = fac(symbol, ctx)
        except Exception as e:
            return h._json({"error": str(e)}, 400)
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream; charset=utf-8")
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Accel-Buffering", "no")
        h.send_header("Connection", "close")
        h.end_headers()
        try:
            h.connection.settimeout(15)
        except Exception:
            pass
        ovs = parse_overlays(g("ov", "ema:20,ema:50,st:10:3"))
        bars = _agg(feed.history(days), tf)
        live = {}
        prev_snap = {}

        def arrays():
            ts = sorted(bars)
            return ts, [bars[t][0] for t in ts], [bars[t][1] for t in ts], [bars[t][2] for t in ts], [bars[t][3] for t in ts]

        def prev_close(ts, c):
            if not ts:
                return None
            d0 = ts[-1] // 1440
            for t, x in zip(reversed(ts), reversed(c)):
                if t // 1440 < d0:
                    return x
            return None
        ts, o_, h_, l_, c_ = arrays()
        pc = prev_close(ts, c_)
        inds = calc_overlays(ts, o_, h_, l_, c_, ovs) if ts else []
        _sse(wf, "history", {"symbol": symbol, "tf": tf, "feed": feed.name, "feeds": list(CHART_FEEDS), "note": feed.note,
                             "bars": [{"time": _ist_sec(t), "open": bars[t][0], "high": bars[t][1], "low": bars[t][2], "close": bars[t][3], "volume": bars[t][4]} for t in ts],
                             "ind": [{"id": i, "color": col, "data": [{"time": _ist_sec(t), "value": v} for t, v in dd.items() if v is not None]} for i, col, dd in inds],
                             "ltp": c_[-1] if c_ else None, "prev_close": pc, "tz": "IST"})
        prev_snap = {t: tuple(bars[t]) for t in bars}
        lo_day, hi_day = (ts[0] // 1440, ts[-1] // 1440) if ts else (0, 0)
        want_sig = g("signals", "1") != "0"
        sig_done = not want_sig
        seen = set()
        sess_sent = False
        t0 = time.time()
        last_ping = time.time()
        next_poll = 0.0
        last_note = feed.note
        while time.time() - t0 < CHART_MAX_SECS:
            now = time.time()
            if _peer_closed(h.connection):
                break
            if not sig_done:
                sig_done = True
                cfgid = g("cfg")
                cs = CHART_CFG.get(cfgid) or default_settings()
                try:
                    cs = json.loads(json.dumps(cs))
                    cs.setdefault("general", {})["tf"] = tf
                    mk = backtest_markers(D, cs, tf, lo_day, hi_day) if ts else []
                    _sse(wf, "signals", {"markers": mk, "source": "backtest"})
                except Exception as e:
                    _sse(wf, "status", {"msg": "সিগন্যাল তৈরি হয়নি: %s" % e})
            if now >= next_poll:
                next_poll = now + max(0.5, feed.interval)
                try:
                    rows = feed.poll()
                except Exception as e:
                    rows = None
                    feed.note = "⚠ ফিড ত্রুটি: %s" % e
                if rows:
                    lt = {}
                    _agg(rows, tf, lt)
                    for b in lt:
                        bars[b] = lt[b]
                    chg = [b for b in sorted(bars) if prev_snap.get(b) != tuple(bars[b])]
                    if chg:
                        ts, o_, h_, l_, c_ = arrays()
                        inds = calc_overlays(ts, o_, h_, l_, c_, ovs)
                        cset = set(chg)
                        _sse(wf, "bar", {"bars": [{"time": _ist_sec(b), "open": bars[b][0], "high": bars[b][1], "low": bars[b][2], "close": bars[b][3], "volume": bars[b][4]} for b in chg],
                                         "ind": [{"id": i, "color": col, "points": [{"time": _ist_sec(t), "value": v} for t, v in dd.items() if t in cset]} for i, col, dd in inds],
                                         "ltp": c_[-1], "prev_close": prev_close(ts, c_)})
                        for b in chg:
                            prev_snap[b] = tuple(bars[b])
                if feed.note != last_note:
                    last_note = feed.note
                    _sse(wf, "status", {"msg": feed.note})
                sess = PAPER.get("sess")
                if sess and _symbol_inst(sess.get("inst")) == _symbol_inst(symbol):
                    mk = session_markers(sess, tf, seen)
                    if mk:
                        _sse(wf, "signals", {"markers": mk, "source": "session", "append": True})
                last_ping = time.time()
            if time.time() - last_ping > 15:
                wf.write(b": ping\n\n")
                wf.flush()
                last_ping = time.time()
            time.sleep(0.4)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, socket.timeout, OSError):
        pass
    except Exception:
        traceback.print_exc()
    finally:
        STREAM_STATS["open"] -= 1
        STREAM_SEM.release()
        try:
            h.close_connection = True
        except Exception:
            pass


# ---------------- হেডার-টিকার (/api/ticker) ----------------
TICK_CACHE = {"t": 0.0, "v": None}
TICK_NAMES = [("N50", "NIFTY 50"), ("BN", "BANK NIFTY"), ("FIN", "FIN NIFTY"), ("SEN", "SENSEX")]


def ticker_data():
    """Upstox টোকেন থাকলে লাইভ (আজকের ওপেনের তুলনায়), না থাকলে ডেটাবেসের শেষ ক্লোজ (আগের দিনের ক্লোজের তুলনায়) — শুধু লোড করা সিম্বলের জন্য। ১৫ সেকেন্ড ক্যাশ"""
    now = time.time()
    if TICK_CACHE["v"] is not None and now - TICK_CACHE["t"] < 15:
        return TICK_CACHE["v"]
    D = DATA.get("D")
    inst = (DATA.get("src") or {}).get("inst")
    try:
        tok = profile_token(get_current_user(), "upstox")
    except Exception:
        tok = ""
    items, live_n = [], 0
    for k, nm in TICK_NAMES:
        it = {"sym": k, "name": nm, "ltp": None, "chg": None, "pct": None, "src": None}
        if tok and k in LIVE_KEYS:
            try:
                st, rows = make_feed("upstox").spot_today(LIVE_KEYS[k])
                if st == 200 and rows:
                    ltp, ref = rows[-1][4], rows[0][1]
                    it.update(ltp=ltp, chg=ltp - ref, pct=(ltp - ref) / ref * 100 if ref else 0, src="live")
                    live_n += 1
            except Exception:
                pass
        if it["ltp"] is None and D is not None and ((inst or "BN") == k):
            days = np.unique(D.day)
            if len(days) >= 2:
                last_d, prev_d = days[-1], days[-2]
                ltp = float(D.c[D.day == last_d][-1])
                pc = float(D.c[D.day == prev_d][-1])
                it.update(ltp=ltp, chg=ltp - pc, pct=(ltp - pc) / pc * 100 if pc else 0, src="db")
        items.append(it)
    out = {"items": items, "live": live_n > 0, "t": dt.datetime.now().strftime("%H:%M:%S")}
    TICK_CACHE.update(t=now, v=out)
    return out
# =====================================================================
#  AppStore — কেন্দ্রীয়, আপডেট-নিরাপদ, মাল্টি-ইউজার-প্রস্তুত ইউজার-ডেটা স্তর
#   * ডিফল্ট: SQLite (WAL) — শুধু stdlib; অবস্থান: $GB_DATA_DIR → <db_dir>/app_data → ~/.greenbull_data
#   * মার্কেট-ডেটা (gb.db, gb_opt.db) এখানে ছোঁয়া হয় না
#   * প্রতিটি টেবিলে user_id; প্রতিটি কোয়েরি user_id দিয়ে স্কোপ করা
#   * সিক্রেট (ব্রোকার/অ্যালার্ট/LLM) SecretBox-এ এনক্রিপ্ট করা (stdlib; PBKDF2 + SHA256-CTR + HMAC)
#   * MongoDB: পরের ধাপ (GB_MONGO_URI দিলে স্পষ্ট বার্তা দিয়ে SQLite-এ ফিরে আসে)
# =====================================================================
import sqlite3, hashlib, hmac, base64, secrets
STORE_SCHEMA = 1
STORE_GENERAL = "সাধারণ"
STORE_LEGACY = "পুরনো প্রিসেট"
STORE_DEFAULT_FOLDERS = [STORE_GENERAL, "Option Buying", "Option Selling", "Live Ready"]
SECRET_FIELDS = {"api_key", "api_secret", "access_token", "token", "totp_secret", "consumer_key", "apikey", "gemini_key", "anthropic_key"}
MASK = "••••"


def _now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


def mask_secret(v):
    v = str(v or "")
    if not v:
        return ""
    return (v[:4] + MASK + v[-3:]) if len(v) > 10 else MASK


class SecretBox:
    """stdlib-only authenticated encryption (encrypt-then-MAC): PBKDF2 → (enc,mac) কী; প্রতি-রেকর্ড ১৬-বাইট nonce;
    SHA-256 CTR কীস্ট্রিম; HMAC-SHA256 ট্যাগ। (ডেটা-ফাইল চুরি হলেও কী আলাদা ফাইলে — কিন্তু কী-ফাইলও একই ফোনে থাকলে সীমিত সুরক্ষা)"""

    def __init__(self, master):
        if isinstance(master, str):
            master = master.encode("utf-8")
        dk = hashlib.pbkdf2_hmac("sha256", master, b"greenbull-secretbox-v1", 20000, 64)
        self.ek, self.mk = dk[:32], dk[32:]

    def _ks(self, nonce, n):
        out, c = b"", 0
        while len(out) < n:
            out += hashlib.sha256(self.ek + nonce + c.to_bytes(8, "big")).digest()
            c += 1
        return out[:n]

    def encrypt(self, text):
        raw = (text or "").encode("utf-8")
        nonce = secrets.token_bytes(16)
        ct = bytes(a ^ b for a, b in zip(raw, self._ks(nonce, len(raw))))
        tag = hmac.new(self.mk, nonce + ct, hashlib.sha256).digest()
        return "v1:" + base64.b64encode(nonce + ct + tag).decode("ascii")

    def decrypt(self, blob):
        if not blob:
            return ""
        if not str(blob).startswith("v1:"):
            raise ValueError("অচেনা এনক্রিপশন-ফরম্যাট")
        d = base64.b64decode(str(blob)[3:])
        nonce, ct, tag = d[:16], d[16:-32], d[-32:]
        if not hmac.compare_digest(tag, hmac.new(self.mk, nonce + ct, hashlib.sha256).digest()):
            raise ValueError("এনক্রিপ্টেড ডেটা যাচাই ব্যর্থ (ভুল মাস্টার-কী বা নষ্ট ডেটা)")
        return bytes(a ^ b for a, b in zip(ct, self._ks(nonce, len(ct)))).decode("utf-8")


def _walk_secrets(obj, fn):
    """নেস্টেড ডিক্টে সিক্রেট-ফিল্ডগুলোতে fn(key, value) প্রয়োগ (ইন-প্লেস নয়; নতুন ডিক্ট ফেরত)"""
    if isinstance(obj, dict):
        return {k: (fn(k, v) if (k in SECRET_FIELDS and not isinstance(v, (dict, list))) else _walk_secrets(v, fn)) for k, v in obj.items()}
    return obj


def default_profile_parts():
    return {
        "prefs": {"default_capital": 100000, "default_lots": 1, "daily_kill_switch": 0, "feed_fail_stop": 5,
                  "default_brokerage": 20, "default_slip": 0.5, "default_charges_pct": 0.15},
        "brokers": {"active": "upstox",
                    "upstox": {"client_id": "", "api_key": "", "api_secret": "", "access_token": "", "updated_at": ""},
                    "flattrade": {"user_id": "", "api_key": "", "api_secret": "", "token": "", "updated_at": ""},
                    "kotak": {"consumer_key": "", "mobile": "", "ucc": "", "token": "", "updated_at": ""},
                    "dhan": {"client_id": "", "access_token": "", "updated_at": ""},
                    "zerodha": {"api_key": "", "api_secret": "", "access_token": "", "updated_at": ""},
                    "angel": {"client_id": "", "api_key": "", "totp_secret": "", "token": "", "updated_at": ""}},
        "alerts": {"telegram": {"on": False, "token": "", "chat_id": ""}, "whatsapp": {"on": False, "phone": "", "apikey": ""},
                   "events": {"entry_exit": True, "partial": True, "kill_switch": True, "feed_error": True, "eod_summary": True, "alert_rule": True}},
        "llm": {"provider": "auto", "gemini_key": "", "anthropic_key": "", "model": "gemini-3.5-flash-lite"},
    }


class AppStore:
    """সব ব্যাকএন্ডের জন্য অভিন্ন ইন্টারফেস (কোনো রুট/ইঞ্জিন সরাসরি sqlite3 ছোঁয় না)"""
    ENGINE = "abstract"
    METHODS = ("info", "counts", "run_migrations", "active_user", "set_active_user", "list_users", "get_user", "create_user", "update_user",
               "get_profile", "get_profile_secret", "save_profile", "list_folders", "create_folder", "rename_folder", "delete_folder",
               "save_strategy", "import_strategy_raw", "get_strategy", "list_strategies", "update_strategy", "dup_strategy", "delete_strategy", "restore_strategy",
               "list_holdings", "save_holding", "delete_holding", "list_watchlists", "save_watchlist", "delete_watchlist",
               "save_session", "get_session", "list_sessions", "export_user_bundle", "import_user_bundle")


class StoreCommon:
    """AppStore-এর সব ব্যাকএন্ডের সাধারণ লজিক — শুধু ছোট primitive (_profile_row/_profile_write/_wipe_user_data…) ব্যাকএন্ড দেয়"""

    def get_profile_secret(self, uid):
        r = self._profile_row(uid)
        if not r:
            raise ValueError("প্রোফাইল পাওয়া যায়নি")
        base = default_profile_parts()

        def dec(x, k):
            try:
                v = json.loads(self.box.decrypt(x) or "{}")
            except Exception:
                v = {}
            return deep_merge(base[k], v)
        try:
            prefs = deep_merge(base["prefs"], json.loads(r["prefs_json"] or "{}"))
        except Exception:
            prefs = base["prefs"]
        return {"prefs": prefs, "brokers": dec(r["brokers_enc"], "brokers"), "alerts": dec(r["alerts_enc"], "alerts"), "llm": dec(r["llm_enc"], "llm"), "updated_at": r["updated_at"]}

    def get_profile(self, uid):
        """মাস্ক করা প্রোফাইল (প্লেইন কী কখনো ফেরত যায় না)"""
        p = self.get_profile_secret(uid)

        def mk(k, v):
            return mask_secret(v)

        def flags(o):
            if isinstance(o, dict):
                out = {}
                for k, v in o.items():
                    if k in SECRET_FIELDS and not isinstance(v, (dict, list)):
                        out[k] = mask_secret(v)
                        out["has_" + k] = bool(v)
                    else:
                        out[k] = flags(v)
                return out
            return o
        out = {"prefs": p["prefs"], "brokers": flags(p["brokers"]), "alerts": flags(p["alerts"]), "llm": flags(p["llm"]), "updated_at": p["updated_at"]}
        out["upstox_token_status"] = self.token_status(p["brokers"].get("upstox", {}).get("updated_at", ""), bool(p["brokers"].get("upstox", {}).get("access_token")))
        return out

    @staticmethod
    def token_status(updated_at, has):
        if not has:
            return "missing"
        return "today" if (updated_at or "")[:10] == dt.date.today().isoformat() else "old"

    def save_profile(self, uid, patch):
        """patch: {prefs?, brokers?, alerts?, llm?, user?}। মাস্ক করা ('••••') বা অনুপস্থিত সিক্রেট = আগেরটাই থাকে; clear_<field>:true = মুছে ফেলা"""
        cur = self.get_profile_secret(uid)
        changed_upstox = False

        def merge(old, new):
            res = copy.deepcopy(old)
            for k, v in (new or {}).items():
                if k.startswith("clear_") or k.startswith("has_"):
                    continue
                if isinstance(v, dict) and isinstance(res.get(k), dict):
                    res[k] = merge(res[k], v)
                    continue
                if k in SECRET_FIELDS:
                    if (new or {}).get("clear_" + k):
                        res[k] = ""
                        continue
                    if v is None or MASK in str(v):
                        continue
                    res[k] = str(v).strip()
                    continue
                if k in res or isinstance(v, (str, int, float, bool)):
                    res[k] = v
            for k in list((new or {}).keys()):
                if k.startswith("clear_") and k[6:] in SECRET_FIELDS and (new or {}).get(k):
                    res[k[6:]] = ""
            return res
        old_tok = cur["brokers"].get("upstox", {}).get("access_token", "")
        now = _now_iso()
        newp = {k: merge(cur[k], patch.get(k)) if patch.get(k) else cur[k] for k in ("prefs", "brokers", "alerts", "llm")}
        # প্রতিটি ব্রোকারের টোকেন-ফিল্ড বদলালে updated_at আপডেট
        for b, d in newp["brokers"].items():
            if isinstance(d, dict):
                o = cur["brokers"].get(b, {})
                if any(d.get(f) != o.get(f) for f in ("access_token", "token") if f in d):
                    d["updated_at"] = now
        new_tok = newp["brokers"].get("upstox", {}).get("access_token", "")
        self._profile_write(uid, self.box.encrypt(json.dumps(newp["brokers"])), self.box.encrypt(json.dumps(newp["alerts"])), self.box.encrypt(json.dumps(newp["llm"])),
                            json.dumps(newp["prefs"]), now)
        if patch.get("user"):
            self.update_user(uid, patch["user"])
        return {"upstox_token_changed": new_tok != old_tok, "upstox_token": new_tok}

    def dup_strategy(self, uid, sid):
        s = self.get_strategy(uid, sid)
        if not s:
            raise ValueError("স্ট্র্যাটেজি পাওয়া যায়নি")
        return self.save_strategy(uid, s["name"] + " (কপি)", s["settings"], s.get("folder"), s["note"], s["stats"], s["inst"], tags=s["tags"])

    def export_user_bundle(self, uid, include_secrets=False):
        prof = self.get_profile_secret(uid)
        if not include_secrets:
            prof = {k: (_walk_secrets(v, lambda kk, vv: "") if isinstance(v, dict) else v) for k, v in prof.items()}
        strats = []
        for tr in (False, True):
            for r in self.list_strategies(uid, "ALL", tr):
                full = self.get_strategy(uid, r["id"])
                strats.append(full)
        return {"kind": "greenbull_user_bundle", "schema_ver": STORE_SCHEMA, "exported_at": _now_iso(), "secrets_included": bool(include_secrets),
                "user": self.get_user(uid), "profile": prof, "folders": self.list_folders(uid), "strategies": strats, "portfolios": self.list_holdings(uid),
                "watchlists": self.list_watchlists(uid), "sessions": [self.get_session(uid, s["id"]) for s in self.list_sessions(uid, 50)]}

    def import_user_bundle(self, uid, bundle, mode="merge"):
        if not isinstance(bundle, dict) or bundle.get("kind") != "greenbull_user_bundle":
            raise ValueError("এটা Green Bull ব্যাকআপ ফাইল নয়")
        n = {"strategies": 0, "holdings": 0, "watchlists": 0, "sessions": 0}
        if mode == "replace":
            self._wipe_user_data(uid)
        prof = bundle.get("profile") or {}
        patch = {k: prof[k] for k in ("prefs", "brokers", "alerts", "llm") if prof.get(k)}
        if bundle.get("secrets_included") is False:      # সিক্রেট ফাঁকা থাকলে বিদ্যমান সিক্রেট অক্ষত রাখতে মাস্ক বসাই
            patch = {k: _walk_secrets(v, lambda kk, vv: MASK) if isinstance(v, dict) else v for k, v in patch.items()}
        self.save_profile(uid, patch)
        fmap = {}
        for f in bundle.get("folders") or []:
            try:
                fmap[f["folder_id"]] = self._folder_by_name(uid, f["name"], f.get("kind", "strategy"), create=True)
            except Exception:
                pass
        have = {(s["name"], json.dumps(s.get("settings"), sort_keys=True)) for s in (self.get_strategy(uid, r["id"]) for r in self.list_strategies(uid, "ALL", False))}
        for s in bundle.get("strategies") or []:
            key = (s["name"], json.dumps(s.get("settings"), sort_keys=True))
            if key in have and not s.get("deleted_at"):
                continue
            sid = self.save_strategy(uid, s["name"], s.get("settings") or {}, s.get("folder") or STORE_GENERAL, s.get("note", ""), s.get("stats"), s.get("inst", ""), tags=s.get("tags"))
            if s.get("pinned"):
                self.update_strategy(uid, sid, pinned=True)
            if s.get("deleted_at"):
                self.delete_strategy(uid, sid)
            n["strategies"] += 1
        for h in bundle.get("portfolios") or []:
            h = dict(h)
            h.pop("user_id", None)
            old = h.get("holding_id")
            if old and any(x["holding_id"] == old for x in self.list_holdings(uid)):
                pass
            else:
                h["holding_id"] = None
            self.save_holding(uid, h)
            n["holdings"] += 1
        for w in bundle.get("watchlists") or []:
            w = dict(w)
            if not any(x["name"] == w.get("name") and x["symbols"] == w.get("symbols") for x in self.list_watchlists(uid)):
                w["list_id"] = None
                self.save_watchlist(uid, w)
                n["watchlists"] += 1
        for s in bundle.get("sessions") or []:
            if s and not self.get_session(uid, s["id"]):
                self.save_session(uid, dict(s, started=s.get("started")))
                n["sessions"] += 1
        return n

    def run_migrations(self, db_dir=None, cwd=None, vault_root=None):
        uid = self.active_user()
        out = {}
        cwd = cwd or os.getcwd()
        # ০) পুরনো ফাইল-ভল্ট (strategies/ + trash/) → DB (আইডিসহ; ফাইল মোছা হয় না)
        if vault_root and self._meta("mig_vault") != "1" and os.path.isdir(vault_root):
            n = 0
            try:
                for sub, deleted in (("strategies", False), ("trash", True)):
                    d = os.path.join(vault_root, sub)
                    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                        if not fn.endswith(".json"):
                            continue
                        try:
                            with open(os.path.join(d, fn), encoding="utf-8") as f:
                                rec = json.load(f)
                            if deleted and not rec.get("deleted"):
                                rec["deleted"] = _now_iso()
                            if rec.get("id") and self.import_strategy_raw(uid, rec):
                                n += 1
                        except Exception:
                            pass
                if os.path.exists(os.path.join(vault_root, ".presets_migrated")):
                    self._set_meta("mig_presets", "1")
                self._set_meta("mig_vault", "1")
                out["vault"] = n
            except Exception as e:
                out["vault_err"] = str(e)
        # ১) presets.json → "পুরনো প্রিসেট"
        pf = os.path.join(cwd, "presets.json")
        if self._meta("mig_presets") != "1" and os.path.exists(pf):
            try:
                with open(pf, encoding="utf-8") as f:
                    pr = json.load(f)
                n = 0
                have = {x["name"] for x in self.list_strategies(uid, STORE_LEGACY)}
                for name, st in (pr or {}).items():
                    if name in have:
                        continue
                    meta = (st or {}).get("_meta") or {}
                    self.save_strategy(uid, name, st, STORE_LEGACY, meta.get("note", ""), meta.get("stats"))
                    n += 1
                out["presets"] = n
                self._set_meta("mig_presets", "1")
            except Exception as e:
                out["presets_err"] = str(e)
        # ২) upstox_token.txt → প্রোফাইল (শুধু প্রোফাইলে টোকেন না থাকলে)
        if db_dir:
            tf = os.path.join(db_dir, "upstox_token.txt")
            try:
                if os.path.exists(tf):
                    tok = open(tf, encoding="utf-8").read().strip()
                    cur = self.get_profile_secret(uid)["brokers"].get("upstox", {})
                    if tok and not cur.get("access_token"):
                        self.save_profile(uid, {"brokers": {"upstox": {"access_token": tok}}})
                        # updated_at = ফাইলের পরিবর্তনের সময়
                        pr = self.get_profile_secret(uid)
                        pr["brokers"]["upstox"]["updated_at"] = dt.datetime.fromtimestamp(os.path.getmtime(tf)).isoformat(timespec="seconds")
                        self._profile_write_brokers(uid, self.box.encrypt(json.dumps(pr["brokers"])))
                        out["token"] = True
            except Exception as e:
                out["token_err"] = str(e)
            # ৩) paper/*.json → trade_sessions
            pd = os.path.join(db_dir, "paper")
            if self._meta("mig_paper") != "1" and os.path.isdir(pd):
                n = 0
                for fn in glob.glob(os.path.join(pd, "*.json")):
                    try:
                        with open(fn, encoding="utf-8") as f:
                            s = json.load(f)
                        if s.get("id") and not self.get_session(uid, s["id"]):
                            self.save_session(uid, s)
                            n += 1
                    except Exception:
                        pass
                out["paper"] = n
                self._set_meta("mig_paper", "1")
        return out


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
        kp = os.path.join(self.dir, ".master.key")
        try:
            with open(kp, "r", encoding="utf-8") as f:
                k = f.read().strip()
            if k:
                return k
        except Exception:
            pass
        k = secrets.token_hex(32)
        fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(k)
        try:
            os.chmod(kp, 0o600)
        except Exception:
            pass
        return k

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
            CREATE TABLE IF NOT EXISTS portfolios (holding_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                portfolio_name TEXT DEFAULT 'Main Portfolio', symbol TEXT, exchange TEXT DEFAULT 'NSE', asset_type TEXT DEFAULT 'EQ', qty REAL, avg_price REAL,
                target REAL, sl REAL, buy_date TEXT, thesis TEXT, tags_json TEXT, status TEXT DEFAULT 'OPEN', updated_at TEXT);
            CREATE TABLE IF NOT EXISTS watchlists (list_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, folder_id TEXT,
                name TEXT, symbols_json TEXT, updated_at TEXT);
            CREATE TABLE IF NOT EXISTS trade_sessions (session_id TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                strategy_id TEXT, name TEXT, mode TEXT, inst TEXT, status TEXT, capital REAL, pnl REAL, from_date TEXT, to_date TEXT, trades_json TEXT,
                events_json TEXT, settings_json TEXT, started_at TEXT, ended_at TEXT, PRIMARY KEY (user_id, session_id));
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
        if full:
            d["settings"] = json.loads(r["settings_json"] or "{}")
        return d

    def save_strategy(self, uid, name, settings, folder=None, note="", stats=None, inst="", strategy_id=None, tags=None):
        name = (name or "").strip()
        if not name:
            raise ValueError("স্ট্র্যাটেজির নাম দিন")
        now = _now_iso()
        with self.lock:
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
            self.db.commit()
        return sid

    def get_strategy(self, uid, sid):
        with self.lock:
            r = self.db.execute("SELECT s.*, f.name fname FROM strategies s LEFT JOIN folders f ON f.folder_id=s.folder_id WHERE s.strategy_id=? AND s.user_id=?", (sid, uid)).fetchone()
        return self._srow(r) if r else None

    def list_strategies(self, uid, folder="ALL", trash=False, q="", sort="updated"):
        sql = "SELECT s.*, f.name fname FROM strategies s LEFT JOIN folders f ON f.folder_id=s.folder_id WHERE s.user_id=? AND s.deleted_at IS %s" % ("NOT NULL" if trash else "NULL")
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
        with self.lock:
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
                self.db.execute("UPDATE strategies SET %s, updated_at=? WHERE strategy_id=? AND user_id=?" % ", ".join(sets), args + [_now_iso(), sid, uid])
                self.db.commit()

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
        closed = s.get("closed") or []
        pnl = float(sum(t.get("net", 0) for t in closed))
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO trade_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (str(s["id"]), uid, strategy_id, s.get("name"), s.get("mode"), s.get("inst"), s.get("status"),
                             float(((s.get("settings") or {}).get("general") or {}).get("capital") or 0), pnl, s.get("from"), s.get("to"),
                             json.dumps(clean(closed), ensure_ascii=False), json.dumps(clean(s.get("events") or []), ensure_ascii=False),
                             json.dumps(clean(s.get("settings") or {}), ensure_ascii=False), s.get("started"), s.get("ended") or (_now_iso() if s.get("status") not in ("running", None) else None)))
            self.db.commit()

    def get_session(self, uid, sid):
        with self.lock:
            r = self.db.execute("SELECT * FROM trade_sessions WHERE session_id=? AND user_id=?", (str(sid), uid)).fetchone()
        if not r:
            return None
        return {"id": r["session_id"], "name": r["name"], "mode": r["mode"], "inst": r["inst"], "status": r["status"], "from": r["from_date"], "to": r["to_date"],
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
            for t in ("strategies", "portfolios", "watchlists", "trade_sessions"):
                self.db.execute("DELETE FROM %s WHERE user_id=?" % t, (uid,))
            self.db.commit()

    # ---- তথ্য ----
    def counts(self, uid):
        with self.lock:
            g = lambda sql, *a: self.db.execute(sql, a).fetchone()[0]
            return {"strategies": g("SELECT COUNT(*) FROM strategies WHERE user_id=? AND deleted_at IS NULL", uid), "trash": g("SELECT COUNT(*) FROM strategies WHERE user_id=? AND deleted_at IS NOT NULL", uid),
                    "holdings": g("SELECT COUNT(*) FROM portfolios WHERE user_id=?", uid), "watchlists": g("SELECT COUNT(*) FROM watchlists WHERE user_id=?", uid),
                    "sessions": g("SELECT COUNT(*) FROM trade_sessions WHERE user_id=?", uid)}

    def info(self, uid=None):
        try:
            jm = self.db.execute("PRAGMA journal_mode").fetchone()[0]
        except Exception:
            jm = "?"
        return {"engine": "SQLite (%s)" % str(jm).upper(), "path": self.path, "schema_ver": int(self._meta("schema_ver", STORE_SCHEMA)), "mongo": False,
                "counts": self.counts(uid or self.active_user())}

    # ---- ব্যাকআপ / রিস্টোর ----


    # ---- একবার-চলা মাইগ্রেশন ----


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
        for c, keys in (("folders", ["user_id"]), ("strategies", ["user_id"]), ("portfolios", ["user_id"]), ("watchlists", ["user_id"]), ("trade_sessions", ["user_id"])):
            try:
                self.m[c].create_index(keys[0])
            except Exception:
                pass
        self._set_meta_if_absent("schema_ver", STORE_SCHEMA)
        self._ensure_default_user()

    def _col(self, n):
        return self.m[n]

    # ---- meta ----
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
        for c in ("strategies", "portfolios", "watchlists", "trade_sessions"):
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
        closed = s.get("closed") or []
        key = uid + ":" + str(s["id"])
        self._col("trade_sessions").replace_one({"_id": key}, {"_id": key, "session_id": str(s["id"]), "user_id": uid, "strategy_id": strategy_id, "name": s.get("name"), "mode": s.get("mode"), "inst": s.get("inst"),
            "status": s.get("status"), "capital": float(((s.get("settings") or {}).get("general") or {}).get("capital") or 0), "pnl": float(sum(t.get("net", 0) for t in closed)),
            "from_date": s.get("from"), "to_date": s.get("to"), "trades_json": json.dumps(clean(closed), ensure_ascii=False), "events_json": json.dumps(clean(s.get("events") or []), ensure_ascii=False),
            "settings_json": json.dumps(clean(s.get("settings") or {}), ensure_ascii=False), "started_at": s.get("started"),
            "ended_at": s.get("ended") or (_now_iso() if s.get("status") not in ("running", None) else None)}, upsert=True)

    def get_session(self, uid, sid):
        d = self._col("trade_sessions").find_one({"_id": uid + ":" + str(sid)})
        if not d:
            return None
        return {"id": d["session_id"], "name": d["name"], "mode": d["mode"], "inst": d["inst"], "status": d["status"], "from": d["from_date"], "to": d["to_date"],
                "closed": json.loads(d["trades_json"] or "[]"), "events": json.loads(d["events_json"] or "[]"), "settings": json.loads(d["settings_json"] or "{}"),
                "started": d["started_at"], "ended": d["ended_at"], "pnl": d["pnl"]}

    def list_sessions(self, uid, limit=30):
        rows = sorted(self._col("trade_sessions").find({"user_id": uid}), key=lambda d: d.get("started_at") or "", reverse=True)[:limit]
        return [{"id": d["session_id"], "name": d["name"], "mode": d["mode"], "from": d["from_date"], "to": d["to_date"], "n": len(json.loads(d["trades_json"] or "[]")), "net": d["pnl"], "status": d["status"]} for d in rows]

    def counts(self, uid):
        n = lambda c, **f: sum(1 for _ in self._col(c).find({"user_id": uid, **f}))
        st = list(self._col("strategies").find({"user_id": uid}))
        return {"strategies": sum(1 for d in st if not d.get("deleted_at")), "trash": sum(1 for d in st if d.get("deleted_at")), "holdings": n("portfolios"), "watchlists": n("watchlists"), "sessions": n("trade_sessions")}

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
            print("⚠ MongoDB সংযোগ ব্যর্থ (%s) — SQLite ব্যবহার হচ্ছে।" % e)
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
# =====================================================================
#  পেপার ট্রেডিং (রিপ্লে + লাইভ)
#  নীতি: কোনো আলাদা "লাইভ লজিক" নেই। প্রতি টিকে ব্যাকটেস্ট ইঞ্জিনকেই আজকের দিনের জন্য, "এখন পর্যন্ত জানা ডেটা"
#  দিয়ে চালানো হয় (স্পট শুধু সম্পূর্ণ হওয়া চার্ট বার; চলতি মিনিটের শুধু open)। তাই পেপারের ফল ও ব্যাকটেস্ট
#  একই কোড থেকে আসে, আর অবস্থা (state) ফাইলে না রেখে প্রতিবার নতুন হিসাব — রিস্টার্টে কিছু হারায় না।
# =====================================================================
PAPER = {"sess": None, "stop": False, "thread": None}
PLOCK = threading.Lock()


def paper_dir():
    src = DATA.get("src") or {}
    d = os.path.join(src.get("db_dir") or os.getcwd(), "paper")
    os.makedirs(d, exist_ok=True)
    return d


def paper_view(D, now, tf, warm=25):
    """'now' মিনিট পর্যন্ত যা জানা, শুধু সেটুকুর স্পট ডেটা-অবজেক্ট (অপশন ডেটা শেয়ার্ড)।"""
    day = now // 1440
    i0 = int(np.searchsorted(D.day, day - warm, "left"))
    i1 = int(np.searchsorted(D.t, (day + 1) * 1440, "left"))
    t = D.t[i0:i1]
    m = t % 1440
    bs = OPEN_MIN + ((m - OPEN_MIN) // tf) * tf
    keep = (t // 1440 < day) | (bs + tf <= now % 1440)
    V = Data()
    V._bars, V._cache = {}, {}
    V.t = t[keep]
    V.o, V.h, V.l, V.c, V.v = (a[i0:i1][keep] for a in (D.o, D.h, D.l, D.c, D.v))
    _spot_finish(V, lambda *a: None, view=True)
    V.opt, V.strikes, V.exp_lot, V.exp_range, V.expiries = D.opt, D.strikes, D.exp_lot, D.exp_range, D.expiries
    return V


def paper_eval(D, settings, now):
    """আজকের (now-এর দিনের) ট্রেড-তালিকা, এখন পর্যন্ত জানা তথ্যে।"""
    st = copy.deepcopy(settings)
    G = st["general"]
    day = now // 1440
    G["from"] = G["to"] = day_str(day)
    tf = int(float(G["tf"]))
    with RUN_LOCK:
        V = paper_view(D, now, tf)
        return backtest(V, st, light="trades", now=now)["trades"]


def _tkey(t):
    return (t["date"], t["in"], t["side"], t["case"])


def paper_diff(sess, today, now):
    """আগের টিকের সাথে তুলনা করে ঘটনা-লগ (ENTRY / PARTIAL / EXIT) বানায়।"""
    prev = sess.get("_prev", {})
    cur = {}
    for t in today:
        k = _tkey(t)
        nl = len(t["legs"]) if t.get("legs") else 1
        cur[k] = (bool(t["open"]), nl)
        if k not in prev:
            paper_event(sess, now, "ENTRY", "%s %s | ইন %s @ %.2f | %d লট" % (t["case"], t["side"], t["in"], t["entry"], t["lots"]))
            if not t["open"]:
                paper_event(sess, now, "EXIT", "%s | %s @ %.2f | নেট %+.0f" % (t["side"], t["reason"], t["exit"], t["net"]))
        else:
            po, pl = prev[k]
            if po and not t["open"]:
                paper_event(sess, now, "EXIT", "%s | %s @ %.2f | নেট %+.0f" % (t["side"], t["reason"], t["exit"], t["net"]))
            elif t["open"] and nl > pl:
                paper_event(sess, now, "PARTIAL", "%s | আংশিক বুকিং (লেগ %d)" % (t["side"], nl))
    sess["_prev"] = cur


def paper_event(sess, now, kind, msg):
    with PLOCK:
        sess["events"].append({"t": hm_str(now), "day": day_str(now // 1440), "k": kind, "msg": msg})
        del sess["events"][:-400]
    if kind in ("ENTRY", "EXIT", "PARTIAL", "KILL", "FEED_ERROR") and sess.get("mode") == "live":
        ic = {"ENTRY": "🟢", "EXIT": "🔴", "PARTIAL": "🟡", "KILL": "⛔", "FEED_ERROR": "⚠️"}[kind]
        tg_send(sess, "%s %s | %s" % (ic, kind, msg))
        if sess.get("_uid"):
            send_alert(sess["_uid"], kind, "%s Green Bull %s" % (ic, kind), "%s | %s" % (sess.get("name", ""), msg))


def paper_tick(sess, D, now):
    today = paper_eval(D, sess["settings"], now)
    paper_diff(sess, today, now)
    day = now // 1440
    a = int(np.searchsorted(D.t, day * 1440, "left"))
    b = int(np.searchsorted(D.t, now, "right"))
    sp = [[int(D.t[k] % 1440), float(D.c[k])] for k in range(a, b)]
    if len(sp) > 400:
        sp = sp[::len(sp) // 400 + 1] + [sp[-1]]
    dpnl = float(sum(t["net"] for t in today))
    with PLOCK:
        sess["now"] = int(now)
        sess["day"] = day_str(day)
        sess["today"] = [t for t in today]
        sess["open"] = next((t for t in today if t["open"]), None)
        sess["spot"] = sp
        m = sess.setdefault("mtm", [])
        tot = float(sum(t["net"] for t in sess["closed"])) + dpnl
        if not m or m[-1][0] != int(now):
            m.append([int(now), round(tot, 2)])
            del m[:-3000]
        sess["day_pnl"] = dpnl
    kl = float(sess.get("kill_loss") or 0)
    if kl > 0 and dpnl <= -kl and not sess.get("killed"):
        sess["_killnow"] = "আজকের লস ₹%d সীমা (₹%d) ছুঁয়েছে" % (round(-dpnl), round(kl))
    return today


def tg_send(sess_or_cfg, text):
    """Telegram অ্যালার্ট (ঐচ্ছিক)। ব্যর্থ হলে নীরবে বাদ — ট্রেডিং থামে না।"""
    cfg = sess_or_cfg.get("_tg") if "_tg" in sess_or_cfg else sess_or_cfg
    if not cfg or not cfg.get("token") or not cfg.get("chat"):
        return False

    def go():
        try:
            import requests
            requests.post("https://api.telegram.org/bot%s/sendMessage" % cfg["token"], json={"chat_id": cfg["chat"], "text": text}, timeout=8)
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()
    return True


def paper_kill_finish(sess, today, why):
    """Kill-Switch: খোলা ট্রেড বর্তমান MTM-এ বন্ধ ধরে সেশন থামানো"""
    with PLOCK:
        for t in today:
            if t["open"]:
                t["open"] = False
                t["reason"] = "Kill-Switch"
        sess["killed"] = True
        sess["kill_why"] = why
    paper_event(sess, sess.get("now", 0), "KILL", "⛔ Kill-Switch: %s — সব ট্রেড বন্ধ, সেশন থামল" % why)
    paper_finalize_day(sess, today)
    PAPER["stop"] = True


def paper_finalize_day(sess, today):
    with PLOCK:
        done = [t for t in today if not t["open"]]
        sess["closed"].extend(done)
        sess["days_done"] = sess.get("days_done", 0) + 1
        sess["_prev"] = {}
        sess["today"], sess["open"] = [], None
    if sess.get("mode") == "live" and sess.get("_uid"):
        net = float(sum(t["net"] for t in done))
        send_alert(sess["_uid"], "EOD", "📊 Green Bull দিনশেষ", "%s | আজ %d ট্রেড, নেট ₹%+.0f | মোট ₹%+.0f" % (sess.get("name", ""), len(done), net, sum(t["net"] for t in sess["closed"])))
    paper_save(sess)


def paper_save(sess):
    try:
        slim = {k: v for k, v in sess.items() if not k.startswith("_")}
        if STORE is not None:
            STORE.save_session(sess.get("_uid") or get_current_user(), slim)
        else:
            with open(os.path.join(paper_dir(), "%s.json" % sess["id"]), "w", encoding="utf-8") as f:
                json.dump(clean(slim), f, ensure_ascii=False)
    except Exception:
        traceback.print_exc()


def paper_replay(sess):
    D = DATA["D"]
    st = sess["settings"]
    G = st["general"]
    tf = int(float(G["tf"]))
    sq = hm(G["sqoff"])
    d0, d1 = day_int(sess["from"]), day_int(sess["to"])
    days = [d for d in D.du.tolist() if d0 <= d <= d1]
    sess["n_days"] = len(days)
    step = max(int(sess.get("step", tf)), 1)
    delay = float(sess.get("delay", 0))
    for d in days:
        if PAPER["stop"]:
            break
        now = d * 1440 + OPEN_MIN + tf
        end = d * 1440 + sq
        today = []
        while now < end and not PAPER["stop"]:
            today = paper_tick(sess, D, now)
            if sess.get("_killnow"):
                break
            if delay:
                time.sleep(delay)
            now += step
        if sess.get("_killnow"):
            paper_kill_finish(sess, today, sess.pop("_killnow"))
            break
        if PAPER["stop"]:
            break
        today = paper_tick(sess, D, end)
        paper_finalize_day(sess, today)


# ---------------------------------------------------------------------
#  লাইভ ফিড (মাল্টি-ব্রোকার কাঠামো)। ব্রোকার-নির্ভর অংশ শুধু Feed ক্লাসে; পেপার ইঞ্জিন একই থাকে।
#  এখন শুধু Upstox ডেটা-ফিড আছে। অন্য ব্রোকার = নতুন Feed ক্লাস (spot_today / contracts / option_today) + LIVE_FEEDS-এ নাম।
# ---------------------------------------------------------------------
LIVE_KEYS = {"BN": "NSE_INDEX|Nifty Bank", "N50": "NSE_INDEX|Nifty 50", "FIN": "NSE_INDEX|Nifty Fin Service",
             "SEN": "BSE_INDEX|SENSEX"}


def ist_now():
    n = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=5, minutes=30)
    return int((n.date().toordinal() - 719163) * 1440 + n.hour * 60 + n.minute), n.second


def _cmin(ts):
    """Upstox ক্যান্ডেলের সময় ('2026-11-27T09:15:00+05:30') → IST মিনিট (epoch থেকে)"""
    p = pd.Timestamp(str(ts))
    if p.tzinfo is not None:
        p = p.tz_localize(None)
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
        """প্রথমে প্রোফাইলের টোকেন, না থাকলে upstox_token.txt"""
        t = ""
        try:
            t = (self.token_fn() or "").strip() if self.token_fn else ""
        except Exception:
            t = ""
        if not t:
            if not os.path.exists(self.token_file):
                raise ValueError("টোকেন নেই — প্রোফাইল হাবে Upstox Access Token দিন (বা %s রাখুন)" % self.token_file)
            t = open(self.token_file, encoding="utf-8").read().strip()
        return t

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
                rows.append((_cmin(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5] or 0)))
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


LIVE_FEEDS = {"upstox": UpstoxFeed}


def make_feed(name):
    cls = LIVE_FEEDS.get(name)
    if cls is None:
        raise ValueError("এই ব্রোকারের ফিড এখনো নেই: %s" % name)
    src = DATA.get("src") or {}
    uid = get_current_user()
    feed = cls(os.path.join(src.get("db_dir") or os.getcwd(), "upstox_token.txt"))
    feed.token_fn = lambda: profile_token(uid, "upstox")
    return feed


class LiveState:
    def __init__(self, feed, inst, band, min_dte):
        self.feed, self.inst, self.band, self.min_dte = feed, inst, band, min_dte
        self.key = LIVE_KEYS[inst]
        self.contracts = None       # নির্বাচিত এক্সপায়ারির কন্ট্র্যাক্ট: {(typ, strike): (ikey, lot)}
        self.expiry = None
        self.spot = []
        self.opt = {}               # (typ, strike) -> rows
        self.fetched = set()
        self.last_err = ""

    def pick_expiry(self, today):
        st, cons = self.feed.contracts(self.key)
        if st != 200 or not cons:
            raise ValueError("কন্ট্র্যাক্ট তালিকা আসেনি (status %s %s)" % (st, UpstoxFeed.why(getattr(self.feed, "last_body", {}))))
        by = {}
        for c in cons:
            try:
                e = _exp_date(c.get("expiry"))
                stk = float(c.get("strike_price"))
            except Exception:
                continue
            if c.get("instrument_type") in ("CE", "PE") and c.get("instrument_key"):
                by.setdefault(e, {})[(c["instrument_type"], stk)] = (c["instrument_key"], int(c.get("lot_size") or 0))
        tgt = dt.date.fromordinal(719163 + today) + dt.timedelta(days=self.min_dte)
        ex = [e for e in sorted(by) if e >= tgt]
        if not ex:
            raise ValueError("আজ বা পরের কোনো এক্সপায়ারি পাওয়া যায়নি")
        self.expiry = ex[0]
        self.contracts = by[self.expiry]

    def refresh(self, now):
        today = now // 1440
        if self.contracts is None:
            self.pick_expiry(today)
        st, rows = self.feed.spot_today(self.key)
        if st != 200:
            raise ValueError("স্পট ক্যান্ডেল আসেনি (status %s %s)" % (st, UpstoxFeed.why(getattr(self.feed, "last_body", {}))))
        self.spot = [r for r in rows if r[0] // 1440 == today]
        if not self.spot:
            return False
        strikes = sorted({k[1] for k in self.contracts})
        last = self.spot[-1][4]
        i = int(np.argmin(np.abs(np.array(strikes) - last)))
        for j in range(max(0, i - self.band), min(len(strikes), i + self.band + 1)):
            for typ in ("CE", "PE"):
                if (typ, strikes[j]) in self.contracts:
                    self.fetched.add((typ, strikes[j]))
        from concurrent.futures import ThreadPoolExecutor
        keep = set(getattr(self, 'hold_keys', ()) or ())     # খোলা ট্রেডের কন্ট্র্যাক্ট কখনো বাদ নয়
        far = {k for k in self.fetched if k not in keep and abs(strikes.index(k[1]) - i) > self.band + 2} if self.fetched else set()
        self.fetched -= far          # দাম অনেক সরে গেলে পুরনো দূরের স্ট্রাইক আর পোল নয়
        ks = sorted(self.fetched)

        def one(k):
            if PAPER["stop"]:
                return k, 0, []
            st, r = self.feed.option_today(self.contracts[k][0])
            return k, st, r
        with ThreadPoolExecutor(max_workers=4) as ex:
            for k, st, r in ex.map(one, ks):
                if st == 200:
                    self.opt[k] = [x for x in r if x[0] // 1440 == today]
                elif st:
                    self.last_err = "অপশন %s %s: status %s" % (k[0], k[1], st)
        return True

    def build(self, Dh, now):
        """ইতিহাস (Dh-এর শেষ ৩০ দিন) + আজকের লাইভ বার → ডেটা-অবজেক্ট"""
        today = now // 1440
        i0 = int(np.searchsorted(Dh.day, today - 30, "left"))
        i1 = int(np.searchsorted(Dh.day, today, "left"))
        a = np.array(self.spot, dtype="float64")
        t = np.r_[Dh.t[i0:i1], a[:, 0].astype("int64")]
        V = Data()
        V._bars, V._cache = {}, {}
        V.t = t
        V.o, V.h, V.l, V.c, V.v = (np.r_[getattr(Dh, n)[i0:i1], a[:, k]] for n, k in (("o", 1), ("h", 2), ("l", 3), ("c", 4), ("v", 5)))
        _spot_finish(V, lambda *x: None, view=True)
        ex = day_int(self.expiry.isoformat())
        V.opt, V.strikes, V.exp_lot, V.exp_range = {}, {}, {}, {}
        lo = hi = None
        for (typ, stk), rows in self.opt.items():
            if not rows:
                continue
            b = np.array(rows, dtype="float64")
            V.opt[(ex, typ, float(stk))] = (b[:, 0].astype("int64"), b[:, 1], b[:, 2], b[:, 3], b[:, 4])
            lo = int(b[0, 0]) if lo is None else min(lo, int(b[0, 0]))
            hi = int(b[-1, 0]) if hi is None else max(hi, int(b[-1, 0]))
            if self.contracts[(typ, stk)][1]:
                V.exp_lot[ex] = self.contracts[(typ, stk)][1]
        if lo is not None:
            V.exp_range[ex] = (lo, hi)
        _opt_finish(V, lambda *x: None)
        return V


def live_selftest(inst, provider="upstox"):
    """সাবধানী কানেকশন টেস্ট: প্রতিটি ধাপের status ও কয়টা বার এল — সমস্যা হলে এই আউটপুট পাঠান।"""
    out = []

    def ck(name, ok, detail):
        out.append({"name": name, "ok": bool(ok), "detail": detail})
    try:
        feed = make_feed(provider)
        has = feed.has_token()
        ck("ব্রোকার টোকেন", has, "প্রোফাইল/টোকেন-ফাইলে পাওয়া গেছে" if has else "নেই — প্রোফাইল হাবে Upstox Access Token দিন")
        if not has:
            return {"checks": out, "all_ok": False}
        key = LIVE_KEYS[inst]
        st, rows = feed.spot_today(key)
        ck("স্পট আজকের ১-মিনিট ক্যান্ডেল", st == 200 and len(rows) > 0,
           "status %s, %d বার%s" % (st, len(rows), (", শেষ " + hm_str(rows[-1][0]) + " IST") if rows else ((" — " + UpstoxFeed.why(feed.last_body)) if st != 200 else " (বাজার বন্ধ/ছুটি হলে ০ স্বাভাবিক)")))
        st, cons = feed.contracts(key)
        ck("চলতি অপশন কন্ট্র্যাক্ট তালিকা", st == 200 and len(cons) > 0, "status %s, %d কন্ট্র্যাক্ট%s" % (st, len(cons), (" — " + UpstoxFeed.why(feed.last_body)) if st != 200 else ""))
        if cons:
            ex = sorted({_exp_date(c.get("expiry")) for c in cons if c.get("expiry") is not None})
            ck("এক্সপায়ারি", bool(ex), ", ".join(str(e) for e in ex[:4]))
            if rows:
                last = rows[-1][4]
                e0 = ex[0]
                cs = [c for c in cons if _exp_date(c.get("expiry")) == e0 and c.get("instrument_type") == "CE"]
                if cs:
                    c = min(cs, key=lambda c: abs(float(c["strike_price"]) - last))
                    st2, r2 = feed.option_today(c["instrument_key"])
                    ck("অপশন (ATM CE) ১-মিনিট", st2 == 200 and len(r2) > 0, "%s স্ট্রাইক %s: status %s, %d বার" % (e0, c["strike_price"], st2, len(r2)))
    except Exception as e:
        ck("ত্রুটি", False, "%s: %s" % (type(e).__name__, e))
    return {"checks": out, "all_ok": all(c["ok"] for c in out) and len(out) >= 3}


def paper_live(sess):
    """লাইভ পেপার: প্রতি মিনিটে ফিড টেনে আজকের দিন আবার হিসাব। একটি দিনের সেশন (বাজার বন্ধে শেষ)।"""
    D = DATA["D"]
    G = sess["settings"]["general"]
    inst = sess.get("inst") or (DATA.get("src") or {}).get("inst") or ""
    if inst not in LIVE_KEYS:
        raise ValueError("লাইভের জন্য ইনডেক্স অজানা (%s)" % inst)
    feed = make_feed(sess.get("feed", "upstox"))
    LS = LiveState(feed, inst, int(sess.get("band", 3)), int(G["min_dte"]))
    sq = hm(G["sqoff"])
    sess["msg"] = "লাইভ ফিডের অপেক্ষা…"
    clock = sess.get("_clock") or ist_now
    def isleep(n):
        end = time.time() + n
        while time.time() < end and not PAPER["stop"]:
            time.sleep(0.25)
    sleeper = sess.get("_sleep") or isleep
    last_now = -1
    fails = 0
    while not PAPER["stop"]:
        now, sec = clock()
        mod = now % 1440
        if mod < OPEN_MIN + 1:
            sess["msg"] = "বাজার খোলার অপেক্ষা (৯:১৫)…"
            sleeper(15)
            continue
        if now == last_now:
            sleeper(max(1, 60 - sec + 3))
            continue
        t_net = time.time()
        try:
            _o = sess.get('open')
            if _o:
                try:
                    _p = _o['side'].split()
                    LS.hold_keys = {(_p[1], float(_p[2]))}
                except Exception:
                    LS.hold_keys = set()
            else:
                LS.hold_keys = set()
            ok = LS.refresh(now)
            fails = 0
        except ValueError as e:
            sess["msg"] = "ফিড ত্রুটি: %s" % e
            if "টোকেন" in str(e):
                raise
            fails += 1
            if fails == 3:
                paper_event(sess, sess.get("now", 0), "FEED_ERROR", "ফিড টানা ৩ বার ব্যর্থ: %s" % e)
            lim = int(sess.get("kill_feed") or 0)
            if lim and fails >= lim and sess.get("open"):
                paper_kill_finish(sess, list(sess.get("today") or []), "ফিড টানা %d বার ব্যর্থ — খোলা ট্রেড বন্ধ" % fails)
                break
            sleeper(20)
            continue
        sess["feed_secs"] = round(time.time() - t_net, 1)
        if PAPER["stop"]:
            break
        if not ok:
            sess["msg"] = "আজকের স্পট ক্যান্ডেল নেই (ছুটি/বাজার বন্ধ?)"
            if mod > sq + 5:
                break
            sleeper(30)
            continue
        Dl = LS.build(D, now)
        today = paper_tick(sess, Dl, now)
        if sess.get("_killnow"):
            paper_kill_finish(sess, today, sess.pop("_killnow"))
            break
        sess["msg"] = "চলছে | ফিড %.1fs | স্ট্রাইক %d | %s" % (sess["feed_secs"], len(LS.fetched), LS.last_err)
        last_now = now
        if mod >= sq:
            paper_finalize_day(sess, today)
            sess["msg"] = "আজকের সেশন শেষ"
            break
        sleeper(max(1, 60 - sec + 3))


def paper_start(payload):
    if PAPER["thread"] is not None and PAPER["thread"].is_alive():
        raise ValueError("একটি পেপার সেশন চলছে — আগে থামান")
    mode = payload.get("mode", "replay")
    st = norm_settings(payload["settings"])
    if st["general"].get("chart") == "prem":
        raise ValueError("পেপার ট্রেড এখন শুধু স্পট-সিগন্যাল মোডে চলে (প্রিমিয়াম-চার্ট মোডে নয়)")
    if any(c["on"] and len(c["legs"]) > 1 for c in st["cases"]):
        raise ValueError("পেপার ট্রেড এখন শুধু একক-লেগ Case সমর্থন করে — মাল্টি-লেগ Case বন্ধ করে চালান (মাল্টি-লেগ ব্যাকটেস্টে পুরো চলে)")
    D = DATA["D"]
    uid = get_current_user()
    try:
        pf = STORE.get_profile_secret(uid)["prefs"]
    except Exception:
        pf = {}
    if not payload.get("kill_loss") and pf.get("daily_kill_switch"):
        payload["kill_loss"] = pf["daily_kill_switch"]
    if not payload.get("kill_feed") and pf.get("feed_fail_stop"):
        payload["kill_feed"] = pf["feed_fail_stop"]
    sid = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    sess = {"id": sid, "name": payload.get("name") or ("Paper " + sid), "mode": mode, "inst": (DATA.get("src") or {}).get("inst", ""),
            "started": dt.datetime.now().isoformat(timespec="seconds"), "status": "running", "msg": "",
            "settings": st, "capital": st["general"]["capital"], "closed": [], "events": [], "today": [], "open": None,
            "now": 0, "day": "", "days_done": 0, "n_days": 0,
            "from": payload.get("from") or day_str(int(D.du[-1])), "to": payload.get("to") or day_str(int(D.du[-1])),
            "step": int(payload.get("step") or st["general"]["tf"]), "delay": float(payload.get("delay") or 0),
            "feed": payload.get("feed", "upstox"), "band": int(payload.get("band") or 3),
            "kill_loss": float(payload.get("kill_loss") or 0), "kill_feed": int(payload.get("kill_feed") or 0),
            "_uid": uid, "_tg": {"token": (payload.get("tg_token") or "").strip(), "chat": (payload.get("tg_chat") or "").strip()}}
    if payload.get("_test_clock"):
        sess["_clock"], sess["_sleep"] = payload["_test_clock"], payload["_test_sleep"]
    PAPER["stop"] = False
    PAPER["sess"] = sess

    def work():
        try:
            if mode == "replay":
                paper_replay(sess)
            else:
                paper_live(sess)
            sess["status"] = "stopped" if PAPER["stop"] else "done"
        except Exception as e:
            traceback.print_exc()
            sess["status"] = "error"
            sess["msg"] = "%s: %s" % (type(e).__name__, e)
        finally:
            paper_save(sess)
    th = threading.Thread(target=work, daemon=True)
    PAPER["thread"] = th
    th.start()
    return sid


def paper_status():
    sess = PAPER["sess"]
    if not sess:
        return {"sess": None}
    with PLOCK:
        out = {k: v for k, v in sess.items() if not k.startswith("_") and k not in ("settings", "closed")}
        closed = list(sess["closed"])
        today_closed = [t for t in sess.get("today", []) if not t["open"]]
    allc = closed + today_closed
    cap = sess["capital"]
    out["stats"] = calc_stats(allc, cap)
    out["trades"] = allc
    out["equity"] = [round(x, 2) for x in np.cumsum([t["net"] for t in allc]).tolist()] if allc else []
    out["live_pnl"] = float(sum(t["net"] for t in allc) + (out["open"]["net"] if out.get("open") else 0.0))
    out["running"] = bool(PAPER["thread"] is not None and PAPER["thread"].is_alive())
    return {"sess": out}


def paper_list():
    if STORE is not None:
        return {"list": STORE.list_sessions(get_current_user())}
    res = []
    for fn in sorted(glob.glob(os.path.join(paper_dir(), "*.json")))[-30:]:
        try:
            with open(fn, encoding="utf-8") as f:
                s = json.load(f)
            res.append({"id": s["id"], "name": s.get("name"), "mode": s.get("mode"), "from": s.get("from"), "to": s.get("to"),
                        "n": len(s.get("closed", [])), "net": float(sum(t["net"] for t in s.get("closed", []))), "status": s.get("status")})
        except Exception:
            pass
    return {"list": res[::-1]}


UPD = {"running": False, "log": [], "started": ""}


def run_update(backend_dir, db_dir):
    """backend-এর ডাউনলোডারগুলো পালা করে চালায়: স্পট → ফিউচার ভলিউম → অপশন"""
    env = dict(os.environ, GB_HOME=db_dir, PYTHONUNBUFFERED="1")
    try:
        for name, script in (("স্পট", "downloader.py"), ("ফিউচার ভলিউম", "futures.py"), ("অপশন", "options.py")):
            UPD["log"].append("== %s ==" % name)
            p = subprocess.Popen([sys.executable, "-u", script], cwd=backend_dir, env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                UPD["log"].append(line.rstrip())
                del UPD["log"][:-300]
            p.wait()
            if p.returncode:
                UPD["log"].append("⚠ %s ধাপ ত্রুটিতে থেমেছে (কোড %s)" % (name, p.returncode))
    except Exception as e:
        UPD["log"].append("ত্রুটি: %s" % e)
    finally:
        UPD["running"] = False


def start_job(kind, payload):
    JOB_N[0] += 1
    jid = str(JOB_N[0])
    JOBS[jid] = {"status": "queued", "progress": 0.0}
    for old in list(JOBS.keys())[:-20]:
        JOBS.pop(old, None)

    def work():
        with RUN_LOCK:
            JOBS[jid]["status"] = "running"
            t0 = dt.datetime.now()
            try:
                prog = lambda p: JOBS[jid].__setitem__("progress", float(p))
                D = DATA["D"]
                if kind == "run":
                    res = backtest(D, payload["settings"], progress=prog)
                    try:
                        a_ = ((res.get("stats") or {}).get("all") or {})
                        LAST_RUN_SUMMARY["txt"] = "ট্রেড %s, নেট %s, উইন%% %s, PF %s, MaxDD%% %s" % (a_.get("n"), a_.get("net"), a_.get("win"), a_.get("pf"), a_.get("dd_pct"))
                    except Exception:
                        pass
                elif kind == "sell":
                    res = sell_backtest(D, payload["settings"], progress=prog)
                elif kind == "sellprev":
                    o_ = payload.get("opts") or {}
                    cfg_ = payload["settings"]
                    if "cases" in (cfg_ or {}):            # একীভূত Case → সেলিং-কনফিগ
                        st_ = norm_settings(cfg_)
                        ci_ = int(o_.get("case", 0))
                        cfg_ = unified_to_sell_cfg(st_, st_["cases"][ci_])
                        cfg_["entry"]["time"] = st_["cases"][ci_]["entry_time"] if st_["cases"][ci_]["trigger"] != "cond" else st_["general"]["win_from"]
                    res = sell_preview(D, cfg_, o_.get("date"))
                elif kind == "portfolio":
                    res = portfolio_run(D, payload["settings"], progress=prog)
                elif kind == "stress":
                    res = stress_test(D, payload["settings"])
                elif kind == "advise2":
                    res = advise3(D, payload["settings"], payload.get("opts", {}), progress=prog)
                elif kind == "advise":
                    res = advise(D, payload["settings"], payload.get("opts", {}), progress=prog)
                elif kind == "multi":
                    res = run_multi(payload, prog)
                else:
                    res = run_sweep(D, payload["settings"], payload["params"], progress=prog)
                JOBS[jid].update(status="done", progress=1.0, result=clean(res),
                                 secs=(dt.datetime.now() - t0).total_seconds())
            except Exception as e:
                traceback.print_exc()
                JOBS[jid].update(status="error", error="%s: %s" % (type(e).__name__, e))
    threading.Thread(target=work, daemon=True).start()
    return jid


def data_info():
    D = DATA["D"]
    ex = []
    for e in D.expiries:
        lo, hi = D.exp_range[e]
        ex.append({"expiry": day_str(e), "lot": D.exp_lot.get(e), "from": day_str(lo // 1440), "to": day_str(hi // 1440),
                   "ce": int(len(D.strikes.get((e, "CE"), []))), "pe": int(len(D.strikes.get((e, "PE"), [])))})
    src = DATA.get("src") or {}
    return {"spot_from": day_str(D.du[0]), "spot_to": day_str(D.du[-1]), "spot_days": int(len(D.du)),
            "expiries": ex, "contracts": len(D.opt), "base": BASE_TF,
            "name": src.get("name", "BankNifty"), "inst": src.get("inst", ""), "mode": src.get("mode", "csv"),
            "from": src.get("from", ""), "to": src.get("to", ""),
            "vol_days": int(len(np.unique(D.day[D.v > 0])))}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, (bytes, bytearray)) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(clean(obj), ensure_ascii=False))

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path in ("/", "/index.html"):
                return self._send(200, HTML, "text/html")
            if u.path == "/api/meta":
                return self._json({"sources": SOURCES, "ops": OPS, "defaults": default_settings(),
                                   "case": default_case(1), "slot": slot(), "info": data_info(), "case_templates": case_templates(),
                                   "sell": {"templates": sell_templates(), "defaults": sell_defaults()},
                                   "datasets": (datasets_info(DATA["src"]["db_dir"]) if (DATA.get("src") or {}).get("mode") == "db" else None),
                                   "presets": {"builtin": builtin_presets(), "user": {}}, "vault": vault_api("list", {}), "vault_dir": vault_backend().root()})
            if u.path == "/api/update/status":
                return self._json({"running": UPD["running"], "log": UPD["log"][-60:], "started": UPD["started"]})
            if u.path == "/api/paper/status":
                return self._json(clean(paper_status()))
            if u.path.startswith("/api/profile/"):
                bd = {k: v[0] for k, v in parse_qs(u.query).items()}
                bd["include_secrets"] = bd.get("include_secrets") == "1"
                return self._json(profile_api(u.path[len("/api/profile/"):], bd, get_current_user(self)))
            if u.path == "/api/chart/stream":
                return chart_stream(self, parse_qs(u.query))
            if u.path.startswith("/api/pm/"):
                bd = {k: v[0] for k, v in parse_qs(u.query).items()}
                return self._json(pm_api(u.path[len("/api/pm/"):], bd, get_current_user(self)))
            if u.path.startswith("/api/alerts/"):
                bd = {k: v[0] for k, v in parse_qs(u.query).items()}
                return self._json(alerts_api(u.path[len("/api/alerts/"):], bd, get_current_user(self)))
            if u.path.startswith("/api/mkt/"):
                bd = {k: v[0] for k, v in parse_qs(u.query).items()}
                return self._json(mkt_api(u.path[len("/api/mkt/"):], bd, get_current_user(self)))
            if u.path == "/api/dm/export.csv":
                b_ = dm_export_csv().encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "text/csv; charset=utf-8"); self.send_header("Content-Disposition", "attachment; filename=spot_export.csv")
                self.send_header("Content-Length", str(len(b_))); self.end_headers(); self.wfile.write(b_); return
            if u.path.startswith("/api/dm/"):
                return self._json(dm_api(u.path[len("/api/dm/"):], {}, get_current_user(self)))
            if u.path == "/api/ticker":
                return self._json(clean(ticker_data()))
            if u.path == "/api/chart/feeds":
                return self._json({"feeds": list(CHART_FEEDS), "streams": STREAM_STATS})
            if u.path == "/api/paper/list":
                return self._json(paper_list())
            if u.path == "/api/job":
                jid = parse_qs(u.query).get("id", [""])[0]
                j = JOBS.get(jid)
                return self._json(j if j else {"status": "error", "error": "job নেই"})
            return self._send(404, "not found", "text/plain")
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": str(e)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            if u.path == "/api/chart/cfg":
                cid = uuid.uuid4().hex[:8]
                CHART_CFG[cid] = body.get("settings") or {}
                while len(CHART_CFG) > 20:
                    CHART_CFG.pop(next(iter(CHART_CFG)))
                return self._json({"cfg": cid})
            if u.path == "/api/paper/start":
                return self._json({"id": paper_start(body)})
            if u.path == "/api/copilot":
                key = llm_key(body.get("key"))
                LLM_OPTS["model"] = (body.get("model") or "").strip() or profile_model(key)
                if not key:
                    return self._json({"error": "API Key দেওয়া নেই (এটি ঐচ্ছিক ফিচার; অফলাইন অ্যাডভাইজার Key ছাড়াই চলে)"})
                try:
                    if body.get("mode") == "idea":
                        return self._json({"case": copilot_idea(str(body.get("text", ""))[:1500], key)})
                    return self._json({"text": copilot_explain(body.get("payload") or {}, key)})
                except Exception as e:
                    return self._json({"error": str(e)})
            if u.path == "/api/live/test":
                src = DATA.get("src") or {}
                return self._json(live_selftest(body.get("inst") or src.get("inst") or "N50", body.get("provider", "upstox")))
            if u.path == "/api/alert/test":
                ok = tg_send({"token": str(body.get("token", "")).strip(), "chat": str(body.get("chat", "")).strip()}, "✅ Green Bull Algo Builder: Telegram অ্যালার্ট সংযোগ ঠিক আছে")
                return self._json({"ok": bool(ok), "error": None if ok else "Token ও Chat ID দুটোই দিন"})
            if u.path == "/api/paper/stop":
                PAPER["stop"] = True
                return self._json({"ok": True})
            if u.path == "/api/paper/reset":
                if PAPER["thread"] is not None and PAPER["thread"].is_alive():
                    return self._json({"error": "আগে থামান"}, 400)
                PAPER["sess"] = None
                return self._json({"ok": True})
            if u.path == "/api/paper/load":
                ls = STORE.get_session(get_current_user(), body.get("id"))
                if not ls:
                    return self._json({"error": "সেশন নেই"}, 404)
                if PAPER["thread"] is not None and PAPER["thread"].is_alive():
                    return self._json({"error": "আগে চলমান সেশন থামান"}, 400)
                PAPER["sess"] = ls
                PAPER["sess"].setdefault("today", [])
                PAPER["sess"]["open"] = None
                return self._json({"ok": True})
            if u.path == "/api/start":
                return self._json({"id": start_job(body["kind"], body)})
            if u.path == "/api/update":
                src = DATA.get("src")
                bd = DATA.get("backend") or ""
                if not src or src.get("mode") != "db":
                    return self._json({"error": "আপডেট শুধু --db মোডে"}, 400)
                if not os.path.exists(os.path.join(bd, "downloader.py")):
                    return self._json({"error": "backend ফোল্ডার পাওয়া যায়নি: %s (--backend দিয়ে দিন)" % bd}, 400)
                if UPD["running"]:
                    return self._json({"started": False})
                UPD.update(running=True, log=[], started=dt.datetime.now().isoformat(timespec="seconds"))
                threading.Thread(target=run_update, args=(bd, src["db_dir"]), daemon=True).start()
                return self._json({"started": True})
            if u.path == "/api/load":
                src = DATA.get("src")
                if not src or src.get("mode") != "db":
                    return self._json({"error": "এই মোড CSV-র। SQLite ডেটার জন্য --db দিয়ে চালান"}, 400)
                inst = str(body.get("inst", "")).upper()
                with RUN_LOCK:
                    DATA["D"] = load_db(src["db_dir"], inst, body.get("from") or None, body.get("to") or None)
                    d = DATA["D"]
                    src.update(inst=inst, name=INSTR_NAMES.get(inst, inst), **{"from": day_str(d.du[0]), "to": day_str(d.du[-1])})
                info = data_info()
                if not info["expiries"]:
                    info["warn"] = "এই ইনডেক্সে অপশন ডেটা এখনো নেই (ডাউনলোড বাকি)। ব্যাকটেস্ট চলবে না।"
                return self._json({"info": info})
            if u.path == "/api/sell/chain":
                with RUN_LOCK:
                    return self._json(clean(sell_chain(DATA["D"], body.get("settings"), body)))
            if u.path == "/api/chart":
                with RUN_LOCK:
                    return self._json(chart_data(DATA["D"], body["settings"], body))
            if u.path == "/api/chart/live/config":
                return self._json({"cfg": chart_cfg_put(body)})
            if u.path.startswith("/api/vault/"):
                return self._json(vault_api(u.path[len("/api/vault/"):], body))
            if u.path.startswith("/api/profile/"):
                return self._json(profile_api(u.path[len("/api/profile/"):], body, get_current_user(self)))
            if u.path.startswith("/api/dm/"):
                return self._json(dm_api(u.path[len("/api/dm/"):], body, get_current_user(self)))
            if u.path.startswith("/api/pm/"):
                return self._json(pm_api(u.path[len("/api/pm/"):], body, get_current_user(self)))
            if u.path.startswith("/api/alerts/"):
                return self._json(alerts_api(u.path[len("/api/alerts/"):], body, get_current_user(self)))
            if u.path.startswith("/api/mkt/"):
                return self._json(mkt_api(u.path[len("/api/mkt/"):], body, get_current_user(self)))
            if u.path.startswith("/api/portfolio/") or u.path.startswith("/api/watchlist/"):
                return self._json(list_api(u.path[5:], body, get_current_user(self)))
            if u.path == "/api/preset/save":
                p = load_user_presets()
                p[body["name"]] = body["settings"]
                save_user_presets(p)
                return self._json({"ok": True, "user": p})
            if u.path == "/api/preset/delete":
                p = load_user_presets()
                p.pop(body["name"], None)
                save_user_presets(p)
                return self._json({"ok": True, "user": p})
            return self._send(404, "not found", "text/plain")
        except Exception as e:
            traceback.print_exc()
            return self._json({"error": str(e)}, 500)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spot", default="banknifty_5min.csv")
    ap.add_argument("--opt", default="data_opt")
    ap.add_argument("--db", default="", help="gb.db ও gb_opt.db যে ফোল্ডারে আছে (SQLite মোড)")
    ap.add_argument("--inst", default="N50", help="SQLite মোডে: BN, N50, FIN, SEN")
    ap.add_argument("--from", dest="d_from", default="", help="শুরুর তারিখ YYYY-MM-DD (ফাঁকা = সব ডেটা)")
    ap.add_argument("--backend", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"),
                    help="downloader.py ইত্যাদির ফোল্ডার (ডেটা আপডেট বোতামের জন্য)")
    ap.add_argument("--to", dest="d_to", default="", help="শেষ তারিখ YYYY-MM-DD")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--migrate-to-mongo", dest="mig_mongo", default="", metavar="URI", help="প্রোফাইল-ডেটা (gb_app.db) → MongoDB কপি করে বেরিয়ে যাও (pymongo লাগবে)")
    a = ap.parse_args()
    if a.mig_mongo:
        ad = app_data_dir(os.path.expanduser(a.db) if a.db else None)
        res = migrate_sqlite_to_mongo(os.path.join(ad, "gb_app.db"), a.mig_mongo, os.environ.get("GB_MONGO_DB", "greenbull"))
        print("✔ মাইগ্রেশন শেষ:", res, "\nএখন চালাতে: GB_MONGO_URI='%s' python algo_builder.py ..." % a.mig_mongo)
        return
    print("ডেটা লোড হচ্ছে...")
    if a.db:
        db_dir = os.path.abspath(os.path.expanduser(a.db))
        inst = a.inst.upper()
        DATA["D"] = load_db(db_dir, inst, a.d_from or None, a.d_to or None)
        D = DATA["D"]
        DATA["backend"] = os.path.abspath(os.path.expanduser(a.backend))
        DATA["src"] = {"mode": "db", "db_dir": db_dir, "inst": inst, "name": INSTR_NAMES.get(inst, inst),
                       "from": day_str(D.du[0]), "to": day_str(D.du[-1])}
        if not D.expiries:
            print("সতর্কতা: %s-এর অপশন ডেটা এখনো নেই। অন্য ইনডেক্স বা সময় বেছে নিন (Data ট্যাব)।" % inst)
    else:
        if not os.path.exists(a.spot):
            raise SystemExit("স্পট ফাইল নেই: %s (ফোল্ডারটা ঠিক আছে তো?)" % a.spot)
        DATA["D"] = load_data(a.spot, a.opt)
        if not DATA["D"].expiries:
            raise SystemExit("অপশন ডেটা পাওয়া যায়নি: %s ফোল্ডারে opt_*.csv.gz নেই" % a.opt)
    sd = DATA.get("src") or {}
    ad = app_data_dir(sd.get("db_dir"))
    init_store(ad)
    init_alerts(ad)
    init_manual_paper(ad)
    mg = STORE.run_migrations(sd.get("db_dir"), os.getcwd(), VAULT.root())
    print("প্রোফাইল-ডেটা: %s%s" % (os.path.join(ad, "gb_app.db"), ("  (মাইগ্রেট: %s)" % mg) if mg else ""))
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print("\nতৈরি! ব্রাউজারে খুলুন:  http://127.0.0.1:%d\n(বন্ধ করতে Ctrl+C)" % a.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nবন্ধ।")


HTML = r'''<!doctype html>
<html lang="bn">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0a1710">
<title>Green Bull Algo Builder</title>
<style>
/* স্বয়ংক্রিয়: python3 gen_assets.py */
:root{
--art-hero:url(data:image/webp;base64,UklGRowlAABXRUJQVlA4IIAlAABwcwCdASr1AGQAPj0YiUMiIaEXTGbAIAPEtgBbuZokI+38zGtf4n+3frX2VdTXWPlSdF/+L7mfm7/tP+V7M/05/4P7z8BP6zeez61/3X9SP9O/v3/a/2fu5/739mPdZ/ePUH/qf+W/9Hri+x9+5vsJ/sj6a37bfCL/aP+D+3PwL/st/+vYA/9XqAZ3Hez46fVn7n+4H909znIf17/63oP/L/wJ+0/wX7q+1XgX8ef7b1C/yn+ff6j+6/up6Ie6/tr6BfuX9p/4P+F/eP3p/u/+t6N/Zz/r+4B/P/7R/u/zh/u/y//2vC8+5f9r2AP6Z/c//F7N/95/8P9R6DPp7/0/6f4Cv6F/aP+j/iPyi8G/7u+0D+4ahShOgMt3R0UUHNo8lvksq+GddbKOVDKwX/fUSdGdBIvPvaXqjmuS1PnmbUblFbjO8SK1ItVY2Hj2oABcEm3QGU8Q73TZan1HE5K0J7LHt0UOUrFrZzledpA58zbufMa8m9rZo8P7ZYSDX7ktb2iUxAYp6AiMoeoU1WabKfJ4ccirprXdSxEQb/WkALUNvoV1L+fzAN1S4TXjIr6igqzpplRepxPAg7b3dafWe17YbZI3oT0N3UpyGCrMJmCzNADaQgg7jg+WKMBU6/48swqiDVQWPg1g7RMvMzuw4wm+LLtMoRE5K9MKYw9KtWWvmNKq1qYLzxbVutxTqcqpVKteUNq2x0x8khdzDJjlQ7AhdNKNMYXBfr6FTnYasgBQLtSR1TqMptebNkg0dyCKU4ikD9h4/D/ObrPIIas4fuDNCicOhCWu0oZxz+TOs32OYwDz5lVCZsa9Trr2e6d58gNXFr52Plzjyr0UL0l/db2RM3AfTNOx1S8OmIvFWorFZtt/W7OazbRT87LHd4aByLKkr/QYDPJt+hkL9KJM//k2xZXEHkWt7NaigzU4oy61EF+I57WiQ5WYGpUK4HGWHUyag10F/FOpA9ZpglFrL/bsvvgkTt6vth7RiTk3ZlBrUTdUbe3sEdCyxVeBsgDSGfs0DAAiht7OxmuMf1VB12XOH6wkjCsL5z1S+/l6EXFvPDLQba+7AAOibJgDHmMxRgqCoo76mf/wzS7gKBNP/d3ktwUnclv66/kJbm2XSCuau8/VzgZVhEk9RLvWyc72QJTMLNrtiGUmY4c4/9JrrodXe64B70WFstk3YRUHWCChJ9RhKeY8y1f1IF6NYOlVcn4Rk022knzcjHskN6TG/VogAAD+//4OvKHTVq4q5HR6fjTuW2AeG7dgl8su9taKJN/zzADzveCp3Uh3qpnjvs1+tLfrprGn2fx0Jtflua35ZV5UM0b7OdHbepBbSYToR0tsDs51qUzc4+2mn8VZfVt2ZMSusglpsWqyzgYHvLWxDkHwK3vi9c+dGWgHaB+5SSb8/PIibYcnV1zC3LV9w4V7j9hW2R6P+Cn864pNgeqplkO7jAspDvSonPdQ5NbAmuEzRM8Yuivemm1q2OvCi7BZfjpeGiZ6MEe1tDt/644k9UA/ApExrTc35diMYCowQiyQ3XvAbcSyIupYNsH8j+tZLOscBlNrzu2fuwzCH79u0FfbAHRnAQ+X+uCgy2rOAIJAwXz54/AkWhEMlRtqXrvZmU1ZYZvzg2vf0StX+A9yDRKyjxaMOayrYGDC9H5Fzl7zxJWdl1SSCPjnyhtPZIAJoiek6rtTSJR3JTldRSF/nubm5y+2KOUVOs4TIYpsizTrw20xPT5Z87VQr+Ki/bQvYFtSg7d4ef3qJP7cRmGw6Xy8hOxqKN/9APvOOkY1Rj8cQGQrhf1OD5l0W5cIARAfbqsoNrdG25f/0zhZCtiDuzo1RpInDVfnJi4m5DNTrkG859aCJOdbHOdnIEiRHXc7GXdtlhmnad+uvOXmeeb+ogXefDiMrYPZPOIlxj1qsi5/PFI3jWpudvWX291Wd7k6H9esVQCpGzM/ekwKr5ruN/ax9IdLX/tLn9VEGCoV82LHFmpy3I1kntZoiFiAAtL2HEAT7Do6QURWEjV+K9I/JrSQj/qD1BsKfx5KRKlcyBXoS4lNIrgAX4CUEWusLiZWqgRQVJDKuLostZ8VqtAiXq8F8Assk8tRaD24ohgMun9lfpRZAVfV7ebSKhoUzhQhsri8/viHG5pxuc4aZzLEPJ0E8vymSpXryia0dy3zK9sb/0fuSDMrzusAlOqaTK3yDwOwsDxolVtw/AzjXBZZ3HkZofvCUhyHsWIY8PoYnQPLwxHGj3WNG27uVd0MY1hjBoX+nztqX1EPwZBNWOd5UJTrebkGtLy8r5lhwEa1H8J0EL9B++mjhETKrBOJ/Jt+WxLorcsFG3aMXCcPY6Mnnnb1G7cNQwlKL3/J02ZP+q2oU2j1JeueIY1kccemdQ1FeR/1COlk5zAuSkF5Dh1XQ93ezl15JF8TcbGFLQk0UB+YGSuWuQSXH+Hb06I4gyK0vD7+XrFi6cd5n4HMV/n+Fks1pnxIyay9xSl4JAoN88HqYH8jQuBTwNKhMbZ35EMpvTLZHrxdWZk8kJgx/VzidC+UHOiBhc3b4vQbnKk7rluuPqSad/o5OTbLFbnqfj8ywiqYH4IppmreMb+jelbBi93+7/1QyKcZZTL/CxRgdsTaG6YOJ1az6bCoO1Q3be3BbJZj8gf+H3EXgmeBMiTXWbidv+msw9xFCk6on6ET1z03r/WbvOCDQvwoPCb0GwnUC3h6+Tys3gzGHk7KBGlNVKeYaqbYPcpC9FOy57cUtaqHMeN/QmrwMf/Sw3cCXJXanEFYTZIdtH+aV/qIEpKhrYmc0y+kcXpicGDwU8GbkZOcIsH1YpTXDsYrFQWe477XueY164Iae8hh7mIADMpKDDfBnZ/XL79oUTAu6YcrCnXRYHWyVzUy6ptOuLvatoeIngiV62PdcD+AOjD43IShyg91ocUOYf/nKc8A2Xb5fqsRM8S4SWGFtI2QWDXkBbqlFKuF86QgFSXE1pX1wVZB8V9GB5VllXDWKwBzGPqxFGi968nQ8bb57MoBsKHfzPrgR7nn0J/VkRFoD9EA6U/7RweDCrFxYpFyJzcsbaUeNc1hL8d8oUiyH2MUj4iWFtWlWDh5p82WnuNPXsHS644rFeNuhKa5wlHQepi+OvNmbZwCB/rts3EdiYwoXCDE+cRR5a2/6hf+iixaF1ms2YwFdUgNxTA/5lGlADOcGzHMzOhGYC3irjsJs7CVGOzv7twGg3D6HHUFeSJU96TVqVXmyTisbNm5+ZEyStcnNK3P8dHa5OpX2onis3KO1CU0MUpTV7S3pU7rQOXiJGecQ+VUht7b1/Vkn9hB8hdiZ6Cxlwjq2b/CONRTkPAUhMRKgnUIuomhp1F9BB0Y6XB7tbeDXDuAb5xq+gH8MeEkwKGxFkgD87ULzOr/tc9TP7psE8sGSruiU6mt2xlaL4LydW1GFrOUO/LsOw5JXxppUeK1/iSK3PXB3ZRi5g5HI8nIFOjtAwi4SAYZ70KjNuSXWrLRz40VAr1cDYvZjqJ5m/kdCZFjbjfIZo1ej/d+ub/M2aWKpmRJ+CE0Enhl+210I+bbPc5C3NmfJFg1BYJixtzDICg+XYN8SkI6dseagmEOglc7GaUKNonVD3bEWcOqD0kXdz4QUwqG+hYqCjAqjEqs85BYrXqEkTuDiYNvEPwwq63eFYkO01VoNj9DbjjDGpvE6UAPF03bZq8q2DBwl4dJ14D3jPoehwV7KymvPFMkpIYmzfOBuX93MC+Jwy8Ye/GMZknCMu2YvtUP9DowKFyzxkygeb5YSmirM1xHltTrL4PUokd29xGUQOkE7EKiXTU1aFJpzcsI9RkwNsJr8ARNbgOpK57Bm/u+AfbwBVbqs/f1xbiPk1OTv0BtPxIl3YcCqTjdfSp7qCC6s2Lwj3qk9FZAa/LDNm3xQwSXyRx6zMpPQkH9GKuWngu9NfnIj7ajuC0gU84qh2xfOqFZlAm6DZ5jJQtKUOvbbyZNxbpPDa04c3BPwPQv8KST+BXchmXqhV/GY546Ni3UulqfI9G20qI3BGsn5oRSq0BVMc9V+nWjJpiUiYXRAXD5JZC30D7EW7fDSZRS8gXTqsX8Ve8mfJxin4HKDuUj+/xv/Q31nAEo2fC6rvF5z7hr/qByJFPfgzTUZK+UTDWmAqJtqg1t3biNWPawWutvsYWR3tmSbVrvdFtyPmKF+UlKZSgBQvwmg6gB9ZHKdqIdEMDtrpmYQvUlW6WPgF2khvVxMWAuZ3bvNOiXec5Q6BeaQgr6rQ6HSEDcuamckVzEVYkKuRndr9kkOaHOkvtmByQqHDE/L14YnlsMP3UlWofvJ+UH+mp5GPtj0Lr3WqjBNF7Kk010EgfUTOaSMQz4UxhwJzDURzBIfAM8oga0YuKhdlR1Q8K8uI1dWnvEuJ5pJrgA3LLHPn7V3g/99w/O4eEukssOR/BD0aoOpYawyaDYZ87kr7NUX12TwspKtd34p7GiUiewDAqarDSEHwaBwMTN8w+6ThweLq0q/2gnXDQagdd5CJ6bMvASQSt33kDwsPxCJYkZvG15Ll6vrjW85MOLiWt6cXeEMV9XexeNeb0qpxPGmKzkUb1diKts+VtYekSRfR4OZRePSSfZnFFIx6NNyCrEU+04vjW9y5bOpzlY9iiMEW0ygcipSJ6twlbOkwf2Fxk5JUnJgf6phuBDCDQhKe1dIOXoTxej5OzQ0mR4htRwk/JOSeAwjG92DLdmU/K1WHEWhA3WSSHXfsp/ZRY6bUaNnVt+F9P+S9Q/bRYaGFKuM16UDrGn2FI27wMb0/wzsYbcLLKl92dOUl9GUt6JiYa+z/zTOeRADe8X9Pc5xd5ULbipVAxd6n+mk20qxNIIM+w611WCj6JmWz4bHmxXvVthN4NnKryRmEeOhZ3RWVAypTP2xcBo9qKLWoEU4sJTe+z1g/GuyRwVscJWFQF9nK+q8JwXT/olc8NuBBHRL5bXxJ7GTGkcFYgVpD09Ny8ICNtLqVTKnZSg5N/vRgRsr7AZwzigDrH08mnlbdpFAcP14wpT0NoIM4dty8HfkL3xre/SdilIdhDazN+h7bxOGy2MSr1hN8893uznHf5zuEdHXzbMxnxm2lQvr3DVYKKdy74wr0gjxn6cbv5HOlEf2Fw8d97un2p6Oe69/7g0CXKfDhH8Ql67KcObFB+R2nfm87NAO3943VhZnIVodzl4KxO+5DLXF8S9mnitiyoTpI+CAFpKNMYcjXDF8lbFdmOpkbUvkiz2Pmprt2O8Jcf8C72CV3cx3j/9Tk7I0NtUIcFP49VBrdIAgXaT5kL/Olum9z3uf6GN97Lp29EL4XvsPzPxOy++boG40j/vkH7FS4Vl5Hp+k/xHTfkEJazxbqD7POeyfHOrMGGLZCemfvcSJqxb/kLQkPIKU5xiQ19Di3+or7RBXtOANdiMsI5fu284+2A/DhK7kCWo8pDEkohdQ5F9q3sUnwAf0mgAdqu6i/joj5t0kjEMN2W9YroWg2ke7J2VA743EXtoDVMf05ifq4jC67GxEcm6+usjRO1zgk5HbfasW62eoUxYWD8KGm6Sq87xqhw15hgzQQPotE1YanBCeetxuBDd9NXvU/9TdF2vitbS+r2Z/KLmQQomUBObVfII1Ap6TWpEKL6aAUtd9K3ajCCEIA+PGh0bkuLvCxQzU4GCdE0lLKaBtveH/MDxaVHTPssI1VHcKT5cnLxmRI6zRTcTewliOBK37JxgCC8eXKHOTVeKilAEMyeH+Wh8XCRsOqpL3furIUjk4gXdJ3OAYyTRqbGFmIDgahhNgwPma/SODoFL5VMaorFh/JQAClE+qJuiwlY38hIoBSg1sYVDT8KWfvHq9kJ8k5Zc0G+zihGSOvORJ9IE/Nn98r+/2CJFbNqsttNp4FZ+GLm8sBVlwCPw41HnpGBtgOBxXY/nVpjbQrdp723/XxTHbR9FwPVwtHxYCFzBcydXqLhwhc39Mmo4XUKNFmTMXsifQXYDDqfGZyrYNpIXAcBUhcLxza9yFFF6liTf09l9YfJl1737McssbCHMv/0o2oMQiBHooxHDhkOZiyM87PC3Ym9M9yOsIdOEdWYHGZyZCYwYbTO8Z1sjbGJUFPk1Zh3cOcu6xAXtwvTF0AkXGhH/SlCmG3NzPDg6Ef/N495jaIW4yZxBIZY1ECKRjCWY30boskUW4jmb3uEXgjAXxhqs97Gt7Ig9SLjl/D7DgPZ2kGL1tCcO7PZ14c5ijtgXasz8CbLpqGLXhVRs7df3/yTPvw7bK8vVyT0zCPEqFI62X4vXx/kQzAl6yTM9GPlq1FAGA7e/4sD0CRyaQLrTRaKps6HEF2YES2H5zxOHSvE+vbbyd3LKj488ydceRzj4WcWAAikyURIGcubEvWJ7fddcpfxlXWQhHSApNh9xMfh+frnJLehb64mUznJJHT753Mz6eusfDpHDzWdY9/Fbq57UpY9FZvqO0Qet8Oan4ANBunhmL9GRqer35lPHouuIlTvl5IUnW2WmRYDY4jpzywyc7hUuZr6YB9g1fp13bVbO/593WRK4Ry9mHa9rmetVk/5LynRxb06ccSUASoQTLHQPbAFYtTEbmA6Qfi3SlMYaf/Ffkhvrno7muUMR/MUqRjLW1mdvVXjDVYYSdQ05Dompy9dbADvD4yQYZLQ25FYplzeDkkcjslngl+1gIrpV7F5lnjxwIgXavEovjQ0yZZtS2ztetiPEr0ueky05lkkPafh5G6SsSaXU/kpk9WbRmir+knlforQR0XAtBo+7QG7ZpfXQndtw51g8ZhFm9IRs8fWCdwMDKFjibav4Xa3vKUB+ir7cjMXQkPEwnsrBn5LjfLVQkowe3k5KX6ZA3DyEmFnaRvmpoNTF+wFVKvhNbVN4Ba34TUlFtWvYUoMJ8fC9Ku5piaCSd2vbJHidLbMGIAkH2uhFpGkxyOoggkUXMjhKw+LB1EfBSde+yODaEDEROEaoM0Cn3co61Jx43rNuNj3248yZC3ZLJoGJ2F3JO01ydv7mVf+OjwJ0mipd0Wtqrqbt+YUP43WJg/fVC9QyoW0xhgyUWm21CiyZJD1k3qE/bNbJUkxifs+QJ9ah2M0y/3yOQNUqdiwLEMe78so2zk358ze0ZNSlIwAuDGN988/kUhZ6TaFaWGv5+a/3eKxp/JEjYenh+KhwUV692F3DeSKMDlCdyxPfhpYtdxFYw0guQ86G7IclaYZBRqp2RvUbtmy8tMiEquZa65T4+3QMzhSAmplCb8TVJzwI89hbZO5G/QeWqXb3geShQ7hGa6SVXJ3j04pg5rrOjrgB8ZyJ3LT3rjnSFxheuxxH//q0o/Taxvb8uHrTLh6foUP8mfU1yhAnQU3MC+xb+2xKGssNZHus297h57s/AreI+ThqkFVMxPidYpxDXD/fwX00ejIx8Isf6gwRE0RrzC363uA5w66iGXLKnFkE4WHTmUelBPGczUMr0ascXGK6WKoUdgW9mtRwYsaoIL9vloKHQcqFo7+eueRI2Ary40wmYbOOpQLmIsawEvUAoYz4m7AZaMxhV5AB10QJgHa7fyDVZSt2Ij3cOQGVHU5XkDFfQ5g3lzLMJAKWBehQlm7EUa5tlwnjTfgessLKxQy7jbdou/qLxRm4UERSCtvVpg0BjY3vAxr1oXCmOsDaR7TuatsWVnNH5xE0txh2z62dwAdYoVGZpVrVTGLmzbyxiFY0J4eaG30SK+cseeefninPQ1tHjUJPKJwWBQrDR+cZAnIFdl2Kow7euJu7udG9c3muk83AiBHtn5y1BbOQy50/4VfHTy1j13WVa13gbCTpca4Kta6zvhmiGZQ3V+zcdoOqNL402jueoALIb9cLV//jMzdddUkJss43/P6b+nBJiRcmrdWHGypU/OkpnlgLQ0/XR+GDVP/17pGMZ6K2dBtKS1Mzzt377jkwBS68Jd8ggJfqXOmtEnEbgEczzQoZoQT0W2DCoAdBQ4kwvNAZX+e8OTWmuO+w+9s3lHzpMAk9rXFmr3nzO9rlh7cDh/MAOanakeIZ2x6ARO/UBYA/GBdIEGGTdExvFrinltWaKsBcMHcYmVuM2mcxZCS/GdaJ87mtFEl2HcYQrOENUh/181EEDq3HyDb7/8GVlGr8+CK/0Utfyr/kSPS6IN+TZgQUZQlK3rOKZNiA2NzeJfN4CYSZcDF7XN6RsyqvzhjFzQAkV5iXqD9SC1L4Jpmv/2bEkcbFQsPHswTiglVij2AAMkBKdsV+FYsJHepBfaVUZQCglSEZA6WBtDUOPkYA403Wc7N+wZtnGXosJYQb/IZhHkeqbbZViwj182SwuaSC+XAVTTq26+dtSCx+9S72u86jaDUB+zMvXoYZEnXDz1srM5oX+JLQKA9+AQgil9wfDJS5/3e/8sSGIscZDLeVytNHiY5Bgk/LhKtoN+P0j1i2KIdEisn83CMGS38tbUQikCA8Nz2mFiPyfDZxnJNiy9WJHR4KIn4jInBxpP+zhVquTIiEKh0kTTR/fI1fZqG2KXR7QU94dkUpqZ2xOzmN+l6vlBDU/4Qhyc/2SOPVoX+oXlaCE2Nq3n807LBBIidU5g1uLp4MFUwK3Cu6KqSCRl0vO5CDz+Hmm567slCroFQn6xqZeBFAhWcwDLVqkRZ2MaqH6GowVvHbgHAduIJRmzz9BuHgwt3S7ktrkdjCWiDzmOe7lwdmcGkOIIJlDhQApEHteKbomvgBt6DF2oIKR0xTdMtjAuf3JRub9mCPzhwb7gWwAgjFDSw/8Xl7d6t3nA7Q7Bn7MrEIOosBWBr9a3PK8YWr5GtXSJ8mib7wR974bY/XMzi7a8ggO7OBGFkcCFLg+e1CCUcCzcGvU0vwPvEcabIVmDz0qNKf8Ay3zlZWkUXFPeyh+HKmLo1fPtbw5abqCnKs7ZkJYLTn/GB+1DzP3QGpDSe9xBJajHEzhjwEAWY+A2IkkkoKjln/bvZXOD+pfYb+P8JVwUeIBdRT96lyb/8AJFqwviNjU5JWse+OwyU3Xt18GjNUIsEqvBzC8rPU4sHgdU7js8G/idqxJBAYWdkvclHSxCvmtvAr3GhPBg78faFloVIhL5UpyzZO02OlRjNVRdloj4SQe3iijFyeNCvtXlK9H5PrZ8L5W1mut/ZO41XJyP299RPRlqN/38UjEBN/+IRvtE1qHm/eCOWIpsmYK7o9/xHwhvPZfvnIGceXIc9ndXILwuKK4ZD0mfjuLrgS4uRdqZ4cqC1qA6pM72mnpijJT5n63owcWw+yXQKRQy7IusEnJgqfIMdpXfGwWbfIcwFraeztpiwEF/PVSWGArwC0Pf5yqcFZIMLbQXdYl32HsFzJ1xRhosiaDH5arroUIOfST5+/G+E1a8aIfykjkbeM+DENorK/XBjg/XuoXumL0wm5BRIVxj6Uso+oXSjJRd3OReEACP2OTQ2DR7Y29BJWtz3NyhoHSXb8pkl4rL7Po8MQpl2LEmvDxa7ViEEuaHlzGD1JVhy+ZefBEQVWYAHS+X8yc9tnaaCYpZppNoiHRL+vUYyEKQUItPs/e+qveTgjAXU+0Pv/VhpyJcSwxY89zwIvS8g7u2gtnRwCt7CcTVLzc6+cV5N6Um5AXQNDNhxqc/cjbdv3oSNp0IH7nMdiTxHLQ9PwUv7cBPInQ2FNlkGV1rpWSDxQLPx1cLpPC8azc1nRhye6Hg/3itMyhBw4jG+9YA1gshtKzIP4/fkQxfnqIFz6r/v3huuKHM5gvSg6v0JG/WgZoJsj/+zrTyYsr9QLtoZxwvICmwCshHR1Qy8PrDMH1tQGCpGvaq9Ivw7E70xX6DvPHp5Vzmm8c3pH5ASILdx+TjBs02jPYFpLW3pp0vfceKNdJASenKdyLXLpy6rN7Cq1gIgpAafkPnEXZG0cfEr1TZhxzH19R4eLF/Y5/9BRVNDCdyTI8FOGgKA3rl57WRZ7dEVk5/lmTN6dFxRO8L3Zjee1e+bm6H0XrSqO4W2Cv0klm7b1tK7sBZo06LqfItZf1U+n/CSjWqy6Y2nUk/YqlMOyaQqMs2qN3IkzVuczmx4OPC342MW1bF4KkRUhZWUKJcZj/hSm32/AypnizvERIteI+w9G/v5p8MP6JKKKcEmahRF6pqNoF1KpLyoIjHU3C58xIyfXvYZxGXf3XajoJSBvUaoxfwGzokLCMMAf0RjhKUNsWN/eaQGwPSBy5B/Vlt1IhLLH3BH/3Szhzis6K1n57SvoIVrPVMYOcJvs/fSxNv0D/YOsUMOfR/OQhvQ5j2XgjR8NewZd7DkYk2I8azgkrTItLaqZid4CzZaiVc0tM4XdO8I1df+EioMdsMaj71yK/BJ9DxLR31eRXHxNA/LI/5j4mE6b5/TvZP/3Qded3AmRV1EfH1yyGX6ouM2Ezv2i7swovHnLBs6kdlvBODLD2hS6miftUwd4ivxWWnCvs8NbhERq/6xvSfz+CatNvgWvdtbPtRcZmHEfvXQZNhQxh62GBI2FU/v3r8xx3qEHY6DuiqVSbjX5G1fE8ksniAkEgcKbX5e69Hid4mz715SLC5eKgPcR8DWcxeXNjdV4o6YTD9AcGaBsA3Km5F2EnZmCPDWLidoR7EMNA9dUSw1mpNtkav3ODiwgw8ah56D03Eia5XHAyxeDRo5g1C7cxoTBIHcY8QPzfFK1fngVxs1FxQ4jwC0mnfmz7zM4PUTJQYD1LWFmRgXz4YXzqeXDX1j5Put3k4ooxMdq/M+zO0p26315czUFvQDXlfrZqe1NLBYwTduAb4iVHFG94VV4sD7UM1pYXK9J1YA2ftDkP7uvsTRwhq5A+EdsgHadL5AeOmZ6z5GpldvcynqXhypkNNY6WIHolSkLdsVLcuvMp4R+nGhWIZuyG4BDNCxOTmVQEHT3GMi91+fqKk//RaO1Ci8rmyaTXm4pjs/NYEEiqgj1h6u8om2ifjvApfwX4WFRzBPm5p0MN2EAZvCtbf8Vaezz+6sVPyg5+j3rwUkxP6/U7kQpc6DCAgHN2p+IY3Smmm16VOj7wlbn98RKcy8m1VlxhQYA0Dj4p2jdvze6CwZF04SF/x6rMazxhFjaGuBz4mtnzgPB6PF6OrfQloPSyHAZLRItmpFTA3sWCTuPG9YuPuhfthaQC5D3p3M8i3loZKh7flH244Cd1iDNGRmOy1mgJdf/Hog+ZKVLjNBUYolXYPGBsIE3pzS6+Hf+eJPHeUCepnqYMGhhaWbqPrlVCMMZWX1TLQzt9OhJdVKrPFJkFkpWxsbtQGnhXtxI9CJtB0gwmjuaXRKTjrrK8VCJHdgbNEjJVrwCu0+2bzN30EPUxQHoykQd8xHn1YA94MlMSlQUc58PQShJ7DznSGAfdKYzYz+1WJvNyzwjKZ4AzZshxploIRHL7P+s3VIkEAGruTupQZfedGnH14aTAXRkEwMDMF90L4EZNbXKP+1SLLOAXBPQzexeJif62RP51aImSHGuXECpwjQhn2keZplF/LvyJ47EUL0Cgr4JpdJKxwgYutuYj29x1Lu3gTcUgBxwzdTb5mmaTP4H3K1DUpuA++KxivGB7779QlWVgCW88c848ztBT3nTc8fP7gm+b1hZ/aI9b8kBOmg/4COLUCt2j0y8gwVfJA15gSh0K5EXOvbjpE9dJe0U7KV0b5j7TtQradYfmkzAdd7GQz0gMRJss+AVzE0fvVlg6mMPUAare48V/fnnqGBptjE9C2xbTNwNxMv/BL5RDlYd3xn+xWFfMQjOZfF8u0JCmVFzxm8hnk32esXMv64w77HxzJAoUAdiXF57VwVwxh9KX/zYqR/QDzfa7CL9RHVdZVr6apX1GFn/5HRjR3dvqLVqNv8yFTuYs9DyI/BU2r/sI37QGIPAuLQbrs1NV01JaO+Q+T92+fcSJwushRMiFY98oPonDJJ7JSnn4L9dTVuZQZrwUDcoEgH5aQSOm+3Eyb/wzPDFKCgY3PvX77/brJdtHhgbW+2TLqIuuMK305U3VGG0DDUIx5Y0zeV9PPXLB56lyn04LgrOvSE740YWzqpWztqLxjdeBfsWaziLKp7MqH+vflgnevI8iFUmiyiPBrOPw3d6t0hOcskOb0lffKiZV6mp5fG/GKDpJJ05MVOQEIGfzNoKzHnUs3sS/p43IH96+HRIVkiKk3J+RqBs+3E3HJXamNI1MPtIyQgbHnSedYGuHNuq6rR7eqnhnhdM2+rGNrtXOV+2zHNkrUXKJkaBxh6v2X4UCmHIcVDoVb7+hkW7/JUKA19ibn7q4y9nXshgOirgHffiGdcYiPBhsnlwsfc/0Wd4sXeECFO6u/cJ+mgz6hxgd9xEmXEgxBLHT9hAo2YIF16LZIWiQxdPK77oKI5vALvZpEBx+YN+AFoOy6Mur8kyD+IBW+5ZIO4T0R3RRVQaxLXZAIDBhm42KUujr1BwvrLrL8rouf8FqYJBRXfL/tacEzmUsyR6Akt6P3KWJt+I1Fg4xZZ8+mTw3iCJiEf7svYHXmg00hbQjSeoysN5cOGYGeE02if007UAbWZNTB6HwiPP5vJGb5Pxpf/wqwGJlDHXcN8kJrWw+Bb2VXHYzpe8yfyF64EB/ff1U++u11A3x5p4cRdomuvJwHoETwOSdsKKjjWDSYTAnwXMCMhkRTHXXcCUcMiDx0rlFKEYUnqzAmfIgnRlNX2DtC2pRAlu04Q3CRNZMt+DVPETI2nyJKHTbkVE+xIN4aiiXUsKMetIzv0jlQrDzCfyJVWxsAYbcByq/liwiZnylzzhAHxdu+SPQT4rYslrY5ypd6tVrSb2+KZ+uLyi92iUwGkUZAuAAAA=);
--art-logo:url(data:image/webp;base64,UklGRmoRAABXRUJQVlA4IF4RAABQTwCdASqqAJEAPj0ci0QiIaEiKVWKqEAHiU2r+QH3c9efJBCh9rf+44FCz/M1Hw5b32R87L6g/7h6QHVGb0bP0+dP3F+2fuH7AFM76Efyn8J/vfO//cePPyj/xvUO/JP55/p+G1AN+df1H/b8dPiAfq7/r/K68U/0D2AP0N/z/7j7En/H/r/Ql9Hf9//K/AZ/Ov7Z/xOwt+6vs8fuOZG76C/QAQJiQ4ROHjyCGbv6eUfIdqML+KrOIFQsdy/2swOi33Rcksn6yDQ5164LSVDZBD5S6uZqfhXKyh0G2V8g3oFCUg3vwUtZdpfslKPl6INIA/pRUuO2dR7Tvd+Ry3EoZtAEbJ8aenKBdZu0X9v44+D+RXXUo5m7n4xpwXiwPjhroftfJ/NBkHfX4cpaqi9XJcZ+PikmMfCvn45WPBn3opu0wniTihwBmoiZl5Q8c01sqxCkw/faKKtEciXYXOW6Ba2/L5M+ZTvJ+GVRvkmNDqmcBVtSnPyFbTdVUn+yQnj6T2CCisnvVpC3JvQXvGWDwYnLfkYxRkqfCRxaosONZEYRy3cJ9EZNXiv7XHSiE3nTEQxMfGnisiJD+LjtsMEY0V0gHFLegK6zup2Jjeb20L+GO9AR0UVgSx1Ezc7+etZl/kqLn1LX68R6FRZiVFbosP5ZDQMbLgDDpqoL/w6GlhgLV1TdBSxujM3NFwFsxDefEaKRokuP3h1IwwalGOpE/Ihmv+1K89mTxQimZcexJhDaxQpejWF8hl1ekA3QqhkdZ3gXmX727gcZIxaP19/OyCFSSrW80jsjkAkUJm4dj7fOWXPRG3ID8Xbz4/MZD0oytcYQbG//xiqbOp8hUOk6tuoAAP7/3ynFZMJ+X+I2JAmqz4awGNo840E1Duun37i6cpGkngSLp1JQx0bhXlOlCWRUWT0hy6kiobNrGjjCuZ+PNpSk0WfdJrUavMMf6pLGH5dgn2TYpSSc4DHWSogB78yOCvBFpEUm/uwWgcUWKfa7CaErfG/iqSi5P9zKLV5mtAxewfygLdgMJah7MtH5UahxZ+lrrPdjbpyd+0Yap5kYRPRvGAQrN8DDP6cvOuq5d/AQQTpCLzv+wpU3tgrS6hiLrVKd4oiKY9VHTWqZ0pdq0kGtV+fuRi1nd+LkC0vJ0QULx6h1dB1R4tFgkVTcsPkeDwXGVG5FINVLRnKgVqPpnGkOH/HHYVZK9+hoTCpD3dpB+zU6b4aFN0AehoWzalx9mHyrwddnSrs9X/dZ0ZCDpmHOf+oO2LI+Q3BnqyEi3Dzsq6Jngz9C88GFDW0Axt9781ACG0sPdULPYu0/155zl5tAzAaPLgiKiclrw8lQwbdj2OS0WscTpz9o2zUxobuQA68NnuZmakkTwXwBDzqtWP8hp6HuHv9AJ2klJKpcpaRXeK5TV2PhF/eup67Wep6tUr1stwPJzYZi58xlJUvTd7LrL5knwaBQui2dRzRVHTzOyfzKbGIBjBxIaiIhwD+N3Rsr4JveOMvf9LlbCjJIx/OnHKTAQUwE1BxcGNyUg+t7HBLX8vDm+m7aw+fKc6Y8Sg0WQJvrp5KK4pNp4jntIvfHH55tgUCv7uNaNJ04jiEQfMfTfgoqGRXsCCFkGEqHRuouQ96ssz2NzqTn1NWuuI7mDfbaU7V8A7oVz2M+Lhijw/Wdxr3xICRGdZgYJhVaioETWSdBKp+PubPIW++UFLDbAsrRn3IGCrv5ApKv91mUgGJqQ9RkmDEUt0Oan3KTmZAUWgdhvEjfREPaKGYbA+ojcKnqaNzUXJzY2Zlj+6kNqc2gpUCkZBvdQ9SKuZaurcskf8chSAy5zOfCQMNFB1V/BWxDY6lOH7/cBCjnik4Nb5KqfOX9eAHRc2C2lSLe/77Sbvuy+TnU6VJD7oaY+eQYW/ySbkf1P1RsxMB2zYhoH3fz71iVD4HBfD6awMttik1RZ3UKkxL+TOy3LchN67usIQ/Y6BDDfsIASvrmcBvYHSjnw6btezibwXb/ubWdFPn4+tBrP9Ya0MI+oIt3PrdsnHXf+Y2fikcE6sr3Hxbz2v6alOUxp0fjAmMMn6ufDW6MEGkBxDrrpjlrnLzbYt0nkScw5gjB4MVJ5d3ncaTW4m5XhjyjE4smF5LDemIYDqP/QyQ1Lx1o9BeF2fCWyy1czwVh9jUHBaqG8jkCrFxuaGproX9Z4d3idvDHc5D594DMprfbtzoYR4Xp2C4jLvf/wgVRhw+UGmpPGwUo2/KnMkOxb1wpU4+2tdemHtmNo8FaQ2VxEy8r4B5h5BqkgGj1Jw2ITo+WCo6QJhxG9e5DRD+TP8Ts1Vu5W3MDfpFlpKjgoYbUb3rUMcQ5MgzUDQVc+3NVLb0IkOdJBlPUoDG8MU6FhdocyfMz2/O+71AXDkL4ySqiU191ujjdZJhAxJCy0n3B0A4VMIPKsQ0PtRiGjEuYFUeTx4WZ5j6VmCDMO92CG6ER3f2bfjRrPD5sGlqzdBPqT/4KRtUwECoqpfDgPrID4tZkUz5DP/T4XDRpD1/1jV3ZA4bK6QofbppxhY56uophJt5gwZTPnxyZdeVJ8pmA/kDW0QXFiuJA76lbAVmCpvM8ilHR2w1awSsnP9FLILp3X/YupyXdXnjrDAMnYm25jZi1YmKG8VGVAg7JGf+JVzowPK973jJDWmexjWV92wlErctqta+NPnqA2N9vxSn8xj1T+4K6ImWPCHxKnT6WIJbg0xFnpEZaDZoW05++N53VnJ6LU//O+9bqTHi/1bVcMOmAvpuYHm85M6s7IPjICBtiwy+TwhZtNo7EWTJsyMxZ/JbFSiuv4ZJk2x0YvDUQIK7iMeA6pLm1bLAWfihtkL7LOfhLY2ekhEAvwT83UAdAhGeRdcvOVbowcjcX3B3l/eSFRHRv5qKlzYfqnj8LxFB0lCkIfH2y0vwUdJRuIxb6ffv6u3eCK1YDu9pGF+/PMf6bV8DB4eC8/jDr/afk6DP4mCOmGGJZIQ6/mH9UPcxG5nDpZSz88IYMbu220A/438UZrD1CO7vbOhUpw16d3B2fhFWh2XMVSP8QKTIdB+Wdj/XKqCuECWsX/RwAeM2gtqyCOWxVkAPC48DfVx4nfioBwarS+oL4JYFC2n+gZrJgkAMooESswdCNcrw2xYKa0MOngUG0qo+pG3lT8kwq1FA2uJYmvzVlbJqZAOmzAuIl8ObjBhmc/yQgBUbYOY+C1+LjKAhxg0vsXG3/8sWk5qSoTmFaQDzSxdbcVRkMU1MHUe0XPc2x9n05vM9lFZCjRDWMaLJLu9F9gbYi75B1f3pai0nVdmAEn4WcNZBN6vZDeo+YRd6w6t1pYX5Q94gZRXT4d8TRKiDVx9681dJfZUGD4c+aFN+6ejSFeYg7W+4R+6WEdKdLoE9w9onUG/V71Hy7pE+t+DUBv+8jjXjSK6e3inAPcHuwMo4eTlWyQ4yodMef+kX6eX923ZgJWo/MIbWorAGw0no/ZoXZqwqJfSSqqJJGsSdsAuBAbb/38iLLjS3abw03/QBwYW4b44kJckF5kIqo4hwm2XOwUVgBo8Z9lUbs6HTIz6ozm80cYjZWvkvhpqMYmqKFo3Q4147LBkrPRzt89e77cvqENC79DznBq7P3zMYn9BH2/VIbW1OlRTF0f3DkWmgNsln+FSMsBmNXCKeTUNfnYx6iWttTaiBMWgEEZk8I3tkf+fINfCx7NXM61nL1aQZTnltHuEBvPWnPt1mhDgnOW4EQdrkS0hjFwU74ahv1ujDrNlV2I4mMg88nTnzndgQnEitwXxYFBG+LMOYKStBN1lfvJHk5U0lGnkW321iAiuOGlwOomvEvIcQKcFUjh2eAmlkBz43RROWf4w83vBHnF9GF1TQMyWrMkecRf3gP21BFxOIktVUFdJZXxVsKA4FOO26y4o6SzvF86ZNaHf3F+HRCOk/MmYgFPb1Eb9PX1sGR3azt7EPGO6AZY9/umrf+MKkyYGQtgxUzqUasuzDXqLwcSeXv7/Q1s85ePbyLylmY7d3lHCNpkmobbEISI90iGylCmf1don8lxjujT28jkZaEFtxptDFPj/T22whstf5BvNHjWJilSlkQk2F47+1ZXlMTOEwaRT9EYCf31H+6cylDv8KqzW8/6z2IlRlbNxmrdC3R4+XEzNngO2aTaqOkn/K8wAHQON3gJr0Z9jGTyEWnwT4Q8GebbW4E2O8is8zlpo+Id+Dv7PHEn46DF07zGW+BcKIPtH0fkpit5nzR0M32CnT7yl+oooIElJMteC9Qo/fT9SAysEJJ2KJpxoZT81qwEy+ynV/E2DxhD34WNr8mUd8ral270UFu4t/RXLqt+eJofbvx7eVgSHbB/AvdzazLqQkSU2OHXOY09h1cQ10dmjQEm/AoE9JhH991g7EUg+ROaouUZy5B21BTn0Uv8lIsFtahZO1CprjDp3N/krXGe3LXGqYzIPdA+L4Jiw/UWJLwyEt6wuHYVlzG6w+zIZRb0h228x38Af7bh9pN8XB98k6r5joEZbU/ITjizhER9PGNT2W7OoXctA+4t+UxcLLmDTOJT75xLhb6nOMdJyU7r3VbZIMBs4OidwQttbuuGcHrxlMawuN8XFv2O7rCU+S1Vw+yhZvmXp0/03hkNbJh7KhTNRo2PGjOLjq+Biq4ItvuBhCRBEjp/EzPUiVkipNVkdNWlUVQr3Exyw5kprBG7i1bi/Tyy2c6mtCggkFm7BJ5RziloU7/zNv103tL8IvJzepubgCPHQmKC6bIWSEaM62JL8LZrl+y0aFCHYMMmipX5yGlewDKSfMzU+5SyunqiB03EExlaUih05FNDuGfdLSGXBDvk0Z7HZDErubV9ykEeCJNbCs6TohuB6FuV9sGtszjM5YOcwPieNFDNhXEq27PfbzNtV+HPiPncQGZiDxIOLluLzm7O6swszGlgWnhu5WzctWC9jZV8pm4v0pdcHITHYmAxEg6Yf5XLTN1hK6PHqo+oObtMMqIoVL73gixA/xkEleHIJIDdWPUGOuXH5n88MyDrmjnwRCDRl9PKUXpSWHtHE41/+5EFWUlMT7/6U6/GUfrbZtlJYBm/BqyNPSV6Jm2i518rrSZDQRYZnJFfqNMin9nGxx7NQ/CQcoH43Ewo5JPiM4v/32XEed/S6bmQHpS/JyNZRDCj8SIiN2iq1suRDxX7ytbHiZyAd+B5I0U8SkPF9b/EJiuPlHZW0upZs224qJWJ9ie42SFy/Nx4zU1qpkLbljqm5v3cdU8Pdq4rJx73HXa8BiSHn0T+Hph829oHO56JX9Ri2EftCvczQPdQMf99NCJmJB5+oy7xXln6hzQQi4BytttDa5OT9YeXequDZN5ltvBg1XJD42dano5Z1Bnul9FtXg1cfrnm0tqcxbzD/NzICwF8TL8a/82spTwzVLNuUIb83YUV8+lRcLWT778THQ4vaCbffVFMY7sIKBup0tV2LB+nr6vGyGJ352A254YpiqrW467FDDvNwFNaZ1UAjble1PeecqhOT/uqu0ky3nS/Bgig+7uxpSZwgLAntrjAl96F2G1xhoA7+b+VJEl9ssJ2AGz0bpd7/GQ00ifE4yFrcRxJa0uHPIPxTEWiZ/AexptCO3MMqAV48+ftpmQvxMpXCvg4pTlqm4/SkSdouikRxKy8bkHL8v9GoVYPLZaTWFEV7oudAugh3ujXh82toVz/qp3a/YziNFm+Ac5ABu2RWPR3s8svPLB5uVkp6l2pxr7oVY3ORFeS8sXRNSnjq4/4DfE67mI6Xp5AUSx9ECmFfaZWOB9IBpG1YTbalJJNJyn2iUQA5O3vpPRhchxtZaRVul33T24dxU66EjfVpR0xTCS8n5PjJISvkRIP1j8UHZTh9OtqqmncBkAJXfgADLw7UbNXjB2lz87DYjoABVIHjHHSPquENEciJRgdp2xAAA=);
--art-robot:url(data:image/webp;base64,UklGRiAgAABXRUJQVlA4IBQgAACQZgCdASqgAJYAPj0YiUMiIaEWbWZ0IAPEth6TjdXUWyJ7TzO62/hv71+vuBhpTy+ekv+t94HzD/5X7Ae7v9J+wJ+uf69dc39z/Ud+zX7c+7//xv2S93X9u9QD+0f5D1tv+f7If+E/7/sIfs76a/7o///5S/7N/yv3N+Bf9l///7AH/z9QDnd4b7H3Ob7B9xPY5y59nOo781/BX6X+/fj/74eFfys/vfUR/Jv6L/l/zN96yJt0b7cepB7hfYv9p/f/3h/tnp9f6npB9kf+X7gP8v/pX+4/tf7f/2r5779H0b2Af6L/av+H/ivzG+Qz/m/1H+q/c/3H/TH/d/z3wFfzT+v/73/B/vl/m/nZ9jf7pey/+yf/xbb/0XsETtWMwKudcJnEhtu/dqvgPxmfRwkj1S4JpwMbN4xuMcx1j1DmdqDCwBpaAZeUeoMhGXhPoD0pBl8rDsoAnKseDXsB63KLVom05SBtFP6Z1to4pKknVu3KfWBxxXsvWcOYKF4bY+MdDWlfStZCStPbRCo66BbEU2lPK58gE/qhttVSyC2YddIhltFW1ii6iaGql21a9Fj+XkLBcYeJdwx//brKZbWrBP3AcckLQqpOf+fC/U99KIaSxPMj5lGUaCjHIXbOhrdAY6yfV4DrrKQk9dT+WiJsvUh4NkbrUYZ0s/WKk7hM6yIGnxks0uO+Ht5hyRbghOW1AGWH1i4YIJoM8HaXLUhr+W6uvfaIHnp+WJrpZIeF+4wnSm723C7Vw6KxEzff8bHtVy7HDHe7II56K+dPLWDxwTYOFqOomI+iOqm+DNPR2gTRWDJP9TYBO7Nem2ZNT2g0i8pOt3AKaqI+GsWukVYWLAePXCHrAt3bWRkWpTe6XF4K56tOib6kJ3WsLtZEK0v/UjQ+fWxk2cViv6oqC6UyXNT/pGEpqJEyaC6zuqYUcDyMP/Ig7GZYKxMZ5ElQSzdbQR77oeylMI/vRymXlUNG7pzUbl4sOIjwlx5utdNmcaQUa90WpwX090Twl7aigm65baCoQSGnY5ZyEEJPp92FFcTgXrKhS8HfHnylJyY1o7GwuXHvbA7l3U5GmW9ZPperGOCBYOBcQIc+gBkMAP7//QfWERgVOp1WfLH475OHxCslNz8kiH9ltEartINXKBMTQDxquJ1rWKZq1/Exegg/NfmkXLHFa54vM2PD5dADgsjqXLxqaj8XEt60qPVFg4tTQlnXJzxUFcGTGQpXhOvUemti+r0ARNbIKX+yRAlZ43JzvEgRs10mQ5KsHpzZXxm40CIDMi4GCqEe8S00WWF6f2L4SQev8TDPpZiI3jwHyRiWTZUkYeP+pMJwFARzHOStZPR/vQzYhHqOr2KvdNE9oIHLS2vOVpgWNm0Du3Ssmd0mUPuTm5kcIAb/VT87PzN21ohQNTKJlBr30h5jLkkDfuTTsiEEhEVPDImHRwaLdghfa+XQXG2+RXgbGXBU0X+hMhp5vHo6u2N1qPmTiFviwVayaCUBkMFKya9RLvdYRtAE81EfvapGyiPq2tNqmUqk3bOOvyzvbgIWX0vuLQJmy1OKyS2K5Stx8xuESYrAwbGCqb/I0Y31XtNgsA34bNjx5YfUyC+11v7FJxDa5knwNDxt42o8Sjcti1RBkMxCkYFtK5H8uAlTUzzWfVkeEhtuX/OmYRHiElRu5rzQS8DDzUsP4cLpnWj7LmCHYpFIgkeEqCLVJKMYogiwRaU12aghUGwkIdiDgD72G/q8ViYE3R0a9Ml0HF/YgnxirNImpCU6nQrfwpG5KvqEVVQnSbfcxoPUmroIEUfqLsSbnoXseXME9V/4M4hIenVFuwsC2l8XcNAaxAKcv9KWYHzExDhJUceVUQicKa6aWt48/gfFcindGUgaHLKNkiMdtSXcZVwxeCv2+7MNZh+Wnn/pnlQaXCYFROAfhaY/qIK4p6YOWBVaQ/hb0S52hcoK+SGBRoiPIN6C3QMnpXU18B27Lt1Ja6q/l85VBmc5L8CTUAVpInNHccHLT/+x9M5sNgO36ldZ6kaCD9DvZByRwlrHdbaQ83Mu41LAYdosT/BCWnV2Iu7IirBrJHLUFTGMlfbHjtBZBXVRYmafmdo5jVx5myEmplTk5XaZGfE9tYavc9+VZrvFyzPH5/h/V8pTkNMYOJZofsjpDKbiewvb2p7q8qXYX4GXQBqtGbBwLmT3QVMCU/Pfg3W9uT0OxaxWvAP3GFM9HVz64XMzsIwWAdFMkRU5Db4QAPfmOd4+RIIlMjgkTzLkqyL+fUlXxhkLMmVDTdBCZVMD0CEBqndK0ZQ56vmraip0aTXUI0Rr3rCQigEfw0mdpUbNmzvrln5k9zP+xP0AwMtJSFFmaQ7WAvatW9uyMfI+b2hqif6ftWSE8yLXzIVpK1/HzkLsKllUyURInBMDfIHIXup9rPu0E2yexrB7xvOsUvjeMFIhANJRvv3razU7FVwuDD+namFhWeRaiMKhPFLdv8xAZL6iVuTWpKeSm2pCZQRXEiHEuOWra9B+6gtbJnW4LXNFmTXBX5B/NGHUPcXvQN2AtPKuBRJB8+8EFGNPIvaeBbK/J41fEO828LpNdJcgQJUBKDY8hztWMpjUtPptrcbPRq41OcMdGRFvYfKmOTvLcEHLJX+Pd97OSC7h/CFfXTNWQhf+9qIrIPKibElkM5Sc4kqFtIqvLPykI8WFGb1f8QqHVTEkayYMq2RTJn7ssxo8y/x1tmZgaeyLz1KTn8xzBDoGmCF+WNfbLijDkINIQ6uK4rmKylm4iCO0s8UDeIv/0sahL1VA02R8/kgTrrQGniNoJJMTcdRYQxsbUcZZsrhyCjwKNV6WjY1OtzD7KHrVvere+IEVY50uQjzoFcINDSPa77UiZNTU35xkV+ldlBVK8zkCmCRZdAQRlvcRC75+NMcxUPGOZjtlFXHF8PIz92z6e3Hfn8wLg7vdQGY9ueDQg5pImwuhONgzAoWEQUeYBwL9exKAzrWbAXveRCG+YwGMOFYt3Jwy+mScdQLoIA7moT5vnHm2B71LppM2SJ/WLCjkfHPBxl2ttlTRHlvxpu7UpTRF67/uqK1hJ//jaejyp2knH6PeK1HP2YBREX3gyyBVxC0oVz5y6ACIJLVgZwd9Az0E8ZO9M8izlzJoUkBcCe6ZDPOcEA0LttiziJjUE0Xeb6DWjdUnhkI61APUK+gnxOvY/Oa2uU9Lf+c5nH26G7qRFq3W9iWbGaTMsRpcK5oZoSfQy7C2WAMGK9NSiz0ctKkj6+FFe5QiKg2BxcngTYbbupVwf3mubZWManKbaQ6Pv15jqonl9S5DnNEj7MTVfJmLca7VPrGSHtJGDfSW65T4+yKUgwo5pMja1Rs9OO82Xzs+asdqKeP3dyip6EAdoMDnescouUCkvf1KM8xgTAoxJSpCSPR7V5XhrVbHNQAxRGDShOXRyATFSz2Sy3/a/6OmZqoleHaq1YGpdhxIq80FLsa2zdEk4+hIXejEf9uqrTFe9CYQxOuiNCj53GGuN4pZejtVud107VczO0FnetEWWgAebsFTzCecElnbxg6GX5bImDSYe7QJ4o50FksCDs+PMv8QtQD+gEyt95NTf8jlSlK5XhLB0jqT7FT5WTm8iNBYjkLMVL2VVGcNwecHUaFbleRlanxTjqraU/a32cOXjmsSrySyvIMSfT5EhAd4VAn2HcPxtJ4AIWNTs1vGKlpGTSwdvdAtIasNGekgNCE+nlNdsc4GC8isQFH1ppkxAl7yxYP211U2FQ/wF8UpEFccTMYzeQ9mlObMrnsDmtOiuZjCyBXpMEPaX1rXNP057ElWisjQQJ1bzOtj8PXIqwoKkam0AzIDskrCtNZoQdYGZtRFC3g9N9KIWzcP7rZN4iYuMDhwuZtEWD3iYe4EA9nyDf1Sje1u1UZHYkSfbgGJXZf8KnRGtu4hNzz4TgV8rh+2Xu/3b2ASxExtat1vXqXkaXscVZBZ2SUBya2FkGPGm4i7T4gAEEWGlZoHMiTygLgaGg1zTJ0zf7/5GTSJiwIF1KnBqS3FG8c6vAX35NRXKMl+kOSgFpSfpEXIz/Ci2X/AJKnfIKM9RwVlv2+NreH3kftdjEanw7h6yeJFOvBlRZ2G1O8IGcZ/3rU5UrwCLIrTwiTb66bKGGL0ikd7V1jbfjd13zRdpthpRIru69vE2lBmOnE7B87wCZe9AnYoMtJn0EHWb3fTDirCfI3RAfg3kPy1TU6440xJBgKzLQ+Y7I+tbhZ6y9wdW2Ifp6C+40sTjkyWoa4EXeilCDOfD4t5xY+J66Kfb/nmAEqmk5aceIaq9wGym6V+EpilTJIJ7Z2Szr5P/2aZitLhM3QtYkicVUBphG5+ZpH371AnzAJRbf+9VrIr6o/SjR1aJ3/+bhOGpkQzc/2M9YGQhY9UipwxlMUQLBdUcQNPaS8h1F5WtQJGufUdMDPhZJhqfLYQdwMJU/zwvSda25BERo9m2buF6vffh22FdwcJrn4Y5oxC5ReUTNGw6/pQEwz8UyBzZP6llSLOHTh4m9FPiU85bFW4LPQw6lmUCffGyM7icLTyu/8EcdhCse4jiVPK49NO3TYmuSxGXStsF/dKO4c5vDMz9yImjWz8O7nVXSMFYJ5ZQ1jMcFtKuqTM0UYxZTTaCejBSDHxWP+OqdKLotCFPw0Np5WBLjtSwuy38nyTeAZYHBpLAO3Td4PdolRkvHt3SNKHph2jQzPNMAkiDZ8x+dNvd396GhsGxsCqqAJFsCZ3M0p3jwi0cXiGKZ7emRjMmNnXOhbuIapeJbBChtVPzEcMCptPMwpXCuHesR3uKuCGZ6DAPt+pkfqIXaCCZph5OP/DzlS5JkF5Y8k4WvRl9OGpHjIM1S12wUE6Z9r+rJy+VKXa7vrRMVnj4U2B1WiANx8FXaSeMQO1OZP653/h0sol3+WruLeIq2lIF7wXOJt3DJT3/+BPYqOprX+n0QAutp7q8CbmCaVj1aEAKhBb9Lq/l5SfIErN+bPR6Db8pWmHHXERmnU78kkRrpaks3qc57LZoQBcla7lk/IVepzV7cd7BoqEPpIqBFZQmx19l3FwJTrdMWkR4e1/yZKeABPiHWrL6dbAGywd8pkEjqYyLEuWDNRwaUOcwOZdo/mks3ReEVj4/K5KljbOcFy8vSM3XkobJWDreNtcY2a9UYpqUGeiJ+ql8OYo3qtq5ApvGrcCV9qVjrl/fWo8n5AkUCPcPUG6KO19k8RMAcrDoHEcZZs5GefFqpXu/u2W0MzETDojFWAMfCoyDMxvYXEtsyN60Lky4o/5mBPwPOTBtTObSN2wKbiCHH52CkPwQ3LK2fXUpXxGKeUEV+oC6ksnYIaU5JRiXZBqXgHp6s07kpD+WikJaUw4gHVngQTEWXFOfX9eQVuAcL8mcm2UptUWdxZCiCeHfwHXXGigENJYnyNDAGqlRNCGpm5AtHuzUTJc33NoilnW/I0tG7s71sUjEVZ0ngB8Yuouj9x12uhgS0yuNmWBnv1kOZKqO3FpUUz+8SYpFB5poD7buky4E8gXX7WrRflFDOhEn2SMTr2NDS6w4XvgowN7jYL7xo69lJo1Wyc9w8EbKzFx5WzK1gflkX4FMQXarxnLAQcfxxeqzGcdwOcxzAVf4lA18rhfJ4L7q/LL7OJKxNO9TFeWb+hSq3phhqaFNKFYQqGRazSWXCF7pEIVrdD11t7GQTTGYNeAA4j0VOClWN0XeYTiF0BpIcePZ29OrXaDEa3VJn9k3fjEWlJdUMA9uOV4xFp9WphfmKqff9AHFO90+BSRGwied+XTVqq/m6WaBEFfUFt1sjYVMZ/khFHKWmyub+DggFxkn5eEVsWN8YbvFn15W98JbtdjpyTeLpTUThCAmFz25MXZThUx+xmD8p064iFVEBeT4+567zMxd/0C5P40AzWXiVZspuQcCPtfEn58VJheLbzvAV7m/AWoxP2xh+2Ju1MRHqQZIe1j/z/wLRxlvKS+1h7XybTvxzKDBQN7Krp3jKYLYRlAiKUM5bG4DP+ccQ+rk5zYheSgMYf+qI3ptYEwTEp5aEtFtdUwAEsQJtiN6x14Vrz32nPkK7huMwLd3W/+ZsadK7HwnNWuE0oGaEB47JsJFaNO4X6/ah9TPjtmUHzUnCjMbQR202Ggu4wkI+qYj9dZhOh+GcMwhXMOYPxs6M3K2X2oIaCiE+XyoI5Kvt8LzLvGD3e/3h7U7dmFHwSmGIVpL/IEsJ0x6UsjJAdFc7jtF/QP3YnTzkSQnglm8zmkZIBlAldp/zJ8Mq70OGnldBrs7hyzUfu8lwmzD2gd1QrmBS35joSJlvxfrus+cnkV/IYc0hj/PYVGHRr9nu+JZE95+dcVFqJXcgJpDdzA3S2VhKA37fDifmF6GcUjoHl03lWx3+0inLwgul8ZIJpG1OoFtehfrNFakgRXfzYocLSXGHZ0QOopBZi8FimLTq1zCQo0ZLGQoURw3CZ3JiWu9ZIsPer5sMOA2zYZMwhoGQ8ToVGEfL5IlVDL3++AAs5HzmYPojezrD6vZGxusAguT88HmpZgGfLL75qO4WEHnakh4prDSkmQHg2iZXqIYB/t/5A/FvsBBO0Eby1LSfCLnBmYeotsspqimQ+xWeCXdQi7wFc/8MSHsmMWJmpdAb+6sZsWXR1+4RHb4pVIXRng9JToq8hPDuTprqAoOjmS4W1pPr4RY07CPoM+fqdVO7Ql4W2CzGr0g/fqYR7qqYyka/bzlhwVAs6oRnnTw562+efJ+Zj0AxzYNyfdsGRs7c27/MfCHuLgLnoGAd26m8l7tQv6uA0FtApv3T2ZWU2Iee4XNDW91Tl/Fy1eTZ2OITmOdPLKNKhpfu/ZtewdgbPM2OGwOsrjtLweaPvbXC9uMz/1Zg0HXbC4QKEDIF0ALNJNwsGf9itLQDzWmujGv13qszpCdqY8TiyZoyV1dT4mfmsV3qcsqmwMg68yL9K3kM6afwu+NxglntW9ruK/5GEDGHno09/jJos4Wg7cHL9Y3bxyqdGug+KVQ7NEy4fFzqmSiBRRml79SzybxYgiztO88EwA+OhbSAL5tuxGXDaBdyb4HoOE970CNfHiIXXU8J1Kb0j0hhzoFOLqrCGJZ0POPqb4etDYqX18P4ujZp1EvBGDukr8Q5e0EhnT063XpRm3nbX62cZjj3cqJ/XbLiTOkcCPcLlzf/2BLn0zurlm6Jmu0wBbTUYP5DmG2Ubg1XiuFta9IYNQFz8Eu5lHigiR+ktDedc1oKgAvU7KMfpiyEYHlaRD7X4SSBjo783b11YYz1wueAUsA/rtOkOoex1yLlrYYCYfHAOk36bCwb+BbFhqkZ3mL+X+CTvnQm1z0bNA0uD+vIRshd8ZhsnML0wh57XmfnkQSyMX2W5LyIgbOzlSsvA6g2Ort/9GnDjFrP7VhZiae+sMBgRkOlNrgAewN550V6/FZ8qrPa1nRbPt9Pc3i7sf6/wC80oZz3nC7I5ATQD3PWY+L7UsT3hNqoeMwaTmZ4FpQUsM0yi4GeWkPDbX+doO3AhKkdgdIoqvRBqQVBEDwD24wYOCMPwZnd48oo7JDOR8Kts3/bmlWz4BJuKPGXP+uhyNFcNjkcwNZo560KdJ3xWJUswMfwzkc91S5iNC2B4PpJR4Cb/EOIXPggh8GZte1Ai/4F8TsdT5b/0nVM8MWDa8NMpdDKO3/l/ML8nuBTOHSbzk1prSKctDSpka0TVVo1WeMnc5F3lmqqYtkcy1eVtv9XZx0XBe1GCst6DthG/tkiajXZo2H5hWyUJdofGwJdJUZ3bQstrGlZpamP9vmE6Q1ZJ/ddml0L4pvFYWwYEGLa5fX14pqm0xvj5B9N9vfrduditZZ2oXkTFEDGBQa5J0VU5V2jPiH3Cj2rnTq0crlnywsJFz7GWz7qYf6XssIDkyfO/WkzsqUxSQnAGRUTw8tYNTHW6p/CZo5zUtvrrLtfrbgtTdA0986fts9auki3wp/cYZ2yVXbn2i2RGlo4BA/XNw04grfOsA9ZH+MNt4KAXu67xp/OhBEPDY4AktfY2hyMH5SnpG0XN8K3PaxU49aHoh5LAoRDzgHdK78NE9+UqrqIQ8S1FVGGDG0XlQeWeBqfrWcEtpdnr3CKPcFQEzFz1JgyzLLDBcg7bVqImvKOUSGjJjSDoe4sehogxI2sQaZ2bQwpmgl6BmUVlZLYQFj7OU61URfZYqaEQQC5XdrRDpZRaDJR/uiiIVLnNMLFl4Wh6rCfIVwpBmkCSvXM/H8pN76IEENghc2KkeSnetimH4d/HKBIZHk1j9VK84PIPCfuKQBROk1gd8kUQ7k0LsFrnp9o2Vc/jMN1UJFNHYvq95dP+pcgaToO2YZ/PHRvxrm0VTjGHLo7LS9Q5y6u+dVr4ERAZ+x4pzK56Q5Wdr901rlhzIRFLSxF1FTx2gcW/2zoOcAIb2aZmx3yDNJa7ajMJ6MbmBa+kwjobIXSdKVrP2QY3A2EvlVZpGy9B5I/EnYsCi/bSpk6DqPtR5VPB6H74V2YKehAGcO/OD7LaNPsDxbgzGIspbVAUBY+IwgMLVTs9abmgqNW85/NRVKSLcXOOI0DqyMndnAMuQ9U1zqjCYnvQ9fEg0TbJK68Shd8yOA1ayGNgsKwFMNaxI3m22G6k/JNOgA+o+I5J/JR0/EQ5Ys/esDgceAgb8gH4olRAsewlrhObekPGSVdHW8JIUCZ0UAjf/UXjEWuwHwMiDvgb4HY1jSNx3JOJk7n3qgeIvD/3BR0yPFnV7KA9xC+6u77D2vpi12LPctVDZtTHxiih+EBk3oY9IBSdqXG6rjmhs2Yp47xJZ2fFwagzKWVse1Pzegz5Kj6AD13mnsYHOkHKGLbTyCMeXBIvQ9Wpm/KUYHTD/D3toiyY5qxrHA3m+i8xxKGvJ0OpgGvhd9yllNWzr03xbOwWUS4y0veFFiz4nNvTJyfoHEaWxI/QVjgZRpefJ15mureKSOGfk07JfKU3XXdGxR/I1j29dZRqcyFwjqtLx9BQ4DpybNGkyQfn5HvWUQkhFIq2C9GYIyJOAt4qUUWDhJvN4phA37pkdUEx1l2brHATTWNrLDVP6mz295j177EFhFTmp4WB2Pr75fP/MMxGNCoek9fXcCHps+tpd62CrkA2nh2O+bGg4IjCrqryCb9gPbPO4VWbd/lW7sxZf6iMfBo2ybhbjELni1bMEw2w5I9JymWdv5xIDmQh9nq2ri7RkDK8eZfzr3+A2DPsBJXFBGAW4tltwWIJzjmYogzlyJs2w16jzzGNxi8BSWj1a8WjESvTZuL23U9BcN1YbzB1PVLi+vaX1yNkAMqBKqAWSw6wZbvW/NpSnmGkBFREeOiJhektxxGi94Z+wfA81jgDxsxg5nO9AGqoflGdtwGX2W4S4lnlgafE3wmI+EAJhw1IEiaF5MzW6Xf1FZ9k/arC9jK2r+aKgkaHeEyc60hF1TyOT8FKW4Hevk3IONPHbRzs2NBrP4xvdCJ6epG5G749QosdooSOHF8SpHgmyMUAed13pL4PXTwv8EcsQb4xsUZcshfj1LtLYtjqAtg9Dv7iT4qd7qIJjTeII/yvjVb32rzchKuBz/VM1IieYiAc38m8tVRSJp6EsqHRooGDTLmYtVhU+AV1IKRjTuhcwlq/PKCVCUpzyh/P5gCzowP1zJtk/UXS+dF7XFk0TiFW/RDyuazMkV7eQ6WBshS5NhDiGWZ+WqADdlsWeZMMNvNBy3d/CY1Otg+R7e9gDxAwZKTALjPV0isEiAkBcgmSUxsCCGC4AXQGA8yvj4HyN+SSkXNC7NiKKjq7MPsjVT0lIGwZLO4GSlMnLs/9QPCXuAtyNCaCMKLstAiawzmEnNcZ6ikzVpOJDEPl2aKg9frSNonHE0EZBwlu4O2h6L7la7AHTSz6kw3QWxv3bmuAPdDAINlyiZS0/HAsay/tQGX1uhdl98EmH5vYl1TSi9IJpg/qmXcJ2nSnnCiZ6EJhGHCNLsIQzBWGgAsosc2SJ1BRD717c40Xpfk9DgiW97aRgH/yUGl1WNrQGKZnK7MoVzv06oSIIC+hqaekBt3dR4oO4WdbpCbPrOAAUNn/f3cZCVmQQoSa+B/YGECvG6CH/EtscMXmtLcrzzuoyZWaRXKfejr+MZIhveYUFccHc45VkjZuZJwJbH9NPql8XITUbNAgyXsKcm1+XJmLjb6WSMKWMsKzQBmgUyyW5dq2cO3BflUAZMUpseUSttQWbuVv+/s5JqAYlIU67lztDt9BPmXzZ+ukjvJQ4Xrou/XppOzImAp9QlpT4zRJiAyNSDABeX18Ajv53LAXIiEno+4kh87mCA64+scQ8ubHNs3PZgXOL7grjTGQ+CBv9NPxyt2TPG/Tk4kREVEMh8mGFLtdh1Zqy3ba78Vx+4YR6HXlPOTpZReew6qF/sftGpJ0TKThhv+vpu1pDLhcimb1vejrjGJo1gCl7c2Cy59fsIfvMa+rXaISd5J8OZsiSCsYvH9RFMJz/pLxlvKnk1Awpmsmu5CspyzvNtqh0Db3ca1Kl50cgCydADunsXAEniXTnAQAYmIVpCE2dJbuujhwSStGbGjjmEYqIpNR8QtZT2ht5wWEF9hPQOZVymIDHyL+09YQJej5eCRuIwuMz2+0lfBY11R4Lwzh0dJoErsXajKXEhuN/uoDOl3DVMOhQQjNUfE73uH0A/suf47eMQTyp9Nbo5LvsIHTo5H9Kqhwd5LekRSlDfnBd2t+ykDhOBfu61jQ1l3lxLyka7Sn1ccFAYaJrl6r9mRWNSZz7Z2MEvw5HPJwZWtClPrPXbDWKn9Ipl4QV8EA2xzoBHnmUyv0ZDZpAPsJ8HHDwKnqI1Xnwbyv1RfaF2bUEbHMrRN9c/+nCuZtAEY+JRJ6xbeWG5AxZM2skzawnQUF+7uNnSFbVv5iKeNJtNSkXptsg+1ZhQ4KUeqxxQAAA);
}
:root{--bg:#050908;--card:#0c1511;--card2:#111d17;--line:#1b2c23;--line2:#27412f;--tx:#eaf3ee;--mut:#7f948a;--ac:#22d36b;--ac2:#13a352;--g:#2ee27d;--r:#ff5a67;--y:#f5c542;--b:#4f9cff}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;color:var(--tx);font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans Bengali",sans-serif;font-variant-numeric:tabular-nums}
body{background:radial-gradient(900px 420px at 50% -140px,#12351f 0%,transparent 62%),radial-gradient(600px 300px at 100% 40%,#0c2a1a55 0%,transparent 70%),var(--bg);background-attachment:fixed;min-height:100vh}
header.top{position:sticky;top:0;z-index:5;padding:11px 14px 10px;background:linear-gradient(180deg,#0b1a12f2,#08120dd9);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid #1d4430;display:flex;flex-direction:column;gap:7px}
header.top:after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:1px;background:linear-gradient(90deg,transparent,#22d36b99,transparent)}
.brand{display:flex;align-items:center;gap:11px}
.logo{width:42px;height:42px;border-radius:13px;background:conic-gradient(from 210deg,#22d36b,#0f7a3a,#22d36b);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 1px #5df5a255,0 6px 22px #22d36b44}
.logo svg{filter:drop-shadow(0 1px 2px #0006)}
h1{margin:0;font-size:18px;letter-spacing:.3px;font-weight:800;line-height:1.15}
h1 span{background:linear-gradient(90deg,#4ef08d,#22d36b);-webkit-background-clip:text;background-clip:text;color:transparent;font-weight:800}
.tag{font-size:10px;color:#6fae8e;letter-spacing:1.4px;text-transform:uppercase;margin-top:2px}
#dinfo{display:flex;flex-wrap:wrap;gap:5px;font-size:11px;color:var(--mut)}
#dinfo .pl{background:#0b1a12;border:1px solid #1d3a2a;border-radius:20px;padding:2px 10px;color:#a9d3bd}
#dinfo .pl:first-child:before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--ac);margin-right:6px;box-shadow:0 0 8px var(--ac);vertical-align:1px}
nav{display:flex;position:fixed;left:10px;right:10px;bottom:calc(8px + env(safe-area-inset-bottom));height:58px;background:#09130ff0;backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border:1px solid #1f4030;border-radius:20px;z-index:8;padding:5px;box-shadow:0 12px 34px -8px #000c,0 0 0 1px #ffffff06 inset}
nav button{flex:1;padding:4px 2px;border:0;background:transparent;color:#6f857b;font-size:10px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;border-radius:14px;letter-spacing:.5px;font-weight:600;transition:all .18s}
nav button svg{width:21px;height:21px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
nav button.on{color:#06210f;background:linear-gradient(180deg,#34e57c,#1fbf5e);box-shadow:0 4px 14px #22d36b55}
main{padding:12px 11px 200px;max-width:760px;margin:0 auto}
.h2{display:flex;align-items:center;gap:8px;font-size:11px;letter-spacing:1.2px;text-transform:uppercase;color:#6fae8e;margin:16px 2px 8px}
.h2:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line2),transparent)}
.pill{display:inline-block;font-size:10px;border:1px solid #2a5a40;color:#7fe0a8;border-radius:20px;padding:1px 8px;margin-left:6px}
.pill.soon{border-color:#5a4a1a;color:#f5c542}
.tilegrid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
section[hidden]{display:none}
.card{background:linear-gradient(180deg,#0e1914,#0b130f);border:1px solid var(--line);border-radius:16px;margin:0 0 11px;padding:0;box-shadow:0 1px 0 #ffffff08 inset,0 14px 28px -18px #000}
.card>summary{padding:13px 14px;font-weight:700;cursor:pointer;list-style:none;letter-spacing:.2px}
.card>summary::-webkit-details-marker{display:none}
.card>summary:after{content:"";float:right;width:8px;height:8px;margin-top:6px;border-right:2px solid var(--mut);border-bottom:2px solid var(--mut);transform:rotate(45deg);transition:transform .2s}
.card[open]>summary:after{transform:rotate(-135deg);margin-top:9px}
.card[open]>summary{border-bottom:1px solid var(--line)}
.body{padding:12px 14px 14px;display:flex;flex-wrap:wrap;gap:10px}
.f{display:flex;flex-direction:column;gap:3px;min-width:92px;flex:1 1 92px}
.f>span{font-size:11px;color:var(--mut);letter-spacing:.2px}
.f.chk{flex-direction:row;align-items:center;gap:8px;flex:1 1 100%}
select,input[type=text],input[type=number],input[type=password],input[type=date],input[type=time],input[type=tel],input[type=email],input[type=search],input[type=url],textarea{background:#0a120e;color:var(--tx);border:1px solid var(--line);border-radius:10px;padding:9px 10px;font-size:14px;width:100%;min-width:0;transition:border-color .15s,box-shadow .15s}
select:focus,input:focus,textarea:focus{outline:0;border-color:var(--ac);box-shadow:0 0 0 3px #22d36b22}
input[type=checkbox]{width:19px;height:19px;accent-color:var(--ac)}
.ind{width:100%;background:#0a120e;border:1px solid var(--line);border-radius:12px;padding:10px;display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end}
.ind>b{flex:1 1 100%;font-size:13px}
.case{border-color:#1f5a3f;border-left:3px solid var(--ac)}
.case>summary{color:#8df0b3}
.sub{flex:1 1 100%;font-size:12px;color:var(--mut);margin:8px 0 0;padding-top:10px;border-top:1px dashed var(--line);display:flex;justify-content:space-between;align-items:center}
.cond{flex:1 1 100%;background:#0a120e;border:1px solid var(--line);border-radius:12px;padding:9px;display:flex;flex-direction:column;gap:7px}
.r1{display:flex;gap:6px;align-items:flex-end}
.r1>select,.r1>.mini{flex:1 1 0;min-width:0}
.r1 .mini{min-width:60px}
.r1 input[type=checkbox]{flex:0 0 22px;margin:0 2px 9px 2px}
.r1 .btn{flex:0 0 auto;margin-bottom:1px}
.cond.off{opacity:.45}
select.jn{flex:0 0 70px!important}
.btn{background:#101d16;color:var(--tx);border:1px solid var(--line2);border-radius:11px;padding:9px 13px;font-size:13px;font-weight:600;transition:transform .08s,filter .15s}
.btn:active{transform:scale(.97)}
.btn.p{background:linear-gradient(180deg,#34e57c,#1aa855);border-color:#4cf08e;color:#04180b;font-weight:800;box-shadow:0 6px 18px -4px #22d36b88}
.btn.g{background:#1f6f43;border-color:#2a8a57;color:#fff}
.btn.d{color:var(--r);border-color:#4a2228}
.btn.s{padding:5px 10px;font-size:12px}
.bar{position:fixed;left:10px;right:10px;bottom:calc(74px + env(safe-area-inset-bottom));background:#09130ff2;backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1px solid #1f4030;border-radius:16px;padding:8px 10px;display:flex;gap:10px;align-items:center;z-index:6;box-shadow:0 10px 30px -10px #000c}
.bar .btn.p{flex:0 0 auto;padding:11px 22px;font-size:14px;letter-spacing:.4px}
#status{flex:1;font-size:12px;color:var(--mut);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#prog{height:3px;background:linear-gradient(90deg,#22d36b,#9bf5c0);box-shadow:0 0 10px #22d36b;width:0;position:fixed;bottom:calc(74px + env(safe-area-inset-bottom));left:10px;z-index:7;transition:width .3s;border-radius:3px}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:7px 6px;text-align:right;border-bottom:1px solid #15241c;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{color:#6fae8e;font-weight:600;font-size:10.5px;letter-spacing:.7px;text-transform:uppercase;position:sticky;top:0;background:#0b130f;z-index:1}
tr:nth-child(even) td{background:#0a110e}
tr[data-i]:hover td,tr[data-i]:active td{background:#122419}
.pos{color:var(--g)}.neg{color:var(--r)}
.scroll{overflow:auto;max-height:420px;border:1px solid var(--line);border-radius:12px;background:#0a110e}
.kpis{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;margin-bottom:12px}
.kpi{position:relative;overflow:hidden;background:linear-gradient(160deg,#0f1b15,#0a110e);border:1px solid var(--line);border-radius:14px;padding:11px 12px 11px 15px}
.kpi:before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:#2a4a39}
.kpi.good:before{background:linear-gradient(180deg,#34e57c,#13a352)}.kpi.bad:before{background:linear-gradient(180deg,#ff7a85,#d63a49)}
.kpi small{color:var(--mut);display:block;font-size:10.5px;letter-spacing:.5px;text-transform:uppercase}
.kpi b{font-size:19px;font-weight:800;letter-spacing:.2px}
.kpi.hero{grid-column:1/-1;padding:16px 16px 14px 18px;border-radius:18px}
.kpi.hero b{font-size:34px;line-height:1.15;display:block;margin:3px 0 6px}
.kpi.hero.up{background:radial-gradient(500px 160px at 0% 0%,#14402a 0%,transparent 70%),linear-gradient(160deg,#0d2418,#08130d);border-color:#1f6f43}
.kpi.hero.up:before{background:linear-gradient(180deg,#5df5a2,#13a352);width:4px}
.kpi.hero.dn{background:radial-gradient(500px 160px at 0% 0%,#4a1a20 0%,transparent 70%),linear-gradient(160deg,#241012,#130a0b);border-color:#6b2a31}
.kpi.hero.dn:before{background:linear-gradient(180deg,#ff7a85,#d63a49);width:4px}
.hsub{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px;color:var(--mut)}
.hsub i{font-style:normal;color:var(--tx);font-weight:700}
canvas{width:100%;height:200px;background:linear-gradient(180deg,#0c1511,#09100c);border:1px solid var(--line);border-radius:14px;display:block}
.note{color:var(--mut);font-size:12px;margin:7px 2px}
.warn{background:linear-gradient(180deg,#3a2c12,#2c210d);border:1px solid #6b4a14;color:#ffd58a;border-radius:12px;padding:9px 12px;font-size:12px;margin:0 0 11px}
.ok{background:#12301f;border:1px solid #1f6f43;color:#9be7bb}
h3{margin:18px 2px 7px;font-size:14px;font-weight:700;letter-spacing:.2px}
.chip{display:inline-block;background:#101d16;border:1px solid var(--line);border-radius:99px;padding:2px 10px;font-size:11px;color:var(--mut);margin:2px 3px 0 0}
.tgbox{flex:1 1 100%;display:flex;flex-wrap:wrap;gap:10px;background:linear-gradient(160deg,#10200f,#0b150e);border:1px solid #2c5a22;border-radius:14px;padding:11px}
.tgbox>.tgh{flex:1 1 100%;font-weight:700;color:#d6f5a3;display:flex;align-items:center;gap:7px}
.lotplan{flex:1 1 100%;display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:12px;color:var(--mut)}
.lp{display:inline-flex;align-items:center;gap:5px;border-radius:9px;padding:3px 9px;font-weight:700;font-size:12px;border:1px solid}
.lp.t1{background:#2a2410;border-color:#6b5a14;color:#f5c542}.lp.t2{background:#2a1c10;border-color:#6b4214;color:#f59e42}.lp.rn{background:#10281a;border-color:#1f6f43;color:#5df5a2}

.avpill{display:inline-flex;align-items:center;gap:7px;background:#101d16;border:1px solid var(--line2);border-radius:999px;padding:3px 10px 3px 4px;color:var(--tx);font-size:12px;font-weight:700;cursor:pointer;margin-left:8px}
.avpill .av{width:26px;height:26px;border-radius:50%;background:linear-gradient(135deg,var(--ac),var(--ac2));color:#04120a;display:flex;align-items:center;justify-content:center;font-weight:800}
.dot{width:9px;height:9px;border-radius:50%;display:inline-block;background:#3a4a41}.dot.g{background:#2ee27d;box-shadow:0 0 6px #2ee27d88}.dot.y{background:#f5c542}.dot.r{background:#ff5a67}
.pstrip{display:flex;flex-wrap:wrap;gap:8px;align-items:center;flex:1 1 100%;font-size:12px;background:#0a120e;border:1px solid var(--line);border-radius:11px;padding:7px 10px}
.pstrip span.it{display:inline-flex;align-items:center;gap:5px}
.pov{position:fixed;inset:0;z-index:999;background:#050908f2;overflow:auto;-webkit-overflow-scrolling:touch}
.pov .pin{max-width:760px;margin:0 auto;padding:0 12px 90px}
.pov .ptop{position:sticky;top:0;z-index:2;background:#050908;display:flex;gap:8px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line);margin-bottom:10px}
.pov .ptop select{flex:1 1 auto;width:auto}
.pov .psave{position:fixed;left:0;right:0;bottom:0;padding:10px 12px;background:#050908ee;border-top:1px solid var(--line);z-index:3}
.pov .psave .btn{display:block;max-width:760px;margin:0 auto;width:100%}
.pov summary{font-weight:700;padding:12px 14px;cursor:pointer}
.pov .pb{padding:4px 14px 14px;display:flex;flex-direction:column;gap:9px}
.pov .eye{flex:0 0 auto}
.pov .row2{display:flex;gap:6px;align-items:center}
.pov label.f{margin:0;min-height:0;height:auto;flex:0 0 auto}
.pov .guide{white-space:pre-line;font-size:11.5px;color:var(--mut);line-height:1.5}

.lcard{background:linear-gradient(180deg,#0e1914d9,#0b130fd9);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);border:1px solid var(--line2);border-radius:16px;margin:0 0 12px;box-shadow:0 14px 28px -18px #000}
.lcard>summary{list-style:none;padding:10px 12px;cursor:pointer;display:flex;flex-wrap:wrap;gap:7px;align-items:center}
.lcard>summary::-webkit-details-marker{display:none}
.lbadge{font-size:11px;font-weight:800;border:1px solid var(--line2);border-radius:8px;padding:2px 8px;background:#0a120e;color:#d6f5a3}
.lltp{font-size:17px;font-weight:800;margin-left:auto;font-variant-numeric:tabular-nums}
.lchg{font-size:12px;font-weight:700}.lchg.up{color:#2ee27d}.lchg.dn{color:#ff5a67}
.lbody{padding:0 8px 10px}
.lctl{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:0 4px 8px;font-size:12px}
.lctl select{width:auto;padding:5px 7px;font-size:12px}
.lctl label{display:inline-flex;align-items:center;gap:4px;color:var(--mut)}
.lbox{height:340px;width:100%;position:relative;border-radius:12px;overflow:hidden}
.lbox canvas{position:absolute;inset:0;width:100%;height:100%}
.lstat{font-size:11.5px;color:var(--mut);padding:6px 4px 0;min-height:16px}
.lst-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#3a4a41;margin-right:5px}.lst-dot.on{background:#2ee27d;box-shadow:0 0 6px #2ee27d}

/* ===== THEME v2 — GREEN BULL neon-glass (ডিজাইন-মকআপ অনুযায়ী) ===== */
:root{--bg:#030a06;--card:#07110c;--line:#14392a;--line2:#1f6b43;--ac:#1fff72;--ac2:#10c955;--g:#2cff7d;--neon:#2cff7d}
body{background:radial-gradient(1100px 520px at 70% -180px,#0f4a28 0%,transparent 60%),radial-gradient(700px 360px at 0% 30%,#0a2c1b88 0%,transparent 70%),
 linear-gradient(115deg,transparent 62%,#1fff7210 62.2%,transparent 62.6%),linear-gradient(115deg,transparent 70%,#1fff7208 70.2%,transparent 70.5%),var(--bg);background-attachment:fixed}
header.top{flex-direction:row;flex-wrap:wrap;align-items:center;gap:8px 14px;padding:10px 14px;background:linear-gradient(180deg,#071a0fee,#040e08e6);border-bottom:1px solid #1fff7233}
header.top:after{background:linear-gradient(90deg,transparent,#1fff72cc,transparent)}
.brand{gap:10px;flex:0 0 auto}
.logo{width:50px;height:50px;border-radius:14px;background:radial-gradient(circle at 50% 35%,#0e3a20,#04100a);box-shadow:0 0 0 1px #1fff7255,0 0 22px #1fff7255}
.logo svg{width:38px;height:38px;filter:drop-shadow(0 0 6px #2cff7d)}
h1{font-size:19px;letter-spacing:.8px;text-transform:uppercase}
h1 span{background:none;color:#2cff7d;-webkit-text-fill-color:#2cff7d;text-shadow:0 0 14px #2cff7d77}
.tag{color:#3fe58a;font-size:10px;letter-spacing:.6px;text-transform:none;font-style:italic}
.sub1{font-size:12px;color:#d7efe0;line-height:1.1;margin-top:1px}
.tick{display:flex;gap:0;flex:1 1 320px;min-width:0;overflow-x:auto;scrollbar-width:none;border:1px solid #1fff7233;border-radius:16px;background:#050f09cc;order:3;width:100%}
.tick::-webkit-scrollbar{display:none}
.tk{flex:1 0 auto;padding:6px 14px;border-right:1px solid #14392a;min-width:108px}
.tk:last-child{border-right:0}
.tk small{display:block;font-size:10px;letter-spacing:.8px;color:#a9d3bd;text-transform:uppercase}
.tk b{font-size:14px;font-weight:700;white-space:nowrap}
.tk i{font-style:normal;font-size:11px;font-weight:700;margin-left:6px}
.tk i.up{color:#2cff7d}.tk i.dn{color:#ff5a67}
.tk u{text-decoration:none;font-size:8px;margin-left:5px;padding:1px 4px;border-radius:5px;border:1px solid #1f6b43;color:#7fe0a8}
#dinfo{order:4;width:100%}
.avpill{margin-left:auto;background:#06150d;border-color:#1fff7244;padding:4px 12px 4px 5px;order:2}
.avpill .av{width:30px;height:30px;background:linear-gradient(135deg,#1fff72,#0f9a49)}
.card{border:1px solid #1fff7226;border-radius:18px;background:linear-gradient(180deg,#08140eee,#050d09f2);box-shadow:0 0 0 1px #1fff720d inset,0 0 26px -12px #1fff7266,0 14px 28px -18px #000}
.card[open]{border-color:#1fff723d}
.card>summary{font-size:15px}
.h2{color:#3fe58a;letter-spacing:1.6px}
.btn{background:#07150e;border:1px solid #1f6b43;border-radius:12px}
.btn.p,.btn.g{background:linear-gradient(180deg,#27ff7c,#0fc653);border-color:#6bffa4;color:#02170a;font-weight:800;box-shadow:0 0 18px -2px #1fff7299}
.bar{background:#050f09f2;border-color:#1fff7233;box-shadow:0 0 26px -10px #1fff72aa}
select,input[type=text],input[type=number],input[type=password],input[type=date],input[type=time],input[type=tel],input[type=email],input[type=search],input[type=url],textarea{background:#050d09;border-color:#14392a}
nav{height:60px;border-color:#1fff7233;background:#040e08f2;box-shadow:0 0 28px -10px #1fff7288;overflow:visible}
nav button.on{background:linear-gradient(180deg,#1fff72,#0fc653);color:#02170a;box-shadow:0 0 16px #1fff7288}
nav button.home{flex:0 0 58px;height:58px;margin-top:-22px;border-radius:50%;background:radial-gradient(circle at 50% 35%,#0f3d22,#040e08);border:2px solid #2cff7d;color:#2cff7d;box-shadow:0 0 20px #2cff7d88,0 0 0 4px #040e08;padding:0}
nav button.home svg{width:34px;height:34px;fill:#2cff7d18;stroke-width:2.6;filter:drop-shadow(0 0 5px #2cff7d)}
nav button.home.on{background:radial-gradient(circle at 50% 35%,#16603a,#05140b);color:#2cff7d;box-shadow:0 0 28px #2cff7dcc,0 0 0 4px #040e08}
nav button.home span{display:none}
/* হোম/ড্যাশবোর্ড */
.sg{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;margin:0 0 12px}
.st{display:flex;align-items:center;gap:10px;padding:11px 12px;border-radius:16px;border:1px solid #1fff7233;background:linear-gradient(135deg,#0b2a18,#07140d);box-shadow:0 0 22px -12px #1fff7288}
.st .ic{font-size:26px;filter:drop-shadow(0 0 6px #0008)}
.st small{display:block;font-size:11px;color:#c3dccf}
.st b{font-size:19px;font-weight:800;display:block;line-height:1.15}
.st i{font-style:normal;font-size:11px;font-weight:700}
.st.p{background:linear-gradient(135deg,#1c1740,#0b0e24);border-color:#7a5cff55}
.st.y{background:linear-gradient(135deg,#33270a,#1a1405);border-color:#f5c54255}
.st.r{background:linear-gradient(135deg,#3a0f15,#1a070a);border-color:#ff5a6755}
.st.b{background:linear-gradient(135deg,#0c2437,#07111c);border-color:#4f9cff55}
.qa{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.qa button{background:#06140d;border:1px solid #1fff7233;border-radius:14px;color:#d7efe0;padding:12px 4px;font-size:11px;font-weight:600;display:flex;flex-direction:column;align-items:center;gap:5px;cursor:pointer}
.qa button span{font-size:22px;filter:drop-shadow(0 0 6px #2cff7d88)}
.rowl{display:flex;justify-content:space-between;gap:8px;padding:7px 2px;border-bottom:1px solid #14392a;font-size:13px}
.rowl:last-child{border:0}
.spark{width:100%;height:92px;display:block}
.hgrid{display:grid;grid-template-columns:1fr;gap:12px}
@media(min-width:900px){
  header.top{padding:10px 22px;flex-wrap:nowrap}
  .tick{order:0;width:auto}
  #dinfo{order:0;width:auto;max-width:260px}
  .avpill{margin-left:0}
  nav{position:fixed;left:14px;top:96px;bottom:14px;right:auto;width:206px;height:auto;flex-direction:column;justify-content:flex-start;gap:4px;padding:10px 8px;border-radius:20px;overflow:auto}
  nav button{flex:0 0 auto;flex-direction:row;justify-content:flex-start;gap:12px;font-size:13px;padding:11px 14px;letter-spacing:.2px;border-radius:12px}
  nav button svg{width:20px;height:20px}
  nav button.home{order:-1;flex:0 0 auto;width:auto;height:auto;margin:0;border-radius:12px;border:1px solid #1fff7244;box-shadow:none;background:transparent;padding:11px 14px;color:#6f857b}
  nav button.home span{display:inline}
  nav button.home svg{width:20px;height:20px;filter:none;fill:none;stroke-width:1.8}
  nav button.home.on{color:#02170a;background:linear-gradient(180deg,#1fff72,#0fc653);box-shadow:0 0 16px #1fff7288}
  main{margin-left:240px;max-width:1120px;padding:16px 22px 120px}
  .bar{left:240px;right:22px;bottom:14px;max-width:1076px}
  #prog{left:240px;bottom:62px}
  .sg{grid-template-columns:repeat(4,1fr)}
  .hgrid{grid-template-columns:1.6fr 1fr}
  .lbox{height:420px}
}
@media(max-width:380px){.qa{grid-template-columns:repeat(2,1fr)}}
/* মার্কেট স্ক্রিন + নেভ "More" */
.demo{display:inline-block;background:#ff8a3d22;border:1px solid #ff8a3d;color:#ffb27a;border-radius:99px;padding:1px 9px;font-size:10.5px;font-weight:800;letter-spacing:.4px;margin-left:8px}
.mhead{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:2px 0 10px;justify-content:space-between}
.seg{display:flex;gap:4px;overflow-x:auto;margin:0 0 10px;padding:3px;border:1px solid #1fff7226;border-radius:12px;background:#050d09}
.seg button{flex:1;white-space:nowrap;border:0;background:transparent;color:#9db7a9;padding:7px 10px;border-radius:9px;font-size:12px;font-weight:700}
.seg button.on{background:linear-gradient(180deg,#1fff72,#0fc653);color:#02170a}
.fl,.frow{padding:8px 10px}.frow{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 8px}
.frow label{font-size:11px;color:#9db7a9;display:flex;gap:5px;align-items:center}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}
.chipb{border:1px solid #1fff7233;background:#08140e;color:#c3dccf;border-radius:99px;padding:5px 12px;font-size:12px}
.chipb.on{background:#1fff7226;border-color:#2cff7d;color:#2cff7d}
.tbl{overflow-x:auto}.tbl table{width:100%;border-collapse:collapse;font-size:12.5px}
.tbl th{text-align:left;color:#9db7a9;font-weight:700;padding:8px 8px;border-bottom:1px solid #1fff7222;white-space:nowrap;cursor:pointer}
.tbl td{padding:7px 8px;border-bottom:1px solid #1fff720f;white-space:nowrap}.tbl td small{display:block;color:#6f857b;font-size:10px}
.tbl tr:hover td{background:#1fff720a}
.sig{display:inline-block;padding:2px 9px;border-radius:99px;font-size:11px;font-weight:800}
.sig.buy{background:#1fff7226;color:#2cff7d;border:1px solid #2cff7d}.sig.sell{background:#ff5a6726;color:#ff7480;border:1px solid #ff5a67}.sig.neutral,.sig.na{background:#ffffff12;color:#c3dccf;border:1px solid #ffffff33}
.up{color:#2cff7d}.dn{color:#ff6672}
.heat{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:6px}
.heat div{border:1px solid;border-radius:12px;padding:9px 8px;text-align:center}.heat b{display:block;font-size:12px}.heat i{font-style:normal;font-size:13px;font-weight:800}
.ins{margin:4px 0 8px 18px;padding:0;font-size:12.5px;color:#c3dccf}
.gi{display:grid;grid-template-columns:repeat(2,1fr);gap:9px}.gcard{padding:10px 12px;margin:0}.gcard small{display:block;color:#9db7a9;font-size:11px}.gcard b{font-size:17px;display:block}.gcard i{font-style:normal;font-size:12px;font-weight:700}
.news{padding:9px 0;border-bottom:1px solid #1fff7214}.news a{color:#e7fff0;text-decoration:none;font-size:13px}.news small{display:block;color:#6f857b;font-size:10.5px;margin-top:2px}
.diag{padding:10px 12px}.diag .dh{display:flex;justify-content:space-between;align-items:center}.diag ul{margin:6px 0 6px 16px;padding:0;font-size:12.5px;color:#c3dccf}.diag .dg{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.ltp{margin:2px 0 6px}.ltp b{font-size:22px}.ltp i{font-style:normal;margin-left:8px;font-weight:700}
.chat{max-height:46vh;overflow:auto;display:flex;flex-direction:column;gap:7px;margin-bottom:6px}.msg{padding:8px 11px;border-radius:12px;font-size:13px;white-space:pre-wrap;max-width:92%}
.msg.u{align-self:flex-end;background:#1fff7222;border:1px solid #1fff7255}.msg.a{align-self:flex-start;background:#0b1a12;border:1px solid #1fff721f}
.msp{width:90px;height:26px}
nav button.x{display:none}nav button.more{display:flex}
#more{position:fixed;inset:0;z-index:60;background:#000a;display:flex;align-items:flex-end}#more[hidden]{display:none}
#more .mbox{width:100%;background:#06120b;border-top:1px solid #2cff7d66;border-radius:20px 20px 0 0;padding:14px 12px 74px;display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
#more .mbox button{display:flex;flex-direction:column;align-items:center;gap:4px;padding:12px 4px;border:1px solid #1fff7233;border-radius:14px;background:#08140e;color:#c3dccf;font-size:12px}
#more .mbox svg{width:22px;height:22px;stroke:#2cff7d;fill:none;stroke-width:1.8}
@media(min-width:900px){nav button.x{display:flex}nav button.more{display:none}.gi{grid-template-columns:repeat(4,1fr)}}
.tbl th:not(:first-child){text-align:right}.tbl td:last-child{text-align:right}
/* ============================================================
   GREEN BULL 2050 — ডিজাইন সিস্টেম (টোকেন + শেল + কম্পোনেন্ট)
   সবার শেষে লোড হয়; আগের CSS-কে এখানে এককভাবে নিয়ন্ত্রণ করা হয়।
   ============================================================ */
:root{
  /* surfaces */ --bg:#030706;--s1:#07100c;--s2:#0b1812;--s3:#10231a;--glass:#08130dd9;
  /* brand */ --em:#19e56f;--em2:#0cb356;--neon:#39ff8a;--em-d:#0a5a30;
  /* edges */ --ln:#16372a;--ln2:#1f5a3d;--glow:#19e56f33;
  /* text */ --tx:#e9f5ee;--tx2:#a8c0b2;--mut:#6d8678;
  /* market */ --up:#2cf27c;--dn:#ff5b6b;--warn:#f4c03e;--info:#4aa3ff;--neu:#9fb3a8;
  --rad:12px;--mono:ui-monospace,"SF Mono","JetBrains Mono",Menlo,Consolas,monospace;
  --card:var(--s1);--line:var(--ln);--line2:var(--ln2);--ac:var(--em);--ac2:var(--em2);--g:var(--up);--r:var(--dn);--y:var(--warn);--b:var(--info)}
html,body{font-feature-settings:"tnum" 1,"lnum" 1}
body{background:
  radial-gradient(900px 480px at 88% -120px,#0d4527aa,transparent 62%),
  radial-gradient(640px 380px at -5% 45%,#0a2a1b77,transparent 70%),
  radial-gradient(#19e56f0c 1px,transparent 1.2px) 0 0/22px 22px,var(--bg);background-attachment:fixed}
/* ---------- হেডার ---------- */
header.top{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;padding:8px 12px;background:linear-gradient(180deg,#06130c,#040b07f2);border-bottom:1px solid var(--ln2);backdrop-filter:blur(14px)}
header.top:after{background:linear-gradient(90deg,transparent,var(--em),transparent);opacity:.7}
.brand{display:flex;align-items:center;gap:10px;flex:0 0 auto}
.logo{width:40px;height:40px;border-radius:11px;background:radial-gradient(circle at 50% 30%,#0d3a21,#030c07);box-shadow:0 0 0 1px var(--ln2),0 0 20px #19e56f40;color:var(--neon);display:flex;align-items:center;justify-content:center}
.logo svg{width:30px;height:30px;filter:drop-shadow(0 0 5px var(--neon))}
h1{font-size:17px;letter-spacing:1.4px;text-transform:uppercase;font-weight:800}
h1 span{color:var(--neon);-webkit-text-fill-color:var(--neon);background:none;text-shadow:0 0 12px #39ff8a66}
.sub1{font-size:10.5px;color:var(--tx2);letter-spacing:.6px;margin:0}
.ibtn{position:relative;width:38px;height:38px;display:inline-flex;align-items:center;justify-content:center;border-radius:10px;border:1px solid var(--ln);background:var(--s1);color:var(--tx2);padding:0}
.ibtn:hover{border-color:var(--em);color:var(--neon)}
.ibtn svg,.ic{width:19px;height:19px;stroke:currentColor;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;vertical-align:-4px}
.icw{display:inline-flex;margin:0 2px}.icw .ic{width:1.05em;height:1.05em;vertical-align:-.15em}
.ibtn b{position:absolute;top:-4px;right:-4px;background:var(--dn);color:#fff;font-size:10px;min-width:16px;height:16px;border-radius:8px;display:flex;align-items:center;justify-content:center;padding:0 4px}
.sdot{display:inline-block;width:8px;height:8px;border-radius:50%;margin:0 4px 0 1px;background:var(--neu)}.sdot.g{background:var(--up);box-shadow:0 0 7px var(--up)}.sdot.y{background:var(--warn)}.sdot.r{background:var(--dn);box-shadow:0 0 7px var(--dn)}
.hact{display:flex;align-items:center;gap:8px;margin-left:auto}
.avpill{margin:0;background:var(--s1);border:1px solid var(--ln);border-radius:12px;padding:3px 10px 3px 4px;display:flex;align-items:center;gap:8px;color:var(--tx)}
.avpill .av{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--em),#0a7a3c);color:#02150a;font-weight:800;display:flex;align-items:center;justify-content:center}
.tick{order:5;flex:1 1 100%;display:flex;overflow-x:auto;scrollbar-width:none;border:1px solid var(--ln);border-radius:10px;background:#040c08cc;min-width:0}
.tick::-webkit-scrollbar{display:none}
.tk{flex:1 0 auto;padding:5px 12px;border-right:1px solid var(--ln);min-width:104px}.tk:last-child{border:0}
.tk small{display:block;font-size:9.5px;letter-spacing:.9px;color:var(--mut);text-transform:uppercase}
.tk b{font:700 13.5px var(--mono);white-space:nowrap}
.tk i{font:700 11px var(--mono);margin-left:6px;font-style:normal}.tk i.up{color:var(--up)}.tk i.dn{color:var(--dn)}
.gsearch{position:relative;flex:1 1 220px;order:4;display:none}
.gsearch input{width:100%;padding:9px 12px 9px 36px;border-radius:10px;background:var(--s1);border:1px solid var(--ln);font-size:13px}
.gsi{position:absolute;left:11px;top:9px;color:var(--mut)}
#gsr{position:absolute;top:44px;left:0;right:0;background:#06120c;border:1px solid var(--ln2);border-radius:12px;z-index:70;box-shadow:0 18px 40px #000c;overflow:hidden}
#gsr button{display:flex;gap:10px;align-items:center;width:100%;border:0;background:transparent;color:var(--tx);text-align:left;padding:9px 12px;font-size:13px}
#gsr button:hover{background:#19e56f14}#gsr small{margin-left:auto;color:var(--mut)}
#dinfo{order:6;width:100%}#dinfo .pl{background:var(--s1);border-color:var(--ln)}
.ibtn.desk{display:none}.ibtn.mob{display:inline-flex}.brand .bt{min-width:0}
/* ---------- সাইডবার / ড্রয়ার / নিচের নেভ ---------- */
#side{display:none}
.ngrp{font-size:9.5px;letter-spacing:1.6px;text-transform:uppercase;color:var(--mut);margin:12px 12px 4px}
.ni{display:flex;align-items:center;gap:11px;width:100%;border:0;background:transparent;color:var(--tx2);padding:9px 12px;border-radius:9px;font-size:13px;text-align:left;position:relative;font-weight:500}
.ni:hover{background:#19e56f10;color:var(--tx)}
.ni.on{background:linear-gradient(90deg,#19e56f24,#19e56f05);color:var(--neon);font-weight:700}
.ni.on:before{content:"";position:absolute;left:0;top:7px;bottom:7px;width:3px;border-radius:2px;background:var(--neon);box-shadow:0 0 10px var(--neon)}
.ni .ic{width:18px;height:18px}
nav#bnav{display:flex;position:fixed;left:8px;right:8px;bottom:calc(8px + env(safe-area-inset-bottom));height:58px;background:#05110bf4;border:1px solid var(--ln2);border-radius:18px;z-index:40;backdrop-filter:blur(16px);box-shadow:0 -6px 30px #000a,0 0 26px -8px #19e56f66;padding:0 4px;overflow:visible}
#bnav button{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;border:0;background:transparent;color:var(--mut);font-size:10px;padding:0;border-radius:12px;box-shadow:none}
#bnav button.on{color:var(--neon);background:none}#bnav button.on .ic{filter:drop-shadow(0 0 5px var(--neon))}
#bnav .ic{width:21px;height:21px}
#bnav .bull{flex:0 0 62px;height:62px;margin-top:-24px;border-radius:50%;background:radial-gradient(circle at 50% 30%,#0f4426,#030c07);border:2px solid var(--neon);color:var(--neon);box-shadow:0 0 22px #39ff8a88,0 0 0 5px #030a06}
#bnav .bull svg{width:38px;height:38px;filter:drop-shadow(0 0 6px var(--neon))}
#drawer{position:fixed;inset:0;z-index:80}#drawer[hidden]{display:none}
#drawer .dbg{position:absolute;inset:0;background:#000b}
#drawer .dpn{position:absolute;left:0;top:0;bottom:0;width:min(300px,86vw);background:#04100a;border-right:1px solid var(--ln2);padding:10px 10px 90px;overflow:auto;animation:slin .22s ease-out}
@keyframes slin{from{transform:translateX(-100%)}to{transform:none}}
.dhead{display:flex;justify-content:space-between;align-items:center;padding:4px 6px 8px;color:var(--neon);letter-spacing:1.4px;text-transform:uppercase}
#bellpn{position:fixed;top:58px;right:10px;width:min(360px,94vw);max-height:70vh;overflow:auto;background:#05110b;border:1px solid var(--ln2);border-radius:14px;z-index:75;box-shadow:0 20px 50px #000d}#bellpn[hidden]{display:none}
.bph{display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border-bottom:1px solid var(--ln)}.lnk{background:none;border:0;color:var(--neon);font-size:12px}
.bpi{display:flex;gap:9px;padding:10px 12px;border-bottom:1px solid #16372a66}.bpi b{display:block;font-size:12.5px}.bpi small{display:block;color:var(--mut);font-size:11px}
/* ---------- পৃষ্ঠা কাঠামো ---------- */
main{padding:12px 10px 120px;max-width:none;margin:0 auto}
.ptitle{display:flex;align-items:flex-end;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:2px 0 12px}
.ptitle h2{margin:0;font-size:20px;letter-spacing:.4px;font-weight:800}.ptitle p{margin:2px 0 0;color:var(--mut);font-size:12px}
.h2{color:var(--em);letter-spacing:1.5px;font-size:10.5px}
.card{background:linear-gradient(180deg,#09160f,#050d09);border:1px solid var(--ln);border-radius:var(--rad);box-shadow:inset 0 1px 0 #ffffff06,0 12px 30px -20px #000;position:relative}
.card:before,.card:after{content:"";position:absolute;width:9px;height:9px;pointer-events:none;border:1px solid var(--em);opacity:.55}
.card:before{left:-1px;top:-1px;border-right:0;border-bottom:0;border-top-left-radius:var(--rad)}
.card:after{right:-1px;bottom:-1px;border-left:0;border-top:0;border-bottom-right-radius:var(--rad)}
.btn{border-radius:10px;border:1px solid var(--ln2);background:var(--s2);color:var(--tx);font-weight:600}
.btn:hover{border-color:var(--em)}
.btn.p,.btn.g{background:linear-gradient(180deg,#2bf47f,#0fc356);color:#021508;border-color:#7dffb0;box-shadow:0 0 18px -4px #19e56f99}
.btn.ghost{background:transparent}.btn.danger{border-color:#7a2630;color:#ff8d98}
input,select,textarea{background:#040c08;border:1px solid var(--ln);border-radius:9px;color:var(--tx)}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--em);box-shadow:0 0 0 3px #19e56f1f}
.num,.tbl td,.tk b,.st b{font-family:var(--mono)}
.up{color:var(--up)}.dn{color:var(--dn)}
.seg{border-radius:10px;background:#040c08;border-color:var(--ln)}.seg button.on{background:linear-gradient(180deg,#2bf47f,#0fc356)}
.st{border-radius:var(--rad);border-color:var(--ln2);background:linear-gradient(135deg,#0a2417,#06110b)}
.st b{font-size:18px}
.tbl th{font-size:10.5px;letter-spacing:.8px;text-transform:uppercase;color:var(--mut);background:#050e09}
.tbl td{border-color:#16372a55}
.pill-s{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--ln2);border-radius:99px;padding:2px 10px;font-size:11px;color:var(--tx2)}
.badge{display:inline-block;font-size:10px;font-weight:800;letter-spacing:.6px;border-radius:6px;padding:2px 7px;border:1px solid}
.badge.ok{color:var(--up);border-color:#2cf27c66;background:#2cf27c14}.badge.warn{color:var(--warn);border-color:#f4c03e66;background:#f4c03e14}.badge.bad{color:var(--dn);border-color:#ff5b6b66;background:#ff5b6b14}.badge.info{color:var(--info);border-color:#4aa3ff66;background:#4aa3ff14}.badge.off{color:var(--mut);border-color:var(--ln)}
.empty{padding:28px 12px;text-align:center;color:var(--mut)}.empty .ic{width:34px;height:34px;opacity:.6;display:block;margin:0 auto 8px}
.skel{height:14px;border-radius:6px;background:linear-gradient(90deg,#0c1f15,#13301f,#0c1f15);background-size:200% 100%;animation:sk 1.2s infinite}@keyframes sk{to{background-position:-200% 0}}
.tgl{position:relative;width:40px;height:22px;border-radius:99px;background:#0c1f15;border:1px solid var(--ln2);display:inline-block;vertical-align:middle;cursor:pointer;flex:0 0 auto}
.tgl:after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:var(--mut);transition:.15s}
.tgl.on{background:#19e56f33;border-color:var(--em)}.tgl.on:after{left:20px;background:var(--neon);box-shadow:0 0 8px var(--neon)}
.kv{display:grid;grid-template-columns:1fr auto;gap:6px 14px;font-size:13px}.kv span:nth-child(odd){color:var(--tx2)}.kv span:nth-child(even){font-family:var(--mono);text-align:right}
.grid2{display:grid;grid-template-columns:1fr;gap:12px}.grid3{display:grid;grid-template-columns:1fr;gap:12px}
.bar{left:8px;right:8px;bottom:calc(74px + env(safe-area-inset-bottom));background:#05110bf4;border-color:var(--ln2)}
#prog{bottom:122px}
/* ---------- ডেস্কটপ ---------- */
@media(min-width:900px){
  header.top{flex-wrap:nowrap;padding:8px 18px;gap:14px;height:62px}
  .tick{order:0;flex:1 1 360px;max-width:640px}.gsearch{display:block;order:0;flex:0 1 260px}.hact{margin-left:0}
  #dinfo{display:none}.ibtn.mob{display:none}.ibtn.desk{display:inline-flex}.sub1{display:block}
  #side{display:block;position:fixed;left:12px;top:74px;bottom:12px;width:224px;overflow:auto;padding:6px 8px 20px;background:linear-gradient(180deg,#06120b,#040b07);border:1px solid var(--ln);border-radius:16px;z-index:20}
  nav#bnav{display:none}
  main{margin-left:252px;padding:16px 22px 110px}
  .bar{left:252px;right:22px;bottom:14px;max-width:none}#prog{left:252px;bottom:62px}
  .grid2{grid-template-columns:1fr 1fr}.grid3{grid-template-columns:repeat(3,1fr)}
  .sg{grid-template-columns:repeat(4,1fr)}.hgrid{grid-template-columns:1.7fr 1fr}
}
@media(min-width:1500px){.grid4{grid-template-columns:repeat(4,1fr)}}

/* ---------- পেজ-নির্দিষ্ট ---------- */
.setwrap{display:grid;grid-template-columns:1fr;gap:12px}.setnav{display:flex;gap:6px;overflow-x:auto;padding-bottom:4px}.setnav .ni{width:auto;flex:0 0 auto;white-space:nowrap;border:1px solid var(--ln)}
.setpane>*{margin-bottom:12px}.srow{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:9px 0;border-bottom:1px solid #16372a55}.srow:last-child{border:0}.srow small{display:block;color:var(--mut);font-size:11px;max-width:420px}.srow select,.srow input{width:auto;min-width:130px}
@media(min-width:900px){.setwrap{grid-template-columns:210px 1fr}.setnav{flex-direction:column;overflow:visible;position:sticky;top:84px;align-self:start}.setnav .ni{width:100%}}
.prof-hero{display:flex;gap:16px;align-items:center;padding:16px;margin-bottom:12px}.bigav{width:72px;height:72px;border-radius:18px;background:linear-gradient(135deg,var(--em),#0a7a3c);color:#02150a;font-size:32px;font-weight:800;display:flex;align-items:center;justify-content:center;box-shadow:0 0 28px #19e56f55;flex:0 0 auto}
.prof-hero h3{margin:0;font-size:20px}.prof-hero small{color:var(--mut)}
.shead{display:grid;grid-template-columns:1fr;gap:14px;padding:14px;margin-bottom:12px;align-items:center}
@media(min-width:900px){.shead{grid-template-columns:1.2fr auto 1fr}}
.sig-big{display:flex;flex-direction:column;align-items:flex-start;gap:4px}.sig-big .sig{font-size:15px;padding:5px 18px}
.rbar{height:6px;border-radius:3px;background:linear-gradient(90deg,#ff5b6b55,#f4c03e55,#2cf27c55);position:relative;margin:8px 0 4px}.rbar i{position:absolute;top:-4px;width:3px;height:14px;background:var(--neon);box-shadow:0 0 8px var(--neon);border-radius:2px}
.rlab{display:flex;justify-content:space-between;font:11px var(--mono);color:var(--tx2)}
.bar2{display:grid;grid-template-columns:90px 1fr 70px;gap:8px;align-items:center;padding:4px 0;font-size:12.5px}.bar2 .bt{height:8px;background:#0c1f15;border-radius:4px;overflow:hidden}.bar2 .bt i{display:block;height:100%;background:linear-gradient(90deg,var(--em2),var(--neon));border-radius:4px}.bar2 .bt i.neg{background:linear-gradient(90deg,#a02030,var(--dn))}.bar2 b{text-align:right;font:12px var(--mono)}
.f{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--tx2);margin:0 0 8px}
.guide{font-size:11.5px;color:var(--mut)}
/* থিম/ঘনত্ব */
:root[data-theme=cyan]{--em:#22d3ee;--em2:#0891b2;--neon:#67e8f9;--ln2:#155e75}
:root[data-theme=amber]{--em:#f4c03e;--em2:#d99a06;--neon:#ffd76a;--ln2:#6b4e0e}
:root[data-density=compact] main{padding-top:6px}:root[data-density=compact] .tbl td{padding:4px 8px}:root[data-density=compact] .card{margin-bottom:8px}
/* ---------- সংশোধন ---------- */
.ibtn b[hidden]{display:none}
.ptitle .frow select{width:auto;min-width:150px}.ptitle .frow{flex-wrap:wrap}
.ni{padding:7px 12px}.ngrp{margin:9px 12px 3px}
@media(max-width:899px){
  .avpill .nm{display:none}.avpill{padding:3px}.sub1{display:none}h1{font-size:15px}.logo{width:34px;height:34px}.logo svg{width:26px;height:26px}
  header.top{flex-wrap:wrap}.brand{flex:1 1 auto}.hact{margin-left:0}
  #dinfo{display:none}
  .ptitle h2{font-size:18px}
}
/* ড্যাশবোর্ড */
.dgrid{display:grid;grid-template-columns:1fr;gap:12px}
@media(min-width:900px){.dgrid{grid-template-columns:repeat(12,1fr)}.dgrid>.c4{grid-column:span 4}.dgrid>.c5{grid-column:span 5}.dgrid>.c6{grid-column:span 6}.dgrid>.c7{grid-column:span 7}.dgrid>.c8{grid-column:span 8}.dgrid>.c12{grid-column:span 12}}
.idx{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}@media(min-width:900px){.idx{grid-template-columns:repeat(4,1fr)}}
.icard{padding:10px 12px;margin:0}.icard small{display:block;color:var(--mut);font-size:10.5px;letter-spacing:.9px;text-transform:uppercase}.icard b{font:700 18px var(--mono);display:block}.icard i{font:700 12px var(--mono);font-style:normal}.icard canvas{width:100%;height:30px;display:block;margin-top:4px}
.list2 .rowl{cursor:pointer}.list2 .rowl:hover{background:#19e56f0d}
.aibox{padding:12px 14px;border-color:#39ff8a55;background:linear-gradient(135deg,#0a2a18,#06110b)}.aibox ul{margin:6px 0 0 16px;padding:0;font-size:13px;color:var(--tx2)}
.ev{display:flex;gap:10px;align-items:flex-start;padding:7px 0;border-bottom:1px solid #16372a55;font-size:12.5px}.ev:last-child{border:0}.ev small{display:block;color:var(--mut);font-size:11px}
/* ---------- পুরনো পেজের নতুন হেডার ---------- */
.pghead{display:flex;align-items:center;gap:12px;margin:2px 0 12px;padding:2px 2px 12px;border-bottom:1px solid var(--ln)}
.pghead[hidden]{display:none}
.pghead .pgic{width:42px;height:42px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:linear-gradient(135deg,#0d3a21,#06150d);border:1px solid var(--ln2);color:var(--neon);box-shadow:0 0 18px -6px var(--em)}
.pghead .pgic svg{width:22px;height:22px;stroke:currentColor;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.pghead h2{margin:0;font-size:20px;letter-spacing:.3px}.pghead p{margin:2px 0 0;font-size:12px;color:var(--mut)}
@media(max-width:600px){.pghead h2{font-size:17px}.pghead p{font-size:11px}}
#t-res>.note:first-child{display:flex;align-items:center;justify-content:center;min-height:46vh;border:1px dashed var(--ln2);border-radius:16px;background:radial-gradient(400px 200px at 50% 40%,#0d3a2133,transparent),var(--s1);color:var(--tx2);font-size:14px;text-align:center;padding:24px}
.rtabs{position:sticky;top:0;z-index:5;background:#030706f2;backdrop-filter:blur(8px);margin:0 0 12px}
.rtabs button{display:flex;align-items:center;justify-content:center;gap:6px}.rtabs svg{width:15px;height:15px;stroke:currentColor;fill:none;stroke-width:1.8}
.rpanel[hidden]{display:none}
@media(max-width:600px){.rtabs button span{display:none}.rtabs button.on span{display:inline}}
@media(min-width:900px){.kpis{grid-template-columns:repeat(4,1fr)!important}.kpis>:first-child{grid-column:1/-1}}
/* ---------- Paper workstation ---------- */
.simban{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:8px 12px;border:1px solid #f4c03e55;background:#f4c03e12;border-radius:12px;margin:0 0 10px;font-size:12px;color:var(--tx2)}
.simban b{color:var(--warn);letter-spacing:1px}.simban svg{width:16px;height:16px;stroke:var(--warn);fill:none;stroke-width:1.8}
.warnb{padding:8px 12px;border:1px solid #ff8a3d55;background:#ff8a3d10;border-radius:12px;margin:0 0 10px;font-size:12px}
.kpirow{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:0 0 12px}
.kpi{padding:10px 12px;border:1px solid var(--ln);border-radius:12px;background:var(--s1)}.kpi small{display:block;font-size:10.5px;color:var(--mut);letter-spacing:.6px;text-transform:uppercase}.kpi b{font:700 17px var(--mono)}
.pmgrid{display:grid;grid-template-columns:1fr;gap:12px}
.tick2{padding:12px}.tick2 .two{display:grid;grid-template-columns:1fr 1fr;gap:8px}.tick2 .tgt{font-size:11.5px;color:var(--tx2);margin:2px 0 8px;min-height:15px}
.bs{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin:0 0 10px}.bs button{padding:10px;border-radius:10px;border:1px solid var(--ln2);background:var(--s2);color:var(--tx2);font-weight:800;letter-spacing:1px}
.bs button.buy.on{background:#19e56f22;border-color:var(--up);color:var(--up)}.bs button.sell.on{background:#ff5b6b22;border-color:var(--dn);color:var(--dn)}
.btn.full{width:100%;padding:12px}.btn.p.sell{background:linear-gradient(180deg,#ff6b79,#d63a4b);border-color:#ff9aa4;color:#fff;box-shadow:0 0 18px -4px #ff5b6b99}
.mini{width:62px;padding:4px 6px;font-size:12px;margin-right:4px}.btn.sm{padding:4px 10px;font-size:12px}
.st-filled{color:var(--up)}.st-open{color:var(--warn)}.st-cancelled,.st-rejected{color:var(--mut)}
.jr{padding:10px 12px}.jh{display:flex;gap:10px;align-items:baseline;margin:0 0 6px}.jh small{margin-left:auto;color:var(--mut)}
.empty{display:flex;flex-direction:column;gap:4px;align-items:center;text-align:center;padding:26px 14px;border:1px dashed var(--ln2);border-radius:14px;color:var(--tx2)}.empty span{font-size:12px;color:var(--mut)}
@media(min-width:900px){.kpirow{grid-template-columns:repeat(6,1fr)}.pmgrid{grid-template-columns:330px 1fr}}
.tick2 input,.tick2 select,.frow input,.frow select{min-height:40px}
.chk{display:flex;gap:10px;align-items:center;padding:9px 12px;border:1px solid var(--ln);border-radius:12px;margin:0 0 7px;background:var(--s1)}.chk b{display:block;font-size:13px}.chk small{color:var(--mut);font-size:11px}.chk em{margin-left:auto;font:700 14px var(--mono);font-style:normal}
.chk svg{width:20px;height:20px;fill:none;stroke-width:1.8}.chk.ok svg{stroke:var(--up)}.chk.bad{border-color:#ff5b6b55}.chk.bad svg{stroke:var(--dn)}.chk.bad em{color:var(--dn)}
.prov{display:flex;align-items:center;gap:10px;padding:11px 14px}.prov small{display:block;color:var(--mut);font-size:11.5px;margin-top:2px}.prov .badge{margin-left:auto}
.badge.g{background:#19e56f22;color:var(--up);border:1px solid var(--up)}.badge.r{background:#ff5b6b22;color:var(--dn);border:1px solid var(--dn)}.badge.y{background:#f4c03e22;color:var(--warn);border:1px solid var(--warn)}.badge.n{background:#ffffff10;color:var(--tx2);border:1px solid var(--ln2)}
.bar2{height:6px;border-radius:3px;background:#ffffff12}.bar2 i{display:block;height:100%;border-radius:3px;background:linear-gradient(90deg,var(--em2),var(--neon))}
.logbox{max-height:300px;overflow:auto;padding:12px;border:1px solid var(--ln);border-radius:12px;background:#02070a;font:11.5px/1.5 var(--mono);white-space:pre-wrap;color:var(--tx2)}
/* ============ গ্রাফিক্স + মসৃণতা (ডেমো-ডিজাইনের আর্ট) ============ */
/* লোগো */
.logo{width:48px;height:48px;border-radius:12px;background:#02100a var(--art-logo) center/cover no-repeat;box-shadow:0 0 0 1px var(--ln2),0 0 22px #19e56f55}
.logo svg{display:none}
/* হেডার হিরো (দুই ষাঁড়) — চওড়া স্ক্রিনে ব্র্যান্ডের পাশে ইন-ফ্লো */
.tagl{display:none}
@media(min-width:1180px){
  .tagl{display:flex;align-items:center;flex:0 0 auto;height:62px;margin:-6px 0 -6px 0}
  .tagl::before{content:"";width:240px;height:62px;background:var(--art-hero) center/cover no-repeat;mix-blend-mode:screen;
    -webkit-mask-image:linear-gradient(90deg,transparent,#000 24%,#000 76%,transparent);mask-image:linear-gradient(90deg,transparent,#000 24%,#000 76%,transparent)}
  .tagl b,.tagl small{display:none}
}
@media(min-width:1580px){.tagl b,.tagl small{display:block}.tagl>*{margin-left:0}.tagl b{font-size:15px;white-space:nowrap}.tagl em{font-style:normal;color:var(--neon)}.tagl small{color:var(--mut);font-size:11px}
  .tagl{gap:8px}.tagl b+small{margin-left:-8px}}
/* অ্যাম্বিয়েন্ট নিয়ন রেখা (ডেমোর কোণার আলো) — fixed নয়, তাই মোবাইলে লেগ নেই */
body{background-attachment:scroll}
main{position:relative}
main::before{content:"";position:absolute;right:0;top:0;width:340px;height:300px;pointer-events:none;opacity:.55;z-index:0;
  background:linear-gradient(115deg,transparent 44%,#19e56f55 49%,transparent 52%),linear-gradient(115deg,transparent 56%,#19e56f33 60%,transparent 63%),linear-gradient(115deg,transparent 66%,#39ff8a44 69%,transparent 71%)}
main>*{position:relative;z-index:1}
/* KPI কার্ড: বড় রঙিন আইকন-টাইল */
.st{padding:14px 16px;gap:14px;position:relative;overflow:hidden}
.st .ic{width:54px;height:54px;border-radius:14px;display:flex;align-items:center;justify-content:center;flex:0 0 auto;
  background:radial-gradient(circle at 30% 25%,#1f7a47,#0a2a19);box-shadow:inset 0 0 0 1px #39ff8a55,0 0 20px -4px #19e56f88;color:#7dffb0}
.st .ic svg{width:30px;height:30px;stroke-width:1.5;filter:drop-shadow(0 0 5px currentColor)}
.st.p .ic{background:radial-gradient(circle at 30% 25%,#5b3fc4,#1b1240);box-shadow:inset 0 0 0 1px #8f7bff66,0 0 20px -4px #7a5cff99;color:#c3b6ff}
.st.y .ic{background:radial-gradient(circle at 30% 25%,#a8780c,#3a2905);box-shadow:inset 0 0 0 1px #f4c03e66,0 0 20px -4px #f4c03e88;color:#ffe08a}
.st.r .ic{background:radial-gradient(circle at 30% 25%,#a8283a,#3a0d14);box-shadow:inset 0 0 0 1px #ff5b6b66,0 0 20px -4px #ff5b6b88;color:#ffa3ad}
.st small{font-size:12px;color:var(--tx2)}.st b{font-size:24px;letter-spacing:.2px}
.st:after{content:"";position:absolute;right:-30px;top:-30px;width:120px;height:120px;border-radius:50%;background:radial-gradient(circle,#19e56f1f,transparent 70%);pointer-events:none}
/* AI অ্যাসিস্ট্যান্ট */
.airow{display:flex;gap:14px;align-items:center}
.aiart{flex:0 0 120px;height:120px;border-radius:16px;background:var(--art-robot) center/cover no-repeat;box-shadow:0 0 0 1px #39ff8a44,0 0 26px -6px #39ff8a99}
.aitx{flex:1;min-width:0}
.aibar{display:flex;gap:8px;margin-top:10px;padding:4px 4px 4px 14px;border:1px solid #39ff8a66;border-radius:99px;background:#02100a;box-shadow:0 0 18px -6px #19e56f99}
.aibar input{flex:1;background:transparent;border:0;outline:0;color:var(--tx);min-width:0;min-height:36px}
.aibar button{width:40px;height:40px;border-radius:50%;border:0;background:linear-gradient(180deg,#2bf47f,#0fc356);color:#021508;display:flex;align-items:center;justify-content:center}
.aibar button svg{width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:2}
@media(max-width:560px){.aiart{flex-basis:76px;height:76px}}
/* সাইডবার ফুটার কার্ড */
.pro{margin:14px 6px 4px;padding:12px;border:1px solid #f4c03e55;border-radius:14px;background:linear-gradient(160deg,#2a2208,#0a0904);display:flex;flex-direction:column;gap:6px}
.pro b{color:#ffd566;font-size:13px}.pro b svg{width:15px;height:15px;stroke:currentColor;fill:none;vertical-align:-2px}.pro span{font-size:11px;color:var(--tx2)}
/* হিটম্যাপ টাইল: বড়, ডেমোর মতো */
.heat{grid-template-columns:repeat(2,1fr)!important;gap:8px}
.heat div{padding:12px 12px;text-align:left;border-radius:14px}.heat b{font-size:14px}.heat i{font-size:16px;display:block;margin-top:2px}
@media(min-width:900px){.dgrid .heat{grid-template-columns:repeat(3,1fr)!important}.dgrid .heat div{padding:9px 10px}.dgrid .heat b{font-size:12.5px}.dgrid .heat i{font-size:14px}}
/* চার্ট বক্স */
.lbox{height:380px!important}
@media(max-width:600px){.lbox{height:300px!important}}
/* মসৃণতা: পেজ ট্রানজিশন, ভারী ইফেক্ট ছাঁটাই */
main>section:not([hidden]){animation:pgIn .28s cubic-bezier(.2,.7,.2,1)}
@keyframes pgIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.skel{background:linear-gradient(90deg,#0b1812 25%,#12261b 37%,#0b1812 63%);background-size:400% 100%;animation:shim 1.3s ease infinite;border-radius:10px}
@keyframes shim{0%{background-position:100% 50%}100%{background-position:0 50%}}
.card,.st,.lcard,.kpi{transition:border-color .18s,box-shadow .18s,transform .18s}
@media(hover:hover){.card:hover,.st:hover{border-color:var(--ln2)}}
button,.btn,.chipb,nav button,.ni{transition:background-color .15s,border-color .15s,color .15s,transform .1s}
button:active{transform:scale(.97)}
@media(max-width:899px){.lcard,.card,header.top,.tick{backdrop-filter:none!important;-webkit-backdrop-filter:none!important}
  .st:after{display:none}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
html{scroll-behavior:smooth;-webkit-tap-highlight-color:transparent}
@media(max-width:600px){.st{padding:11px 12px;gap:10px}.st .ic{width:42px;height:42px;border-radius:12px}.st .ic svg{width:23px;height:23px}.st b{font-size:19px}.st small{font-size:11px}.st>div{min-width:0}}
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><symbol id="bull" viewBox="0 0 64 64"><path d="M5 7c0 14 8 23 19 25M59 7c0 14-8 23-19 25" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/><path d="M24 32l-4 9 6 14h12l6-14-4-9c-5-3-11-3-16 0z" fill="currentColor" fill-opacity=".14" stroke="currentColor" stroke-width="2.6" stroke-linejoin="round"/><path d="M25 39l5 2M39 39l-5 2M28 50q4 3 8 0" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></symbol></svg>
<header class="top">
  <button class="ibtn mob" id="menubtn" aria-label="Menu"></button>
  <div class="brand"><div class="logo"><svg viewBox="0 0 64 64"><use href="#bull"/></svg></div><div class="bt"><h1>Green <span>Bull</span></h1><div class="sub1">The Quant Analysis Lab</div></div></div>
  <div class="tagl"><b>Trade Smarter. <em>Not Harder.</em></b><small>AI-Powered Quant Platform</small></div>
  <div class="tick" id="tick"><div class="tk"><small>মার্কেট</small><b>লোড হচ্ছে…</b></div></div>
  <div class="gsearch"><span class="gsi"></span><input id="gs" type="search" placeholder="স্টক বা পেজ খুঁজুন  ( / )" autocomplete="off"><div id="gsr" hidden></div></div>
  <div class="hact"><button class="ibtn" id="bellbtn" aria-label="Alerts"><b id="bellc" hidden>0</b></button><button class="ibtn desk" id="fsbtn" aria-label="Fullscreen"></button>
  <button class="avpill" id="avatar" title="প্রোফাইল"><span class="av">?</span><span class="nm">প্রোফাইল</span><span class="dot"></span></button></div>
  <div id="dinfo"><span class="pl">লোড হচ্ছে…</span></div>
</header>
<aside id="side"></aside>
<nav id="bnav"></nav>
<div id="drawer" hidden><div class="dbg"></div><div class="dpn"></div></div>
<div id="bellpn" hidden></div>
<main>
  <div id="pghead" class="pghead" hidden></div>
  <section id="t-home"></section>
  <section id="t-build" hidden></section>
  <section id="t-res" hidden><div class="note">এখনও কোনো রান হয়নি। নিচে ▶ Run চাপুন।</div></section>
  <section id="t-tune" hidden></section>
  <section id="t-ai" hidden></section>
  <section id="t-paper" hidden></section>
  <section id="t-pre" hidden></section>
  <section id="t-data" hidden></section>
  <section id="t-scan" hidden></section>
  <section id="t-mchart" hidden></section>
  <section id="t-intel" hidden></section>
  <section id="t-fund" hidden></section>
  <section id="t-pf" hidden></section>
  <section id="t-sai" hidden></section>
  <section id="t-stock" hidden></section>
  <section id="t-pfa" hidden></section>
  <section id="t-alerts" hidden></section>
  <section id="t-profile" hidden></section>
  <section id="t-settings" hidden></section>
</main>
<div class="bar"><button class="btn p" id="run">▶ Run</button><div id="status">প্রস্তুত</div></div>
<div id="prog"></div>

<script>
"use strict";
let META = null, S = null, SW = [], LAST = null, TUNE = {a: {i: 0, from: 5, to: 30, step: 5}, b: {i: -1, from: 0, to: 0, step: 1}, min: 20, sort: 'net'};
const $ = (s, r) => (r || document).querySelector(s);
const MATYPES = [['ema','EMA'],['sma','SMA'],['wma','WMA'],['rma','RMA'],['hma','HMA']];
let TFS = [[0,'চার্ট TF'],[5,'5m'],[10,'10m'],[15,'15m'],[30,'30m'],[60,'60m']];
let CTFS = TFS.slice(1);
function setBase(b) { const L = [1,3,5,6,9,10,12,15,18,21,30,45,60].filter(x => x % b === 0 && x >= b); TFS = [[0,'চার্ট TF']].concat(L.map(x => [x, x + 'm'])); CTFS = TFS.slice(1); }
const PSRC = [['close','Close'],['open','Open'],['high','High'],['low','Low'],['hl2','HL2'],['hlc3','HLC3'],['ohlc4','OHLC4']];
const OFFS = (() => { const a = []; for (let k = -5; k <= 15; k++) a.push([k, k < 0 ? 'ITM ' + (-k) : k === 0 ? 'ATM' : 'OTM ' + k]); return a; })();

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === 'class') e.className = v;
    else if (k === 'value') e.value = v;
    else if (k === 'checked') e.checked = !!v;
    else if (k === 'on') for (const [ev, fn] of Object.entries(v)) e.addEventListener(ev, fn);
    else if (k === 'html') e.innerHTML = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(9)) { if (kid == null || kid === false) continue; e.append(kid.nodeType ? kid : document.createTextNode(String(kid))); }
  return e;
}
function getp(p) { return p.split('.').reduce((o, k) => o[k], S); }
function setp(p, v) { const ks = p.split('.'); let o = S; for (let i = 0; i < ks.length - 1; i++) o = o[ks[i]]; o[ks[ks.length - 1]] = v; persist(); }
function persist() { try { localStorage.setItem('ab_S2', JSON.stringify(S)); } catch (e) {} }
function merge(def, inc) {
  if (inc == null) return JSON.parse(JSON.stringify(def));
  if (Array.isArray(def) || typeof def !== 'object') return inc;
  const out = JSON.parse(JSON.stringify(def));
  for (const k of Object.keys(inc)) out[k] = (k in def && def[k] && typeof def[k] === 'object' && !Array.isArray(def[k])) ? merge(def[k], inc[k]) : inc[k];
  return out;
}
function fixSettings(inp) {
  const d = META.defaults, s = {general: merge(d.general, (inp || {}).general), ind: merge(d.ind, (inp || {}).ind), cases: []};
  for (const c of ((inp || {}).cases || d.cases)) {
    const m = merge(META.case, Object.assign({}, c, {entry: undefined, exit: undefined}));
    m.entry = (c.entry || META.case.entry).map(x => merge(META.slot, x));
    m.exit = (c.exit || META.case.exit).map(x => merge(META.slot, x));
    s.cases.push(m);
  }
  return s;
}

/* ---------- ফিল্ড বিল্ডার ---------- */
function selCtl(path, opts, cb, numeric) {
  const s = h('select');
  for (const [v, t] of opts) s.append(h('option', {value: v}, t));
  s.value = String(getp(path));
  s.addEventListener('change', () => { setp(path, numeric ? parseFloat(s.value) : s.value); cb && cb(); });
  return s;
}
function numCtl(path, label, step, noreg) {
  const i = h('input', {type: 'number', step: step || 'any', inputmode: 'decimal', value: getp(path)});
  i.addEventListener('change', () => { const x = parseFloat(i.value); setp(path, isNaN(x) ? 0 : x); });
  if (!noreg) SW.push({path, label});
  return i;
}
function txtCtl(path, ph) {
  const i = h('input', {type: 'text', value: getp(path), placeholder: ph || ''});
  i.addEventListener('change', () => setp(path, i.value.trim()));
  return i;
}
function chkCtl(path, cb) {
  const i = h('input', {type: 'checkbox', checked: !!getp(path)});
  i.addEventListener('change', () => { setp(path, i.checked); cb && cb(); });
  return i;
}
const F = (label, ctl) => h('label', {class: 'f'}, h('span', {}, label), ctl);
const FC = (label, ctl) => h('label', {class: 'f chk'}, ctl, h('span', {style: 'font-size:13px;color:var(--tx)'}, label));


/* ---------- Green Bull আইকন সেট (লাইন-আইকন, ২৪ গ্রিড) + ইমোজি→আইকন রূপান্তর ---------- */
const ICO = {
  home: 'M4 11l8-7 8 7M6 10v10h12V10M10 20v-6h4v6',
  scan: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-5-5M8 11h6M11 8v6',
  stock: 'M4 20h16M6 20V10M11 20V5M16 20v-7M21 20V8',
  chart: 'M4 4v16h16M7 15l4-5 3 3 5-7',
  globe: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18',
  ai: 'M12 3l1.8 4.6L18.5 9l-4.7 1.4L12 15l-1.8-4.6L5.5 9l4.7-1.4zM18 15l.9 2.1L21 18l-2.1.9L18 21l-.9-2.1L15 18l2.1-.9z',
  fund: 'M5 3h14v18H5zM9 8h6M9 12h6M9 16h3',
  wallet: 'M3 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 7l2-3h12M16 14h2',
  analytics: 'M12 12m-8 0a8 8 0 1 0 16 0 8 8 0 1 0-16 0M12 12V4M12 12l6 5',
  build: 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4',
  flask: 'M9 3h6M10 3v6L5 19a1.5 1.5 0 0 0 1.4 2h11.2a1.5 1.5 0 0 0 1.4-2l-5-10V3M8 15h8',
  tune: 'M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zM12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1',
  paper: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5',
  library: 'M6 3h12v18l-6-4-6 4z',
  data: 'M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4',
  user: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-4 3.6-6 8-6s8 2 8 6',
  gear: 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM21 21l-5-5',
  expand: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
  menu: 'M4 7h16M4 12h16M4 17h16',
  close: 'M6 6l12 12M18 6L6 18',
  bolt: 'M13 2L4 14h7l-1 8 9-12h-7z',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  warn: 'M12 3l10 18H2zM12 10v5M12 18v.5',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  checkc: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.5l3 3 5-6',
  xc: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9 9l6 6M15 9l-6 6',
  stop: 'M8 3h8l5 5v8l-5 5H8l-5-5V8zM9 9l6 6M15 9l-6 6',
  plus: 'M12 5v14M5 12h14',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6',
  save: 'M5 3h12l3 3v15H5zM8 3v6h8V3M8 21v-7h8v7',
  refresh: 'M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2',
  calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  target: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2z',
  flame: 'M12 3c1 4 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-4-1-6 1-10z',
  bulb: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 3h6c0-1 0-2 1-3a6 6 0 0 0-4-10z',
  folder: 'M3 6h6l2 2h10v11H3z',
  lock: 'M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4M12 15v2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
  download: 'M12 4v11M7 11l5 5 5-5M4 20h16',
  upload: 'M12 16V5M7 9l5-5 5 5M4 20h16',
  send: 'M21 3L3 11l7 3 3 7zM10 14l4-4',
  chat: 'M4 5h16v11H9l-5 4z',
  news: 'M4 4h13v16H6a2 2 0 0 1-2-2zM17 8h3v10a2 2 0 0 1-2 2M8 8h5M8 12h5M8 16h3',
  coin: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2 0 0 1 5 0c0 2-5 1.5-5 4a2.5 2 0 0 0 5 0M12 7v10',
  building: 'M4 21V6l8-3 8 3v15M9 21v-5h6v5M8 9h2M14 9h2M8 13h2M14 13h2',
  pin: 'M9 3h6l-1 6 3 3H7l3-3zM12 12v9',
  star: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z',
  trophy: 'M7 4h10v5a5 5 0 0 1-10 0zM7 6H4v2a3 3 0 0 0 3 3M17 6h3v2a3 3 0 0 1-3 3M12 14v4M8 21h8M10 18h4',
  scale: 'M12 3v18M6 21h12M5 7h14M5 7l-3 7a3 3 0 0 0 6 0zM19 7l-3 7a3 3 0 0 0 6 0z',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19',
  plug: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4',
  ruler: 'M3 17L17 3l4 4L7 21zM8 10l2 2M11 7l2 2M5 13l2 2',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  dots: 'M5 12h.01M12 12h.01M19 12h.01',
  pulse: 'M3 12h4l2-6 4 12 2-6h6',
  bull: null
};
const ic = (n, s) => { const p = ICO[n]; return p ? '<svg class="ic" viewBox="0 0 24 24"' + (s ? ' width="' + s + '" height="' + s + '"' : '') + '><path d="' + p + '"/></svg>' : ''; };
const icEl = (n, s) => { const w = document.createElement('span'); w.className = 'icw'; w.innerHTML = ic(n, s); return w; };
const EMO = {'📈': 'chart', '📉': 'chart', '💹': 'chart', '📊': 'analytics', '✅': 'checkc', '🟢': '.g', '🟩': '.g', '🟡': '.y', '🔴': '.r', '⛔': 'stop', '🛑': 'stop', '🎯': 'target', '❌': 'xc', '🤖': 'ai', '🧠': 'ai', '🗣': 'ai',
  '💾': 'save', '🗑': 'trash', '🛡': 'shield', '🏥': 'shield', '🩺': 'shield', '⚖': 'scale', '📄': 'paper', '🧾': 'paper', '⬇': 'download', '⬆': 'upload', '🔁': 'refresh', '🔄': 'refresh', '👤': 'user', '🔌': 'plug', '🔗': 'link',
  '📂': 'folder', '📁': 'folder', '🗂': 'folder', '🌐': 'globe', '🌦': 'globe', '💼': 'wallet', '🏆': 'trophy', '⭐': 'star', '🧩': 'build', '📐': 'ruler', '📏': 'ruler', '📌': 'pin', '⚡': 'bolt', '🚀': 'bolt', '➕': 'plus', '➤': 'send', '📨': 'send',
  '🧪': 'flask', '🔬': 'flask', '⚙': 'gear', '👁': 'eye', '🏦': 'building', '🏢': 'building', '🔔': 'bell', '🎛': 'tune', '☀': 'sun', '🗄': 'data', '🕳': 'data', '🪨': 'data', '🌫': 'data', '🔍': 'search', '🔎': 'search', '📆': 'calendar', '📅': 'calendar',
  '⏱': 'clock', '⏰': 'clock', '🔥': 'flame', '📚': 'library', '💰': 'coin', '👌': 'check', '🔒': 'lock', '💡': 'bulb', '💬': 'chat', '⚠': 'warn'};
const EMO_RX = /[\u{1F000}-\u{1FAFF}⛔✅❌⚠⚖⚙☀⭐⏰⏱⬇⬆➕➤️]/gu;
function deemoji(root) {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), hits = [];
  for (let n; (n = w.nextNode());) { EMO_RX.lastIndex = 0; if (EMO_RX.test(n.nodeValue)) hits.push(n); }
  hits.forEach(n => {
    const par = n.parentNode; if (!par) return; const tag = par.nodeName;
    EMO_RX.lastIndex = 0; const t = n.nodeValue;
    if (tag === 'OPTION' || tag === 'TEXTAREA' || tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TITLE') { n.nodeValue = t.replace(EMO_RX, '').replace(/^\s+/, ''); return; }
    const f = document.createDocumentFragment(); let last = 0, m; EMO_RX.lastIndex = 0;
    while ((m = EMO_RX.exec(t))) { if (m.index > last) f.append(t.slice(last, m.index)); const k = EMO[m[0]];
      if (k && k[0] === '.') { const d = document.createElement('i'); d.className = 'sdot ' + k.slice(1); f.append(d); } else if (k) f.append(icEl(k)); last = m.index + m[0].length; }
    f.append(t.slice(last).replace(/^️/, '')); par.replaceChild(f, n);
  });
}
let DEMO_Q = 0;
new MutationObserver(() => { if (DEMO_Q) return; DEMO_Q = requestAnimationFrame(() => { DEMO_Q = 0; deemoji(document.body); }); }).observe(document.documentElement, {childList: true, subtree: true, characterData: true});
/* ---------- আংশিক প্রফিট বুকিং (T1/T2) ---------- */
function lotPlan(L, tg) {
  if (L < 2) return null;
  let left = L - 1; const parts = [];
  const spec = [['T1', tg.t1.qty]].concat(tg.t2.on ? [['T2', tg.t2.qty]] : []);
  spec.forEach(([tag, q]) => { if (left <= 0) return; const n = Math.max(1, Math.min(Math.floor(L * q / 100 + 0.4999), left)); parts.push([tag, n]); left -= n; });
  return {parts, runner: L - parts.reduce((a, x) => a + x[1], 0)};
}
function tgBlock(c, p) {
  const tg = c.tg, L = S.general.lots, box = h('div', {class: 'tgbox'});
  box.append(h('div', {class: 'tgh'}, '🎯 আংশিক প্রফিট বুকিং (Scale-out)'));
  box.append(FC('চালু: Target ছুঁলে কিছু লট বেচে SL সরান', chkCtl(p + '.tg.on', () => renderBuild())));
  if (!tg.on) { box.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'যেমন ২ লটে T1-এ ১ লট বেচে SL এন্ট্রিতে আনলে ঝুঁকিহীন রানার বাকি থাকে। লট কমপক্ষে ২ লাগবে।')); return [box]; }
  box.append(F('টার্গেটের একক', selCtl(p + '.tg.unit', [['pct', '% প্রিমিয়াম'], ['pts', 'পয়েন্ট ₹'], ['rr', 'RR × SL']], () => renderBuild())));
  box.append(F('Target 1 মান', numCtl(p + '.tg.t1.val', c.name + ' T1', 1)), F('T1-এ কত % লট বেচবেন', numCtl(p + '.tg.t1.qty', c.name + ' T1 লট%', 5)));
  box.append(F('T1 ছুঁলে SL কোথায় যাবে?', selCtl(p + '.tg.a1.mode', [['none', 'সরবে না'], ['be', 'এন্ট্রিতে (ব্রেকইভেন)'], ['lock', 'এন্ট্রির ওপরে লাভ লক']], () => renderBuild())));
  if (tg.a1.mode === 'lock') box.append(F('লক লাভ % (এন্ট্রির)', numCtl(p + '.tg.a1.val', c.name + ' লক%', 1)));
  box.append(FC('Target 2-ও ব্যবহার করুন', chkCtl(p + '.tg.t2.on', () => renderBuild())));
  if (tg.t2.on) {
    box.append(F('Target 2 মান (T1-এর চেয়ে বড়)', numCtl(p + '.tg.t2.val', c.name + ' T2', 1)), F('T2-তে কত % লট বেচবেন', numCtl(p + '.tg.t2.qty', c.name + ' T2 লট%', 5)));
    box.append(F('T2 ছুঁলে SL কোথায় যাবে?', selCtl(p + '.tg.a2.mode', [['none', 'সরবে না'], ['t1', 'T1-এর দামে'], ['be', 'এন্ট্রিতে']])));
  }
  const plan = lotPlan(L, tg), lp = h('div', {class: 'lotplan'});
  if (!plan) lp.append(h('div', {class: 'warn', style: 'flex:1 1 100%;margin:0'}, 'এখন লট ' + L + ' — ভাগ করা যায় না, তাই বুকিং কাজ করবে না। "লট সংখ্যা" কমপক্ষে ২ দিন।'));
  else {
    lp.append('লট ' + L + ' →');
    plan.parts.forEach(([tag, n]) => lp.append(h('span', {class: 'lp ' + tag.toLowerCase()}, tag + ': ' + n + ' লট')));
    lp.append(h('span', {class: 'lp rn'}, 'রানার: ' + plan.runner + ' লট'));
    lp.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:2px 0 0'}, 'রানার বাকি লট শেষ টার্গেট / SL / ট্রেইলিং / সিগন্যাল এক্সিট / টাইম স্টপে বেরোয়। প্রতিটি আংশিক বিক্রিতে ব্রোকারেজ আলাদা ধরা হয়। লট পূর্ণসংখ্যায় ভাগ হয়, তাই % আনুমানিক।'));
  }
  box.append(lp);
  return [box];
}

/* ---------- বিল্ড ট্যাব ---------- */
const OPEN = (() => { try { return JSON.parse(sessionStorage.getItem('ab_open') || '{}'); } catch (e) { return {}; } })();
function dtl(key, def, ...kids) {
  const e = h('details', {class: key.startsWith('case') ? 'card case' : 'card', open: key in OPEN ? OPEN[key] : def}, ...kids);
  e.addEventListener('toggle', () => { OPEN[key] = e.open; try { sessionStorage.setItem('ab_open', JSON.stringify(OPEN)); } catch (_) {} });
  return e;
}
function renderBuild() {
  SW = [];
  const root = $('#t-build');
  root.innerHTML = '';
  const G = (k, l, st) => F(l, numCtl('general.' + k, l, st));

  root.append(dtl('gen', true, h('summary', {}, '① সাধারণ সেটিংস'),
    h('div', {class: 'body'},
      META.datasets ? F('ইনডেক্স (কোন ডেটায় ব্যাকটেস্ট)', h('select', {on: {change: async ev => { ev.target.disabled = true; const ok = await loadDS(ev.target.value); if (!ok) renderBuild(); }}}, ...META.datasets.map(d => h('option', {value: d.inst, selected: d.inst === META.info.inst}, d.name + (d.contracts ? '' : ' (অপশন নেই)'))))) : null,
      F('সিগন্যাল কোন চার্টে?', selCtl('general.chart', [['spot', 'স্পট (' + INAME() + ' ইনডেক্স)'], ['prem', 'প্রিমিয়াম (অপশনের নিজের চার্ট)']], () => renderBuild())),
      F('চার্ট টাইমফ্রেম', selCtl('general.tf', CTFS, null, true)),
      F('লট সংখ্যা', numCtl('general.lots', 'লট সংখ্যা', 1)),
      F('সাইজিং মোড', selCtl('general.size_mode', [['fixed', 'ফিক্সড লট'], ['compound', 'কম্পাউন্ডিং (মূলধন বাড়লে লট বাড়ে)'], ['risk', 'মূলধনের % ঝুঁকি (SL ধরে লট)']])),
      F('ঝুঁকি % প্রতি ট্রেড (risk মোডে)', numCtl('general.risk_pct', 'ঝুঁকি %', 0.25)),
      F('সর্বোচ্চ লট (কম্পাউন্ড/risk মোডে)', numCtl('general.max_lots', 'সর্বোচ্চ লট', 1)),
      F('মূলধন ₹ (DD% এর জন্য)', numCtl('general.capital', 'মূলধন', 1000, true)),
      F('ডেটা শুরু (YYYY-MM-DD)', txtCtl('general.from', 'খালি = সব')),
      F('ডেটা শেষ', txtCtl('general.to', 'খালি = সব')),
      F('Train/Test ভাগ (ঐচ্ছিক)', selCtl('general.split', [[0,'বন্ধ — পুরো ডেটায় ফাইনাল'],[50,'50 / 50'],[60,'60 / 40'],[70,'70 / 30'],[80,'80 / 20']], null, true)),
      F('এন্ট্রি শুরু (HH:MM)', txtCtl('general.win_from')),
      F('এন্ট্রি শেষ', txtCtl('general.win_to')),
      F('স্কয়ার-অফ', txtCtl('general.sqoff')),
      G('max_trades', 'দিনে সর্বোচ্চ ট্রেড', 1),
      G('day_loss', 'দৈনিক লস লিমিট ₹ (0=বন্ধ)', 100),
      G('day_profit', 'দৈনিক প্রফিট লিমিট ₹ (0=বন্ধ)', 100),
      G('min_dte', 'এক্সপায়ারি কত দিন দূরে (min DTE)', 1),
      G('max_dte', 'সর্বোচ্চ DTE (এর বেশি দূরে ট্রেড নয়)', 1),
      F('ট্রেডের বার', dowCtl()),
      G('ivp_min', 'IV Percentile ন্যূনতম (0=বন্ধ)', 5),
      G('ivp_max', 'IV Percentile সর্বোচ্চ (100=বন্ধ)', 5),
      G('gap_max', 'সর্বোচ্চ গ্যাপ % (0=বন্ধ)', 0.1),
      G('margin_naked', 'নেকেড সেলিং মার্জিন ₹/লট (ROI-র হিসাবে)', 5000),
      G('margin_hedged', 'হেজড সেলিং মার্জিন ₹/লট', 5000),
      FC('এক্সপায়ারির দিন ট্রেড নয়', chkCtl('general.skip_expiry_day')),
      FC('নতুন সিগন্যাল লাগবে (শর্ত false→true হলে তবেই এন্ট্রি)', chkCtl('general.fresh')),
      FC('একই বারে SL ও টার্গেট দুটোই ছুঁলে SL ধরা (রক্ষণশীল)', chkCtl('general.sl_first')))));

  root.append(dtl('cost', false, h('summary', {}, '② খরচ (বাস্তব করুন)'),
    h('div', {class: 'body'},
      G('brokerage', 'ব্রোকারেজ ₹/অর্ডার', 1),
      G('slip', 'স্লিপেজ (প্রিমিয়াম পয়েন্ট/সাইড)', 0.1),
      G('charges_pct', 'চার্জ % (বিক্রয় টার্নওভারে, আনুমানিক)', 0.01),
      h('div', {class: 'note', style: 'flex:1 1 100%'}, 'চার্জ % = STT + এক্সচেঞ্জ + GST ইত্যাদির আনুমানিক যোগফল। নিজের ব্রোকারের চার্জ দেখে ঠিক করুন।'))));

  const I = (k, l, parts) => h('div', {class: 'ind'}, h('b', {}, l), ...parts);
  const ip = (k, f, l, st) => F(l, numCtl('ind.' + k + '.' + f, l + ' [' + k.toUpperCase() + ']', st));
  const itf = k => F('TF', selCtl('ind.' + k + '.tf', TFS, null, true));
  const ind = h('div', {class: 'body'});
  for (const k of ['ma1', 'ma2', 'ma3'])
    ind.append(I(k, 'Moving Average ' + k.slice(2), [F('টাইপ', selCtl('ind.' + k + '.type', MATYPES)), ip(k, 'len', 'Length', 1), itf(k), F('Source', selCtl('ind.' + k + '.src', PSRC))]));
  ind.append(I('rsi', 'RSI', [ip('rsi', 'len', 'Length', 1), itf('rsi'), F('Source', selCtl('ind.rsi.src', PSRC))]));
  ind.append(I('adx', 'ADX / DI', [ip('adx', 'len', 'DI Length', 1), ip('adx', 'smooth', 'Smoothing', 1), itf('adx')]));
  ind.append(I('atr', 'ATR', [ip('atr', 'len', 'Length', 1), itf('atr')]));
  for (const k of ['st1', 'st2'])
    ind.append(I(k, 'Supertrend ' + k.slice(2), [ip(k, 'len', 'Length', 1), ip(k, 'mult', 'Multiplier', 0.5), itf(k)]));
  ind.append(I('macd', 'MACD', [ip('macd', 'fast', 'Fast', 1), ip('macd', 'slow', 'Slow', 1), ip('macd', 'sig', 'Signal', 1), itf('macd')]));
  ind.append(I('bb', 'Bollinger Band', [ip('bb', 'len', 'Length', 1), ip('bb', 'mult', 'Multiplier', 0.1), itf('bb'), F('Source', selCtl('ind.bb.src', PSRC))]));
  ind.append(I('misc', 'অন্যান্য', [ip('orb', 'mins', 'ORB সময় (মিনিট)', 5), ip('vol', 'len', 'Volume SMA Length', 1), ip('don', 'n', 'Highest/Lowest N', 1)]));
  ind.append(h('div', {class: 'note', style: 'flex:1 1 100%'}, 'উচ্চ TF (যেমন 60m EMA) শুধু সম্পূর্ণ হওয়া বার ধরে, তাই লাইভের চেয়ে একটু পিছিয়ে থাকে (রিপেইন্ট নেই)। ইনডেক্সে ভলিউম না থাকলে VWAP = টাইপিক্যাল প্রাইসের গড়।'));
  root.append(dtl('ind', false, h('summary', {}, '③ ইন্ডিকেটর প্যারামিটার'), ind));

  S.cases.forEach((c, ci) => root.append(caseCard(ci)));
  root.append(h('button', {class: 'btn', style: 'width:100%', on: {click: () => {
    S.cases.push(merge(META.case, {name: 'Case ' + (S.cases.length + 1)})); persist(); renderBuild(); }}}, '＋ নতুন Case যোগ করুন'));
  renderTune();
}

function srcSel(path, noNumber) {
  const s = h('select');
  let grp = null, gname = '';
  for (const [id, lb, g] of META.sources) {
    if (noNumber && id === 'number') continue;
    if (g !== gname) { grp = h('optgroup', {label: g}); s.append(grp); gname = g; }
    grp.append(h('option', {value: id}, lb));
  }
  s.value = getp(path);
  return s;
}

function condRow(cpath, list, i, cname, part) {
  const p = cpath + '.' + i, sl = list[i];
  const tag = cname + ' ' + part + '#' + (i + 1);
  const row = h('div', {class: 'cond' + (sl.on ? '' : ' off')});
  const on = chkCtl(p + '.on', () => renderBuild());
  const join = selCtl(p + '.join', [['AND', 'AND'], ['OR', 'OR']]); join.className = 'jn';
  if (i === 0) join.style.visibility = 'hidden';
  const L = srcSel(p + '.l', true); L.addEventListener('change', () => setp(p + '.l', L.value));
  const op = selCtl(p + '.op', META.ops, () => renderBuild());
  const noR = (sl.op === 'rising' || sl.op === 'falling');
  const isNum = sl.r === 'number';
  const R = srcSel(p + '.r', false); R.addEventListener('change', () => { setp(p + '.r', R.value); renderBuild(); });
  const mini = (label, ctl) => h('label', {class: 'f mini'}, h('span', {}, label), ctl);
  const ls = numCtl(p + '.ls', tag + ' বাম shift', 1); ls.min = 0;
  const r3 = h('div', {class: 'r1'}, mini('বাম shift (বার আগে)', ls));
  if (!noR) {
    if (!isNum) { const rs = numCtl(p + '.rs', tag + ' ডান shift', 1); rs.min = 0; r3.append(mini('ডান shift', rs)); }
    r3.append(mini(isNum ? 'সংখ্যা' : 'গুণক ×', isNum ? numCtl(p + '.num', tag + ' সংখ্যা', 'any') : numCtl(p + '.mul', tag + ' গুণক', 0.05)));
  }
  r3.append(h('button', {class: 'btn d s', on: {click: () => { list.splice(i, 1); persist(); renderBuild(); }}}, '✕'));
  row.append(h('div', {class: 'r1'}, on, join, L), h('div', {class: 'r1'}, op, noR ? null : R), r3);
  return row;
}

function condBlock(ci, part, title, hint) {
  const c = S.cases[ci], list = c[part], cpath = 'cases.' + ci + '.' + part;
  const wrap = h('div', {style: 'flex:1 1 100%;display:flex;flex-direction:column;gap:6px'});
  wrap.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, title), h('span', {}, hint)));
  list.forEach((_, i) => wrap.append(condRow(cpath, list, i, c.name, part === 'entry' ? 'Entry' : 'Exit')));
  wrap.append(h('button', {class: 'btn s', style: 'align-self:flex-start', on: {click: () => {
    list.push(merge(META.slot, {join: part === 'exit' ? 'OR' : 'AND'})); persist(); renderBuild(); }}}, '＋ শর্ত যোগ'));
  return wrap;
}


const MIR_SWAP = {orbh: 'orbl', orbl: 'orbh', donhi: 'donlo', donlo: 'donhi', bbup: 'bblow', bblow: 'bbup', pdh: 'pdl', pdl: 'pdh', swh: 'swl', swl: 'swh', fvgb: 'fvgs', fvgs: 'fvgb', r1: 's1', s1: 'r1', r2: 's2', s2: 'r2', r3: 's3', s3: 'r3', cprt: 'cprb', cprb: 'cprt'};
const MIR_OP = {cross_above: 'cross_below', cross_below: 'cross_above', above: 'below', below: 'above', rising: 'falling', falling: 'rising'};
const MIR_NEUTRAL = new Set(['adx', 'atr', 'volume', 'volsma', 'bbw', 'rng', 'body', 'bodyp', 'bodyatr', 'uw', 'lw', 'uwp', 'lwp', 'minsopen', 'cprw', 'orbr', 'gap', 'insb', 'nr7', 'rvol', 'number']);
function mirrorCase(c) {
  const m = JSON.parse(JSON.stringify(c));
  m.opt = c.opt === 'CE' ? 'PE' : 'CE'; m.name = c.name + ' → ' + m.opt + ' মিরর';
  const fl = s => {
    if (MIR_NEUTRAL.has(s.l)) return;
    s.op = MIR_OP[s.op] || s.op;
    if (MIR_SWAP[s.l]) s.l = MIR_SWAP[s.l];
    if (MIR_SWAP[s.r]) s.r = MIR_SWAP[s.r];
    if (s.l === 'rsi' && s.r === 'number') s.num = Math.round((100 - s.num) * 100) / 100;
    if ((s.l === 'cdir' || s.l === 'bos' || s.l === 'choch') && s.r === 'number') s.num = -s.num;
  };
  (m.entry || []).forEach(fl); (m.exit || []).forEach(fl);
  if (m.legs) m.legs.forEach(l => { l.opt = l.opt === 'CE' ? 'PE' : 'CE'; });
  return m;
}


/* ---------- Tier-1: ট্রেডের বার (Mon-Fri) ---------- */
function dowCtl() {
  const wrap = h('div', {style: 'display:flex;gap:6px;flex-wrap:wrap'});
  ['সোম', 'মঙ্গল', 'বুধ', 'বৃহ', 'শুক্র'].forEach((n, i) => {
    const cb = h('input', {type: 'checkbox'}); cb.checked = (S.general.dows || [0, 1, 2, 3, 4]).includes(i);
    cb.addEventListener('change', () => { const cur = new Set(S.general.dows || [0, 1, 2, 3, 4]); cb.checked ? cur.add(i) : cur.delete(i); S.general.dows = [...cur].sort(); persist(); });
    wrap.append(h('label', {style: 'font-size:12px;display:flex;align-items:center;gap:3px'}, cb, n));
  });
  return wrap;
}

/* ---------- Tier-2/3: টেমপ্লেট, লেগ, বাস্কেট ---------- */
const isMulti = c => !!(c.legs && c.legs.length > 1);
const JJ = x => JSON.parse(JSON.stringify(x));
function legFromCaseJS(c) {
  const st = JJ(c.strike); if (st.delta == null) st.delta = 0.25;
  return {action: c.action, opt: c.opt, role: 'main', exp: 'near', lots: 1, strike: st, sl: JJ(c.sl), tp: JJ(c.tp), trail: JJ(c.trail), be: JJ(c.be), tg: JJ(c.tg)};
}
function applyTemplate(ci, key) {
  const T = META.case_templates[key]; if (!T) return;
  const c = S.cases[ci];
  c.name = T.name; c.trigger = T.trigger; c.basket = JJ(T.basket); if (T.entry_time) c.entry_time = T.entry_time;
  if (T.legs.length === 1) {
    const l = T.legs[0]; c.legs = null; c.action = l.action; c.opt = l.opt; c.strike = JJ(l.strike); c.sl = JJ(l.sl); c.tp = JJ(l.tp); c.trail = JJ(l.trail); c.be = JJ(l.be);
  } else { c.legs = JJ(T.legs); c.action = c.legs[0].action; c.opt = c.legs[0].opt; }
  persist(); renderBuild(); $('#status').textContent = '✓ টেমপ্লেট বসেছে: ' + T.name + ' — এবার Run দিন';
}
function backToSingle(c) {
  const l = c.legs[0];
  c.action = l.action; c.opt = l.opt; c.strike = JJ(l.strike); c.sl = JJ(l.sl); c.tp = JJ(l.tp); c.trail = JJ(l.trail); c.be = JJ(l.be); c.tg = JJ(l.tg || c.tg); c.legs = null;
}
function legCard(ci, k) {
  const c = S.cases[ci], lg = c.legs[k], p = 'cases.' + ci + '.legs.' + k;
  const rb = () => renderBuild();
  const box = h('div', {class: 'ind'}, h('b', {}, 'লেগ ' + (k + 1) + ': ' + lg.action + ' ' + lg.opt + (lg.role === 'hedge' ? ' (হেজ)' : '')));
  box.append(F('Action', selCtl(p + '.action', [['BUY', 'BUY'], ['SELL', 'SELL']], rb)), F('অপশন', selCtl(p + '.opt', [['CE', 'CE'], ['PE', 'PE']], rb)),
    F('ভূমিকা', selCtl(p + '.role', [['main', 'মূল (main)'], ['hedge', 'হেজ']], rb)), F('এক্সপায়ারি', selCtl(p + '.exp', [['near', 'কাছের'], ['next', 'পরের']])),
    F('লট ×', numCtl(p + '.lots', 'লেগ লট', 1)),
    F('স্ট্রাইক বাছাই', selCtl(p + '.strike.mode', [['offset', 'ATM / ITM / OTM'], ['prem', 'প্রিমিয়াম কাছাকাছি'], ['delta', 'ডেল্টা কাছাকাছি']], rb)));
  if (lg.strike.mode === 'offset') box.append(F('স্ট্রাইক', selCtl(p + '.strike.off', OFFS, null, true)));
  else if (lg.strike.mode === 'prem') box.append(F('প্রিমিয়াম ≈ ₹', numCtl(p + '.strike.prem', 'লেগ প্রিমিয়াম', 5)));
  else box.append(F('|ডেল্টা| ≈', numCtl(p + '.strike.delta', 'লেগ ডেল্টা', 0.05)));
  box.append(F('Stop Loss', selCtl(p + '.sl.mode', [['none', 'নেই'], ['pct', '%']], rb)));
  if (lg.sl.mode !== 'none') box.append(F('SL %', numCtl(p + '.sl.val', 'লেগ SL', 1)));
  box.append(F('Target', selCtl(p + '.tp.mode', [['none', 'নেই'], ['pct', '%']], rb)));
  if (lg.tp.mode !== 'none') box.append(F('TP %' + (lg.action === 'SELL' ? ' (সর্বোচ্চ ৯৫)' : ''), numCtl(p + '.tp.val', 'লেগ TP', 1)));
  box.append(F('Trailing SL', selCtl(p + '.trail.mode', [['none', 'নেই'], ['pct', 'পিক থেকে % পিছনে']], rb)));
  if (lg.trail.mode === 'pct') box.append(F('দূরত্ব %', numCtl(p + '.trail.val', 'লেগ Trail %', 1)), F('শুরু লাভ ≥ %', numCtl(p + '.trail.act', 'লেগ Trail শুরু', 1)));
  box.append(FC('Breakeven', chkCtl(p + '.be.on', rb)));
  if (lg.be.on) box.append(F('BE ট্রিগার %', numCtl(p + '.be.val', 'লেগ BE', 1)));
  box.append(h('button', {class: 'btn d s', on: {click: () => { c.legs.splice(k, 1); if (c.legs.length === 1) backToSingle(c); persist(); renderBuild(); }}}, '🗑 লেগ মুছুন'));
  return box;
}
async function openPayoff(ci) {
  let ov = $('#payoff_ov'); if (ov) ov.remove();
  ov = h('div', {id: 'payoff_ov', style: 'position:fixed;inset:0;z-index:60;background:#0b0f14;overflow:auto;padding:10px'});
  const pd = h('input', {type: 'text', placeholder: 'YYYY-MM-DD (খালি = শেষ দিন)', style: 'width:170px'});
  const box = h('div', {id: 'sell_pay'});
  const go = async () => { box.innerHTML = '<div class="note">হিসাব হচ্ছে…</div>'; const r = await runJob({kind: 'sellprev', settings: S, opts: {case: ci, date: pd.value.trim()}}, 'Payoff'); if (r) { SELLP = r; SELLW = {spot: 0, iv: 0, day: 0}; drawPayoff(); } else box.innerHTML = ''; };
  ov.append(h('div', {style: 'display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px'}, h('b', {}, '📊 Payoff ও Greeks — ' + S.cases[ci].name), pd,
    h('button', {class: 'btn p s', on: {click: go}}, 'দেখান'), h('button', {class: 'btn d s', on: {click: () => ov.remove()}}, '✕ বন্ধ')), box);
  document.body.append(ov); go();
}

function caseCard(ci) {
  const c = S.cases[ci], p = 'cases.' + ci;
  const body = h('div', {class: 'body'});
  body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:7px;flex-wrap:wrap'},
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, JSON.parse(JSON.stringify(c))); S.cases[ci + 1].name += ' copy'; persist(); renderBuild(); $('#status').textContent = '✓ Case কপি হয়েছে (নিচে)'; }}}, '⎘ হুবহু কপি'),
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, mirrorCase(c)); persist(); renderBuild(); $('#status').textContent = '✓ ' + (c.opt === 'CE' ? 'PE' : 'CE') + ' মিরর তৈরি — শর্তগুলো চোখে দেখে নিন'; }}}, '🔁 ' + (c.opt === 'CE' ? 'PE' : 'CE') + ' মিরর কপি')),
    F('Case নাম', txtCtl(p + '.name')),
    FC('চালু', chkCtl(p + '.on')),
    F('⚡ Quick Template', (() => { const sl = h('select', {}, h('option', {value: ''}, '— বেছে নিন —'), ...Object.keys(META.case_templates).map(k => h('option', {value: k}, META.case_templates[k].name))); sl.addEventListener('change', () => { if (sl.value && confirm('এই Case-এর ট্রিগার/বাস্কেট/লেগ টেমপ্লেট দিয়ে বদলাবে। চালিয়ে যাবেন?')) applyTemplate(ci, sl.value); else sl.value = ''; }); return sl; })()),
    F('এন্ট্রি ট্রিগার', selCtl(p + '.trigger', [['cond', 'ইন্ডিকেটর শর্ত'], ['time', 'নির্দিষ্ট সময়'], ['both', 'সময়ের পর + শর্ত']], () => renderBuild())),
    c.trigger !== 'cond' ? F('এন্ট্রি সময় (HH:MM)', txtCtl(p + '.entry_time')) : h('span'),
    ...(isMulti(c) ? [] : [
      F('Action', selCtl(p + '.action', [['BUY', 'BUY (কেনা)'], ['SELL', 'SELL (বিক্রি)']], () => renderBuild())),
      F('অপশন', selCtl(p + '.opt', [['CE', 'CE'], ['PE', 'PE']])),
      F('স্ট্রাইক বাছাই', selCtl(p + '.strike.mode', [['offset', 'ATM / ITM / OTM'], ['prem', 'প্রিমিয়াম কাছাকাছি']], () => renderBuild()))])
  );
  if (isMulti(c)) {
    body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'লেগ (' + c.legs.length + 'টি)'), h('span', {})));
    c.legs.forEach((lg, k) => body.append(legCard(ci, k)));
    body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:7px;flex-wrap:wrap'},
      h('button', {class: 'btn s', on: {click: () => { c.legs.push(Object.assign(JJ(c.legs[c.legs.length - 1]), {role: 'hedge', action: 'BUY'})); persist(); renderBuild(); }}}, '➕ লেগ যোগ'),
      h('button', {class: 'btn s', on: {click: () => { if (confirm('শুধু প্রথম লেগ রেখে একক-লেগে ফিরবেন?')) { backToSingle(c); persist(); renderBuild(); } }}}, '◀ একক-লেগে ফিরুন')));
    body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'বাস্কেট নিয়ম (সব লেগ একসাথে)'), h('span', {})));
    body.append(F('বাস্কেট MTM SL ₹/লট (0=বন্ধ)', numCtl(p + '.basket.mtm_sl', c.name + ' বাস্কেট SL', 100)), F('বাস্কেট MTM টার্গেট ₹/লট (0=বন্ধ)', numCtl(p + '.basket.mtm_tp', c.name + ' বাস্কেট TP', 100)),
      F('মূল লেগ SL হলে', selCtl(p + '.basket.on_leg_sl', [['none', 'কিছু নয়'], ['cost', 'বাকি মূল লেগের SL = কস্ট'], ['exit_all', 'সব লেগ স্কোয়ার-অফ']])),
      F('রি-এন্ট্রি (বার, 0=বন্ধ)', numCtl(p + '.basket.reentry', c.name + ' রি-এন্ট্রি', 1)),
      F('টাইম স্টপ (মিনিট, 0=বন্ধ)', numCtl(p + '.time_stop', c.name + ' টাইম স্টপ', 5)),
      h('div', {class: 'note', style: 'flex:1 1 100%'}, 'মাল্টি-লেগে লেগ-লেভেল SL/TP/Trail(%)/BE চলে; আংশিক বুকিং (T1/T2) শুধু একক-লেগে। লট = সাধারণ সেটিংসের লট × লেগ লট। পেপার ট্রেড এখন শুধু একক-লেগ।'));
  } else {
    if (c.strike.mode === 'offset') body.append(F('স্ট্রাইক', selCtl(p + '.strike.off', OFFS, null, true)));
    else body.append(F('প্রিমিয়াম ≈ ₹', numCtl(p + '.strike.prem', c.name + ' প্রিমিয়াম লক্ষ্য', 10)));
    if (c.strike.mode === 'prem' && S.general.chart === 'prem') body.append(F('প্রিমিয়াম সীমা ± % (সিগন্যালের সময়)', numCtl(p + '.strike.band', c.name + ' ব্যান্ড', 5)));
    body.append(h('button', {class: 'btn s', style: 'align-self:flex-start', on: {click: () => { c.legs = [legFromCaseJS(c), Object.assign(legFromCaseJS(c), {role: 'hedge', action: c.action === 'SELL' ? 'BUY' : 'SELL'})]; persist(); renderBuild(); }}}, '➕ লেগ যোগ করুন (মাল্টি-লেগ বানান)'));
  }
  body.append(h('button', {class: 'btn g s', style: 'align-self:flex-start', on: {click: () => openPayoff(ci)}}, '📊 Payoff ও Greeks দেখুন'));
  body.append(condBlock(ci, 'entry', 'এন্ট্রি শর্ত', 'সিগন্যাল ক্যান্ডেল ক্লোজে, এন্ট্রি পরের বারের ওপেনে'));
  body.append(condBlock(ci, 'exit', 'এক্সিট শর্ত (ঐচ্ছিক)', 'ফাঁকা = শুধু SL/টার্গেট/স্কয়ার-অফ'));
  const pr = '(প্রিমিয়ামের উপর)';
  body.append(h('div', {class: 'sub'}, h('b', {style: 'color:var(--tx)'}, 'SL / টার্গেট ' + pr), h('span', {})));
  body.append(...[
    F('Stop Loss', selCtl(p + '.sl.mode', [['none', 'নেই'], ['pct', '% '], ['pts', 'পয়েন্ট']], () => renderBuild())),
    c.sl.mode !== 'none' ? F('SL মান', numCtl(p + '.sl.val', c.name + ' SL মান', 1)) : null,
    F('Target', selCtl(p + '.tp.mode', [['none', 'নেই'], ['pct', '%'], ['pts', 'পয়েন্ট'], ['rr', 'RR (×SL)']], () => renderBuild())),
    c.tp.mode !== 'none' ? F('টার্গেট মান', numCtl(p + '.tp.val', c.name + ' টার্গেট মান', 1)) : null,
    F('Trailing SL', selCtl(p + '.trail.mode', [['none', 'নেই'], ['step', 'স্টেপ: দাম X সরলে SL Y সরবে'], ['pct', 'পিক থেকে % পিছনে']], () => renderBuild())),
    c.trail.mode === 'pct' ? F('পিক থেকে দূরত্ব %', numCtl(p + '.trail.val', c.name + ' Trail %', 1)) : null,
    c.trail.mode === 'pct' ? F('শুরু হবে লাভ ≥ % (0=সাথে সাথে)', numCtl(p + '.trail.act', c.name + ' Trail শুরু %', 1)) : null,
    c.trail.mode === 'step' ? F('একক', selCtl(p + '.trail.unit', [['pct', '% (এন্ট্রি প্রিমিয়ামের)'], ['pts', 'পয়েন্ট (₹)']], () => renderBuild())) : null,
    c.trail.mode === 'step' ? F('দাম এগোলে (X)', numCtl(p + '.trail.trig', c.name + ' Trail X', 1)) : null,
    c.trail.mode === 'step' ? F('SL সরবে (Y)', numCtl(p + '.trail.move', c.name + ' Trail Y', 1)) : null,
    c.trail.mode === 'step' ? h('div', {class: 'note', style: 'flex:1 1 100%'}, 'উদাহরণ X=10, Y=5: প্রিমিয়াম এন্ট্রি থেকে ১০ এগোলে SL ৫ ওপরে ওঠে, ২০ এগোলে ১০ ওপরে… (শুরুর SL থেকে গোনা)। Y ≤ X রাখুন। হিসাব হয় প্রতিটি বারের শেষে, SL পরের বার থেকে কার্যকর।') : null,
    FC('Breakeven (লাভ এত % হলে SL = এন্ট্রি)', chkCtl(p + '.be.on', () => renderBuild())),
    c.be.on ? F('BE ট্রিগার %', numCtl(p + '.be.val', c.name + ' BE %', 1)) : null,
    F('টাইম স্টপ (মিনিট, 0=বন্ধ)', numCtl(p + '.time_stop', c.name + ' টাইম স্টপ', 5))].filter(Boolean));
  body.append(...tgBlock(c, p));
  body.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px'},
    h('button', {class: 'btn s', on: {click: () => { S.cases.splice(ci + 1, 0, JSON.parse(JSON.stringify(c))); S.cases[ci + 1].name += ' copy'; persist(); renderBuild(); }}}, '⎘ কপি'),
    h('button', {class: 'btn d s', on: {click: () => { if (S.cases.length > 1 || confirm('শেষ Case মুছবেন?')) { S.cases.splice(ci, 1); persist(); renderBuild(); } }}}, '🗑 মুছুন')));
  return dtl('case' + ci, ci === 0, h('summary', {}, '④ ' + c.name + ' — ' + c.action + ' ' + c.opt + (c.on ? '' : ' (বন্ধ)')), body);
}

/* ---------- জব রানার ---------- */
async function api(path, body) {
  const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : undefined);
  return r.json();
}
function INAME() { return (META && META.info && META.info.name) || 'BankNifty'; }
function setHeader(i) {
  $('#dinfo').innerHTML = [(i.name || 'BankNifty'), i.spot_from + ' → ' + i.spot_to, i.spot_days + ' দিন', i.expiries.length + ' এক্সপায়ারি', i.contracts + ' কন্ট্র্যাক্ট', (i.base || 5) + ' মিনিট'].concat(i.vol_days == null ? [] : [i.vol_days > 0 ? 'ভলিউম ✓ ' + i.vol_days + ' দিন' : 'ভলিউম ✗']).map(x => '<span class="pl">' + x + '</span>').join('');
}
async function loadDS(inst, from, to, status) {
  const say = t => { if (status) status.textContent = t; };
  say('লোড হচ্ছে… (১-২ মিনিট লাগতে পারে, অপেক্ষা করুন)');
  try {
    const r = await api('/api/load', {inst, from: from || '', to: to || ''});
    if (r.error) throw new Error(r.error);
    META = await api('/api/meta');
    const ni = META.info; setBase(ni.base || 5); setHeader(ni);
    if (S.general.tf % (ni.base || 5)) S.general.tf = (5 % (ni.base || 5) === 0) ? 5 : (ni.base || 5);
    S.general.from = ''; S.general.to = '';
    persist(); renderBuild(); if (!$('#t-data').hidden) renderData();
    if (r.info && r.info.warn) alert(r.info.warn);
    return true;
  } catch (e) { say('ত্রুটি: ' + e.message); alert('ডেটা লোড হয়নি: ' + e.message); return false; }
}
let BUSY = false;
let LASTRUN = null;
let VLT = {folder: 'all', q: '', sort: 'upd', active: null, trash: false, trashItems: []};
try { VLT.active = localStorage.getItem('gb_active_id') || null; } catch (e) {}
function setActive(id) { VLT.active = id; try { if (id) localStorage.setItem('gb_active_id', id); else localStorage.removeItem('gb_active_id'); } catch (e) {} }
function vsummary() {
  if (LAST && LASTRUN === JSON.stringify(S)) { const a = LAST.stats.all; return {n: a.n, net: Math.round(a.net), pf: +a.pf.toFixed(2), win: +a.win.toFixed(1), dd: Math.round(a.dd), from: LAST.meta.from, to: LAST.meta.to}; }
  return null;
}
async function saveStrategy(name, note, folder) {
  name = (name || '').trim();
  if (!name) { alert('স্ট্র্যাটেজির নাম দিন'); return false; }
  const r = await api('/api/vault/save', {name, note: (note || '').trim(), settings: JSON.parse(JSON.stringify(S)), summary: vsummary(), folder: folder || (VLT.folder !== 'all' && VLT.folder !== '__trash' ? VLT.folder : null)});
  if (r.error) { alert(r.error); return false; }
  META.vault = r; setActive(r.id); renderPresets();
  $('#status').textContent = '✓ ভল্টে সেভ হয়েছে: ' + name;
  return true;
}
async function updateActive() {
  if (!VLT.active) return false;
  const r = await api('/api/vault/update', {id: VLT.active, settings: JSON.parse(JSON.stringify(S)), summary: vsummary()});
  if (r.error) { alert(r.error); return false; }
  META.vault = r; renderPresets(); $('#status').textContent = '✓ আপডেট হয়েছে (একই স্ট্র্যাটেজি)'; return true;
}
async function runJob(payload, label) {
  if (BUSY) return null;
  BUSY = true; $('#run').disabled = true;
  const st = $('#status'), pg = $('#prog');
  st.textContent = label + ' চলছে…'; pg.style.width = '2%';
  try {
    const s = await api('/api/start', payload);
    if (s.error) throw new Error(s.error);
    for (;;) {
      await new Promise(r => setTimeout(r, 500));
      const j = await api('/api/job?id=' + s.id);
      pg.style.width = Math.max(2, (j.progress || 0) * 100) + '%';
      st.textContent = label + ' ' + Math.round((j.progress || 0) * 100) + '%';
      if (j.status === 'done') { st.textContent = 'শেষ (' + (j.secs || 0).toFixed(1) + ' সেকেন্ড)'; return j.result; }
      if (j.status === 'error') throw new Error(j.error);
    }
  } catch (e) {
    st.textContent = 'ত্রুটি: ' + e.message;
    alert('ত্রুটি: ' + e.message);
    return null;
  } finally {
    BUSY = false; $('#run').disabled = false;
    setTimeout(() => { pg.style.width = '0'; }, 600);
  }
}

/* ---------- রেজাল্ট ---------- */
const inr = x => (x < 0 ? '−' : '') + '₹' + Math.abs(Math.round(x)).toLocaleString('en-IN');
const cls = x => x > 0 ? 'pos' : (x < 0 ? 'neg' : '');
const f1 = x => (x == null ? '–' : Number(x).toFixed(1)), f2 = x => (x == null ? '–' : Number(x).toFixed(2));
const tbl = (head, rows, mh) => h('div', {class: 'scroll', style: 'max-height:' + (mh || 'none'), html: '<table><tr>' + head.map(x => '<th>' + x + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(c => '<td>' + c + '</td>').join('') + '</tr>').join('') + '</table>'});
const legTxt = t => (t.legs && !t.basket) ? t.legs.map(l => l.why.replace('Target', 'TP') + '×' + l.q).join('→') : t.reason;
const csvVal = (c, v) => c === 'legs' ? (v ? v.map(l => l.why + ' x' + l.q + ' @' + l.px + ' ' + l.t).join(' | ') : '') : String(v);
const pn = (v, d) => '<span class="' + cls(v) + '">' + (d ? v.toFixed(d) : inr(v)) + '</span>';
function grpTable(root, title, arr, note) {
  if (!arr || !arr.length) return;
  root.append(h('h3', {}, title));
  root.append(tbl(['', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'গড় ₹', 'RR', 'DD ₹'],
    arr.map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), f2(r.pf), pn(r.exp), f2(r.rr), inr(r.dd)])));
  if (note) root.append(h('div', {class: 'note'}, note));
}
function renderResults(res) {
  LAST = res;
  const root = $('#t-res'); root.innerHTML = '';
  const A = res.stats.all, T = res.stats.train, E = res.stats.test, M = res.meta, N = res.an || {};
  if (!A.n) {
    root.append(h('div', {class: 'warn'}, 'কোনো ট্রেড হয়নি। শর্ত কড়া হতে পারে, বা সময়সীমা/ডেটা মেলেনি। ' + JSON.stringify(M.skipped)));
    return;
  }
  const kp = (l, v, c) => h('div', {class: 'kpi ' + (c === 'neg' ? 'bad' : c === 'pos' ? 'good' : '')}, h('small', {}, l), h('b', {class: c || ''}, v));
  root.append(h('div', {class: 'note', style: 'margin-top:0'}, 'ফাইনাল ফল: পুরো ডেটা ' + M.from + ' → ' + M.to + ' (' + M.days + ' দিন), একবারে চালানো।'));
  (M.warn || []).forEach(w => root.append(h('div', {class: 'warn'}, '⚠ ' + w)));
  const sn = h('input', {type: 'text', placeholder: 'নাম (যেমন: BB Breakout v3)'}), sno = h('input', {type: 'text', placeholder: 'নোট (ঐচ্ছিক)'});
  root.append(h('details', {class: 'card'}, h('summary', {}, '💾 এই স্ট্র্যাটেজি সেভ করুন'), h('div', {class: 'body'}, F('নাম', sn), F('নোট', sno),
    h('button', {class: 'btn p', style: 'align-self:flex-end', on: {click: () => saveStrategy(sn.value, sno.value)}}, 'সেভ'),
    h('div', {class: 'note', style: 'flex:1 1 100%'}, 'সব সেটিং আর এই ফলাফলের সারাংশ সেভ হবে। পরে "প্রিসেট" ট্যাব থেকে লোড করবেন।'))));
  const hero = h('div', {class: 'kpi hero ' + (A.net >= 0 ? 'up' : 'dn')}, h('small', {}, 'নেট P&L'), h('b', {class: cls(A.net)}, inr(A.net)),
    h('div', {class: 'hsub'}, [['ট্রেড', A.n], ['Win', A.win.toFixed(1) + '%'], ['PF', f2(A.pf)], ['Max DD', A.dd_pct.toFixed(1) + '%']].map(([k, v]) => h('span', {}, k + ' ', h('i', {}, String(v))))));
  root.append(h('div', {class: 'kpis'},
    hero, kp('Profit Factor', f2(A.pf)),
    kp('Win %', A.win.toFixed(1) + '%'), kp('ট্রেড', A.n),
    kp('Max Drawdown', inr(A.dd) + ' (' + A.dd_pct.toFixed(1) + '%)', 'neg'), kp('RR (গড় লাভ ÷ গড় লস)', f2(A.rr)),
    kp('গড় ট্রেড (Expectancy)', inr(A.exp), cls(A.exp)), kp('Recovery (নেট ÷ DD)', f2(A.rec)),
    kp('লাভজনক মাস', A.pm.toFixed(0) + '% (' + A.nm + ' মাসে)'), kp('মোট খরচ', inr(A.costs))));
  if (A.n < 100) root.append(h('div', {class: 'warn'}, 'ট্রেড মাত্র ' + A.n + 'টি। ১০০-র কম ট্রেডের ফলে ভরসা কম, ভাগ্যের প্রভাব বেশি থাকে।'));
  else if (A.pm < 50 && A.net > 0) root.append(h('div', {class: 'warn'}, 'নেট লাভ আছে, কিন্তু অর্ধেকের কম মাস লাভে। লাভ হয়তো কয়েকটা বড় ট্রেডের ওপর নির্ভর করছে।'));
  root.append(h('h3', {}, 'ইকুইটি কার্ভ'));
  root.append(h('canvas', {id: 'eq'}));
  root.append(h('h3', {}, 'ড্রডাউন কার্ভ'));
  root.append(h('canvas', {id: 'ddc'}));
  const row = (n, v) => [n, v];
  root.append(h('h3', {}, 'পুরো পরিসংখ্যান'));
  root.append(tbl(['মেট্রিক', 'মান'], [
    row('মোট ট্রেড / দিনে গড়', A.n + ' / ' + f2((N.days || {}).tpd)),
    row('Gross P&L (খরচের আগে)', pn(A.gross)), row('মোট খরচ', inr(A.costs)), row('নেট P&L', pn(A.net)),
    row('Profit Factor', f2(A.pf)), row('Win %', A.win.toFixed(1) + '%'),
    row('গড় লাভ', inr(A.avg_w)), row('গড় লস', inr(A.avg_l)), row('RR (লাভ ÷ লস)', f2(A.rr)),
    row('গড় R (SL ঝুঁকির গুণিতক)', A.avg_r == null ? 'SL নেই' : f2(A.avg_r) + 'R'),
    row('Expectancy প্রতি ট্রেড', pn(A.exp)), row('সেরা / খারাপ ট্রেড', inr(A.best) + ' / ' + inr(A.worst)),
    row('টানা জয় / টানা হার (সর্বোচ্চ)', A.mcw + ' / ' + A.mcl),
    row('গড় হোল্ডিং সময়', A.hold.toFixed(0) + ' মিনিট'),
    row('Max Drawdown', inr(A.dd) + ' (' + A.dd_pct.toFixed(1) + '% মূলধনের)'),
    row('সবচেয়ে লম্বা DD (ট্রেড সংখ্যা)', A.dd_len), row('Recovery Factor', f2(A.rec))]));
  const D = N.days, I = N.dd_info;
  if (I) root.append(tbl(['ড্রডাউন ও দিন', ''], [
    ['সবচেয়ে বড় DD', pn(I.max) + ' (' + I.pct.toFixed(1) + '%)'],
    ['শিখর → তলা', (I.peak_date || '–') + ' → ' + I.trough_date],
    ['ঘুরে দাঁড়ানো', I.recovered ? I.rec_date : 'এখনও পুরোপুরি হয়নি'],
    ['ওই DD-তে ট্রেড', I.trades_in_dd],
    ['ট্রেড হওয়া দিন / লাভজনক দিন %', D.n + ' / ' + D.win.toFixed(0) + '%'],
    ['সেরা / খারাপ দিন', inr(D.best) + ' / ' + inr(D.worst)],
    ['টানা লস দিন (সর্বোচ্চ)', D.mcl]]));
  if (M.split_date) {
    root.append(h('h3', {}, 'Train / Test যাচাই (ঐচ্ছিক)'));
    root.append(tbl(['', 'Train', 'Test'], [['ট্রেড', T.n, E.n], ['নেট', pn(T.net), pn(E.net)], ['PF', f2(T.pf), f2(E.pf)], ['Win%', T.win.toFixed(0) + '%', E.win.toFixed(0) + '%'], ['DD', inr(T.dd), inr(E.dd)]]));
    root.append(h('div', {class: 'note'}, 'এটা শুধু যাচাইয়ের জন্য। বিভাজন তারিখ: ' + M.split_date + '। বন্ধ করতে সেটিংসে "Train/Test ভাগ" বন্ধ করুন।'));
  }
  grpTable(root, '⏰ টাইমিং: এন্ট্রির সময় (৩০ মিনিটের স্লট)', N.by_slot, 'কোন সময়ে এন্ট্রি লাভ/লস দিচ্ছে। খারাপ স্লট বাদ দিতে "এন্ট্রি শুরু/শেষ" বদলান।');
  grpTable(root, 'সপ্তাহের দিন', N.by_dow);
  grpTable(root, 'এক্সিটের কারণ', N.by_reason, 'SL-এ যাওয়া ট্রেড বেশি খারাপ হলে SL ঢিলে বা এন্ট্রি আরও বাছাই করুন।');
  grpTable(root, 'Case অনুযায়ী', N.by_case);
  grpTable(root, 'CE / PE', N.by_type);
  grpTable(root, 'এক্সপায়ারি থেকে দূরত্ব (DTE)', N.by_dte);
  grpTable(root, 'হোল্ডিং সময়', N.by_hold);
  grpTable(root, 'এন্ট্রির প্রিমিয়াম (₹)', N.by_prem);
  const X = N.exc;
  if (X) {
    root.append(h('h3', {}, '🎯 SL / টার্গেট / ট্রেইল ঠিক করার প্যানেল'));
    root.append(h('div', {class: 'note'}, 'MAE = ট্রেডে এন্ট্রির তুলনায় সবচেয়ে বেশি উল্টো যাওয়া, MFE = সবচেয়ে বেশি অনুকূলে যাওয়া (প্রিমিয়ামের %)।'));
    const q = a => a.map(v => v.toFixed(1) + '%');
    root.append(tbl(['', 'মধ্যম', '৭৫%', '৯০%', 'সর্বোচ্চ'], [
      ['জেতা ট্রেডের MAE (' + X.nw + 'টি)'].concat(q(X.mae_w)), ['হারা ট্রেডের MAE (' + X.nl + 'টি)'].concat(q(X.mae_l))]));
    root.append(h('div', {class: 'note'}, 'SL-এর নিয়ম: জেতা ট্রেডের ৯০% MAE-র একটু বাইরে SL রাখলে বেশিরভাগ জেতা ট্রেড টিকে থাকে।'));
    root.append(tbl(['', '২৫%', 'মধ্যম', '৭৫%', '৯০%'], [
      ['জেতা ট্রেডের MFE'].concat(q(X.mfe_w)), ['হারা ট্রেডের MFE'].concat(q(X.mfe_l))]));
    root.append(h('div', {class: 'note'}, 'লাভ ফেরত যাওয়া (জেতা ট্রেডে শিখর থেকে নামা): মধ্যম ' + X.give_med.toFixed(1) + '%, গড় ' + X.give_avg.toFixed(1) + '% → ট্রেইলিং SL এর আশেপাশে রাখা যায়। হারা ট্রেডের ' + X.l_touch['10'].toFixed(0) + '% একসময় +১০% ছুঁয়েছিল, ' + X.l_touch['20'].toFixed(0) + '% +২০% ছুঁয়েছিল (ব্রেকইভেন/ট্রেইল কাজে লাগতে পারে)।'));
    root.append(h('div', {class: 'note'}, 'এই প্যানেল শুধু বর্ণনামূলক (MAE/MFE-র বণ্টন)। "SL/টার্গেট বদলালে কী হতো" এখানে আনুমানিক হিসাব দেওয়া হয় না — সেটার সঠিক উত্তরের জন্য 🧠 AI Advisor ট্যাব ব্যবহার করুন, যা প্রতিটি মান আসল ইঞ্জিনে চালিয়ে মাপে।'));
  }
  const sk = Object.entries(M.skipped).filter(([, v]) => v > 0);
  if (sk.length) root.append(h('div', {class: 'note'}, 'বাদ পড়া সিগন্যাল: ' + sk.map(([k, v]) => k + ' ' + v).join(', ')));
  const per = (arr, ttl) => {
    root.append(h('h3', {}, ttl));
    root.append(tbl(['', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'DD ₹'], arr.map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), f2(r.pf), inr(r.dd)]), '360px'));
  };
  if (N.adv && !N.adv.err) drawAdv(root, N.adv);
  per(res.yearly, 'বছর অনুযায়ী'); per(res.monthly, 'মাস অনুযায়ী');
  root.append(h('h3', {}, 'ট্রেড তালিকা'));
  const jn = h('input', {type: 'number', inputmode: 'numeric', placeholder: 'ট্রেড নং (১ থেকে ' + res.trades.length + ')', style: 'flex:1'});
  root.append(h('div', {style: 'display:flex;gap:6px;align-items:center'}, jn,
    h('button', {class: 'btn p s', on: {click: () => { const n = parseInt(jn.value); if (n >= 1 && n <= res.trades.length) openChart(n - 1); else alert('১ থেকে ' + res.trades.length + ' এর মধ্যে নম্বর দিন'); }}}, '📈 চার্ট দেখুন'),
    h('button', {class: 'btn s', on: {click: dlCsv}}, '⬇ CSV')));
  root.append(h('div', {class: 'note'}, 'যেকোনো ট্রেডের সারিতে ট্যাপ করলে সেই দিনের স্পট ও প্রিমিয়াম চার্ট খুলবে।'));
  const tb = h('div', {class: 'scroll', style: 'margin-top:6px;max-height:520px', html: '<table><tr><th>#</th><th>তারিখ</th><th>ট্রেড</th><th>ইন</th><th>আউট</th><th>এন্ট্রি</th><th>এক্সিট</th><th>কারণ</th><th>MAE%</th><th>MFE%</th><th>R</th><th>নেট ₹</th></tr>' +
    res.trades.map((t, k) => '<tr data-i="' + k + '" style="cursor:pointer"><td>' + (k + 1) + '</td><td>' + t.date + '</td><td>' + t.side + '</td><td>' + t.in + '</td><td>' + t.out + '</td><td>' + t.entry + '</td><td>' + t.exit + '</td><td>' + legTxt(t) + '</td><td>' + t.mae + '</td><td>' + t.mfe + '</td><td>' + (t.r == null ? '–' : t.r) + '</td><td class="' + cls(t.net) + '">' + Math.round(t.net) + '</td></tr>').join('') + '</table>'});
  tb.addEventListener('click', e => { const r = e.target.closest('tr[data-i]'); if (r) openChart(parseInt(r.dataset.i)); });
  root.append(tb);
}

/* ---------- Backtest Results: লম্বা এক-কলাম → ৬ ট্যাবের ওয়ার্কস্পেস (রেন্ডার-পরবর্তী গ্রুপিং) ---------- */
const RES_TABS = [['ov', 'Overview', 'chart'], ['st', 'Statistics', 'analytics'], ['bk', 'Breakdown', 'data'], ['rk', 'Risk Lab', 'bulb'], ['hm', 'Heatmaps', 'scan'], ['tr', 'Trades', 'paper']];
const RES_MAP = [[/পুরো পরিসংখ্যান|রিস্ক-অ্যাডজাস্টেড|টপ-৫ ড্রডাউন/, 'st'], [/টাইমিং|সপ্তাহের দিন|এক্সিটের কারণ|Case অনুযায়ী|CE \/ PE|DTE|হোল্ডিং|প্রিমিয়াম \(|বছর অনুযায়ী|মাস অনুযায়ী/, 'bk'],
  [/SL \/ টার্গেট|মার্কেট রেজিম|ই-রেশিও|E-Ratio|MAE বনাম|স্ট্রেস টেস্ট/i, 'rk'], [/হিটম্যাপ/, 'hm'], [/ট্রেড তালিকা/, 'tr'], [/ইকুইটি|ড্রডাউন কার্ভ/, 'ov']];
let RES_CUR = 'ov';
function tabifyResults() {
  const root = $('#t-res'); if (!root || root.querySelector('.rtabs')) return;
  const kids = [...root.children], panels = {}; RES_TABS.forEach(([k]) => panels[k] = h('div', {class: 'rpanel', 'data-p': k}));
  let cur = 'ov';
  kids.forEach(e => { if (e.tagName === 'H3') { const t = e.textContent; const m = RES_MAP.find(([re]) => re.test(t)); cur = m ? m[1] : 'bk'; } panels[cur].append(e); });
  // Overview-এ মূল সূচক ছাড়া কিছু না থাকলে ফাঁকা থাকবে না
  const bar = h('div', {class: 'seg rtabs'}); const pick = k => { RES_CUR = k; bar.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.k === k)); Object.entries(panels).forEach(([x, p]) => p.hidden = x !== k); if (k === 'ov' && typeof drawEq === 'function') setTimeout(drawEq, 0); if (k === 'rk' && SCAT_REDRAW) setTimeout(SCAT_REDRAW, 0); };
  RES_TABS.forEach(([k, l, i]) => bar.append(h('button', {'data-k': k, html: ic(i) + '<span>' + l + '</span>', on: {click: () => pick(k)}})));
  root.innerHTML = ''; root.append(bar, ...Object.values(panels)); pick(RES_CUR);
}
(function () { const _rr = renderResults; window.renderResults = function (res) { _rr(res); try { tabifyResults(); } catch (e) { console.error(e); } }; })();
/* ---------- উন্নত অ্যানালিটিক্স ও চার্ট ---------- */
function heatCell(v, mx) {
  const a = Math.min(1, Math.abs(v) / (mx || 1)) * 0.75;
  return '<td style="background:' + (v >= 0 ? 'rgba(38,194,129,' : 'rgba(255,93,93,') + a.toFixed(2) + ');text-align:center;font-size:10.5px;padding:3px 2px">' + (v === 0 ? '' : (Math.abs(v) >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v))) + '</td>';
}
let SCAT_REDRAW = null;
function drawAdv(root, V) {
  root.append(h('h3', {}, '📐 রিস্ক-অ্যাডজাস্টেড মেট্রিক্স'));
  root.append(tbl(['মেট্রিক', 'মান', 'মানে'], [
    ['Sharpe (দৈনিক P&L, ×√252)', f2(V.sharpe), '১+ ভালো, ২+ খুব ভালো'],
    ['Sortino', f2(V.sortino), 'শুধু লসের ওঠানামা ধরে'],
    ['Calmar (বার্ষিক নেট ÷ Max DD)', f2(V.calmar), '১+ গ্রহণযোগ্য'],
    ['SQN', f2(V.sqn), '২+ ভালো, ৩+ খুব ভালো (১০০+ ট্রেডে অর্থপূর্ণ)'],
    ['E-ratio (গড় MFE ÷ গড় MAE)', f2(V.eratio), '১-এর বেশি = এন্ট্রিতে সামান্য ধার আছে'],
    ['বার্ষিক নেট (আনুমানিক)', pn(V.ann_net) + ' (' + V.ann_pct.toFixed(0) + '% মূলধনের)', V.days + ' ট্রেডিং-দিনের ভিত্তিতে'],
    ['সবচেয়ে লম্বা আন্ডারওয়াটার', V.uw_max + ' দিন', 'এখন: ' + V.uw_now + ' দিন'],
    ['গড় বিনিয়োগ প্রতি ট্রেড (প্রিমিয়াম)', inr(V.avg_deployed), 'বিনিয়োগের ওপর ROI: ' + V.roi_deployed.toFixed(1) + '%'],
    ['লাভজনক দিন (ট্রেড হওয়া দিনের)', V.daily_win.toFixed(0) + '%', '']]));
  const R = V.regime || {}, keys = Object.keys(R);
  if (keys.length) {
    root.append(h('h3', {}, '🌦 মার্কেট রেজিম অনুযায়ী (সিগন্যালের সময়ের মান)'));
    keys.forEach(k => root.append(tbl(['রেজিম', 'ট্রেড', 'Win%', 'নেট ₹', 'PF', 'গড়/ট্রেড'], R[k].map(r => [r.k, r.n, r.win.toFixed(0) + '%', pn(r.net), f2(r.pf), pn(r.exp)]))));
    root.append(h('div', {class: 'note'}, 'কোন রেজিমে নেট ঋণাত্মক হলে সেখানে এন্ট্রি ফিল্টার (যেমন ADX শর্ত) যোগ করার কথা ভাবুন — AI v2-র ফিল্টার মাইনিং এটা যাচাই করে দেখে।'));
  }
  if (V.sync) {
    root.append(h('h3', {}, '📈 ইকুইটি + আন্ডারওয়াটার DD + স্পট বেঞ্চমার্ক'));
    const c3 = h('canvas', {style: 'width:100%;height:260px;background:#10151d;border-radius:10px'}); root.append(c3);
    root.append(h('div', {class: 'note'}, 'সবুজ = আপনার ইকুইটি; ধূসর = স্পট ইনডেক্স (একই মূলধনে বাই-অ্যান্ড-হোল্ড); নিচের লাল অংশ = ডড্রডাউন (শিখর থেকে কত নিচে)।'));
    setTimeout(() => {
      const W = c3.clientWidth || 340, H = 260, dpr = Math.min(window.devicePixelRatio || 1, 2); c3.width = W * dpr; c3.height = H * dpr; const g = c3.getContext('2d'); g.scale(dpr, dpr);
      const Y1 = V.sync, n = Y1.eq.length, L = 8, R = 8, top = 8, split = H * 0.68, bot = H - 14;
      const a1 = Y1.eq.concat(Y1.spot, [0]), mx = Math.max(...a1), mn = Math.min(...a1), dm = Math.min(...Y1.dd, -1);
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Ya = v => top + (split - top - 6) * (1 - (v - mn) / Math.max(mx - mn, 1)), Yb = v => split + 8 + (bot - split - 8) * (v / dm);
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Ya(0)); g.lineTo(W - R, Ya(0)); g.stroke();
      const ln = (arr, col, f, w) => { g.strokeStyle = col; g.lineWidth = w; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(i), f(v)) : g.moveTo(X(i), f(v))); g.stroke(); };
      ln(Y1.spot, '#8b96a8', Ya, 1.2); ln(Y1.eq, '#26c281', Ya, 2);
      g.fillStyle = 'rgba(255,93,93,.35)'; g.beginPath(); g.moveTo(X(0), Yb(0)); Y1.dd.forEach((v, i) => g.lineTo(X(i), Yb(v))); g.lineTo(X(n - 1), Yb(0)); g.closePath(); g.fill();
      g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText(Y1.dates[0], L, H - 2); g.textAlign = 'right'; g.fillText(Y1.dates[n - 1], W - R, H - 2);
      g.textAlign = 'left'; g.fillText(Math.round(mx).toLocaleString('en-IN'), L + 2, top + 8); g.fillText(Math.round(dm).toLocaleString('en-IN'), L + 2, bot - 2);
    }, 0);
  }
  if (V.top_dd && V.top_dd.length) {
    root.append(h('h3', {}, '🕳 টপ-৫ ড্রডাউন পিরিয়ড ও স্থবিরতা'));
    root.append(tbl(['শুরু', 'তলা', 'পুনরুদ্ধার', 'DD ₹', 'দিন'], V.top_dd.map(d => [d.from, d.trough, d.to || 'এখনও হয়নি', pn(d.dd), d.days])));
    root.append(h('div', {class: 'note'}, 'ইকুইটি নতুন শিখর না ছুঁয়ে সর্বোচ্চ ' + V.stagnation_days + ' ক্যালেন্ডার দিন কেটেছে — এই ধৈর্য আপনার আছে কি না আগে ভেবে নিন।'));
  }
  if (V.eratio_decay && V.eratio_decay.length) {
    root.append(h('h3', {}, '⏱ টাইম-ডিকে E-Ratio (এন্ট্রির পর গড় MFE ÷ MAE)'));
    root.append(tbl(['এন্ট্রির পর', 'ট্রেড', 'গড় MFE %', 'গড় MAE %', 'E-ratio'], V.eratio_decay.map(e => [e.min + ' মিনিট', e.n, e.mfe.toFixed(1), e.mae.toFixed(1), '<b>' + e.ratio.toFixed(2) + '</b>'])));
    root.append(h('div', {class: 'note'}, 'প্রিমিয়ামের শতাংশে। ১-এর বেশি এবং সময়ের সাথে বাড়লে এন্ট্রি-সিগন্যালে সত্যিকারের এজ আছে; কোন মিনিটে ratio সর্বোচ্চ সেটাই আদর্শ টাইম-স্টপের ইঙ্গিত।'));
  }
  /* MAE/MFE স্ক্যাটার */
  root.append(h('h3', {}, '🎯 MAE বনাম MFE (প্রতি ট্রেড)'));
  const cv = h('canvas', {style: 'width:100%;height:230px;background:#10151d;border-radius:10px'});
  root.append(cv);
  root.append(h('div', {class: 'note'}, 'অনুভূমিক = সর্বোচ্চ উল্টো যাওয়া (MAE %), উল্লম্ব = সর্বোচ্চ ফেভারে যাওয়া (MFE %)। সবুজ = জেতা, লাল = হারা। লাল বিন্দু বাঁ-নিচে জমলে SL আরও টাইট করা যায়; সবুজ ডানে ছড়ালে SL ঢিলে রাখা দরকার।'));
  const draw = () => {
    if (!cv.isConnected || !cv.clientWidth) return;
    const W = cv.clientWidth || 340, H = 230, dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    let slv = null, tpv = null;
    try { const cs = (JSON.parse(LASTRUN || JSON.stringify(S)).cases || []).filter(c => c.on); const c = cs[0]; if (c && !(c.legs && c.legs.length > 1)) { if (c.sl && c.sl.mode === 'pct') slv = +c.sl.val; if (c.tp && c.tp.mode === 'pct') tpv = +c.tp.val; } } catch (e) {}
    const P = V.scatter, mx = Math.max(10, slv || 0, ...P.map(p => p[0])) * 1.05, my = Math.max(10, tpv || 0, ...P.map(p => p[1])) * 1.05, L = 34, B = 20;
    g.strokeStyle = '#1c2431'; g.fillStyle = '#7d889b'; g.font = '10px sans-serif';
    for (let i = 0; i <= 4; i++) {
      const x = L + (W - L - 6) * i / 4, y = 6 + (H - B - 6) * (1 - i / 4);
      g.beginPath(); g.moveTo(x, 6); g.lineTo(x, H - B); g.stroke(); g.beginPath(); g.moveTo(L, y); g.lineTo(W - 6, y); g.stroke();
      g.textAlign = 'center'; g.fillText((mx * i / 4).toFixed(0), x, H - 6); g.textAlign = 'right'; g.fillText((my * i / 4).toFixed(0), L - 3, y + 3);
    }
    const XX = v => L + v / mx * (W - L - 6), YY = v => 6 + (H - B - 6) * (1 - v / my);
    P.forEach(p => { g.fillStyle = p[2] ? 'rgba(38,194,129,.55)' : 'rgba(255,93,93,.55)'; g.beginPath(); g.arc(XX(p[0]), YY(p[1]), 2.6, 0, 6.3); g.fill(); });
    g.setLineDash([5, 3]); g.lineWidth = 1.3; g.font = 'bold 10px sans-serif';
    if (slv) { g.strokeStyle = '#ff5d5d'; g.beginPath(); g.moveTo(XX(slv), 6); g.lineTo(XX(slv), H - B); g.stroke(); g.fillStyle = '#ff5d5d'; g.textAlign = 'left'; g.fillText('SL ' + slv + '%', XX(slv) + 3, 16); }
    if (tpv) { g.strokeStyle = '#26c281'; g.beginPath(); g.moveTo(L, YY(tpv)); g.lineTo(W - 6, YY(tpv)); g.stroke(); g.fillStyle = '#26c281'; g.textAlign = 'right'; g.fillText('TP ' + tpv + '%', W - 8, YY(tpv) - 3); }
    g.setLineDash([]);
  };
  SCAT_REDRAW = draw; setTimeout(draw, 0);
  /* হিটম্যাপ: দিন × সময় */
  const slots = [...new Set(V.heat_slot.map(x => x.slot))].sort(), dows = ['সোম', 'মঙ্গল', 'বুধ', 'বৃহ', 'শুক্র'];
  const hm = {}; let m1 = 1; V.heat_slot.forEach(x => { hm[x.dow + x.slot] = x.net; m1 = Math.max(m1, Math.abs(x.net)); });
  root.append(h('h3', {}, '🔥 হিটম্যাপ: সময়-স্লট × সপ্তাহের দিন (নেট ₹)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + dows.map(d => '<th>' + d + '</th>').join('') + '</tr>' + slots.map(sl => '<tr><th>' + sl + '</th>' + dows.map(d => heatCell(hm[d + sl] || 0, m1)).join('') + '</tr>').join('') + '</table>'}));
  /* হিটম্যাপ: বছর × মাস */
  const ys = [...new Set(V.heat_month.map(x => x.y))], hmm = {}; let m2 = 1; V.heat_month.forEach(x => { hmm[x.y + '-' + x.m] = x.net; m2 = Math.max(m2, Math.abs(x.net)); });
  const MN = ['জানু', 'ফেব্রু', 'মার্চ', 'এপ্রি', 'মে', 'জুন', 'জুলা', 'আগ', 'সেপ্টে', 'অক্টো', 'নভে', 'ডিসে'];
  root.append(h('h3', {}, '📅 মাসিক হিটম্যাপ (নেট ₹)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + MN.map(m => '<th>' + m + '</th>').join('') + '</tr>' + ys.map(y => '<tr><th>' + y + '</th>' + MN.map((m, i) => hmm[y + '-' + (i + 1)] == null ? '<td></td>' : heatCell(hmm[y + '-' + (i + 1)], m2)).join('') + '</tr>').join('') + '</table>'}));
  /* স্ট্রেস টেস্ট */
  const box = h('div');
  root.append(h('h3', {}, '🧪 স্লিপেজ / খরচ স্ট্রেস টেস্ট'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn p', on: {click: async () => {
    const r = await runJob({kind: 'stress', settings: S}, 'স্ট্রেস টেস্ট');
    if (r) { box.innerHTML = ''; box.append(tbl(['পরিস্থিতি', 'ট্রেড', 'নেট ₹', 'PF', 'Win%', 'Max DD'], r.rows.map(x => [x.k, x.n, pn(x.net), f2(x.pf), x.win.toFixed(0) + '%', inr(x.dd)]))); box.append(h('div', {class: 'note'}, 'স্লিপেজ ×৩-এও নেট ধনাত্মক থাকলে স্ট্র্যাটেজি বাস্তবে (খারাপ ফিলে) টিকবে বলে আশা করা যায়; ×২-এই ঋণাত্মক হলে এজ খুব পাতলা।')); }
  }}}, '▶ স্ট্রেস টেস্ট চালান'), h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'আসল ইঞ্জিনে ৬ বার চালায় (স্লিপেজ ২×/৩×, ব্রোকারেজ ১.৫×, +১/+২ ক্যান্ডেল দেরিতে এন্ট্রি)।'))));
  root.append(box);
}
/* ---------- একটি ট্রেডের চার্ট (স্পট + প্রিমিয়াম) ---------- */
const COLS = ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'];
function hmOf(t) { const d = new Date(t * 1000); return String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0'); }
/* ---------- চার্ট (নতুন): পিঞ্চ-জুম, ক্রসহেয়ার, সিঙ্ক ---------- */
let CH = {i: 0};
const CHS = {view: 'both', hide: {}, vol: true, fvg: true, ctx: false, ruler: false};
const CU = '#26c281', CD = '#ff5d5d';
function fnum(x, rg) { if (x == null || !isFinite(x)) return '–'; return x.toFixed(rg > 80 ? 0 : rg > 6 ? 1 : 2); }
function niceStep(span) { for (const s of [300, 600, 900, 1800, 3600, 7200]) if (span / s <= 6.5) return s; return 7200; }
function setupCv(cv, W, H) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv._w = W; cv._h = H; cv._dpr = dpr; cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
  cv.style.width = W + 'px'; cv.style.height = H + 'px';
}
function pill(g, txt, x, y, bg, fg, align) {
  g.font = 'bold 10px sans-serif'; const w = g.measureText(txt).width + 8;
  const x1 = align === 'center' ? x - w / 2 : align === 'right' ? x - w : x;
  g.fillStyle = bg; g.beginPath(); (g.roundRect ? g.roundRect(x1, y - 8, w, 16, 4) : g.rect(x1, y - 8, w, 16)); g.fill();
  g.fillStyle = fg || '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(txt, x1 + w / 2, y + 0.5);
}
function drawPane(cv, o, R) {
  const dpr = cv._dpr, W = cv._w, H = cv._h, g = cv.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const padR = 52, padT = 24, padB = o.last ? 20 : 6, x0 = 2, a = R.a, b = R.b;
  const X = t => x0 + (t - a) / (b - a) * (W - padR - x0);
  const vis = t => t >= a - 900 && t <= b + 900;
  let vals = [];
  (o.bars || []).forEach(k => { if (vis(k.t)) vals.push(k.h, k.l); });
  (o.lines || []).forEach(L => { if (!L.hide) L.data.forEach(p => { if (vis(p.t)) vals.push(p.v); }); });
  (o.steps || []).forEach(L => L.pts.forEach(p => { if (vis(p.t)) vals.push(p.v); })); (o.hl || []).forEach(v => vals.push(v)); (o.hlines || []).forEach(L => vals.push(L.v));
  (o.hist || []).forEach(k => { if (vis(k.t)) vals.push(k.v, 0); });
  g.fillStyle = '#10151d'; g.fillRect(0, 0, W, H);
  if (!vals.length) { g.fillStyle = '#8b96a8'; g.font = '11px sans-serif'; g.fillText(o.title + ' — এই অংশে ডেটা নেই', 8, 14); return; }
  let mn = Math.min(...vals), mx = Math.max(...vals); if (mx === mn) { mx += 1; mn -= 1; }
  const rg = mx - mn, pd = rg * 0.07; mn -= pd; mx += pd;
  const Y = v => padT + (H - padT - padB) * (1 - (v - mn) / (mx - mn));
  cv._inv = y => mn + (mx - mn) * (1 - (y - padT) / (H - padT - padB));
  const dec = (mx - mn);
  g.font = '10px sans-serif'; g.textBaseline = 'middle';
  for (let k = 0; k <= 4; k++) {
    const v = mn + (mx - mn) * k / 4, y = Y(v);
    g.strokeStyle = '#1c2431'; g.lineWidth = 1; g.beginPath(); g.moveTo(x0, y); g.lineTo(W - padR, y); g.stroke();
    g.fillStyle = '#7d889b'; g.textAlign = 'left'; g.fillText(fnum(v, dec), W - padR + 5, y);
  }
  const ts = niceStep(b - a);
  for (let t = Math.ceil(a / ts) * ts; t <= b; t += ts) {
    const x = X(t); g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(x, padT); g.lineTo(x, H - padB); g.stroke();
    if (o.last) { g.fillStyle = '#7d889b'; g.textAlign = 'center'; g.fillText(hmOf(t), x, H - 8); }
  }
  // ট্রেডের সময়কাল ও SL/টার্গেট জোন
  if (o.zone) {
    const xa = X(o.zone.a), xb = X(o.zone.b);
    g.fillStyle = o.zone.color; g.fillRect(xa, padT, Math.max(xb - xa, 1), H - padT - padB);
    (o.bands || []).forEach(bd => { g.fillStyle = bd.color; const y1 = Y(bd.v1), y2 = Y(bd.v2); g.fillRect(xa, Math.min(y1, y2), Math.max(xb - xa, 1), Math.abs(y2 - y1)); });
  }
  (o.hl || []).forEach(v => { g.strokeStyle = '#4d5a70'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(x0, Y(v)); g.lineTo(W - padR, Y(v)); g.stroke(); g.setLineDash([]); g.fillStyle = '#7d889b'; g.textAlign = 'left'; g.fillText(v, W - padR + 5, Y(v) - 8); });
  // BB ব্যান্ড ফিল
  const up = (o.lines || []).find(L => L.name === 'BB Upper' && !L.hide), lo = (o.lines || []).find(L => L.name === 'BB Lower' && !L.hide);
  if (up && lo && up.data.length === lo.data.length) {
    g.fillStyle = 'rgba(86,182,194,.09)'; g.beginPath();
    up.data.forEach((p, i) => { const x = X(p.t + o.lstep / 2); i ? g.lineTo(x, Y(p.v)) : g.moveTo(x, Y(p.v)); });
    for (let i = lo.data.length - 1; i >= 0; i--) g.lineTo(X(lo.data[i].t + o.lstep / 2), Y(lo.data[i].v));
    g.closePath(); g.fill();
  }
  // FVG বক্স ও ভলিউম হিস্টোগ্রাম
  (o.boxes || []).forEach(bx => { const xa = X(bx.a), xb = X(bx.b + o.step), y1 = Y(bx.hi), y2 = Y(bx.lo); g.fillStyle = bx.k === 'bull' ? 'rgba(38,194,129,.14)' : 'rgba(255,93,93,.14)'; g.fillRect(xa, y1, Math.max(xb - xa, 2), Math.max(y2 - y1, 1)); g.fillStyle = bx.k === 'bull' ? '#26c281' : '#ff5d5d'; g.font = '9px sans-serif'; g.textAlign = 'left'; g.fillText('FVG', xa + 2, y1 + 8); });
  (o.hist || []).forEach(k => { if (!vis(k.t)) return; const w = Math.max(1, (X(k.t + o.step) - X(k.t)) * 0.7), xc = X(k.t + o.step / 2); g.fillStyle = k.up ? 'rgba(38,194,129,.7)' : 'rgba(255,93,93,.7)'; g.fillRect(xc - w / 2, Y(k.v), w, Math.max(1, Y(0) - Y(k.v))); });
  // ক্যান্ডেল
  (o.bars || []).forEach(k => {
    if (!vis(k.t)) return;
    const upc = k.c >= k.o, col = upc ? CU : CD, xc = X(k.t + o.step / 2), w = Math.max(1, (X(k.t + o.step) - X(k.t)) * 0.7);
    g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 1;
    g.beginPath(); g.moveTo(xc, Y(k.h)); g.lineTo(xc, Y(k.l)); g.stroke();
    const y1 = Y(Math.max(k.o, k.c)), y2 = Y(Math.min(k.o, k.c)); g.fillRect(xc - w / 2, y1, w, Math.max(1, y2 - y1));
  });
  // ইন্ডিকেটর লাইন
  (o.lines || []).forEach((L, i) => {
    if (L.hide) return;
    g.strokeStyle = L.color || COLS[i % COLS.length]; g.lineWidth = 1.6; g.lineJoin = 'round'; g.beginPath(); let first = true, last = null;
    L.data.forEach(p => { const x = X(p.t + o.lstep / 2), y = Y(p.v); if (first || (last !== null && p.t - last > o.lstep * 3)) g.moveTo(x, y); else g.lineTo(x, y); first = false; last = p.t; }); g.stroke();
  });
  // এন্ট্রি / SL / টার্গেট লেভেল
  (o.hlines || []).forEach(L => {
    g.strokeStyle = L.color; g.setLineDash([6, 3]); g.lineWidth = 1.1; g.beginPath(); g.moveTo(x0, Y(L.v)); g.lineTo(W - padR, Y(L.v)); g.stroke(); g.setLineDash([]);
    pill(g, fnum(L.v, 0.1), W - padR + 1, Y(L.v), L.color, '#0b0f14', 'left');
    g.fillStyle = L.color; g.font = '10px sans-serif'; g.textAlign = 'left'; g.textBaseline = 'middle'; g.fillText(L.name, x0 + 4, Y(L.v) - 7);
  });
  if (R.ruler && R.ruler.id === cv._id && R.ruler.a) {
    const A = R.ruler.a, Bp = R.ruler.b || null, xa = X(A.t), ya = Y(A.p);
    g.fillStyle = '#f5c542'; g.beginPath(); g.arc(xa, ya, 4, 0, 6.3); g.fill();
    if (Bp) {
      const xb = X(Bp.t), yb = Y(Bp.p), dp = Bp.p - A.p, pc_ = A.p ? dp / A.p * 100 : 0, nb = Math.round((Bp.t - A.t) / o.step);
      g.strokeStyle = '#f5c542'; g.lineWidth = 1.5; g.setLineDash([5, 3]); g.beginPath(); g.moveTo(xa, ya); g.lineTo(xb, yb); g.stroke(); g.setLineDash([]);
      g.beginPath(); g.arc(xb, yb, 4, 0, 6.3); g.fill();
      pill(g, (dp >= 0 ? '+' : '') + fnum(dp, 100) + ' (' + (pc_ >= 0 ? '+' : '') + pc_.toFixed(2) + '%) · ' + nb + ' বার', Math.min(Math.max((xa + xb) / 2, 70), W - padR - 70), Math.min(ya, yb) - 14, '#f5c542', '#0b0f14', 'center');
    }
  }
  // ট্রেইলিং / ব্রেকইভেন SL-এর সিঁড়ি-রেখা
  (o.steps || []).forEach(L => {
    if (L.pts.length < 2) return;
    g.strokeStyle = L.color; g.lineWidth = 1.6; g.setLineDash([2, 2]); g.beginPath();
    L.pts.forEach((p, i) => { const x = X(p.t + o.step / 2), y = Y(p.v); i ? g.lineTo(x, y) : g.moveTo(x, y); });
    g.stroke(); g.setLineDash([]);
    const q = L.pts[L.pts.length - 1]; pill(g, 'SL ' + fnum(q.v, 100), X(q.t + o.step / 2), Y(q.v) + 12, L.color, '#0b0f14', 'center');
  });
  // এন্ট্রি → এক্সিট সংযোগ ও মার্কার
  const mi = (o.marks || []).find(m => m.k === 'in'), mo = (o.marks || []).find(m => m.k === 'out');
  if (mi && mo) { g.strokeStyle = mo.win ? CU : CD; g.setLineDash([3, 3]); g.lineWidth = 1.4; g.beginPath(); g.moveTo(X(mi.t + o.step / 2), Y(mi.p)); g.lineTo(X(mo.t + o.step / 2), Y(mo.p)); g.stroke(); g.setLineDash([]); }
  (o.marks || []).forEach(m => {
    if (m.k === 'part') { const px_ = X(m.t + o.step / 2), py_ = Y(m.p); g.fillStyle = '#f5c542'; g.beginPath(); g.moveTo(px_, py_ - 6); g.lineTo(px_ + 6, py_); g.lineTo(px_, py_ + 6); g.lineTo(px_ - 6, py_); g.closePath(); g.fill();
      pill(g, m.why + ' ×' + m.q + ' ' + fnum(m.p, 100), Math.min(Math.max(px_, 46), W - padR - 46), py_ - 20, '#f5c542', '#0b0f14', 'center'); return; }
    const x = X(m.t + o.step / 2), y = Y(m.p), inn = m.k === 'in', col = inn ? '#4f9cff' : (m.win ? CU : CD);
    g.fillStyle = col; g.beginPath();
    if (inn) { g.moveTo(x, y + 3); g.lineTo(x - 6, y + 13); g.lineTo(x + 6, y + 13); } else { g.moveTo(x, y - 3); g.lineTo(x - 6, y - 13); g.lineTo(x + 6, y - 13); }
    g.closePath(); g.fill();
    pill(g, (inn ? 'IN ' : 'OUT ') + fnum(m.p, 100), Math.min(Math.max(x, 36), W - padR - 36), inn ? y + 25 : y - 25, col, '#0b0f14', 'center');
  });
  // শিরোনাম + লেজেন্ড (ট্যাপ করলে লুকায়/দেখায়)
  g.textAlign = 'left'; g.textBaseline = 'alphabetic'; let lx = 6; o._leg = [];
  g.font = 'bold 11px sans-serif'; g.fillStyle = '#e8ebf0'; g.fillText(o.title, lx, 14); lx += g.measureText(o.title).width + 10; g.font = '10px sans-serif';
  (o.lines || []).forEach((L, i) => {
    const col = L.color || COLS[i % COLS.length], t = '● ' + L.name, w = g.measureText(t).width;
    if (L.name) { g.fillStyle = L.hide ? '#4d5a70' : col; g.fillText(t, lx, 14); o._leg.push({n: L.name, a: lx - 3, b: lx + w + 3}); lx += w + 10; }
  });
  // ক্রসহেয়ার
  if (R.cx != null) {
    const x = X(R.cx);
    if (x >= x0 && x <= W - padR) {
      g.strokeStyle = '#9aa7bb'; g.lineWidth = 1; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(x, padT); g.lineTo(x, H - padB); g.stroke();
      if (R.cy != null && R.cid === o.id) {
        g.beginPath(); g.moveTo(x0, R.cy); g.lineTo(W - padR, R.cy); g.stroke();
        const v = mn + (mx - mn) * (1 - (R.cy - padT) / (H - padT - padB));
        g.setLineDash([]); pill(g, fnum(v, dec), W - padR + 1, R.cy, '#3a4658', '#fff', 'left');
      }
      g.setLineDash([]);
      if (o.last) pill(g, hmOf(R.cx), x, H - 9, '#3a4658', '#fff', 'center');
    }
  }
  g.setLineDash([]);
}
function stepSL(d, mIn, mOut) {
  const sl = d.marks && d.marks.slh; if (!mIn || !mOut || !sl || !sl.length || d.marks.sl0 == null) return [];
  const pts = [{t: mIn.t, v: d.marks.sl0}]; let cur = d.marks.sl0;
  sl.forEach(x => { pts.push({t: x.t, v: cur}); pts.push({t: x.t, v: x.p}); cur = x.p; });
  pts.push({t: mOut.t, v: cur});
  return [{color: '#e5894f', pts}];
}
async function openChart(i) {
  if (!LAST || !LAST.trades.length) return;
  i = Math.max(0, Math.min(LAST.trades.length - 1, i)); CH.i = i;
  let ov = $('#chOv'); if (!ov) { ov = h('div', {id: 'chOv', style: 'position:fixed;inset:0;background:#0b0f14;z-index:30;overflow:auto;-webkit-overflow-scrolling:touch'}); document.body.append(ov); }
  ov.innerHTML = ''; ov.hidden = false;
  const T = LAST.trades[i], N = LAST.trades.length, win = T.net > 0;
  const nav = h('div', {style: 'position:sticky;top:0;z-index:6;background:#0b0f14ee;border-bottom:1px solid #2a3445;padding:8px 10px;display:flex;gap:6px;align-items:center'},
    h('button', {class: 'btn s', on: {click: () => openChart(i - 1)}}, '◀'),
    h('div', {style: 'flex:1;text-align:center;line-height:1.2'}, h('b', {}, 'ট্রেড #' + (i + 1) + ' / ' + N), h('div', {style: 'font-size:11px;color:#8b96a8'}, T.date + ' (' + T.dow + ') · ' + T.case)),
    h('button', {class: 'btn s', on: {click: () => openChart(i + 1)}}, '▶'),
    h('button', {class: 'btn s', on: {click: () => { const e = ov; if (document.fullscreenElement) document.exitFullscreen(); else if (e.requestFullscreen) e.requestFullscreen().catch(() => {}); }}}, '⤢'),
    h('button', {class: 'btn s d', on: {click: () => { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); ov.hidden = true; window.removeEventListener('resize', ov._rs || (() => {})); }}}, '✕'));
  ov.append(nav);
  const pc = win ? '#26c281' : '#ff5d5d';
  ov.append(h('div', {style: 'margin:8px 10px;padding:10px 12px;border:1px solid #2a3445;border-left:4px solid ' + pc + ';border-radius:10px;background:#131922'},
    h('div', {style: 'display:flex;justify-content:space-between;align-items:baseline;gap:8px'},
      h('span', {style: 'font-weight:600'}, T.side), h('b', {style: 'font-size:20px;color:' + pc}, inr(T.net))),
    h('div', {style: 'font-size:12px;color:#8b96a8;margin-top:4px'}, 'এক্সপায়ারি ' + T.expiry + ' · DTE ' + T.dte),
    h('div', {style: 'display:flex;flex-wrap:wrap;gap:6px;margin-top:8px'},
      [['ইন', T.in + ' @ ' + T.entry], ['আউট', T.out + ' @ ' + T.exit], ['কারণ', T.reason], ['হোল্ড', T.hold + ' মি'], ['MAE', T.mae + '%'], ['MFE', T.mfe + '%'], ['R', T.r == null ? '–' : T.r]]
        .map(([k, v]) => h('span', {style: 'font-size:11px;background:#1b2330;border:1px solid #2a3445;border-radius:6px;padding:2px 7px'}, k + ' ', h('b', {}, String(v))))),
    (T.legs && !T.basket) ? h('div', {style: 'margin-top:8px;font-size:11px;color:#8b96a8'}, 'আংশিক বুকিং: ', T.legs.map(l => h('span', {style: 'display:inline-block;margin:2px 6px 0 0;background:#1b2330;border:1px solid #2a3445;border-radius:6px;padding:2px 7px;color:#e8ebf0'}, l.why + ' ×' + l.q + ' লট @ ' + l.px + ' (' + l.t + ')'))) : null));
  if (T.basket) {
    ov.append(h('div', {class: 'scroll', style: 'margin:8px 10px', html: '<table><tr><th>লেগ</th><th>স্ট্রাইক</th><th>Qty</th><th>ইন</th><th>আউট</th><th>এন্ট্রি</th><th>এক্সিট</th><th>P&L</th><th>কারণ</th></tr>' +
      T.legs.map(l => '<tr><td>' + l.act + ' ' + l.opt + (l.role === 'hedge' ? ' (হেজ)' : '') + '</td><td>' + l.strike + '</td><td>' + l.qty + '</td><td>' + l.in + '</td><td>' + l.out + '</td><td>' + l.entry + '</td><td>' + l.exit + '</td><td style="color:' + (l.pnl >= 0 ? '#26c281' : '#ff5d5d') + '">' + Math.round(l.pnl) + '</td><td>' + l.why + '</td></tr>').join('') + '</table>'}));
    ov.append(h('div', {class: 'note', style: 'margin:6px 10px', html: 'মার্জিন ≈ ' + inr(T.margin) + ' · ROM ' + (T.rom == null ? '–' : T.rom + '%') + ' · MTM সর্বোচ্চ ' + inr(T.mtm_peak) + ' / সর্বনিম্ন ' + inr(T.mtm_low) + (T.events && T.events.length ? '<br>ঘটনা: ' + T.events.join(' · ') : '')}));
    return;
  }
  const loading = h('div', {class: 'note', style: 'margin:10px'}, 'চার্ট লোড হচ্ছে...'); ov.append(loading);
  let d;
  try { d = await api('/api/chart', {settings: JSON.parse(LASTRUN || JSON.stringify(S)), date: T.date, side: T.side, expiry: T.expiry, in: T.in, out: T.out, entry: T.entry, exit: T.exit, case: T.case, legs: T.legs, slh: T.slh, sl0: T.sl0}); } catch (e) { d = {error: String(e)}; }
  loading.remove();
  if (d.error) { ov.append(h('div', {class: 'warn', style: 'margin:10px'}, 'চার্ট আনা যায়নি: ' + d.error)); return; }
  const t0 = d.spot[0].t, t1 = t0 + 375 * 60, full = t1 - t0, base = d.base * 60, tfs = d.tf * 60;
  const mIn = d.marks.prem.find(m => m.k === 'in'), mOut = d.marks.prem.find(m => m.k === 'out');
  const R = {a: t0, b: t1, cx: null, cy: null, cid: null};
  const zone = mIn && mOut ? {a: mIn.t, b: mOut.t + base, color: win ? 'rgba(38,194,129,.07)' : 'rgba(255,93,93,.07)'} : null;
  const lv = nm => (d.lines || []).find(l => l.name === nm);
  const bands = [];
  if (lv('এন্ট্রি') && lv('SL')) bands.push({v1: lv('এন্ট্রি').v, v2: lv('SL').v, color: 'rgba(255,93,93,.10)'});
  if (lv('এন্ট্রি') && lv('টার্গেট')) bands.push({v1: lv('এন্ট্রি').v, v2: lv('টার্গেট').v, color: 'rgba(38,194,129,.10)'});
  const ctl = h('div', {style: 'display:flex;gap:6px;flex-wrap:wrap;margin:0 10px 8px'});
  ov.append(ctl);
  const ctxBox = h('div', {style: 'margin:0 10px 8px'}); ov.append(ctxBox);
  const drawCtxBox = () => { ctxBox.innerHTML = ''; if (!CHS.ctx || !d.ctx) return; const cv = h('canvas', {style: 'display:block;border-radius:8px'}); ctxBox.append(h('div', {style: 'font-size:11px;color:#8b96a8;margin-bottom:3px'}, 'মাল্টি-ডে প্রেক্ষাপট (আগের দিনগুলো + আজ, ' + d.tf + 'm বার; PDH/PDL ও গ্যাপ)'), cv); drawCtx(cv, d); };
  const info = h('div', {style: 'margin:0 10px 8px;min-height:88px;font-size:12px;line-height:1.5;background:#131922;border:1px solid #2a3445;border-radius:8px;padding:6px 9px;color:#c7d0de'}, 'চার্টে আঙুল রাখুন বা টানুন: ক্রসহেয়ার ও মান দেখাবে। দুই আঙুলে জুম/সরানো, ডবল-ট্যাপে পুরো দিন। ওপরের নামে ট্যাপ করলে ইন্ডিকেটর লুকাবে।');
  ov.append(info);
  const box = h('div', {style: 'position:relative;margin:0 0 6px;touch-action:pan-y;user-select:none;-webkit-user-select:none'}); ov.append(box);
  let panes = [];
  const mk = (id, h_, o) => { const cv = h('canvas', {style: 'display:block;border-bottom:1px solid #1c2431;touch-action:pan-y'}); cv._id = id; cv._H = h_; cv._o = o; return cv; };
  const lines = (arr, tag) => (arr || []).map(x => ({name: x.name, data: x.data, hide: !!CHS.hide[tag + x.name], tag}));
  function build() {
    box.innerHTML = ''; panes = [];
    const v = CHS.view, single = v !== 'both', Hm = single ? 330 : 250;
    const list = [];
    if (v !== 'prem') {
      list.push(['spot', Hm, {title: 'স্পট ' + d.tf + 'm', bars: d.spot, step: tfs, lstep: tfs, lines: lines(d.overlays, 's:'), zone, boxes: CHS.fvg ? d.fvg : [], hlines: [d.pdh != null ? {v: d.pdh, name: 'PDH', color: '#8b96a8'} : null, d.pdl != null ? {v: d.pdl, name: 'PDL', color: '#8b96a8'} : null].filter(Boolean), marks: d.marks.spot.map(m => Object.assign({win}, m))}]);
      if (CHS.vol && d.vol && d.vol.length) list.push(['vol', 90, {title: 'ভলিউম (শেষ বারের RVOL: ' + rvolTxt(d) + ')', step: tfs, lstep: tfs, hist: d.vol, zone}]);
      (d.panes || []).forEach((p, k) => list.push(['sp' + k, 110, {title: p.name, step: tfs, lstep: tfs, lines: [{name: '', data: p.data, color: '#56b6c2'}], hl: p.hl, zone}]));
    }
    if (v !== 'spot' && d.prem.length) {
      list.push(['prem', Hm, {title: 'প্রিমিয়াম ' + T.side.replace(/^BUY |^SELL /, '') + (d.pmode ? ' · ' + d.tf + 'm সিগন্যাল' : ''), bars: d.prem, step: base, lstep: tfs, lines: lines(d.pov, 'p:'), hlines: d.lines, steps: stepSL(d, mIn, mOut), zone, bands, marks: d.marks.prem.map(m => Object.assign({win}, m))}]);
      (d.ppan || []).forEach((p, k) => list.push(['pp' + k, 110, {title: p.name + ' (প্রিমিয়াম)', step: tfs, lstep: tfs, lines: [{name: '', data: p.data, color: '#56b6c2'}], hl: p.hl, zone}]));
    }
    if (v !== 'spot' && !d.prem.length) box.append(h('div', {class: 'warn', style: 'margin:10px'}, 'এই কন্ট্র্যাক্টের প্রিমিয়াম ডেটা পাওয়া যায়নি।'));
    list.forEach(([id, H_, o], k) => { o.id = id; o.last = k === list.length - 1; const cv = mk(id, H_, o); box.append(cv); panes.push(cv); });
    resize();
  }
  function resize() { const W = Math.max(box.clientWidth, 200); panes.forEach(cv => setupCv(cv, W, cv._H)); redraw(); }
  let raf = 0;
  function redraw() { if (raf) return; raf = requestAnimationFrame(() => { raf = 0; panes.forEach(cv => drawPane(cv, cv._o, R)); }); }
  const plotW = () => (panes[0] ? panes[0]._w : 300) - 52 - 2;
  const tAt = x => R.a + (x - 2) / plotW() * (R.b - R.a);
  function setRange(a, b) {
    const minS = Math.max(base * 6, 1080); let span = Math.min(Math.max(b - a, minS), full);
    const c = (a + b) / 2; a = c - span / 2; b = c + span / 2;
    if (a < t0) { b += t0 - a; a = t0; } if (b > t1) { a -= b - t1; b = t1; }
    R.a = Math.max(a, t0); R.b = Math.min(b, t1); redraw();
  }
  const fitDay = () => setRange(t0, t1);
  const fitTrade = () => { if (mIn && mOut) setRange(mIn.t - 40 * 60, mOut.t + 40 * 60); };
  const zoom = k => { const c = (R.a + R.b) / 2, s = (R.b - R.a) * k / 2; setRange(c - s, c + s); };
  const pan = k => { const s = (R.b - R.a) * k; setRange(R.a + s, R.b + s); };
  const chip = (txt, fn, on) => h('button', {class: 'btn s', style: on ? 'background:#4f9cff;border-color:#4f9cff;color:#fff' : '', on: {click: fn}}, txt);
  function drawCtl() {
    ctl.innerHTML = '';
    [['both', 'দুটোই'], ['spot', 'স্পট'], ['prem', 'প্রিমিয়াম']].forEach(([k, t]) => ctl.append(chip(t, () => { CHS.view = k; drawCtl(); build(); }, CHS.view === k)));
    ctl.append(chip('পুরো দিন', fitDay), chip('ট্রেডে ফোকাস', fitTrade), chip('＋', () => zoom(0.6)), chip('－', () => zoom(1.6)), chip('⟵', () => pan(-0.3)), chip('⟶', () => pan(0.3)),
      chip('📏 রুলার', () => { CHS.ruler = !CHS.ruler; R.ruler = null; drawCtl(); redraw(); }, CHS.ruler), chip('▮ ভলিউম', () => { CHS.vol = !CHS.vol; drawCtl(); build(); }, CHS.vol), chip('▭ FVG', () => { CHS.fvg = !CHS.fvg; drawCtl(); build(); }, CHS.fvg), chip('📆 ৩ দিন', () => { CHS.ctx = !CHS.ctx; drawCtl(); drawCtxBox(); }, CHS.ctx));
  }
  const find = (arr, t, step) => arr.find(k => t >= k.t && t < k.t + step);
  function showInfo(t) {
    const a = find(d.spot, t, tfs), b = find(d.prem, t, base), rows = [];
    const cl = (x, rg) => x ? 'O ' + fnum(x.o, rg) + ' H ' + fnum(x.h, rg) + ' L ' + fnum(x.l, rg) + ' C ' + fnum(x.c, rg) : '–';
    const colr = x => x ? (x.c >= x.o ? CU : CD) : '#8b96a8';
    const sp = h('div', {}, h('b', {}, hmOf(t) + '  '), 'স্পট ', h('span', {style: 'color:' + colr(a)}, cl(a, 100)));
    const pr = h('div', {}, 'প্রিমিয়াম ', h('span', {style: 'color:' + colr(b)}, cl(b, 10)));
    info.innerHTML = ''; info.append(sp, pr);
    const iv = [];
    const val = (L, step) => { const p = L.data.find(q => t >= q.t && t < q.t + step); return p ? L.name + ' ' + p.v.toFixed(2) : null; };
    [...(d.overlays || []), ...(d.panes || [])].forEach(L => { const s = val(L, tfs); if (s) iv.push(s); });
    [...(d.pov || []), ...(d.ppan || [])].forEach(L => { const s = val(L, tfs); if (s) iv.push(s + ' (প্রি)'); });
    if (iv.length) info.append(h('div', {style: 'color:#8b96a8'}, iv.join(' · ')));
  }
  // টাচ/মাউস
  const P = new Map(); let pinch = null, tapAt = 0, moved = 0, startXY = null;
  const local = e => { for (const cv of panes) { const r = cv.getBoundingClientRect(); if (e.clientY >= r.top && e.clientY <= r.bottom) return {cv, x: e.clientX - r.left, y: e.clientY - r.top}; } const r = panes[0].getBoundingClientRect(); return {cv: panes[0], x: e.clientX - r.left, y: 0}; };
  function cross(e) {
    const L = local(e), t = tAt(L.x), snapped = t0 + Math.floor((t - t0) / base) * base + base / 2;
    if (t < t0 || t > t1) return;
    R.cx = snapped; R.cy = L.y; R.cid = L.cv._id; showInfo(snapped); redraw();
  }
  box.addEventListener('pointerdown', e => {
    if (!panes.length) return;
    P.set(e.pointerId, {x: e.clientX, y: e.clientY}); moved = 0; startXY = {x: e.clientX, y: e.clientY};
    try { box.setPointerCapture(e.pointerId); } catch (_) {}
    if (P.size === 2) { const [p, q] = [...P.values()]; const r = box.getBoundingClientRect(); pinch = {d: Math.hypot(p.x - q.x, p.y - q.y) || 1, a: R.a, b: R.b, m: (p.x + q.x) / 2 - r.left}; R.cx = null; }
    else if (e.pointerType !== 'mouse' || e.button === 0) cross(e);
  });
  box.addEventListener('pointermove', e => {
    if (!panes.length) return;
    const prev = P.get(e.pointerId);
    if (prev) { moved += Math.abs(e.clientX - prev.x) + Math.abs(e.clientY - prev.y); P.set(e.pointerId, {x: e.clientX, y: e.clientY}); }
    if (P.size >= 2 && pinch) {
      const [p, q] = [...P.values()], r = box.getBoundingClientRect(), dist = Math.hypot(p.x - q.x, p.y - q.y) || 1, mid = (p.x + q.x) / 2 - r.left;
      const span = (pinch.b - pinch.a) * pinch.d / dist, tc = pinch.a + (pinch.m - 2) / plotW() * (pinch.b - pinch.a);
      const f = (mid - 2) / plotW(); setRange(tc - f * span, tc - f * span + span); return;
    }
    if (e.pointerType === 'mouse') {
      if (e.buttons & 1 && prev) { const dx = e.clientX - prev.x; const s = -dx / plotW() * (R.b - R.a); setRange(R.a + s, R.b + s); }
      else cross(e);
    } else if (prev) cross(e);
  });
  const up = e => {
    const had = P.delete(e.pointerId); if (P.size < 2) pinch = null;
    if (!had || P.size) return;
    if (moved < 8) {
      const L = local(e), o = L.cv._o;
      if (L.y < 22 && o._leg) { const hit = o._leg.find(z => L.x >= z.a && L.x <= z.b); if (hit) { const key = (o.id.startsWith('p') && o.id !== 'prem' ? 'p:' : (o.id === 'prem' ? 'p:' : 's:')) + hit.n; CHS.hide[key] = !CHS.hide[key]; build(); return; } }
      if (CHS.ruler && L.cv._inv) {
        const tt = t0 + Math.floor((tAt(L.x) - t0) / L.cv._o.step) * L.cv._o.step, pt = {t: tt, p: L.cv._inv(L.y)};
        if (!R.ruler || R.ruler.id !== L.cv._id || R.ruler.b) R.ruler = {id: L.cv._id, a: pt, b: null}; else R.ruler.b = pt;
        redraw(); return;
      }
      const now = Date.now(); if (now - tapAt < 320) { fitDay(); tapAt = 0; } else tapAt = now;
    }
  };
  box.addEventListener('pointerup', up); box.addEventListener('pointercancel', e => { P.delete(e.pointerId); pinch = null; });
  box.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') { R.cx = null; redraw(); } });
  box.addEventListener('wheel', e => { e.preventDefault(); const L = local(e), t = tAt(L.x), k = e.deltaY > 0 ? 1.18 : 0.85, f = (L.x - 2) / plotW(); const span = (R.b - R.a) * k; setRange(t - f * span, t - f * span + span); }, {passive: false});
  ov._rs && window.removeEventListener('resize', ov._rs); ov._rs = () => resize(); window.addEventListener('resize', ov._rs);
  drawCtl(); build(); drawCtxBox();
  ov.append(h('div', {class: 'note', style: 'margin:0 10px 24px'}, 'IN = এন্ট্রি (নীল), OUT = এক্সিট (সবুজ/লাল)। প্রিমিয়ামে নীল রেখা = এন্ট্রি, লাল = প্রথম SL, সবুজ = টার্গেট; হালকা লাল/সবুজ জোন = ঝুঁকি/লাভের এলাকা। ইন্ডিকেটর শুধু এই Case-এর শর্তে ব্যবহার হওয়াগুলো দেখায়।'));
}
function rvolTxt(d) { try { const v = d.vol.map(x => x.v), n = v.length; if (n < 6) return '–'; const avg = v.slice(0, n - 1).reduce((a, b) => a + b, 0) / (n - 1); return (v[n - 1] / avg).toFixed(2) + '×'; } catch (e) { return '–'; } }
function drawCtx(cv, d) {
  const W = Math.max(cv.parentNode.clientWidth - 20, 220), H = 190, dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px'; const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = '#10151d'; g.fillRect(0, 0, W, H);
  const all = []; d.ctx.forEach(c => c.bars.forEach(b => all.push(b))); if (!all.length) return;
  let mx = Math.max(...all.map(b => b[1])), mn = Math.min(...all.map(b => b[2])); const pd = (mx - mn) * 0.06; mx += pd; mn -= pd;
  const n = all.length, L = 4, R_ = 52, bw = (W - L - R_) / n, Y = v => 8 + (H - 22) * (1 - (v - mn) / (mx - mn));
  let k = 0;
  d.ctx.forEach((c, ci) => {
    c.bars.forEach(b => { const x = L + (k + 0.5) * bw, up = b[3] >= b[0]; g.strokeStyle = g.fillStyle = up ? CU : CD; g.beginPath(); g.moveTo(x, Y(b[1])); g.lineTo(x, Y(b[2])); g.stroke(); g.fillRect(x - Math.max(bw * 0.35, 0.5), Y(Math.max(b[0], b[3])), Math.max(bw * 0.7, 1), Math.max(1, Math.abs(Y(b[0]) - Y(b[3])))); k++; });
    if (ci > 0) { const x = L + (k - c.bars.length) * bw; g.strokeStyle = '#2a3445'; g.beginPath(); g.moveTo(x, 4); g.lineTo(x, H - 14); g.stroke();
      const pv = d.ctx[ci - 1].bars, gap = c.bars[0][0] - pv[pv.length - 1][3]; g.fillStyle = gap >= 0 ? CU : CD; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText('গ্যাপ ' + (gap >= 0 ? '+' : '') + gap.toFixed(0), x + 3, 12); }
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center'; g.fillText(c.date.slice(5), L + (k - c.bars.length / 2) * bw, H - 4);
  });
  [[d.pdh, 'PDH'], [d.pdl, 'PDL']].forEach(([v, nm]) => { if (v == null) return; g.strokeStyle = '#8b96a8'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(L, Y(v)); g.lineTo(W - R_, Y(v)); g.stroke(); g.setLineDash([]); g.fillStyle = '#8b96a8'; g.textAlign = 'left'; g.fillText(nm + ' ' + v.toFixed(0), W - R_ + 3, Y(v) + 3); });
}
function rgba(hex, a) { const n = parseInt(hex.slice(1), 16); return 'rgba(' + (n >> 16) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')'; }
function drawLine(id, arr, color, fill) {
  const cv = $('#' + id); if (!cv || !arr || !arr.length) return;
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  if (!W) return;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr);
  const e = [0].concat(arr), mn = Math.min(...e, 0), mx = Math.max(...e, 0), padL = 8, padR = 8, padT = 16, padB = 14;
  const X = i => padL + (W - padL - padR) * i / Math.max(e.length - 1, 1), Y = v => H - padB - (H - padT - padB) * (v - mn) / Math.max(mx - mn, 1);
  g.font = '10px sans-serif'; g.textBaseline = 'middle';
  for (let k = 0; k <= 3; k++) {
    const v = mn + (mx - mn) * k / 3, y = Y(v);
    g.strokeStyle = '#16251d'; g.lineWidth = 1; g.beginPath(); g.moveTo(padL, y); g.lineTo(W - padR, y); g.stroke();
    g.fillStyle = '#5d7268'; g.textAlign = 'left'; g.fillText(Math.round(v).toLocaleString('en-IN'), padL + 2, y - 7);
  }
  g.strokeStyle = '#2f4a3b'; g.setLineDash([4, 4]); g.beginPath(); g.moveTo(padL, Y(0)); g.lineTo(W - padR, Y(0)); g.stroke(); g.setLineDash([]);
  const up = e[e.length - 1] >= 0, lc = id === 'eq' ? (up ? '#2ee27d' : '#ff5a67') : color;
  const grd = g.createLinearGradient(0, padT, 0, H - padB); grd.addColorStop(0, rgba(lc, id === 'eq' ? .30 : .26)); grd.addColorStop(1, rgba(lc, 0));
  g.beginPath(); e.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v)));
  g.lineTo(X(e.length - 1), Y(0)); g.lineTo(X(0), Y(0)); g.closePath(); g.fillStyle = grd; g.fill();
  g.strokeStyle = lc; g.lineWidth = 2; g.lineJoin = 'round'; g.shadowColor = lc; g.shadowBlur = 8; g.beginPath();
  e.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); g.shadowBlur = 0;
  const lx = X(e.length - 1), ly = Y(e[e.length - 1]), lab = Math.round(e[e.length - 1]).toLocaleString('en-IN'), w = g.measureText(lab).width + 12;
  g.fillStyle = lc; g.beginPath(); g.arc(lx, ly, 3.5, 0, 7); g.fill();
  g.fillStyle = lc; g.beginPath(); (g.roundRect ? g.roundRect(Math.min(lx - w, W - padR - w), Math.max(ly - 22, 2), w, 16, 5) : g.rect(Math.min(lx - w, W - padR - w), Math.max(ly - 22, 2), w, 16)); g.fill();
  g.fillStyle = '#04140a'; g.textAlign = 'center'; g.font = 'bold 10px sans-serif'; g.fillText(lab, Math.min(lx - w, W - padR - w) + w / 2, Math.max(ly - 22, 2) + 8.5);
}
function drawEq() {
  if (!LAST) return;
  drawLine('eq', LAST.equity, '#2ee27d');
  drawLine('ddc', (LAST.an || {}).dd, '#ff6161', 'rgba(255,97,97,.18)');
}
function dlCsv() {
  const T = LAST.trades, cols = Object.keys(T[0]);
  const csv = [cols.join(',')].concat(T.map(t => cols.map(c => '"' + csvVal(c, t[c]).replace(/"/g, '""') + '"').join(','))).join('\n');
  const a = h('a', {href: URL.createObjectURL(new Blob([csv], {type: 'text/csv'})), download: 'trades.csv'}); document.body.append(a); a.click(); a.remove();
}

/* ---------- টিউনিং ---------- */
function rangeVals(from, to, step) {
  const out = []; if (!(step > 0)) return [from];
  for (let v = from, n = 0; v <= to + 1e-9 && n < 80; v += step, n++) out.push(Math.round(v * 1e6) / 1e6);
  return out;
}
function renderTune() {
  const root = $('#t-tune'); root.innerHTML = '';
  if (META.datasets && META.info.mode === 'db') {
    const ds = META.datasets.filter(d => d.contracts > 0);
    const boxes = ds.map(d => { const c = h('input', {type: 'checkbox', value: d.inst}); c.checked = true; return [c, h('label', {style: 'display:flex;gap:6px;align-items:center;margin-right:12px'}, c, d.name)]; });
    const res = h('div', {id: 'multiRes'});
    const btn = h('button', {class: 'btn g'}, '🌐 সব ইনডেক্সে চালান');
    btn.addEventListener('click', async () => {
      const insts = boxes.filter(([c]) => c.checked).map(([c]) => c.value);
      if (!insts.length) { alert('অন্তত একটা ইনডেক্স বাছুন'); return; }
      const r = await runJob({kind: 'multi', settings: S, insts, from: S.general.from, to: S.general.to}, 'মাল্টি-ইনডেক্স');
      if (r) renderMulti(res, r);
    });
    root.append(h('div', {class: 'h2'}, 'একই স্ট্র্যাটেজি, সব ইনডেক্সে'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'display:flex;flex-wrap:wrap;flex:1 1 100%'}, boxes.map(b => b[1])), btn,
      h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'প্রতিটি ইনডেক্সের ডেটা পালা করে লোড হয়ে ব্যাকটেস্ট চলে, তাই সময় লাগে। সেটিংস ট্যাবের বর্তমান সেটিংসই ব্যবহার হয়। অপশন ডেটা নেই এমন ইনডেক্স তালিকায় আসে না।'))));
    root.append(res);
  }
  if (!SW.length) return;
  const opts = SW.map((s, i) => [i, s.label]);
  const pick = (key, none) => {
    const T = TUNE[key], s = h('select');
    if (none) s.append(h('option', {value: -1}, '— নেই —'));
    opts.forEach(([v, t]) => s.append(h('option', {value: v}, t)));
    s.value = T.i; if (T.i >= SW.length) { T.i = none ? -1 : 0; s.value = T.i; }
    s.addEventListener('change', () => { T.i = parseInt(s.value); const cur = T.i >= 0 ? getp(SW[T.i].path) : 0; if (T.i >= 0) { T.from = cur; T.to = cur * 2 || 10; T.step = Math.max(cur / 2, 1) || 1; } renderTune(); });
    const num = (k, l) => { const i = h('input', {type: 'number', step: 'any', value: T[k]}); i.addEventListener('change', () => T[k] = parseFloat(i.value) || 0); return F(l, i); };
    return h('div', {class: 'body'}, F(none ? 'দ্বিতীয় প্যারামিটার' : 'প্যারামিটার', s), T.i >= 0 ? [num('from', 'শুরু'), num('to', 'শেষ'), num('step', 'ধাপ')] : null,
      T.i >= 0 ? h('div', {class: 'note', style: 'flex:1 1 100%'}, 'এখনকার মান: ' + getp(SW[T.i].path) + ' | মান: ' + rangeVals(T.from, T.to, T.step).join(', ')) : null);
  };
  root.append(h('div', {class: 'note'}, 'এখন সেটিংস ট্যাবে যা আছে সেটাই বেস। এক বা দুটি সংখ্যা বেছে রেঞ্জ দিন, সব কম্বিনেশন ব্যাকটেস্ট হবে (সর্বোচ্চ ১৫০)। ফলাফল পুরো ডেটার ওপর, ✓ চিহ্নিত আর আশপাশের মানও ভালো এমন সেটিং বাছুন।'));
  root.append(h('div', {class: 'card'}, pick('a', false)));
  root.append(h('div', {class: 'card'}, pick('b', true)));
  const mt = h('input', {type: 'number', value: TUNE.min}); mt.addEventListener('change', () => TUNE.min = parseInt(mt.value) || 0);
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, F('ন্যূনতম ট্রেড (সব)', mt),
    h('button', {class: 'btn g', style: 'align-self:flex-end', on: {click: doSweep}}, '🎛 টিউনিং চালান'))));
  root.append(h('div', {id: 'sweepRes'}));
}
function renderMulti(box, r) {
  const rows = r.rows.map(x => x.note ? '<tr><td>' + x.name + '</td><td colspan="7" class="note">' + x.note + '</td></tr>'
    : '<tr><td>' + x.name + '</td><td>' + x.n + '</td><td class="' + cls(x.net) + '">' + inr(x.net) + '</td><td>' + x.pf.toFixed(2) + '</td><td>' + x.win.toFixed(0) + '%</td><td>' + inr(x.dd) + '</td><td>' + x.rec.toFixed(2) + '</td><td>' + x.pm.toFixed(0) + '%</td></tr>').join('');
  box.innerHTML = '<div class="card"><div class="body"><div class="scroll"><table><tr><th>ইনডেক্স</th><th>ট্রেড</th><th>নেট</th><th>PF</th><th>Win</th><th>DD</th><th>Recov.</th><th>লাভের মাস</th></tr>' + rows + '</table></div></div></div>';
}
async function doSweep() {
  const params = [];
  for (const k of ['a', 'b']) {
    const T = TUNE[k]; if (T.i < 0) continue;
    const vals = rangeVals(T.from, T.to, T.step);
    params.push({path: SW[T.i].path, label: SW[T.i].label, values: vals});
  }
  if (!params.length) return;
  const res = await runJob({kind: 'sweep', settings: S, params}, 'টিউনিং');
  if (res) { LASTSWEEP = res; renderSweep(); }
}
let LASTSWEEP = null;
function renderSweep() {
  const box = $('#sweepRes'); if (!box || !LASTSWEEP) return;
  const R = LASTSWEEP, sorters = {net: r => r.all.net, pf: r => r.all.pf, dd: r => r.all.dd, exp: r => r.all.exp, pm: r => r.all.pm, rec: r => r.all.rec, rr: r => r.all.rr};
  if (!(TUNE.sort in sorters)) TUNE.sort = 'net';
  let rows = R.rows.filter(r => r.all.n >= TUNE.min);
  rows = rows.slice().sort((a, b) => sorters[TUNE.sort](b) - sorters[TUNE.sort](a));
  const sel = h('select', {on: {change: e => { TUNE.sort = e.target.value; renderSweep(); }}});
  [['net', 'সবচেয়ে বেশি নেট'], ['pf', 'সবচেয়ে ভালো PF'], ['rec', 'Recovery (নেট ÷ DD)'], ['dd', 'সবচেয়ে কম Drawdown'], ['pm', 'বেশি লাভজনক মাস %'], ['exp', 'গড় ট্রেড'], ['rr', 'RR']].forEach(([v, t]) => sel.append(h('option', {value: v}, t)));
  sel.value = TUNE.sort;
  box.innerHTML = '';
  box.append(h('h3', {}, 'ফল (' + rows.length + '/' + R.rows.length + ')'), F('সাজান', sel));
  if (!rows.length) { box.append(h('div', {class: 'note'}, 'ন্যূনতম ট্রেড শর্তে কিছু মেলেনি।')); return; }
  const head = R.labels.map(l => '<th>' + l.replace(/\[.*?\]/, '') + '</th>').join('');
  const body = rows.slice(0, 80).map(r => {
    const ok = r.all.net > 0 && r.all.pf >= 1.2 && r.all.pm >= 50;
    const id = R.rows.indexOf(r);
    return '<tr>' + r.vals.map(v => '<td>' + v + '</td>').join('') + '<td>' + r.all.n + '</td><td class="' + cls(r.all.net) + '">' + Math.round(r.all.net) + '</td><td>' + r.all.pf.toFixed(2) + '</td><td>' + r.all.win.toFixed(0) + '%</td><td>' + Math.round(r.all.dd) + '</td><td>' + r.all.rr.toFixed(2) + '</td><td>' + r.all.pm.toFixed(0) + '%</td><td>' + (ok ? '✓' : '') + '</td><td><button class="btn s" data-a="' + id + '">লাগান</button></td></tr>';
  }).join('');
  const t = h('div', {class: 'scroll', html: '<table><tr>' + head + '<th>ট্রেড</th><th>নেট ₹</th><th>PF</th><th>Win%</th><th>DD ₹</th><th>RR</th><th>মাস+</th><th>✓</th><th></th></tr>' + body + '</table>'});
  t.addEventListener('click', e => {
    const b = e.target.closest('button[data-a]'); if (!b) return;
    const r = R.rows[parseInt(b.dataset.a)];
    R.paths.forEach((p, i) => setp(p, r.vals[i]));
    renderBuild(); showTab('build'); $('#status').textContent = 'সেটিং লাগানো হয়েছে, ▶ Run চাপুন';
  });
  drawSweepViz(box, R);
  box.append(t, h('div', {class: 'note'}, '✓ = নেট লাভ, PF ≥ ১.২ এবং অন্তত অর্ধেক মাস লাভে। সবচেয়ে ভালো একটা সংখ্যার দিকে না তাকিয়ে এমন মান বাছুন যার আশেপাশের মানগুলোও ভালো, তাতে ভাগ্যের ওপর নির্ভরতা কমে।'));
}

/* ---------- প্রিসেট ---------- */

/* ---------- 📊 পোর্টফোলিও: একাধিক স্ট্র্যাটেজি একসাথে + কোরিলেশন ---------- */
let PORT = {sel: {}, w: {}, res: null, sellOn: false};
function renderPortfolio(root) {
  const vitems = ((META.vault || {}).items || []);
  const box = h('details', {class: 'card'}), b = h('div', {class: 'body'});
  box.append(h('summary', {style: 'padding:11px 12px;font-weight:600;display:block'}, '📊 পোর্টফোলিও ব্যাকটেস্ট (একাধিক স্ট্র্যাটেজি একসাথে)'));
  if (vitems.length < 1) b.append(h('div', {class: 'note'}, 'আগে কমপক্ষে ২টি স্ট্র্যাটেজি ভল্টে সেভ করুন।'));
  vitems.forEach(it => {
    const n = it.id;
    const cb = h('input', {type: 'checkbox'}); cb.checked = !!PORT.sel[n]; cb.addEventListener('change', () => PORT.sel[n] = cb.checked);
    const w = h('input', {type: 'number', value: PORT.w[n] || 1, min: 0.1, step: 0.5, style: 'width:62px'}); w.addEventListener('change', () => PORT.w[n] = parseFloat(w.value) || 1);
    b.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px;align-items:center'}, cb, h('span', {style: 'flex:1'}, it.name), h('span', {class: 'note', style: 'margin:0'}, 'ওজন ×'), w));
  });
  const fa = h('input', {type: 'date'}), fb = h('input', {type: 'date'});
  b.append(F('শুরু (ঐচ্ছিক)', fa), F('শেষ (ঐচ্ছিক)', fb), h('button', {class: 'btn p', on: {click: async () => {
    const items = vitems.filter(it => PORT.sel[it.id]).map(it => ({id: it.id, name: it.name, type: 'buy', weight: PORT.w[it.id] || 1}));
    if (items.length < 2) { alert('কমপক্ষে ২টি বাছুন'); return; }
    const r = await runJob({kind: 'portfolio', settings: {items, from: fa.value, to: fb.value}}, 'পোর্টফোলিও'); if (r) { PORT.res = r; renderPresets(); }
  }}}, '▶ পোর্টফোলিও চালান'));
  box.append(b); root.append(box);
  const R = PORT.res; if (!R) return;
  const C = R.combined;
  root.append(h('h3', {}, 'যৌথ ফল'));
  root.append(h('div', {class: 'kpis'}, kpiBox('যৌথ নেট', inr(C.net), cls(C.net)), kpiBox('যৌথ Max DD', inr(C.dd), 'neg'), kpiBox('Sharpe', f2(C.sharpe)), kpiBox('Calmar', f2(C.calmar)),
    kpiBox('DD সাশ্রয় (একা-একা যোগফলের তুলনায়)', C.dd_benefit_pct.toFixed(0) + '%'), kpiBox('ট্রেড / PF', C.n + ' / ' + f2(C.pf))));
  root.append(tbl(['স্ট্র্যাটেজি', 'ওজন', 'ট্রেড', 'নেট ₹', 'Max DD', 'Sharpe', 'Calmar'], R.rows.map(x => [x.name, x.w, x.n, pn(x.net), inr(x.dd), f2(x.sharpe), f2(x.calmar)])));
  root.append(h('h3', {}, 'যৌথ ইকুইটি বনাম প্রতিটি স্ট্র্যাটেজি'));
  const cv = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(cv);
  setTimeout(() => {
    const W = cv.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    const all = [R.equity].concat(R.series), mn = Math.min(0, ...all.map(a => Math.min(...a))), mx = Math.max(0, ...all.map(a => Math.max(...a))), n = R.equity.length, Lm = 6, Rm = 50, Tm = 8, Bm = 14;
    const X = i => Lm + (W - Lm - Rm) * i / Math.max(n - 1, 1), Y = v => Tm + (H - Tm - Bm) * (1 - (v - mn) / Math.max(mx - mn, 1));
    g.strokeStyle = '#1c2431'; g.fillStyle = '#7d889b'; g.font = '10px sans-serif';
    for (let k = 0; k <= 3; k++) { const v = mn + (mx - mn) * k / 3; g.beginPath(); g.moveTo(Lm, Y(v)); g.lineTo(W - Rm, Y(v)); g.stroke(); g.fillText(Math.round(v / 1000) + 'k', W - Rm + 4, Y(v) + 3); }
    const cols = ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'];
    R.series.forEach((a, k) => { g.strokeStyle = cols[k % 6]; g.globalAlpha = .75; g.lineWidth = 1.2; g.beginPath(); a.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); });
    g.globalAlpha = 1; g.strokeStyle = '#26c281'; g.lineWidth = 2.4; g.beginPath(); R.equity.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
  }, 0);
  root.append(h('div', {class: 'note', html: 'মোটা সবুজ = যৌথ; বাকিগুলো একেকটি স্ট্র্যাটেজি। ' + R.names.map((nm, k) => '<span style="color:' + ['#f1c40f', '#c678dd', '#56b6c2', '#e5894f', '#98c379', '#e06c9f'][k % 6] + '">■</span> ' + nm.replace(/</g, '&lt;')).join('  ')}));
  root.append(h('h3', {}, '🔗 কোরিলেশন ম্যাট্রিক্স (দৈনিক P&L)'));
  root.append(h('div', {class: 'scroll', html: '<table><tr><th></th>' + R.names.map((_, i) => '<th>S' + (i + 1) + '</th>').join('') + '</tr>' + R.corr.map((row, i) => '<tr><th style="text-align:left">S' + (i + 1) + ' ' + R.names[i].slice(0, 16).replace(/</g, '&lt;') + '</th>' + row.map((v, j) => '<td style="text-align:center;background:' + (i === j ? 'rgba(125,136,155,.25)' : v >= 0 ? 'rgba(255,93,93,' + (Math.abs(v) * .7).toFixed(2) + ')' : 'rgba(38,194,129,' + (Math.abs(v) * .7).toFixed(2) + ')') + '">' + v.toFixed(2) + '</td>').join('') + '</tr>').join('') + '</table>'}));
  root.append(h('div', {class: 'note'}, 'সবুজ/শূন্যের কাছাকাছি = কম কোরিলেশন (ভালো, একে অপরের ড্রডাউন ঢাকে); লাল = একসাথে হারে। ' + R.note));
}
function kpiBox(l, v, c) { return h('div', {class: 'kpi ' + (c === 'neg' ? 'bad' : c === 'pos' ? 'good' : '')}, h('small', {}, l), h('b', {class: c || ''}, v)); }
function renderPresets() {
  const root = $('#t-pre'); root.innerHTML = '';
  const V = META.vault || {folders: [], items: [], trash: 0, dir: ''};
  const act = V.items.find(x => x.id === VLT.active);
  if (VLT.active && !act) setActive(null);
  /* --- Smart Save --- */
  const nm = h('input', {type: 'text', placeholder: 'স্ট্র্যাটেজির নাম'}), nt = h('input', {type: 'text', placeholder: 'নোট (ঐচ্ছিক)'});
  const fsel = h('select', {}, ...V.folders.map(f => h('option', {value: f}, f)));
  if (act) fsel.value = act.folder;
  const sb = h('div', {class: 'body', style: 'padding-top:12px'});
  if (act) sb.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, '📌 লোড করা আছে: ', h('b', {}, act.name)), h('button', {class: 'btn p', on: {click: updateActive}}, '🔄 আপডেট করুন'));
  sb.append(F(act ? 'নতুন কপি হিসেবে সেভ (নাম)' : 'বর্তমান সেটিং সেভ করুন', nm), F('নোট', nt), F('ফোল্ডার', fsel),
    h('button', {class: 'btn ' + (act ? 's' : 'p'), style: 'align-self:flex-end', on: {click: () => saveStrategy(nm.value, nt.value, fsel.value)}}, act ? '💾 নতুন কপি সেভ' : '💾 সেভ'));
  root.append(h('div', {class: 'card'}, sb));
  /* --- পোর্টফোলিও --- */
  renderPortfolio(root);
  /* --- ফোল্ডার চিপ বার --- */
  const chips = h('div', {style: 'display:flex;gap:6px;overflow-x:auto;padding:4px 2px 8px;-webkit-overflow-scrolling:touch'});
  const chip = (label, key, extra) => h('button', {class: 'btn s' + (VLT.folder === key ? ' p' : ''), style: 'white-space:nowrap;flex:0 0 auto;padding:5px 11px', on: {click: async () => { VLT.folder = key; if (key === '__trash') { const r = await api('/api/vault/trash_list', {}); VLT.trashItems = r.items || []; } renderPresets(); }}}, label);
  chips.append(chip('সব (' + V.items.length + ')', 'all'));
  V.folders.forEach(f => chips.append(chip(f + ' (' + V.items.filter(x => x.folder === f).length + ')', f)));
  chips.append(h('button', {class: 'btn s', style: 'white-space:nowrap;flex:0 0 auto;padding:5px 11px', on: {click: async () => { const n = prompt('নতুন ফোল্ডারের নাম'); if (!n) return; const r = await api('/api/vault/folder_create', {name: n}); if (r.error) { alert(r.error); return; } META.vault = r; renderPresets(); }}}, '＋ ফোল্ডার'));
  chips.append(chip('🗑 ট্র্যাশ (' + V.trash + ')', '__trash'));
  root.append(chips);
  if (VLT.folder !== 'all' && VLT.folder !== '__trash' && VLT.folder !== 'সাধারণ') {
    root.append(h('div', {style: 'display:flex;gap:6px;margin-bottom:6px'},
      h('button', {class: 'btn s', on: {click: async () => { const n = prompt('ফোল্ডারের নতুন নাম', VLT.folder); if (!n || n === VLT.folder) return; const r = await api('/api/vault/folder_rename', {old: VLT.folder, new: n}); if (r.error) { alert(r.error); return; } VLT.folder = n; META.vault = r; renderPresets(); }}}, '✎ নাম বদলান'),
      h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + VLT.folder + '" ফোল্ডার মুছবেন? ভেতরের স্ট্র্যাটেজি মুছবে না — "সাধারণ"-এ সরে যাবে।')) return; const r = await api('/api/vault/folder_delete', {name: VLT.folder}); if (r.error) { alert(r.error); return; } VLT.folder = 'all'; META.vault = r; renderPresets(); }}}, '✕ ফোল্ডার মুছুন')));
  }
  /* --- সার্চ + সর্ট --- */
  const q = h('input', {type: 'text', placeholder: '🔍 খুঁজুন…', value: VLT.q}); const so = h('select', {}, h('option', {value: 'upd'}, 'সাম্প্রতিক আপডেট'), h('option', {value: 'net'}, 'সর্বোচ্চ নেট'), h('option', {value: 'pf'}, 'সর্বোচ্চ PF')); so.value = VLT.sort;
  q.addEventListener('input', () => { VLT.q = q.value; drawList(); }); so.addEventListener('change', () => { VLT.sort = so.value; drawList(); });
  root.append(h('div', {style: 'display:flex;gap:8px;margin-bottom:8px'}, q, so));
  const box = h('div'); root.append(box);
  function drawList() {
    box.innerHTML = '';
    const trash = VLT.folder === '__trash';
    let items = trash ? VLT.trashItems : V.items.filter(x => VLT.folder === 'all' || x.folder === VLT.folder);
    const qq = VLT.q.trim().toLowerCase(); if (qq) items = items.filter(x => (x.name + ' ' + (x.note || '')).toLowerCase().includes(qq));
    const key = {upd: x => x.updated || '', net: x => (x.summary && x.summary.net) || -1e12, pf: x => (x.summary && x.summary.pf) || -1e12}[VLT.sort];
    items = items.slice().sort((a, b) => (b.pinned - a.pinned) || (key(a) < key(b) ? 1 : key(a) > key(b) ? -1 : 0));
    if (!items.length) box.append(h('div', {class: 'note'}, trash ? 'ট্র্যাশ ফাঁকা।' : 'এই ফোল্ডারে কিছু নেই।'));
    items.forEach(it => {
      const sm = it.summary;
      const card = h('div', {class: 'card', style: 'margin-bottom:8px;' + (it.id === VLT.active ? 'border-color:#26c281' : '')});
      const b = h('div', {class: 'body'});
      b.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:8px;align-items:center'},
        trash ? h('span', {}, '🗑') : h('button', {class: 'btn s', style: 'padding:2px 8px;color:' + (it.pinned ? '#f5c542' : '#7d889b'), on: {click: async () => { const r = await api('/api/vault/pin', {id: it.id, on: !it.pinned}); META.vault = r; renderPresets(); }}}, it.pinned ? '★' : '☆'),
        h('b', {style: 'flex:1'}, it.name), h('span', {class: 'pill'}, it.folder)));
      b.append(h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, sm ? 'ট্রেড ' + sm.n + ' | নেট ' + inr(sm.net) + ' | PF ' + sm.pf + ' | Win ' + sm.win + '% | DD ' + inr(sm.dd) : 'ব্যাকটেস্ট সারাংশ নেই (সেভের আগে Run দিন)', it.note ? ' — ' + it.note : ''));
      const row = h('div', {style: 'flex:1 1 100%;display:flex;gap:6px;flex-wrap:wrap'});
      if (trash) {
        row.append(h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/vault/restore', {id: it.id}); META.vault = r; const t = await api('/api/vault/trash_list', {}); VLT.trashItems = t.items || []; renderPresets(); }}}, '↩ ফিরিয়ে আনুন'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + it.name + '" স্থায়ীভাবে মুছবেন? আর ফেরানো যাবে না।')) return; await api('/api/vault/purge', {id: it.id}); const r = await api('/api/vault/list', {}); META.vault = r; const t = await api('/api/vault/trash_list', {}); VLT.trashItems = t.items || []; renderPresets(); }}}, '✕ স্থায়ী মুছুন'));
      } else {
        row.append(h('button', {class: 'btn p s', on: {click: async () => { const r = await api('/api/vault/get', {id: it.id}); if (r.error) { alert(r.error); return; } S = fixSettings(r.settings); persist(); setActive(it.id); renderBuild(); showTab('build'); $('#status').textContent = '✓ লোড: ' + it.name; }}}, 'লোড'),
          h('button', {class: 'btn s', on: {click: async () => { const f = prompt('কোন ফোল্ডারে সরাবেন?\n' + V.folders.join(' | '), it.folder); if (!f || f === it.folder) return; const r = await api('/api/vault/move', {id: it.id, folder: f}); if (r.error) { alert(r.error); return; } META.vault = r; renderPresets(); }}}, '📁 সরান'),
          h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/vault/duplicate', {id: it.id}); META.vault = r; renderPresets(); }}}, '⎘ কপি'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm('"' + it.name + '" ট্র্যাশে পাঠাবেন? (পরে ফিরিয়ে আনা যাবে)')) return; const r = await api('/api/vault/delete', {id: it.id}); if (it.id === VLT.active) setActive(null); META.vault = r; renderPresets(); }}}, '🗑 মুছুন'));
      }
      b.append(row); card.append(b); box.append(card);
    });
  }
  drawList();
  root.append(h('div', {class: 'note'}, '📂 ভল্ট ফোল্ডার (ব্যাকআপ নিতে এটা কপি করুন): ', h('code', {}, V.dir || META.vault_dir || ''), ' — কোড আপডেট/git pull-এ এটা মোছে না।'));
  /* --- নমুনা টেমপ্লেট --- */
  const tb = h('div', {class: 'card'}, h('summary', {style: 'padding:11px 12px;font-weight:600;display:block'}, 'নমুনা টেমপ্লেট (শুধু উদাহরণ, নিজের মতো বদলান)')), tbd = h('div', {class: 'body'});
  Object.keys(META.presets.builtin).forEach(k => tbd.append(h('div', {style: 'flex:1 1 100%;display:flex;gap:6px;align-items:center'}, h('span', {style: 'flex:1'}, k), h('button', {class: 'btn s', on: {click: () => { S = fixSettings(META.presets.builtin[k]); persist(); setActive(null); renderBuild(); showTab('build'); }}}, 'লোড'))));
  tb.append(tbd); root.append(tb);
  const ta = h('textarea', {rows: 6, placeholder: 'এখানে JSON পেস্ট করে Import করুন', style: 'font-family:monospace;font-size:11px'});
  root.append(h('div', {class: 'card'}, h('div', {class: 'body', style: 'padding-top:12px'}, ta,
    h('button', {class: 'btn s', on: {click: () => { ta.value = JSON.stringify(S, null, 1); }}}, 'Export (বর্তমান সেটিং)'),
    h('button', {class: 'btn s', on: {click: () => { try { S = fixSettings(JSON.parse(ta.value)); persist(); renderBuild(); showTab('build'); } catch (e) { alert('JSON ঠিক নেই: ' + e.message); } }}}, 'Import'),
    h('button', {class: 'btn d s', on: {click: () => { if (confirm('সব সেটিং ডিফল্টে ফেরাবেন?')) { S = fixSettings(META.defaults); persist(); setActive(null); renderBuild(); showTab('build'); } }}}, 'ডিফল্টে ফেরান'))));
}


function renderDataDatasets(root) {
  root.innerHTML = '';
  if (!META) return;
  const i = META.info;
  if (META.datasets) {
    const ds = META.datasets;
    const sel = h('select', {}, ...ds.map(d => h('option', {value: d.inst, selected: d.inst === i.inst}, d.name + ' — স্পট ' + d.spot_from + ' → ' + d.spot_to + (d.contracts ? ' | অপশন ' + d.done + '/' + d.contracts + ' কন্ট্র্যাক্ট' : ' | অপশন নেই'))));
    const f0 = h('input', {type: 'date', value: i.from || ''}), f1 = h('input', {type: 'date', value: i.to || ''});
    const msg = h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'ইনডেক্স ও সময় বেছে "লোড করুন" চাপুন। তারিখ ফাঁকা = সব ডেটা (লোড হতে কয়েক মিনিট লাগতে পারে, বেশি মেমোরি লাগে)। দরকারে তারিখ সীমা দিন।');
    const btn = h('button', {class: 'btn s'}, '⬇ লোড করুন');
    btn.addEventListener('click', async () => { btn.disabled = true; const ok = await loadDS(sel.value, f0.value, f1.value, msg); if (!ok) btn.disabled = false; });
    root.append(h('div', {class: 'h2'}, 'ডেটাসেট বেছে নিন'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, F('ইনডেক্স', sel), F('শুরু (ঐচ্ছিক)', f0), F('শেষ (ঐচ্ছিক)', f1), btn, msg)));
  }
  if (i.mode === 'db') {
    const log = h('pre', {class: 'note', style: 'flex:1 1 100%;max-height:220px;overflow:auto;font-size:11px;white-space:pre-wrap;margin:0'}, 'আপডেটে স্পট, ফিউচার ভলিউম ও অপশনের নতুন অংশ নামে। প্রথমবার বা বেশি দিন বাকি থাকলে সময় লাগে। চলার সময় এই পাতা খোলা রাখুন।');
    const ub = h('button', {class: 'btn g'}, '🔄 ডেটা আপডেট');
    const poll = async () => {
      if (!document.body.contains(log)) return;
      const s = await api('/api/update/status');
      if (s.log && s.log.length) { log.textContent = s.log.join('\n'); log.scrollTop = log.scrollHeight; }
      if (s.running) { ub.disabled = true; setTimeout(poll, 3000); }
      else { ub.disabled = false; if (s.log && s.log.length) log.textContent += '\n\n✔ শেষ। নতুন ডেটা দেখতে ওপরের "লোড করুন" চাপুন।'; }
    };
    ub.addEventListener('click', async () => { const r = await api('/api/update', {}); if (r.error) { alert(r.error); return; } poll(); });
    poll();
    root.append(h('div', {class: 'h2'}, 'ডেটা আপডেট'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, ub, log)));
  }
  root.append(h('div', {class: 'h2'}, 'লোড করা ডেটা'));
  root.append(h('div', {class: 'kpis'},
    [['স্পট রেঞ্জ', i.spot_from + ' → ' + i.spot_to], ['ট্রেডিং দিন', i.spot_days], ['এক্সপায়ারি', i.expiries.length], ['কন্ট্র্যাক্ট', i.contracts]]
      .map(([k, v]) => h('div', {class: 'kpi'}, h('small', {}, k), h('b', {}, String(v))))));
  const rows = i.expiries.map(e => '<tr><td>' + e.expiry + '</td><td>' + (e.lot || '–') + '</td><td>' + e.from + ' → ' + e.to + '</td><td>' + e.ce + '/' + e.pe + '</td></tr>').join('');
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {class: 'scroll', style: 'flex:1 1 100%', html: '<table><thead><tr><th>এক্সপায়ারি</th><th>লট</th><th>রেঞ্জ</th><th>CE/PE স্ট্রাইক</th></tr></thead><tbody>' + rows + '</tbody></table>'}))));
  root.append(h('div', {class: 'h2'}, 'পরিকল্পিত (এখনো তৈরি হয়নি)'));
  [['অটো ডেটা ডাউনলোডার', 'স্পট, ফিউচার, প্রিমিয়াম ও স্টকের ডেটা এক জায়গা থেকে আপডেট'],
   ['স্টক স্ক্যানার', 'Nifty 50 থেকে স্টক বেছে স্ট্র্যাটেজি লাগানো; যেদিন যে স্টকে সেটআপ আগে রেডি হয়, সেখানে এন্ট্রি'],
   ['লাইভ / পেপার সিগন্যাল', 'রোজকার সিগন্যাল ও পেপার ট্রেড ট্র্যাক']]
    .forEach(([t, d]) => root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%'}, h('b', {}, t), h('span', {class: 'pill soon'}, 'শীঘ্রই')), h('div', {class: 'note', style: 'flex:1 1 100%'}, d)))));
}




/* ---------- Data Manager ওয়ার্কস্পেস (৬ ট্যাব) ---------- */
const DMS = {tab: 'ds'};
const DMT = [['ds', 'Datasets', 'data'], ['qa', 'Quality', 'shield'], ['pv', 'Providers', 'globe'], ['st', 'Storage', 'wallet'], ['io', 'Import / Export', 'paper'], ['lg', 'Logs & Symbols', 'bell']];
const dmApi = (p, b) => api('/api/dm/' + p, b);
const fmtB = n => n > 1e9 ? (n / 1e9).toFixed(2) + ' GB' : n > 1e6 ? (n / 1e6).toFixed(1) + ' MB' : (n / 1e3).toFixed(0) + ' KB';
async function renderData() {
  const root = $('#t-data'); root.innerHTML = ''; if (!META) return;
  const body = h('div', {});
  root.append(h('div', {class: 'seg'}, DMT.map(([k, l, i]) => h('button', {class: DMS.tab === k ? 'on' : '', html: ic(i) + '<span>' + l + '</span>', on: {click: () => { DMS.tab = k; renderData(); }}}))), body);
  try {
    if (DMS.tab === 'ds') { const box = h('div', {}); body.append(box); renderDataDatasets(box); return; }
    if (DMS.tab === 'qa') {
      const r = await dmApi('health'); if (!r.loaded) return body.append(emptyState('ডেটা লোড নেই', 'Datasets ট্যাবে ডেটা লোড করুন'));
      const sc = r.score; const chk = (l, v, ok, hint) => h('div', {class: 'chk ' + (ok ? 'ok' : 'bad')}, h('span', {html: ic(ok ? 'shield' : 'bell')}), h('div', {}, h('b', {}, l), h('small', {}, hint)), h('em', {}, v));
      body.append(h('div', {class: 'hgrid'}, h('div', {class: 'card', style: 'padding:12px;text-align:center'}, gauge(sc, 'Data quality'), h('div', {class: 'note'}, r.candles.toLocaleString() + ' ক্যান্ডেল · ' + r.days + ' দিন · ' + r.from + ' → ' + r.to + ' · ' + r.base_tf + ' মিনিট')),
        h('div', {}, chk('ডুপ্লিকেট টাইমস্ট্যাম্প', r.duplicates, r.duplicates === 0, 'একই সময়ে একাধিক ক্যান্ডেল'), chk('মিসিং ক্যান্ডেল (আনুমানিক)', r.missing_candles, r.missing_candles === 0, r.gap_events + ' টি ফাঁক (দিনের ভেতরে)'),
          chk('অবৈধ OHLC', r.invalid_ohlc, r.invalid_ohlc === 0, 'High<Low, ০/ঋণাত্মক দাম, বডি বাইরে'), chk('৫%+ লাফ', r.jumps_5pct, r.jumps_5pct === 0, 'এক ক্যান্ডেলে অস্বাভাবিক চাল — স্প্লিট/ভুল ডেটা হতে পারে'), chk('উইকএন্ড দিন', r.weekend_days, r.weekend_days === 0, 'শনি/রবি'), chk('ভলিউম', r.has_volume ? 'আছে' : 'নেই', r.has_volume, 'VWAP/ভলিউম-শর্তে লাগে'))),
        r.short_days.length ? h('div', {}, h('div', {class: 'h2'}, 'ক্যান্ডেল-কম দিন'), h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['তারিখ', 'আছে', 'প্রত্যাশিত'].map(x => h('th', {}, x)))), h('tbody', {}, r.short_days.map(d => h('tr', {}, h('td', {}, d.day), h('td', {}, d.n), h('td', {}, d.exp))))))) : null);
    }
    if (DMS.tab === 'pv') {
      const r = await dmApi('providers'); const stC = {active: 'g', idle: 'n', down: 'r', token: 'y', none: 'n', fallback: 'y'}, stT = {active: 'সক্রিয়', idle: 'অপেক্ষায়', down: 'ত্রুটি', token: 'টোকেন আছে', none: 'সংযুক্ত নয়', fallback: 'ফলব্যাক'};
      body.append(h('div', {class: 'note'}, 'মোড: ' + (r.mode || '—') + ' · স্টোর: ' + r.store + ' · ক্যাশ এন্ট্রি: ' + r.cache_entries), r.items.map(p => h('div', {class: 'card prov'}, h('div', {}, h('b', {}, p.name), h('small', {}, p.detail)), h('span', {class: 'badge ' + stC[p.state]}, (p.live ? '' : '') + stT[p.state]))),
        h('div', {class: 'frow'}, h('label', {}, 'পছন্দের মার্কেট-ডেটা উৎস', h('select', {on: {change: async e => { await mk('source', {pref: e.target.value}); renderData(); }}}, ['yahoo', 'demo'].map(v => h('option', {value: v, selected: v === r.pref}, v)))),
          h('button', {class: 'btn', on: {click: async () => { const x = await api('/api/live/test', {inst: (META.info || {}).inst || 'N50'}); alert(JSON.stringify(x, null, 1).slice(0, 700)); }}}, 'Upstox কানেকশন টেস্ট')),
        h('div', {class: 'note'}, 'LIVE ব্যাজ শুধু তখনই — যখন আসল ফিড সক্রিয়। এখানে কোনো উৎস চালু না হলে স্ট্যাটাসে "সংযুক্ত নয়" দেখাবে, নকল LIVE নয়।'));
    }
    if (DMS.tab === 'st') {
      const r = await dmApi('storage'), tot = r.total_bytes || 1;
      body.append(h('div', {class: 'kpirow'}, h('div', {class: 'kpi'}, h('small', {}, 'মোট ডেটা-ফাইল'), h('b', {}, fmtB(r.total_bytes))), r.disk ? h('div', {class: 'kpi'}, h('small', {}, 'ডিস্কে ফাঁকা'), h('b', {}, fmtB(r.disk.free))) : null),
        h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['ফাইল', 'ফোল্ডার', 'সাইজ', ''].map(x => h('th', {}, x)))), h('tbody', {}, r.files.sort((a, b) => b.bytes - a.bytes).map(f => h('tr', {}, h('td', {}, f.name), h('td', {}, f.dir), h('td', {}, fmtB(f.bytes)), h('td', {style: 'width:30%'}, h('div', {class: 'bar2'}, h('i', {style: 'width:' + Math.max(2, f.bytes / tot * 100) + '%'})))))))));
    }
    if (DMS.tab === 'io') {
      const out = h('div', {}), fi = h('input', {type: 'file', accept: '.csv,text/csv', on: {change: async e => { const f = e.target.files[0]; if (!f) return; out.innerHTML = ''; const txt = await f.text(); const r = await dmApi('validate', {text: txt});
        out.append(h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, r.ok ? 'ফাইল ঠিক আছে' : 'সমস্যা পাওয়া গেছে'), h('div', {class: 'note'}, r.error || (r.rows + ' সারি · ' + r.first + ' → ' + r.last + ' · ডুপ্লিকেট ' + r.duplicates + ' · অবৈধ OHLC ' + r.invalid_ohlc + ' · পার্স-ব্যর্থ ' + r.unparsable + ' · ক্রমভঙ্গ ' + r.out_of_order + (r.has_volume ? '' : ' · ভলিউম নেই'))))); }}});
      body.append(h('div', {class: 'h2'}, 'CSV যাচাই (আপলোড হয় না — শুধু পরীক্ষা)'), h('div', {class: 'card', style: 'padding:12px'}, h('div', {class: 'note'}, 'প্রত্যাশিত কলাম: datetime, open, high, low, close[, volume]। লোডের আগে সমস্যা ধরতে এটা চালান।'), fi), out,
        h('div', {class: 'h2'}, 'এক্সপোর্ট'), h('div', {class: 'card', style: 'padding:12px'}, h('div', {class: 'note'}, 'বর্তমানে লোড-করা স্পট ক্যান্ডেল CSV হিসেবে নামান।'), h('a', {class: 'btn p', href: '/api/dm/export.csv', download: 'spot_export.csv'}, 'স্পট CSV ডাউনলোড')),
        h('div', {class: 'note'}, 'ডেটা আমদানি (লোড) বর্তমানে --spot/--db স্টার্ট-আর্গুমেন্ট বা Datasets ট্যাবের আপডেটার দিয়ে হয়; ব্রাউজার-আপলোড থেকে সরাসরি রিপ্লেস করা হয় না — নিরাপত্তার জন্য।'));
    }
    if (DMS.tab === 'lg') {
      const l = await dmApi('logs'), u = await mk('universe');
      body.append(h('div', {class: 'h2'}, 'রিফ্রেশ / আপডেট লগ'), h('pre', {class: 'logbox'}, (l.update.length ? l.update.join('\n') : 'এখনও কোনো আপডেট চালানো হয়নি') + '\n\n[মার্কেট-ডেটা শেষ ত্রুটি]\n' + (Object.keys(l.market).length ? JSON.stringify(l.market, null, 1) : 'কোনো ত্রুটি নেই')),
        h('div', {class: 'h2'}, 'সিম্বল ইউনিভার্স (' + u.items.length + ')'), h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Symbol', 'সেক্টর', 'Yahoo টিকার', 'এক্সচেঞ্জ'].map(x => h('th', {}, x)))), h('tbody', {}, u.items.map(x => h('tr', {}, h('td', {}, h('b', {}, x.sym)), h('td', {}, x.sector), h('td', {}, x.sym.replace('&', '%26') + '.NS'), h('td', {}, 'NSE')))))));
    }
  } catch (e) { body.append(emptyState('ডেটা পাওয়া যায়নি', String(e))); }
}
/* ---------- Optimize: 2D Heatmap ও 1D স্টেবিলিটি কার্ভ ---------- */
let HMM = 'net';
const HM_METRICS = {net: ['নেট ₹', r => r.all.net], pf: ['Profit Factor', r => r.all.pf], rec: ['Recovery', r => r.all.rec], dd: ['Max DD (কম লস = ভালো)', r => r.all.dd], win: ['Win %', r => r.all.win], test: ['TEST নেট ₹', r => r.test.net]};
function hmColor(t) { t = Math.max(0, Math.min(1, t)); const a = t < .5 ? [214, 69, 65] : [241, 196, 15], b = t < .5 ? [241, 196, 15] : [38, 194, 129], k = t < .5 ? t * 2 : (t - .5) * 2; return 'rgb(' + a.map((x, i) => Math.round(x + (b[i] - x) * k)).join(',') + ')'; }
function drawSweepViz(box, R) {
  if (R.paths.length > 2) return;
  const wrap = h('div'); box.append(h('h3', {}, R.paths.length === 2 ? '🟩 2D Parameter Heatmap' : '📈 স্টেবিলিটি কার্ভ (প্ল্যাটো খুঁজুন)'), wrap);
  const sel = h('select', {on: {change: e => { HMM = e.target.value; draw(); }}}, ...Object.entries(HM_METRICS).map(([k, v]) => h('option', {value: k}, v[0]))); sel.value = HMM;
  wrap.append(F('মেট্রিক', sel)); const area = h('div'); wrap.append(area);
  function draw() {
    area.innerHTML = ''; const f = HM_METRICS[HMM][1], rows = R.rows.filter(r => r.all.n >= 1);
    if (!rows.length) return;
    if (R.paths.length === 2) {
      const xs = [...new Set(rows.map(r => r.vals[0]))].sort((a, b) => a - b), ys = [...new Set(rows.map(r => r.vals[1]))].sort((a, b) => a - b), m = {};
      rows.forEach(r => m[r.vals[0] + '|' + r.vals[1]] = r);
      const vs = rows.map(f), mn = Math.min(...vs), mx = Math.max(...vs);
      let html = '<table style="border-collapse:separate;border-spacing:2px"><tr><th>' + R.labels[1].replace(/\[.*?\]/, '') + ' ↓ / ' + R.labels[0].replace(/\[.*?\]/, '') + ' →</th>' + xs.map(x => '<th>' + x + '</th>').join('') + '</tr>';
      ys.forEach(y => { html += '<tr><th>' + y + '</th>' + xs.map(x => { const r = m[x + '|' + y]; if (!r) return '<td></td>'; const v = f(r); return '<td data-k="' + x + '|' + y + '" style="background:' + hmColor((v - mn) / Math.max(mx - mn, 1e-9)) + ';color:#06140c;text-align:center;font-weight:600;cursor:pointer;padding:6px 3px;border-radius:5px;font-size:11px">' + (Math.abs(v) >= 1000 ? Math.round(v / 1000) + 'k' : (Math.abs(v) < 10 ? v.toFixed(2) : Math.round(v))) + '</td>'; }).join('') + '</tr>'; });
      const t = h('div', {class: 'scroll', html: html + '</table>'}); const det = h('div');
      t.addEventListener('click', e => { const td = e.target.closest('td[data-k]'); if (!td) return; const r = m[td.dataset.k]; det.innerHTML = '';
        det.append(tbl(['', 'সব', 'Train', 'Test'], [['ট্রেড', r.all.n, r.train.n, r.test.n], ['নেট', pn(r.all.net), pn(r.train.net), pn(r.test.net)], ['PF', f2(r.all.pf), f2(r.train.pf), f2(r.test.pf)], ['Win%', r.all.win.toFixed(0), r.train.win.toFixed(0), r.test.win.toFixed(0)], ['DD', inr(r.all.dd), inr(r.train.dd), inr(r.test.dd)]]));
        det.append(h('button', {class: 'btn p', on: {click: () => { R.paths.forEach((p, i) => setp(p, r.vals[i])); renderBuild(); showTab('build'); $('#status').textContent = 'সেটিং লাগানো হয়েছে, ▶ Run চাপুন'; }}}, '✔ এই সেটিং প্রয়োগ (' + r.vals.join(', ') + ')')); });
      area.append(t, det, h('div', {class: 'note'}, 'লাল = খারাপ, সবুজ = ভালো। একক উজ্জ্বল সবুজ ঘর (চারপাশে লাল) = স্পাইক, ওভারফিটের ঝুঁকি; পাশাপাশি অনেক সবুজ ঘরের চওড়া এলাকা = টেকসই প্ল্যাটো — তার মাঝখান থেকে বাছুন।'));
    } else {
      const cv = h('canvas', {style: 'width:100%;height:200px;background:#10151d;border-radius:10px'}); area.append(cv, h('div', {class: 'note'}, 'সবুজ = মেট্রিক; হলুদ ড্যাশ = ৩-বিন্দু গড় (স্মুথ); নীল রেখা = এখনকার মান। মসৃণ উঁচু এলাকা চাই, একক চূড়া নয়।'));
      const rs = rows.slice().sort((a, b) => a.vals[0] - b.vals[0]), v = rs.map(f), sm = v.map((_, i) => { const a = v.slice(Math.max(0, i - 1), i + 2); return a.reduce((x, y) => x + y, 0) / a.length; });
      setTimeout(() => {
        const W = cv.clientWidth || 340, H = 200, dpr = Math.min(window.devicePixelRatio || 1, 2); cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
        const mn = Math.min(...v, ...sm), mx = Math.max(...v, ...sm), x0 = rs[0].vals[0], x1 = rs[rs.length - 1].vals[0], L = 34, R_ = 8, T = 10, B = 20;
        const X = a => L + (W - L - R_) * (rs.length === 1 ? .5 : (a - x0) / Math.max(x1 - x0, 1e-9)), Y = a => T + (H - T - B) * (1 - (a - mn) / Math.max(mx - mn, 1e-9));
        g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'right'; g.fillText(Math.abs(mx) < 10 ? mx.toFixed(2) : Math.round(mx), L - 3, T + 6); g.fillText(Math.abs(mn) < 10 ? mn.toFixed(2) : Math.round(mn), L - 3, H - B);
        g.textAlign = 'center'; rs.forEach((r, i) => { if (rs.length < 14 || i % 2 === 0) g.fillText(r.vals[0], X(r.vals[0]), H - 6); });
        const cur = getp(R.paths[0]); if (isFinite(cur)) { g.strokeStyle = '#4f9cff'; g.beginPath(); g.moveTo(X(cur), T); g.lineTo(X(cur), H - B); g.stroke(); }
        const ln = (arr, col, dash) => { g.strokeStyle = col; g.setLineDash(dash); g.lineWidth = 2; g.beginPath(); arr.forEach((a, i) => i ? g.lineTo(X(rs[i].vals[0]), Y(a)) : g.moveTo(X(rs[i].vals[0]), Y(a))); g.stroke(); g.setLineDash([]); };
        ln(sm, '#f1c40f', [5, 3]); ln(v, '#26c281', []); g.fillStyle = '#26c281'; rs.forEach((r, i) => { g.beginPath(); g.arc(X(r.vals[0]), Y(v[i]), 3, 0, 7); g.fill(); });
      }, 0);
    }
  }
  draw();
}

/* ---------- 🧩 Option Selling Lab (Sensibull-ধাঁচ) ---------- */
let SELLP = null, SELLW = {spot: 0, iv: 0, day: 0};
function jN(x) { const t = 1 / (1 + 0.2316419 * Math.abs(x)), p = t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429)))), c = 1 - Math.exp(-x * x / 2) / Math.sqrt(2 * Math.PI) * p; return x >= 0 ? c : 1 - c; }
function jP(S, K, T, s, typ, r) {
  if (T <= 1e-6) return Math.max(typ === 'CE' ? S - K : K - S, 0);
  const q = s * Math.sqrt(T), d1 = (Math.log(S / K) + (r + s * s / 2) * T) / q, d2 = d1 - q;
  return typ === 'CE' ? S * jN(d1) - K * Math.exp(-r * T) * jN(d2) : K * Math.exp(-r * T) * jN(-d2) - S * jN(-d1);
}
function jG(S, K, T, s, typ, r) {
  T = Math.max(T, 1e-6); const q = s * Math.sqrt(T), d1 = (Math.log(S / K) + (r + s * s / 2) * T) / q, d2 = d1 - q, pdf = Math.exp(-d1 * d1 / 2) / Math.sqrt(2 * Math.PI);
  const delta = typ === 'CE' ? jN(d1) : jN(d1) - 1, vega = S * pdf * Math.sqrt(T) / 100;
  let th = -S * pdf * s / (2 * Math.sqrt(T)); th += typ === 'CE' ? -r * K * Math.exp(-r * T) * jN(d2) : r * K * Math.exp(-r * T) * jN(-d2);
  return {delta, vega, theta: th / 365};
}
function payoffCalc(P, w) {
  const sg = l => l.act === 'BUY' ? 1 : -1, S0 = P.spot, Tt = Math.max(P.T_days - w.day, 0) / 365, iv0 = P.atm_iv / 100;
  const lo = S0 * 0.82, hi = S0 * 1.18, N = 260, xs = [], ex = [], t0 = [];
  for (let i = 0; i <= N; i++) {
    const S = lo + (hi - lo) * i / N; xs.push(S); let a = 0, b = 0;
    P.legs.forEach(l => {
      const iv = Math.max(((l.iv || P.atm_iv) / 100) * (1 + w.iv / 100), 0.02), q = l.qty * sg(l), intr = Math.max(l.opt === 'CE' ? S - l.strike : l.strike - S, 0);
      a += q * (intr - l.premium);
      const Tl = Math.max((l.T_days - w.day), 0) / 365; b += q * (jP(S, l.strike, Tl, iv, l.opt, P.rf) - l.premium);
    });
    ex.push(a); t0.push(b);
  }
  const mx = Math.max(...ex), mn = Math.min(...ex);
  const slopeL = ex[1] - ex[0], slopeR = ex[N] - ex[N - 1];
  const be = []; for (let i = 1; i <= N; i++) if ((ex[i - 1] < 0) !== (ex[i] < 0)) be.push(xs[i - 1] + (xs[i] - xs[i - 1]) * (0 - ex[i - 1]) / (ex[i] - ex[i - 1]));
  // POP: লগ-নরমাল (শূন্য ড্রিফট) ও বর্তমান IV
  const sd = iv0 * Math.sqrt(P.T_days / 365); let pop = 0, tot = 0;
  for (let i = 0; i <= N; i++) { const z = (Math.log(xs[i] / S0) + sd * sd / 2) / sd, wt = Math.exp(-z * z / 2) / xs[i]; tot += wt; if (ex[i] > 0) pop += wt; }
  const Sx = S0 * (1 + w.spot / 100); let nd = 0, nt = 0, nv = 0, ng = 0;
  P.legs.forEach(l => { const iv = Math.max(((l.iv || P.atm_iv) / 100) * (1 + w.iv / 100), 0.02), g = jG(Sx, l.strike, Math.max(l.T_days - w.day, 0) / 365, iv, l.opt, P.rf), q = l.qty * sg(l); nd += g.delta * q; nt += g.theta * q; nv += g.vega * q; });
  let now = 0; P.legs.forEach(l => { const iv = Math.max(((l.iv || P.atm_iv) / 100) * (1 + w.iv / 100), 0.02), q = l.qty * sg(l); now += q * (jP(Sx, l.strike, Math.max(l.T_days - w.day, 0) / 365, iv, l.opt, P.rf) - l.premium); });
  return {xs, ex, t0, mx, mn, unlimLoss: slopeL < -1e-6 && ex[0] < 0 || slopeR < -1e-6, unlimProfit: slopeL < -1e-6 && ex[0] > 0 || slopeR > 1e-6, be, pop: 100 * pop / tot, sd, nd, nt, nv, now, Sx};
}
function drawPayoff() {
  const box = $('#sell_pay'); if (!box) return; box.innerHTML = ''; const P = SELLP; if (!P) return;
  box.append(h('h3', {}, '📉 Payoff — ' + P.date + ' এন্ট্রি, এক্সপায়ারি ' + P.expiry + ' (' + P.T_days + ' দিন বাকি)'));
  box.append(tbl(['লেগ', 'স্ট্রাইক', 'লট/Qty', 'প্রিমিয়াম', 'IV%', 'Δ', 'Θ/দিন', 'ν'], P.legs.map(l => [l.act + ' ' + l.opt + (l.role === 'hedge' ? ' (হেজ)' : ''), l.strike, l.lots + ' / ' + l.qty, '₹' + l.premium, l.iv == null ? '–' : l.iv, l.delta, l.theta, l.vega])));
  const cv = h('canvas', {style: 'width:100%;height:260px;background:#10151d;border-radius:10px;touch-action:none'}); box.append(cv);
  const out = h('div'); const mk = (lb, key, mn, mx, st) => { const i = h('input', {type: 'range', min: mn, max: mx, step: st, value: SELLW[key], style: 'width:100%'}); const sp = h('span', {}, SELLW[key]); i.addEventListener('input', () => { SELLW[key] = parseFloat(i.value); sp.textContent = SELLW[key]; redraw(); }); return h('label', {class: 'f', style: 'flex:1 1 100%'}, h('span', {}, lb + ': ', sp), i); };
  box.append(h('div', {class: 'card'}, h('div', {class: 'body'}, mk('স্পট পরিবর্তন %', 'spot', -5, 5, 0.1), mk('IV পরিবর্তন % (আপেক্ষিক)', 'iv', -20, 20, 1), mk('দিন এগোনো (DTE ক্ষয়)', 'day', 0, Math.max(0, Math.floor(P.T_days)), 0.25))));
  box.append(out);
  function redraw() {
    const C = payoffCalc(P, SELLW), W = cv.clientWidth || 340, H = 260, dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
    const L = 8, R = 8, Tp = 10, B = 22, all = C.ex.concat(C.t0), mn = Math.min(...all, 0), mx = Math.max(...all, 0), x0 = C.xs[0], x1 = C.xs[C.xs.length - 1];
    const X = v => L + (W - L - R) * (v - x0) / (x1 - x0), Y = v => Tp + (H - Tp - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
    g.fillStyle = 'rgba(86,182,194,.10)'; g.fillRect(X(P.spot - 2 * C.sd * P.spot), Tp, X(P.spot + 2 * C.sd * P.spot) - X(P.spot - 2 * C.sd * P.spot), H - Tp - B);
    g.fillStyle = 'rgba(86,182,194,.16)'; g.fillRect(X(P.spot - C.sd * P.spot), Tp, X(P.spot + C.sd * P.spot) - X(P.spot - C.sd * P.spot), H - Tp - B);
    g.strokeStyle = '#2f4a3b'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center';
    for (let k = 0; k <= 4; k++) { const v = x0 + (x1 - x0) * k / 4; g.fillText(Math.round(v), X(v), H - 8); }
    g.textAlign = 'left'; g.fillText(Math.round(mx).toLocaleString('en-IN'), L + 2, Tp + 8); g.fillText(Math.round(mn).toLocaleString('en-IN'), L + 2, H - B - 3);
    const line = (arr, col, dash, w) => { g.strokeStyle = col; g.lineWidth = w; g.setLineDash(dash); g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(C.xs[i]), Y(v)) : g.moveTo(X(C.xs[i]), Y(v))); g.stroke(); g.setLineDash([]); };
    line(C.ex, '#26c281', [], 2); line(C.t0, '#f1c40f', [5, 3], 2);
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(P.spot), Tp); g.lineTo(X(P.spot), H - B); g.stroke(); g.setLineDash([]);
    g.strokeStyle = '#ff9f43'; g.beginPath(); g.moveTo(X(C.Sx), Tp); g.lineTo(X(C.Sx), H - B); g.stroke();
    out.innerHTML = '';
    const fm = v => inr(v), lim = (v, un) => un ? 'অসীম (হেজ নেই)' : fm(v);
    out.append(tbl(['পে-অফ সারাংশ', ''], [
      ['সর্বোচ্চ লাভ (এক্সপায়ারি)', lim(C.mx, C.unlimProfit)], ['সর্বোচ্চ লস (এক্সপায়ারি)', lim(C.mn, C.unlimLoss)],
      ['ব্রেকইভেন', C.be.length ? C.be.map(v => Math.round(v)).join(' / ') : '–'], ['লাভের সম্ভাবনা (POP, IV-ভিত্তিক)', C.pop.toFixed(0) + '%'],
      ['±1SD / ±2SD রেঞ্জ', Math.round(P.spot * (1 - C.sd)) + '–' + Math.round(P.spot * (1 + C.sd)) + ' / ' + Math.round(P.spot * (1 - 2 * C.sd)) + '–' + Math.round(P.spot * (1 + 2 * C.sd))],
      ['এখনকার (T+0) P&L এই স্লাইডারে', pn(C.now)], ['Net Δ (qty)', C.nd.toFixed(1)], ['Net Θ প্রতিদিন', pn(C.nt)], ['Net ν প্রতি ১ vol-pt', pn(C.nv)], ['আনুমানিক মার্জিন', inr(P.margin)]]));
    out.append(h('div', {class: 'note'}, 'সবুজ কঠিন = এক্সপায়ারি পে-অফ; হলুদ ড্যাশ = T+0 (Black-Scholes); নীলচে ব্যান্ড = ±1SD/±2SD; ধূসর রেখা = এন্ট্রির স্পট, কমলা = স্লাইডারের স্পট। POP/IV কেবল মডেল-অনুমান, ভবিষ্যদ্বাণী নয়।'));
  }
  setTimeout(redraw, 0);
  /* Greeks কার্ভ (স্পট বনাম Net Δ / Net Θ) ও IV স্কিউ */
  const gb = h('div'); box.append(gb);
  const gcv = h('canvas', {style: 'width:100%;height:200px;background:#10151d;border-radius:10px'});
  gb.append(h('h3', {}, '📐 Greeks কার্ভ — স্পট বনাম Net Δ (সবুজ) ও Net Θ/দিন (হলুদ)'), gcv);
  setTimeout(() => {
    const W = gcv.clientWidth || 340, H = 200, dpr = Math.min(window.devicePixelRatio || 1, 2); gcv.width = W * dpr; gcv.height = H * dpr; const g = gcv.getContext('2d'); g.scale(dpr, dpr);
    const sg = l => l.act === 'BUY' ? 1 : -1, lo = P.spot * 0.9, hi = P.spot * 1.1, N = 120, xs = [], dl = [], th = [];
    for (let i = 0; i <= N; i++) { const S = lo + (hi - lo) * i / N; let a = 0, b = 0; P.legs.forEach(l => { const iv = Math.max((l.iv || P.atm_iv) / 100, 0.02), gg = jG(S, l.strike, Math.max(l.T_days, 0.01) / 365, iv, l.opt, P.rf), q = l.qty * sg(l); a += gg.delta * q; b += gg.theta * q; }); xs.push(S); dl.push(a); th.push(b); }
    const L = 6, Rr = 6, Tp = 8, B = 20, X = v => L + (W - L - Rr) * (v - lo) / (hi - lo);
    const sc = (arr, y0, y1) => { const mn = Math.min(...arr, 0), mx = Math.max(...arr, 0), rg = Math.max(mx - mn, 1e-9); return v => y0 + (y1 - y0) * (1 - (v - mn) / rg); };
    const Yd = sc(dl, Tp, H - B), Yt = sc(th, Tp, H - B);
    g.strokeStyle = '#2f4a3b'; g.beginPath(); g.moveTo(L, Yd(0)); g.lineTo(W - Rr, Yd(0)); g.stroke();
    const ln = (arr, Y, col) => { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(xs[i]), Y(v)) : g.moveTo(X(xs[i]), Y(v))); g.stroke(); };
    ln(dl, Yd, '#26c281'); ln(th, Yt, '#f1c40f');
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(P.spot), Tp); g.lineTo(X(P.spot), H - B); g.stroke(); g.setLineDash([]);
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'center'; for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; g.fillText(Math.round(v), X(v), H - 6); }
  }, 0);
  const sk = h('div'); box.append(sk);
  box.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn s', on: {click: async () => {
    const r = await api('/api/sell/chain', {date: P.date, time: P.time || '09:20'}); sk.innerHTML = '';
    if (r.error) { sk.append(h('div', {class: 'warn'}, r.error)); return; }
    sk.append(h('h3', {}, '📈 IV স্কিউ — ' + r.time + ' · স্পট ' + Math.round(r.spot) + ' · এক্সপায়ারি ' + r.expiry));
    const c2 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); sk.append(c2);
    const W = c2.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c2.width = W * dpr; c2.height = H * dpr; const g = c2.getContext('2d'); g.scale(dpr, dpr);
    const rows = r.rows.filter(x => x.iv != null), ks = rows.map(x => x.strike), k0 = Math.min(...ks), k1 = Math.max(...ks), iv0 = Math.min(...rows.map(x => x.iv)), iv1 = Math.max(...rows.map(x => x.iv));
    const X = v => 36 + (W - 44) * (v - k0) / Math.max(k1 - k0, 1), Y = v => 10 + (H - 32) * (1 - (v - iv0) / Math.max(iv1 - iv0, 0.01));
    g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'right'; [iv0, (iv0 + iv1) / 2, iv1].forEach(v => g.fillText(v.toFixed(1) + '%', 32, Y(v) + 3));
    g.textAlign = 'center'; for (let k = 0; k <= 4; k++) { const v = k0 + (k1 - k0) * k / 4; g.fillText(Math.round(v), X(v), H - 6); }
    [['CE', '#26c281'], ['PE', '#ff5d5d']].forEach(([t, col]) => { g.strokeStyle = col; g.lineWidth = 2; g.beginPath(); let f = true; rows.filter(x => x.opt === t).forEach(x => { f ? g.moveTo(X(x.strike), Y(x.iv)) : g.lineTo(X(x.strike), Y(x.iv)); f = false; }); g.stroke(); g.fillStyle = col; g.textAlign = 'left'; g.fillText(t, t === 'CE' ? 44 : 70, 14); });
    g.strokeStyle = '#8b96a8'; g.setLineDash([3, 3]); g.beginPath(); g.moveTo(X(r.spot), 8); g.lineTo(X(r.spot), H - 20); g.stroke(); g.setLineDash([]);
    sk.append(h('div', {class: 'note'}, 'স্ট্রাইকওয়ার্ক Black-Scholes IV (সবুজ CE, লাল PE; ড্যাশ = স্পট)। ডেটাবেসে OI নেই বলে Strike-wise OI চার্ট সম্ভব নয়।'));
  }}}, '📈 IV স্কিউ দেখুন'))));
}
/* ---------- মার্কেট স্ক্রিনের সাধারণ সরঞ্জাম ---------- */
const mk = (p, b) => api('/api/mkt/' + p, b || {});
const demoBadge = (d, err) => d ? h('span', {class: 'demo', title: err || 'আসল সোর্স থেকে ডেটা আসেনি'}, 'DEMO ডেটা') : null;
const pctCls = v => v > 0 ? 'up' : v < 0 ? 'dn' : '';
const pctTxt = v => v == null ? '—' : (v >= 0 ? '+' : '') + v.toFixed(2) + '%';
const sigPill = s => h('span', {class: 'sig ' + (s || '').toLowerCase()}, s === 'NEUTRAL' ? 'HOLD' : s);
function tabs(items, cur, on) {
  const box = h('div', {class: 'seg'});
  items.forEach(([k, l]) => box.append(h('button', {class: k === cur ? 'on' : '', on: {click: () => on(k)}}, l)));
  return box;
}
function miniSpark(arr, col) {
  const cv = h('canvas', {class: 'msp', width: 90, height: 26});
  setTimeout(() => { const g = cv.getContext('2d'); if (!arr || arr.length < 2) return; const mn = Math.min(...arr), mx = Math.max(...arr);
    g.strokeStyle = col || (arr[arr.length - 1] >= arr[0] ? '#2cff7d' : '#ff5a67'); g.lineWidth = 1.6; g.beginPath();
    arr.forEach((v, i) => { const x = i / (arr.length - 1) * 88 + 1, y = 24 - (v - mn) / ((mx - mn) || 1) * 22; i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.stroke(); }, 0);
  return cv;
}
/* সেক্টর হিটম্যাপ */
function heatmap(sectors) {
  const mx = Math.max(1, ...sectors.map(s => Math.abs(s.pct)));
  return h('div', {class: 'heat'}, sectors.map(s => { const a = Math.min(1, Math.abs(s.pct) / mx), c = s.pct >= 0 ? '31,255,114' : '255,90,103';
    return h('div', {style: 'background:rgba(' + c + ',' + (0.12 + a * 0.5).toFixed(2) + ');border-color:rgba(' + c + ',.45)'}, h('b', {}, s.name), h('i', {class: pctCls(s.pct)}, pctTxt(s.pct))); }));
}
function donut(items, size) {
  size = size || 150; const cv = h('canvas', {width: size, height: size, style: 'width:' + size + 'px;height:' + size + 'px'}), cols = ['#2cff7d', '#7a5cff', '#f5c542', '#ff5a67', '#34c3ff', '#ff8a3d', '#c3dccf', '#00d4b4'];
  setTimeout(() => { const g = cv.getContext('2d'), tot = items.reduce((a, x) => a + x.v, 0) || 1; let a0 = -Math.PI / 2;
    items.forEach((x, i) => { const a1 = a0 + x.v / tot * Math.PI * 2; g.beginPath(); g.arc(size / 2, size / 2, size / 2 - 6, a0, a1); g.lineWidth = 16; g.strokeStyle = cols[i % cols.length]; g.stroke(); a0 = a1; }); }, 0);
  return {cv, cols};
}
function gauge(val, label) {   // 0-100
  const cv = h('canvas', {width: 170, height: 100, style: 'width:170px;height:100px'});
  setTimeout(() => { const g = cv.getContext('2d'); g.lineWidth = 12; g.lineCap = 'round'; g.strokeStyle = '#1b2a22'; g.beginPath(); g.arc(85, 90, 66, Math.PI, 2 * Math.PI); g.stroke();
    g.strokeStyle = val > 66 ? '#2cff7d' : val > 33 ? '#f5c542' : '#ff5a67'; g.shadowColor = g.strokeStyle; g.shadowBlur = 8; g.beginPath(); g.arc(85, 90, 66, Math.PI, Math.PI + val / 100 * Math.PI); g.stroke();
    g.shadowBlur = 0; g.fillStyle = '#e7fff0'; g.font = '700 22px sans-serif'; g.textAlign = 'center'; g.fillText(Math.round(val), 85, 82); g.font = '11px sans-serif'; g.fillStyle = '#9db7a9'; g.fillText(label || '', 85, 98); }, 0);
  return cv;
}
function mhead(title, demo, err, extra) { return h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, title), demoBadge(demo, err), extra || null); }
/* ---------- ডিজাইন-সিস্টেম কম্পোনেন্ট ---------- */
const ptitle = (t, sub, ...act) => h('div', {class: 'ptitle'}, h('div', {}, h('h2', {}, t), sub ? h('p', {}, sub) : null), h('div', {class: 'frow', style: 'margin:0'}, act));
const badge = (t, c) => h('span', {class: 'badge ' + (c || 'off')}, t);
const toggle = (on, fn) => { const e = h('span', {class: 'tgl' + (on ? ' on' : ''), role: 'switch', on: {click: () => { e.classList.toggle('on'); fn(e.classList.contains('on')); }}}); return e; };
const emptyBox = (icon, msg, sub) => h('div', {class: 'empty'}, h('span', {html: ic(icon)}), h('div', {}, msg), sub ? h('small', {}, sub) : null);
const panel = (title, ...k) => h('div', {class: 'card', style: 'padding:12px 14px'}, title ? h('div', {class: 'h2', style: 'margin:0 0 10px'}, title) : null, ...k);
const kpi = (icon, label, val, sub, cls) => h('div', {class: 'st ' + (cls || '')}, h('span', {class: 'ic', html: ic(icon, 24)}), h('div', {}, h('small', {}, label), h('b', {}, val), sub ? h('i', {style: 'color:var(--mut)'}, sub) : null));
const fld = (label, el) => h('label', {class: 'f'}, h('span', {}, label), el);
const selOpt = (opts, cur, fn) => h('select', {on: {change: e => fn(e.target.value)}}, opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return h('option', {value: v, selected: String(v) === String(cur)}, l); }));
const sevBadge = s => badge({critical: 'CRITICAL', warning: 'WARNING', info: 'INFO'}[s] || 'INFO', {critical: 'bad', warning: 'warn', info: 'info'}[s] || 'info');
const tsFmt = t => (t || '').replace('T', ' ').slice(0, 16);
/* ---------- Market Scanner ---------- */
const SC = {tab: 'pre', sector: 'All', signal: 'ALL', rsi_min: '', rsi_max: '', adx_min: '', above_ema: 0, q: '', data: null, sort: 'pct', dir: -1};
const SC_TABS = [['pre', 'Predefined'], ['cus', 'Custom'], ['ai', 'AI'], ['sec', 'Sector']];
const SC_PRE = {pre: [['সব', {signal: 'ALL'}], ['BUY সিগন্যাল', {signal: 'BUY'}], ['SELL সিগন্যাল', {signal: 'SELL'}], ['ওভারসোল্ড (RSI<30)', {signal: 'ALL', rsi_max: 30}], ['ওভারবট (RSI>70)', {signal: 'ALL', rsi_min: 70}], ['শক্তিশালী ট্রেন্ড (ADX>25)', {signal: 'ALL', adx_min: 25}]]};
async function renderScanner() {
  const root = $('#t-scan'); root.innerHTML = '';
  const body = h('div', {}); root.append(body);
  const draw = () => {
    body.innerHTML = '';
    const d = SC.data;
    body.append(mhead('🔎 Market Scanner', d && d.demo, d && d.errors && d.errors[0]));
    body.append(tabs(SC_TABS, SC.tab, k => { SC.tab = k; draw(); }));
    const fl = h('div', {class: 'card fl'});
    const inp = (l, k, w) => h('label', {}, l, h('input', {value: SC[k], style: 'width:' + (w || 60) + 'px', on: {change: e => SC[k] = e.target.value}}));
    if (SC.tab === 'pre') {
      fl.append(h('div', {class: 'chips'}, SC_PRE.pre.map(([l, p]) => h('button', {class: 'chipb', on: {click: () => { Object.assign(SC, {signal: 'ALL', rsi_min: '', rsi_max: '', adx_min: ''}, p); run(); }}}, l))));
    } else if (SC.tab === 'cus') {
      fl.append(h('div', {class: 'frow'}, inp('RSI ≥', 'rsi_min'), inp('RSI ≤', 'rsi_max'), inp('ADX ≥', 'adx_min'),
        h('label', {}, 'দাম EMA-র উপরে', h('select', {on: {change: e => SC.above_ema = +e.target.value}}, [[0, 'যেকোনো'], [20, 'EMA20'], [50, 'EMA50']].map(([v, l]) => h('option', {value: v, selected: v == SC.above_ema}, l)))),
        h('label', {}, 'সিগন্যাল', h('select', {on: {change: e => SC.signal = e.target.value}}, ['ALL', 'BUY', 'SELL', 'NEUTRAL'].map(v => h('option', {value: v, selected: v === SC.signal}, v)))),
        h('button', {class: 'btn', on: {click: run}}, 'স্ক্যান')));
    } else if (SC.tab === 'ai') {
      fl.append(h('div', {class: 'note'}, 'বাজারের নিয়ম-ভিত্তিক সারাংশ (গণনা-করা সংখ্যা থেকে):'), h('ul', {class: 'ins'}, ((d && d.insight) || []).map(x => h('li', {}, x))),
        h('button', {class: 'btn', on: {click: () => { showTab('sai'); }}}, '🤖 Screen AI-তে জিজ্ঞেস করুন'));
    } else {
      fl.append(h('div', {class: 'chips'}, ['All'].concat(d ? d.sectors.map(s => s.name) : []).map(s => h('button', {class: 'chipb' + (SC.sector === s ? ' on' : ''), on: {click: () => { SC.sector = s; run(); }}}, s))));
    }
    body.append(fl);
    if (!d) { body.append(h('div', {class: 'note'}, 'লোড হচ্ছে…')); return; }
    body.append(h('div', {class: 'sg'},
      h('div', {class: 'st'}, h('div', {}, h('small', {}, 'বাড়তি / কমতি'), h('b', {}, d.breadth.adv + ' / ' + d.breadth.dec))),
      h('div', {class: 'st'}, h('div', {}, h('small', {}, 'BUY / SELL'), h('b', {}, d.breadth.buy + ' / ' + d.breadth.sell)))));
    const cols = [['sym', 'স্টক'], ['ltp', 'দাম'], ['pct', '%'], ['rsi', 'RSI'], ['adx', 'ADX'], ['signal', 'সিগন্যাল'], ['trend', 'ট্রেন্ড']];
    const rows = d.rows.slice().sort((a, b) => { const x = a[SC.sort], y = b[SC.sort]; return (x > y ? 1 : x < y ? -1 : 0) * SC.dir; });
    body.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, cols.concat([['spark', '30d']]).map(([k, l]) => h('th', {on: {click: () => { SC.dir = SC.sort === k ? -SC.dir : -1; SC.sort = k; draw(); }}}, l + (SC.sort === k ? (SC.dir < 0 ? ' ▼' : ' ▲') : ''))))),
      h('tbody', {}, rows.map(r => h('tr', {on: {click: () => openMChart(r.sym)}}, h('td', {}, h('b', {}, r.sym), h('small', {}, r.sector)), h('td', {}, fmtP(r.ltp)), h('td', {class: pctCls(r.pct)}, pctTxt(r.pct)),
        h('td', {}, r.rsi == null ? '—' : r.rsi.toFixed(0)), h('td', {}, r.adx == null ? '—' : r.adx.toFixed(0)), h('td', {}, sigPill(r.signal)), h('td', {class: r.trend === 'UP' ? 'up' : 'dn'}, r.trend === 'UP' ? '▲' : '▼'), h('td', {}, miniSpark(r.spark))))))),
      rows.length ? null : h('div', {class: 'note', style: 'padding:10px'}, 'শর্তে কোনো স্টক মেলেনি।'));
    body.append(h('div', {class: 'hgrid'},
      h('div', {}, h('div', {class: 'h2'}, '🟩 সেক্টর হিটম্যাপ'), heatmap(d.sectors)),
      h('div', {}, h('div', {class: 'h2'}, '🚀 টপ গেইনার / লুজার'), h('div', {class: 'card', style: 'padding:6px 12px'},
        d.gainers.map(r => h('div', {class: 'rowl', on: {click: () => openMChart(r.sym)}}, h('span', {}, r.sym), h('span', {class: 'up'}, pctTxt(r.pct)))),
        h('hr', {style: 'border:0;border-top:1px solid #1fff7222;margin:4px 0'}),
        d.losers.map(r => h('div', {class: 'rowl', on: {click: () => openMChart(r.sym)}}, h('span', {}, r.sym), h('span', {class: 'dn'}, pctTxt(r.pct))))))));
    body.append(h('div', {class: 'note'}, 'সিগন্যাল নিয়ম: BUY = EMA20>EMA50 ও RSI>50 ও MACD হিস্টো>0; SELL = তিনটিই উল্টো; নইলে HOLD। দৈনিক বন্ধ-দামে গণনা। এটি বিনিয়োগ পরামর্শ নয়।'));
  };
  const run = async () => { SC.data = null; draw(); try { SC.data = await mk('scan', {sector: SC.sector, signal: SC.signal, rsi_min: SC.rsi_min, rsi_max: SC.rsi_max, adx_min: SC.adx_min, above_ema: SC.above_ema, q: SC.q}); } catch (e) { SC.data = {rows: [], sectors: [], gainers: [], losers: [], breadth: {adv: 0, dec: 0, buy: 0, sell: 0}, insight: [], demo: true, errors: [String(e)]}; } draw(); };
  draw(); run();
}
/* ---------- Advanced Charts: ক্যানভাস মাল্টি-পেন (দাম + RSI + MACD), ইন্ডিকেটর টগল, ডায়াগনসিস ---------- */
const MC = {sym: 'RELIANCE', lang: 'bn', on: {ema20: true, ema50: true, sma50: false, bb: false, rsi: true, macd: true, adx: false}, data: null, cmp: null, cmpSym: ''};
function openMChart(sym) { MC.sym = sym; MC.data = null; showTab('mchart'); }
function drawMChart(cv, D, C) {
  const W = cv.clientWidth || 340, panes = ['p'].concat(MC.on.rsi ? ['rsi'] : [], MC.on.macd ? ['macd'] : [], MC.on.adx ? ['adx'] : []), Ht = 250 + (panes.length - 1) * 90, dpr = window.devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = Ht * dpr; cv.style.height = Ht + 'px'; const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, Ht);
  const cs = D.candles, n = cs.length, pw = W - 52, bw = Math.max(1, pw / n * 0.7), X = i => 4 + (i + 0.5) * pw / n;
  const lines = (arr, Y, col, w) => { g.strokeStyle = col; g.lineWidth = w || 1.4; g.beginPath(); let s = false; arr.forEach((v, i) => { if (v == null) { s = false; return; } s ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v)); s = true; }); g.stroke(); };
  let top = 4;
  panes.forEach(p => {
    const ph = p === 'p' ? 236 : 82, y0 = top, y1 = top + ph - 14;
    let vals = [];
    if (p === 'p') { vals = cs.flatMap(c => [c.h, c.l]); if (MC.on.bb) vals = vals.concat(D.ind.bb_u.filter(v => v != null), D.ind.bb_l.filter(v => v != null)); if (C) vals = vals.concat(C.map(v => v)); }
    else if (p === 'rsi') vals = [0, 100]; else if (p === 'macd') vals = D.ind.macd.concat(D.ind.sig, D.ind.hist).filter(v => v != null).concat([0]); else vals = D.ind.adx.filter(v => v != null).concat([0, 40]);
    let mn = Math.min(...vals), mx = Math.max(...vals); if (mx === mn) mx = mn + 1; const Y = v => y1 - (v - mn) / (mx - mn) * (y1 - y0);
    g.strokeStyle = '#1fff7216'; g.lineWidth = 1; g.fillStyle = '#6f857b'; g.font = '10px sans-serif'; g.textAlign = 'left';
    for (let k = 0; k <= 4; k++) { const v = mn + (mx - mn) * k / 4, y = Y(v); g.beginPath(); g.moveTo(0, y); g.lineTo(pw + 6, y); g.stroke(); g.fillText(p === 'p' ? fmtP(v).replace(/\.\d+$/, '') : v.toFixed(p === 'macd' ? 1 : 0), pw + 8, y + 3); }
    if (p === 'p') {
      cs.forEach((c, i) => { const up = c.c >= c.o, col = up ? '#2cff7d' : '#ff5a67'; g.strokeStyle = g.fillStyle = col; g.beginPath(); g.moveTo(X(i), Y(c.h)); g.lineTo(X(i), Y(c.l)); g.stroke(); const yo = Y(c.o), yc = Y(c.c); g.fillRect(X(i) - bw / 2, Math.min(yo, yc), bw, Math.max(1, Math.abs(yo - yc))); });
      if (MC.on.ema20) lines(D.ind.ema20, Y, '#f5c542'); if (MC.on.ema50) lines(D.ind.ema50, Y, '#34c3ff'); if (MC.on.sma50) lines(D.ind.sma50, Y, '#c78bff');
      if (MC.on.bb) { lines(D.ind.bb_u, Y, '#7a5cffaa', 1); lines(D.ind.bb_l, Y, '#7a5cffaa', 1); }
      if (C) { g.setLineDash([4, 3]); lines(C, Y, '#ffffffaa', 1.4); g.setLineDash([]); }
    } else if (p === 'rsi') { g.fillStyle = '#ff5a6711'; g.fillRect(0, Y(100), pw + 6, Y(70) - Y(100)); g.fillStyle = '#2cff7d11'; g.fillRect(0, Y(30), pw + 6, Y(0) - Y(30)); lines(D.ind.rsi, Y, '#c78bff'); g.fillStyle = '#9db7a9'; g.fillText('RSI 14', 4, y0 + 10); }
    else if (p === 'macd') { D.ind.hist.forEach((v, i) => { if (v == null) return; g.fillStyle = v >= 0 ? '#2cff7d99' : '#ff5a6799'; g.fillRect(X(i) - bw / 2, Math.min(Y(0), Y(v)), bw, Math.max(1, Math.abs(Y(v) - Y(0)))); }); lines(D.ind.macd, Y, '#34c3ff'); lines(D.ind.sig, Y, '#f5c542'); g.fillStyle = '#9db7a9'; g.fillText('MACD 12/26/9', 4, y0 + 10); }
    else { lines(D.ind.adx, Y, '#ff8a3d'); g.strokeStyle = '#ffffff33'; g.beginPath(); g.moveTo(0, Y(25)); g.lineTo(pw + 6, Y(25)); g.stroke(); g.fillStyle = '#9db7a9'; g.fillText('ADX 14 (25 = ট্রেন্ড-সীমা)', 4, y0 + 10); }
    top += ph;
  });
}
async function renderMChart() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-mchart'); root.innerHTML = '';
  const head = h('div', {}), cvw = h('div', {class: 'card', style: 'padding:6px'}), diag = h('div', {});
  const cv = h('canvas', {style: 'width:100%;display:block'}); cvw.append(cv);
  const load = async () => { MC.data = null; paint(); try { MC.data = await mk('chart', {sym: MC.sym, lang: MC.lang}); } catch (e) { MC.data = {error: String(e), candles: [], ind: {}, diag: {say: [], good: [], bad: [], labels: {}}, demo: true}; }
    MC.cmp = null; if (MC.cmpSym) { try { const c = await mk('chart', {sym: MC.cmpSym, lang: MC.lang}); const a = c.candles.map(x => x.c), b = MC.data.candles.map(x => x.c), k = b[0] / a[0]; MC.cmp = a.map(v => v * k); } catch (e) {} }
    paint(); };
  const paint = () => {
    const D = MC.data; head.innerHTML = '';
    const sel = h('select', {on: {change: e => { MC.sym = e.target.value; load(); }}}, UNI_LIST().map(s => h('option', {value: s, selected: s === MC.sym}, s)));
    const cmp = h('select', {on: {change: e => { MC.cmpSym = e.target.value; load(); }}}, h('option', {value: ''}, 'Compare…'), UNI_LIST().map(s => h('option', {value: s, selected: s === MC.cmpSym}, s)));
    const last = D && D.candles.length ? D.candles[D.candles.length - 1] : null, prev = D && D.candles.length > 1 ? D.candles[D.candles.length - 2] : null;
    head.append(mhead('📈 Advanced Chart', D && D.demo, D && D.error), h('div', {class: 'frow'}, sel, cmp, h('div', {class: 'seg'}, [['bn', 'বাংলা'], ['en', 'EN'], ['hi', 'हिन्दी']].map(([k, l]) => h('button', {class: MC.lang === k ? 'on' : '', on: {click: () => { MC.lang = k; load(); }}}, l)))),
      last ? h('div', {class: 'ltp'}, h('b', {}, fmtP(last.c)), h('i', {class: pctCls(last.c - prev.c)}, pctTxt((last.c / prev.c - 1) * 100)), h('small', {}, ' ' + MC.sym + ' · দৈনিক')) : null,
      h('div', {class: 'chips'}, [['ema20', 'EMA 20'], ['ema50', 'EMA 50'], ['sma50', 'SMA 50'], ['bb', 'Bollinger'], ['rsi', 'RSI'], ['macd', 'MACD'], ['adx', 'ADX']].map(([k, l]) => h('button', {class: 'chipb' + (MC.on[k] ? ' on' : ''), on: {click: () => { MC.on[k] = !MC.on[k]; paint(); }}}, l))));
    diag.innerHTML = '';
    if (D && D.candles.length) { const dg = D.diag, L = dg.labels || {};
      diag.append(h('div', {class: 'card diag'}, h('div', {class: 'dh'}, h('b', {}, L.say || ''), sigPill(dg.signal)), h('ul', {}, dg.say.map(x => h('li', {}, x))),
        h('div', {class: 'dg'}, h('div', {}, h('b', {class: 'up'}, '✔ ' + (L.good || '')), h('ul', {}, dg.good.length ? dg.good.map(x => h('li', {}, x)) : h('li', {}, '—'))), h('div', {}, h('b', {class: 'dn'}, '✖ ' + (L.bad || '')), h('ul', {}, dg.bad.length ? dg.bad.map(x => h('li', {}, x)) : h('li', {}, '—')))),
        h('div', {class: 'note', style: 'margin:4px 0 0'}, 'নিয়ম-ভিত্তিক ব্যাখ্যা; বিনিয়োগ পরামর্শ নয়।')));
      setTimeout(() => drawMChart(cv, D, MC.cmp), 0); } else { const c2 = cv.getContext('2d'); c2.clearRect(0, 0, cv.width, cv.height); }
  };
  root.append(head, cvw, diag); window.addEventListener('resize', () => { if (MC.data && $('#t-mchart') && !$('#t-mchart').hidden) drawMChart(cv, MC.data, MC.cmp); }); paint(); load();
}
let UNI_CACHE = null;
function UNI_LIST() { if (UNI_CACHE) return UNI_CACHE; return ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK', 'SBIN', 'ITC', 'LT']; }
/* ---------- Market Intelligence: গ্লোবাল ইনডেক্স, সেক্টর ব্রেডথ, নিউজ ---------- */
const MI = {tab: 'glob', q: 'Indian stock market'};
async function renderIntel() {
  const root = $('#t-intel'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '🌐 Market Intelligence')),
      tabs([['glob', 'Global Markets'], ['sec', 'Sectors'], ['news', 'News'], ['flow', 'FII/DII & Economics']], MI.tab, k => { MI.tab = k; draw(); }));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(box);
    try {
      if (MI.tab === 'glob') { const r = await mk('global'); box.innerHTML = ''; box.append(demoBadge(r.demo) || '',
        h('div', {class: 'gi'}, r.items.map(x => h('div', {class: 'card gcard'}, h('small', {}, x.name), h('b', {}, x.ltp == null ? '—' : fmtP(x.ltp)), h('i', {class: pctCls(x.pct)}, pctTxt(x.pct)), miniSpark(x.spark)))),
        h('div', {class: 'note'}, 'দৈনিক বন্ধ-দাম (Yahoo Finance)। বিলম্বিত হতে পারে।')); }
      else if (MI.tab === 'sec') { const r = await mk('scan', {}); box.innerHTML = ''; const tot = r.breadth.adv + r.breadth.dec || 1;
        box.append(demoBadge(r.demo) || '', h('div', {class: 'hgrid'}, h('div', {}, h('div', {class: 'h2'}, 'সেক্টর পারফরম্যান্স (গড় %)'), heatmap(r.sectors)),
          h('div', {}, h('div', {class: 'h2'}, 'মার্কেট ব্রেডথ'), h('div', {class: 'card', style: 'padding:10px;text-align:center'}, gauge(r.breadth.adv / tot * 100, 'বাড়তি স্টক %'), h('div', {class: 'note'}, r.breadth.adv + ' বাড়তি · ' + r.breadth.dec + ' কমতি (NIFTY-50 ইউনিভার্স)')))));
      } else if (MI.tab === 'news') { const r = await mk('news', {q: MI.q}); box.innerHTML = '';
        box.append(h('div', {class: 'frow'}, h('input', {value: MI.q, style: 'flex:1', on: {change: e => MI.q = e.target.value}}), h('button', {class: 'btn', on: {click: draw}}, 'খুঁজুন')), demoBadge(r.demo, r.error) || '',
          h('div', {class: 'card', style: 'padding:4px 12px'}, r.items.map(n => h('div', {class: 'news'}, n.url ? h('a', {href: n.url, target: '_blank', rel: 'noopener'}, n.title) : h('span', {}, n.title), h('small', {}, [n.src, n.time].filter(Boolean).join(' · '))))));
      } else { box.innerHTML = ''; box.append(h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, 'FII/DII ফ্লো ও অর্থনৈতিক ক্যালেন্ডার'),
        h('div', {class: 'note'}, 'এই দুটির জন্য কোনো নির্ভরযোগ্য বিনামূল্যের API নেই (NSE সরাসরি স্ক্র্যাপিং ব্লক করে ও ভাঙনপ্রবণ)। নকল সংখ্যা দেখানো হবে না। উৎস যোগ করতে চাইলে Python-এ register_mdata() অ্যাডাপ্টার দিয়ে জুড়ে দেওয়া যায় — ARCHITECTURE.md দেখুন।'))); }
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}
function hbars(root, labels, vals, title) {
  const mx = Math.max(1, ...vals.map(Math.abs));
  root.append(h('div', {class: 'note', style: 'margin-bottom:2px'}, title));
  root.append(h('div', {style: 'background:#10151d;border-radius:10px;padding:8px 10px', html: labels.map((l, i) => {
    const w = Math.abs(vals[i]) / mx * 46, pos = vals[i] >= 0;
    return '<div style="font-size:11px;color:#9aa6b8;margin-top:5px">' + String(l).replace(/</g, '&lt;') + ' <b style="color:' + (pos ? '#ff5d5d' : '#26c281') + '">' + (vals[i] >= 0 ? '+' : '−') + '₹' + Math.abs(Math.round(vals[i])).toLocaleString('en-IN') + '</b></div>' +
      '<div style="position:relative;height:9px"><div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:#4d5a70"></div><div style="position:absolute;top:1px;height:7px;border-radius:3px;background:' + (pos ? '#ff5d5d' : '#26c281') + ';' + (pos ? 'left:50%;' : 'right:50%;') + 'width:' + w.toFixed(1) + '%"></div></div>';
  }).join('')}));
}

function drawHealth(root, A) {
  const H = A.health, col = H.score >= 75 ? '#26c281' : H.score >= 60 ? '#f1c40f' : H.score >= 45 ? '#e5894f' : '#ff5d5d';
  root.append(h('h3', {}, '🏥 Quant Health Scorecard (Balanced সাজেশনের)'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html:
    '<div style="display:flex;align-items:center;gap:14px"><div style="font-size:38px;font-weight:700;color:' + col + '">' + H.score + '</div><div><b>গ্রেড ' + H.grade + '</b> / ১০০<div class="note" style="margin:0">ঐতিহাসিক বিশ্লেষণ; লাইভ লাভের নিশ্চয়তা নয়</div></div></div>' +
    H.parts.map(p => '<div style="margin-top:7px;font-size:11.5px">' + p.k + ' <span style="color:#8b96a8">(ওজন ' + p.w + '%)</span> <b>' + p.v + '</b><div style="height:6px;border-radius:3px;background:#1c2431"><div style="height:6px;border-radius:3px;width:' + p.v + '%;background:' + (p.v >= 70 ? '#26c281' : p.v >= 45 ? '#f1c40f' : '#ff5d5d') + '"></div></div></div>').join('')}))));
}
function drawAI2(root, A) {
  const sg = v => (v > 0 ? '+' : '') + inr(v).replace('₹', '₹');
  const pc = v => '<span class="' + (v >= 0 ? 'pos' : 'neg') + '">' + (v >= 0 ? '+' : '−') + '₹' + Math.abs(Math.round(v)).toLocaleString('en-IN') + '</span>';
  const V = A.validation, lv = {pass: '✅ টেকসই', keep: '👌 বদল দরকার নেই', warn: '⚠️ সতর্কতা', fail: '❌ যাচাইয়ে টেকেনি'}[V.level] || V.level;
  root.append(h('h3', {}, '🔬 Advisor v3 — ' + A.case + ' (' + A.n_base + ' ট্রেড, ' + A.K + ' সময়-ভাগ, ' + A.runs + ' রান, ' + A.secs.toFixed(0) + 's)'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: '<b>' + lv + '</b><br>' + V.msgs.map(m => '• ' + m).join('<br>')}))));
  const row = (n, x) => [n, x.all.n, pc(x.all.net), x.all.pf.toFixed(2), pc(x.train.net), pc(x.test.net), (x.seg_pos * 100).toFixed(0) + '%'];
  const fmtV = v => v === null || v === undefined ? 'নেই' : Array.isArray(v) ? (v[0] === 'rr' ? 'RR ' + v[1] : v[0] === 'pct' ? 'ট্রেইল ' + v[1] + '% (চালু ' + v[2] + '%)' : v[0] === 'step' ? 'স্টেপ ' + v[1] + '% → ' + v[2] + '%' : v.join(', ')) : (typeof v === 'boolean' ? (v ? 'চালু' : 'বন্ধ') : String(v));
  if (A.health) drawHealth(root, A);
  if (A.diagnosis) { root.append(h('h3', {}, '🩺 Quant Doctor — বর্তমান সেটিংয়ের ডায়াগনসিস'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: A.diagnosis.map(d => '<div style="margin:7px 0"><b>' + ({good: '🟢', warn: '🟡', bad: '🔴'}[d.flag]) + ' ' + d.k + ':</b> ' + d.val + '<div class="note" style="margin:2px 0 0">' + d.txt + '</div></div>').join('')})))); }
  root.append(h('h3', {}, 'আগে বনাম পরে'));
  root.append(tbl(['', 'ট্রেড', 'নেট', 'PF', 'TRAIN', 'TEST', 'লাভজনক সময়-ভাগ'], [row('বর্তমান', A.base)].concat((A.profiles || []).map(p => row(p.label, p.pack)))));
  if (A.leakage_note) root.append(h('div', {class: 'note'}, '🔒 ' + A.leakage_note));
  if (A.profiles) { root.append(h('h3', {}, '৩ প্রোফাইল (Pareto)'));
    A.profiles.forEach(p => { root.append(h('div', {class: 'card'}, h('div', {class: 'body'},
      h('div', {style: 'flex:1 1 100%', html: '<b>' + p.label + '</b><br><span class="note">TRAIN ' + pc(p.pack.train.net) + ' · TEST ' + pc(p.pack.test.net) + ' · PF ' + p.pack.all.pf.toFixed(2) + ' · Max DD ₹' + Math.abs(Math.round(p.pack.all.dd)).toLocaleString('en-IN') + '</span>' +
        (p.changes.length ? '<table style="margin-top:6px"><tr><th>প্যারামিটার</th><th>এখন</th><th>সাজেশন</th></tr>' + p.changes.map(c => '<tr><td>' + c.label + '</td><td>' + fmtV(c.from) + '</td><td><b>' + fmtV(c.to) + '</b></td></tr>').join('') + '</table>' : '<div class="note">কোনো পরিবর্তন নেই</div>')}),
      p.changes.length ? h('button', {class: 'btn ' + (p.key === 'bal' ? 'p' : 's'), on: {click: () => { if (!confirm(p.label + ' Strategy ট্যাবে বসানো হবে। এগিয়ে যাবেন?')) return; p.apply.forEach(x => setp(x.path, x.value)); renderBuild(); showTab('build'); $('#status').textContent = '✓ ' + p.label + ' প্রয়োগ হয়েছে — Run দিয়ে দেখুন'; }}}, '✔ এটা প্রয়োগ করুন') : h('span'))));
    }); }
  if (A.perturb && A.perturb.runs) { const P = A.perturb, vd = {rock: '🪨 Rock-Solid', ok: '🟡 মোটামুটি স্থিতিশীল', fragile: '⚠️ ভঙ্গুর / ওভারফিট সন্দেহ'}[P.verdict];
    root.append(h('h3', {}, '🧪 Parameter Perturbation Acid Test (Balanced)'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: '<b>' + vd + '</b><br>' + P.params + 'টি সংখ্যা ±১০–১৫% নেড়ে ' + P.runs + ' বার চালানো: <b>' + P.profitable_pct.toFixed(0) + '%</b> রান লাভে, <b>' + P.keep50_pct.toFixed(0) + '%</b> রানে মূল নেটের অর্ধেকের বেশি টিকেছে। মধ্যম ' + pn(P.median) + ', সবচেয়ে খারাপ ' + pn(P.worst) + '।'})))); }
  if (A.ablation.length) {
    root.append(h('h3', {}, 'রুল অ্যাব্লেশন — শর্তটি বন্ধ করলে কী হয়'));
    root.append(tbl(['শর্ত', 'ট্রেড', 'নেট Δ', 'TRAIN Δ', 'TEST Δ', 'PF'], A.ablation.map(a => [a.rule, a.n, pc(a.d_net), pc(a.d_train), pc(a.d_test), a.pf.toFixed(2)])));
    hbars(root, A.ablation.map(a => a.rule), A.ablation.map(a => a.d_net), 'শর্ত বন্ধ করলে নেট বদল (বাঁয়ে = শর্তটি লাভ বাড়াচ্ছে, ডানে = ক্ষতিকর)');
    root.append(h('div', {class: 'note'}, 'Δ ঋণাত্মক = শর্তটি লাভ বাড়াচ্ছে (রাখুন); Δ ধনাত্মক = শর্ত বন্ধ করলে ভালো হতো (শর্তটি ক্ষতিকর/অকেজো হতে পারে)।'));
  }
  if (A.ablation_exit && A.ablation_exit.length) {
    root.append(h('h3', {}, 'এক্সিট-রুল অ্যাব্লেশন — সিগন্যাল-এক্সিট বন্ধ করে শুধু SL/TP/ট্রেইল রাখলে'));
    root.append(tbl(['এক্সিট শর্ত', 'ট্রেড', 'নেট Δ', 'TRAIN Δ', 'TEST Δ', 'PF (আগে→পরে)', 'রায়'], A.ablation_exit.map(a => [a.rule, a.n, pc(a.d_net), pc(a.d_train), pc(a.d_test), a.pf_base.toFixed(2) + ' → ' + a.pf.toFixed(2), a.pick ? '✔ বন্ধ রাখা ভালো (TRAIN-এ)' : 'রাখুন'])));
  }
  if (A.filters.length) {
    root.append(h('h3', {}, 'ফিল্টার মাইনিং (আসল ইঞ্জিনে যাচাই)'));
    root.append(tbl(['অতিরিক্ত শর্ত', 'ট্রেড', 'TRAIN Δ', 'TEST Δ', 'রায়'], A.filters.map(f => [f.rule, f.n, pc(f.d_train), pc(f.d_test), f.chosen ? '✔ নির্বাচিত' : (f.ok ? '✓ ভালো' : '✗')])));
  }
  if (A.curves) {
    root.append(h('h3', {}, '📊 বর্তমান বনাম সাজেশন — ইকুইটি (সময় অনুযায়ী)'));
    const c1 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(c1);
    root.append(h('div', {class: 'note'}, 'ধূসর = বর্তমান সেটিং, সবুজ = সাজেশন (এক্সিট + ফিল্টার)। হলুদ খাড়া রেখার ডানদিক = TEST (বাছাইয়ে অদেখা অংশ) — সবুজ রেখা ডানদিকেও ওপরে থাকলেই ভরসা।'));
    setTimeout(() => {
      const C = A.curves, W = c1.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c1.width = W * dpr; c1.height = H * dpr; const g = c1.getContext('2d'); g.scale(dpr, dpr);
      const n = C.dates.length, all = C.base.concat(C.final, [0]), mx = Math.max(...all), mn = Math.min(...all), L = 8, R = 8, T = 8, B = 16;
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Y = v => T + (H - T - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
      const ln = (arr, col, w) => { g.strokeStyle = col; g.lineWidth = w; g.beginPath(); arr.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); };
      ln(C.base, '#8b96a8', 1.5); ln(C.final, '#26c281', 2.2);
      if (C.split) { const k = C.dates.findIndex(d => d >= C.split); if (k > 0) { g.strokeStyle = '#f1c40f'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(X(k), T); g.lineTo(X(k), H - B); g.stroke(); g.setLineDash([]); } }
      g.fillStyle = '#7d889b'; g.font = '10px sans-serif'; g.textAlign = 'left'; g.fillText(C.dates[0], L, H - 3); g.textAlign = 'right'; g.fillText(C.dates[n - 1], W - R, H - 3);
    }, 0);
  }
  if (A.mc && A.mc.final) {
    const M = A.mc.final, Mb = A.mc.base;
    root.append(h('h3', {}, '🌫 Monte Carlo ফ্যান (সাজেশন, ' + M.n + ' ট্রেডের ক্রম ওলট-পালট × ৫০০)'));
    const c2 = h('canvas', {style: 'width:100%;height:210px;background:#10151d;border-radius:10px'}); root.append(c2);
    setTimeout(() => {
      const W = c2.clientWidth || 340, H = 210, dpr = Math.min(window.devicePixelRatio || 1, 2); c2.width = W * dpr; c2.height = H * dpr; const g = c2.getContext('2d'); g.scale(dpr, dpr);
      const n = M.p50.length, all = M.p5.concat(M.p95, [0]), mx = Math.max(...all), mn = Math.min(...all), L = 8, R = 8, T = 8, B = 8;
      const X = i => L + (W - L - R) * i / Math.max(n - 1, 1), Y = v => T + (H - T - B) * (1 - (v - mn) / Math.max(mx - mn, 1));
      const band = (a, b, col) => { g.fillStyle = col; g.beginPath(); a.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); for (let i = n - 1; i >= 0; i--) g.lineTo(X(i), Y(b[i])); g.closePath(); g.fill(); };
      band(M.p95, M.p5, 'rgba(38,194,129,.16)'); band(M.p75, M.p25, 'rgba(38,194,129,.30)');
      g.strokeStyle = '#1c2431'; g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke();
      g.strokeStyle = '#26c281'; g.lineWidth = 2; g.beginPath(); M.p50.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
      g.strokeStyle = '#ff5d5d'; g.lineWidth = 1; g.setLineDash([3, 3]); g.beginPath(); M.p5.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); g.setLineDash([]);
    }, 0);
    root.append(tbl(['', 'বর্তমান', 'সাজেশন'], [['শেষে নেট — খারাপ ৫% (P5)', pn(Mb ? Mb.end_p5 : 0), pn(M.end_p5)], ['শেষে নেট — মধ্যম (P50)', pn(Mb ? Mb.end_p50 : 0), pn(M.end_p50)], ['শেষে নেট — ভালো ৫% (P95)', pn(Mb ? Mb.end_p95 : 0), pn(M.end_p95)],
      ['Max DD — মধ্যম', inr(Mb ? Mb.dd_p50 : 0), inr(M.dd_p50)], ['Max DD — খারাপ ৫%', inr(Mb ? Mb.dd_p95 : 0), inr(M.dd_p95)], ['লাভে শেষ হওয়ার সম্ভাবনা', (Mb ? Mb.p_profit.toFixed(0) : '–') + '%', M.p_profit.toFixed(0) + '%'], ['মূলধনের ৫০% হারানোর সম্ভাবনা', (Mb ? Mb.p_ruin.toFixed(1) : '–') + '%', M.p_ruin.toFixed(1) + '%']]));
    root.append(h('div', {class: 'note'}, 'সবুজ ছায়া: ৫০% ও ৯০% সম্ভাব্য পরিসর; লাল ড্যাশ = খারাপ ৫% পথ। এটা ঐতিহাসিক ট্রেড থেকে নমুনা নেওয়া, ভবিষ্যৎ-নিশ্চয়তা নয়।'));
  }
  if (A.ablation && A.ablation.length) {
    root.append(h('h3', {}, '📊 Rule Ablation বার চার্ট (শর্ত বন্ধ করলে নেট কত বদলায়)'));
    const mxA = Math.max(...A.ablation.map(a => Math.abs(a.d_net)), 1);
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: A.ablation.map(a => '<div style="margin:5px 0"><div style="font-size:11.5px">' + a.rule + ' <b class="' + (a.d_net <= 0 ? 'pos' : 'neg') + '">' + (a.d_net <= 0 ? 'কাজের শর্ত' : 'ক্ষতিকর হতে পারে') + '</b></div><div style="height:12px;border-radius:6px;background:#1a2230;position:relative"><div style="position:absolute;top:0;height:12px;border-radius:6px;width:' + (Math.abs(a.d_net) / mxA * 48) + '%;' + (a.d_net >= 0 ? 'left:50%;background:#ff5d5d' : 'right:50%;background:#26c281') + '"></div></div></div>').join('')}))));
  }
  if (A.ind_search && A.ind_search.length) {
    root.append(h('h3', {}, 'ইন্ডিকেটর ও থ্রেশহোল্ড সার্চ'));
    root.append(tbl(['প্যারামিটার', 'এখন', 'চেষ্টা', 'TRAIN Δ', 'TEST Δ', 'রায়'], A.ind_search.map(r => [r.param.replace('cases.', 'কেস.').replace('.entry.', '.শর্ত.'), r.from, r.to, pc(r.d_train), pc(r.d_test), r.chosen ? '✔ নির্বাচিত' : (r.ok ? (r.plateau === false ? '✗ স্পাইক (প্ল্যাটো নেই)' : '✓') : '✗')])));
    root.append(h('div', {class: 'note'}, 'প্রতিটি মান আসল ইঞ্জিনে চলেছে; নির্বাচনের আগে দুই পাশের প্রতিবেশী মানও ≥৮৫% স্কোর রাখতে হয় — একক চূড়া (স্পাইক) বাদ।'));
  }
  const W = A.wfo;
  root.append(h('h3', {}, 'রোলিং Walk-Forward (অদেখা সময়ে পরীক্ষা)'));
  root.append(tbl(['ট্রেন', 'টেস্ট', 'OOS নেট (টিউন)', 'OOS নেট (বর্তমান)', 'ট্রেড'], W.windows.map(w => [w.train, w.test, pc(w.net_oos), pc(w.net_base), w.n_oos])));
  root.append(h('div', {class: 'note', html: 'মোট OOS: <b>' + pc(W.oos.net) + '</b> (PF ' + W.oos.pf.toFixed(2) + ') বনাম বর্তমান <b>' + pc(W.base.net) + '</b> | WFE ' + (W.wfe * 100).toFixed(0) + '%'}));
  (A.warnings || []).forEach(w => root.append(h('div', {class: 'note'}, '⚠ ' + w)));
}

let AIR2 = null;
let AIR = null, AIOPT = {mode: 'full', case: 0, reqs: []};
function renderAI() {
  const root = $('#t-ai'); root.innerHTML = '';
  root.append(h('div', {class: 'h2'}, '🧠 AI Advisor'));
  root.append(h('div', {class: 'note'}, 'আপনার বর্তমান স্ট্র্যাটেজি নিয়ে একে একে SL, টার্গেট, ট্রেইলিং, ব্রেকইভেন, T1/T2, স্ট্রাইক, টাইম-স্টপ, এন্ট্রি-সময় ও ট্রেড-সংখ্যার প্রতিটি মান আসল ব্যাকটেস্ট ইঞ্জিনে চালিয়ে মাপে (খরচ, স্লিপেজ, ট্রেইল সব ধরে)। বাছাই হয় শুধু TRAIN অংশে; TEST অংশ আলাদা রেখে যাচাই হয়। এটা কোনো ভবিষ্যদ্বাণী নয় — পুরনো ডেটায় কোন সেটিং বেশি স্থিতিশীল ছিল তার গাণিতিক সাজেশন।'));
  const on = S.cases.map((c, i) => [i, c.name, c.on]).filter(x => x[2]);
  if (!on.length) { root.append(h('div', {class: 'note'}, 'কোনো Case চালু নেই।')); return; }
  if (!on.some(x => x[0] === AIOPT.case)) AIOPT.case = on[0][0];
  const cs = h('select'); on.forEach(([i, n]) => cs.append(h('option', {value: i}, n))); cs.value = AIOPT.case; cs.addEventListener('change', () => AIOPT.case = parseInt(cs.value));
  const ms = h('select', {}, h('option', {value: 'quick'}, 'দ্রুত (SL, টার্গেট, ট্রেইল, স্ট্রাইক)'), h('option', {value: 'full'}, 'পূর্ণ (T1/T2, সময়, ট্রেড-সংখ্যা সহ)'));
  ms.value = AIOPT.mode; ms.addEventListener('change', () => AIOPT.mode = ms.value);
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, F('কোন Case', cs), F('মোড', ms),
    h('button', {class: 'btn g', style: 'align-self:flex-end', on: {click: async () => {
      const r = await runJob({kind: 'advise', settings: S, opts: {mode: AIOPT.mode, case: AIOPT.case, req: AIOPT.reqs.map(x => x.text).join('\n')}}, 'AI বিশ্লেষণ');
      if (r) { AIR = r; renderAI(); }
    }}}, '🧠 বিশ্লেষণ চালান'),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'সময় লাগে: প্রায় ৪০–১৭০টি পূর্ণ ব্যাকটেস্ট। ফোনে কয়েক মিনিট হতে পারে; ডেটা বেশি হলে আগে Data ট্যাবে তারিখ-সীমা ছোট করুন।'))));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'},
    h('button', {class: 'btn p', on: {click: async () => {
      const r = await runJob({kind: 'advise2', settings: S, opts: {case: AIOPT.case}}, 'AI v2 গভীর বিশ্লেষণ');
      if (r) { AIR2 = r; renderAI(); }
    }}}, '🔬 গভীর বিশ্লেষণ (Advisor v3)'),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'রুল অ্যাব্লেশন (কোন এন্ট্রি-শর্ত আসলে কাজ করছে), ফিল্টার মাইনিং, স্মার্ট সার্চ ও রোলিং Walk-Forward। কমপক্ষে ~৫০ ট্রেড দরকার।'))));
  if (AIR2) drawAI2(root, AIR2);
  /* ---- LLM কো-পাইলট (ঐচ্ছিক) ---- */
  const lk = {value: ''}, lm = {value: ''};   /* Key/মডেল এখন প্রোফাইল হাব থেকে */
  const prov = profStrip();
  const li = h('textarea', {rows: 2, placeholder: 'আইডিয়া লিখুন, বা চার্ট দেখতে লিখুন: /chart BN 5 — যেমন: "১৫ মিনিটের ORB ব্রেকআউটে ADX ২০-র ওপরে হলে CE কিনব"', style: 'width:100%;flex:1 1 100%;background:#0b130f;color:inherit;border:1px solid var(--line);border-radius:10px;padding:8px;font:inherit'});
  const lo = h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'});
  root.append(h('div', {class: 'h2'}, '🤖 LLM কো-পাইলট (ঐচ্ছিক)'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, prov, li,
    h('button', {class: 'btn p', on: {click: async () => { lo.textContent = 'ভাবছে…'; const cc = chartCmd(li.value); if (cc) { lo.textContent = ''; lo.after(cc); return; } const r = await api('/api/copilot', {mode: 'idea', text: li.value, key: lk.value.trim(), model: lm.value.trim()}); if (r.error) { lo.textContent = '⚠ ' + r.error; return; } S.cases.push(r.case); persist(); renderBuild(); lo.textContent = '✓ নতুন Case যোগ হয়েছে: ' + r.case.name + ' — Strategy ট্যাবে দেখে নিন, তারপর Run দিন।'; }}}, '💡 আইডিয়া → Case'),
    h('button', {class: 'btn s', on: {click: async () => { if (!AIR2 && !AIR) { lo.textContent = 'আগে অ্যাডভাইজার চালান।'; return; } lo.textContent = 'ব্যাখ্যা তৈরি হচ্ছে…'; const A = AIR2 || AIR; const pl = AIR2 ? {validation: A.validation, base: A.base, final: A.final, wfo: A.wfo, changes: A.changes, ablation: A.ablation} : {validation: A.validation, changes: A.changes}; const r = await api('/api/copilot', {mode: 'explain', payload: pl, key: lk.value.trim(), model: lm.value.trim()}); lo.textContent = r.error ? '⚠ ' + r.error : r.text; lo.style.whiteSpace = 'pre-wrap'; }}}, '🗣 ফলাফল ব্যাখ্যা'),
    lo, h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'LLM কোনো গণিত করে না — শুধু আইডিয়াকে Case-এ রূপ দেয় (আমাদের ইঞ্জিন যাচাই করে) ও ফলাফল বোঝায়। Key ইন্টারনেটের মাধ্যমে Anthropic-এ যায়; না দিলে পুরো সিস্টেম আগের মতোই অফলাইনে চলে।'))));
  /* ---- অনুরোধ বাক্স ---- */
  const ta = h('textarea', {rows: 2, placeholder: 'যেমন: ড্রডাউন ৩০% কমাও  |  লাভ বাড়াও  |  ট্রেইল চাই না  |  স্ট্রাইক বদলিও না', style: 'width:100%;flex:1 1 100%;background:#0b130f;color:inherit;border:1px solid var(--line);border-radius:10px;padding:8px;font:inherit'});
  const send = async txt => {
    txt = (txt || '').trim(); if (!txt) return;
    AIOPT.reqs.push({text: txt});
    const r = await runJob({kind: 'advise', settings: S, opts: {mode: AIOPT.mode, case: AIOPT.case, last: txt, req: AIOPT.reqs.map(x => x.text).join('\n')}}, 'AI অনুরোধ');
    if (!r) { AIOPT.reqs.pop(); return; }
    const g = r.goal_rep || {};
    AIOPT.reqs[AIOPT.reqs.length - 1].sum = {dd: g.dd_change_train, ddt: g.dd_change_test, net: g.net_change_train, nett: g.net_change_test, ok: g.target_met};
    AIR = r; renderAI();
  };
  const chips = ['ড্রডাউন একটু কমাও', 'ড্রডাউন ৩০% কমাও', 'লাভ বাড়াও', 'win rate বাড়াও', 'ট্রেইল চাই না', 'স্ট্রাইক বদলিও না', 'ITM চাই না', 'ট্রেড সংখ্যা কমিও না'].map(c => h('button', {class: 'btn s', style: 'padding:4px 9px;font-size:11.5px', on: {click: () => { ta.value = (ta.value ? ta.value + ', ' : '') + c; }}}, c));
  root.append(h('div', {class: 'h2'}, '💬 অ্যাডভাইজারকে বলুন'));
  root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, ta, h('div', {style: 'display:flex;flex-wrap:wrap;gap:5px;flex:1 1 100%'}, chips),
    h('button', {class: 'btn g', on: {click: () => { const t = ta.value; ta.value = ''; send(t); }}}, '➤ পাঠান ও সাজেশন আপডেট নিন'),
    AIOPT.reqs.length ? h('button', {class: 'btn s', on: {click: () => { AIOPT.reqs = []; AIR = null; renderAI(); }}}, '✕ সব অনুরোধ মুছুন') : null,
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'আপনার লেখা কীওয়ার্ড-নিয়ম দিয়ে বোঝা হয় (বাংলা/English), তারপর আসল ব্যাকটেস্ট আবার চালিয়ে লক্ষ্য অনুযায়ী সাজেশন বদলায় — এটা ChatGPT-ধাঁচের স্বাধীন AI নয়, তাই সহজ ছোট বাক্যে লিখুন। অনুরোধগুলো জমা হয়ে একসাথে কাজ করে; একবারে একাধিক লেখা যায় (কমা দিয়ে)। যা বুঝিনি তা নিচে দেখাবে।'))));
  if (AIOPT.reqs.length) {
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%', html: AIOPT.reqs.map((q, i) => '<div style="margin:3px 0">🗣 <b>' + (i + 1) + '.</b> ' + q.text.replace(/</g, '&lt;') + (q.sum ? ' <span class="pill">TRAIN DD ' + (q.sum.dd > 0 ? '+' : '') + (q.sum.dd || 0).toFixed(0) + '%' + (q.sum.ddt != null ? ' | TEST DD ' + (q.sum.ddt > 0 ? '+' : '') + q.sum.ddt.toFixed(0) + '%' : '') + '</span>' : '') + '</div>').join('')}))));
  }
  const A = AIR; if (!A) return;
  if (A.req && (A.req.understood.length || A.req.ignored.length)) {
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {class: 'note', style: 'flex:1 1 100%;margin:0', html:
      (A.req.understood.length ? '<b>আমি যা বুঝেছি:</b><br>' + A.req.understood.map(x => '✓ ' + x).join('<br>') : '') +
      (A.req.ignored.length ? '<br><b style="color:#f5c542">যা বুঝিনি (বাদ দিয়েছি):</b><br>' + A.req.ignored.map(x => '? ' + x.replace(/</g, '&lt;')).join('<br>') : '')}))));
  }
  const GR = A.goal_rep;
  if (GR) {
    const sg = v => v == null ? '–' : (v > 0 ? '+' : '') + v.toFixed(0) + '%';
    const cdd = v => v == null ? '–' : '<span class="' + (v <= 0 ? 'pos' : 'neg') + '">' + sg(v) + '</span>';
    const cnt = v => v == null ? '–' : '<span class="' + (v >= 0 ? 'pos' : 'neg') + '">' + sg(v) + '</span>';
    root.append(h('h3', {}, 'আপনার অনুরোধের ফল (এখনকার সেটিংসের তুলনায়)'));
    root.append(tbl(['', 'TRAIN', 'TEST (যাচাই)'], [
      ['ড্রডাউন বদল (− মানে কমেছে, ভালো)', cdd(GR.dd_change_train), cdd(GR.dd_change_test)],
      ['নেট লাভ বদল', cnt(GR.net_change_train), cnt(GR.net_change_test)]]));
    root.append(h('div', {class: 'note'}, 'Win%: ' + GR.win_from.toFixed(0) + '% → ' + GR.win_to.toFixed(0) + '% | PF: ' + f2(GR.pf_from) + ' → ' + f2(GR.pf_to) + ' | ট্রেড: ' + GR.trades_from + ' → ' + GR.trades_to + (GR.target != null ? ' | লক্ষ্য ড্রডাউন ' + inr(GR.target) + (GR.target_met ? ' ✓ পূরণ' : ' ✗ পূরণ হয়নি') : '')));
  }
  const V = A.validation, col = {pass: '#26c281', keep: '#8fb7ff', warn: '#f5c542', fail: '#ff5d5d'}[V.level] || '#8b96a8';
  const ttl = {pass: '✅ সাজেশন যাচাইয়ে টিকেছে', keep: 'ℹ️ বর্তমান সেটিং-ই ভালো', warn: '⚠️ সতর্কতাসহ সাজেশন', fail: '❌ যাচাইয়ে টেকেনি'}[V.level];
  root.append(h('div', {class: 'card', style: 'border-color:' + col}, h('div', {class: 'body'},
    h('div', {style: 'flex:1 1 100%'}, h('b', {style: 'color:' + col}, ttl), h('span', {class: 'pill'}, A.case)),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0', html: V.msgs.map(m => '• ' + m).join('<br>')}),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, A.runs + 'টি রান, ' + A.secs.toFixed(0) + ' সেকেন্ড' + (A.split_date ? ' | TRAIN/TEST ভাগ: ' + A.split_date : '')))));
  const rowsC = [];
  [['TRAIN', 'train'], ['TEST (যাচাই)', 'test'], ['সব', 'all']].forEach(([t, k]) => {
    rowsC.push(['<b>' + t + '</b> এখন', A.base[k].n, pn(A.base[k].net), f2(A.base[k].pf), inr(A.base[k].dd), A.base[k].win.toFixed(0) + '%']);
    rowsC.push(['<b>' + t + '</b> সাজেশন', A.final[k].n, pn(A.final[k].net), f2(A.final[k].pf), inr(A.final[k].dd), A.final[k].win.toFixed(0) + '%']);
  });
  root.append(h('h3', {}, 'আগে বনাম পরে'));
  root.append(tbl(['', 'ট্রেড', 'নেট ₹', 'PF', 'সর্বোচ্চ DD', 'Win%'], rowsC));
  if (A.changes.length) {
    root.append(h('h3', {}, 'সাজেশন'));
    root.append(tbl(['প্যারামিটার', 'এখন', 'সাজেশন', 'TRAIN Δ', 'TEST Δ', 'স্থিতিশীলতা'],
      A.changes.map(c => [c.label, c.from, '<b>' + c.to + '</b>', pn(c.d_train), (c.test_ok ? '✓ ' : '✗ ') + pn(c.d_test), c.plateau])));
    const bt = h('button', {class: 'btn p', on: {click: () => {
      if (!confirm('সাজেশনগুলো Strategy ট্যাবের সেটিংসে বসানো হবে (পরে আবার বদলানো যাবে)। এগিয়ে যাবেন?')) return;
      A.apply.forEach(x => setp(x.path, x.value));
      renderBuild(); showTab('build'); $('#status').textContent = '✓ সাজেশন প্রয়োগ হয়েছে — এখন Run দিয়ে আসল ফল দেখুন';
    }}}, '✔ সব সাজেশন প্রয়োগ করুন');
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, bt, h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, 'প্রয়োগের পর Run দিন; ফল এই পাতার সাথে মিলবে। ✗ চিহ্নিত পরিবর্তনগুলো TEST-এ উল্টো ফল দিয়েছে — চাইলে Strategy ট্যাবে সেগুলো আগের মানে ফিরিয়ে দিন।'))));
  }
  if (A.tg) {
    const T = A.tg;
    root.append(h('h3', {}, 'T1 / T2 আংশিক বুকিং (' + T.lots_used + ' লটে মাপা)'));
    if (!T.changes.length) root.append(h('div', {class: 'note'}, 'আংশিক বুকিং চালু করলে উন্নতি পাওয়া যায়নি, বা এখনকার সেটিং-ই ভালো।'));
    else {
      root.append(h('div', {class: 'note', html: T.changes.map(x => '• ' + x).join('<br>') + '<br>TRAIN Δ ' + inr(T.d_train) + ' | TEST Δ ' + inr(T.d_test) + (T.d_test < 0 ? '<br><b style="color:#f5c542">⚠ TEST-এ উল্টো ফল — সতর্ক থাকুন</b>' : '')}));
      if (T.settings) root.append(h('button', {class: 'btn s', on: {click: () => {
        if (!confirm('T1/T2 সেটিং বসবে এবং লট ' + T.lots_used + ' করা হবে (T1/T2 ভাগ করতে ২+ লট লাগে)। চালাবেন?')) return;
        S.cases[A.case_idx].tg = T.settings; S.general.lots = T.lots_used; persist(); renderBuild(); showTab('build');
      }}}, 'T1/T2 প্রয়োগ করুন'));
    }
  }
  const M = A.mc.final, B = A.mc.base;
  if (M) {
    root.append(h('h3', {}, 'ঝুঁকি ও নির্ভরযোগ্যতা (সাজেশনের সব ট্রেড, ' + M.N + 'বার বুটস্ট্র্যাপ)'));
    root.append(tbl(['পরিমাপ', 'সাজেশন', 'এখনকার'], [
      ['ট্রেডপ্রতি গড় নেট ₹', inr(M.exp), B ? inr(B.exp) : '–'],
      ['৯৫% আস্থা-সীমা (ট্রেডপ্রতি)', inr(M.exp_lo) + ' … ' + inr(M.exp_hi), B ? inr(B.exp_lo) + ' … ' + inr(B.exp_hi) : '–'],
      ['গড় নেট > ০ হওয়ার সম্ভাবনা', M.p_pos.toFixed(0) + '%', B ? B.p_pos.toFixed(0) + '%' : '–'],
      ['t-স্ট্যাট (≥ ২ ভালো)', f2(M.t), B ? f2(B.t) : '–'],
      ['সম্ভাব্য সর্বোচ্চ DD (মধ্যম)', inr(M.dd_p50), B ? inr(B.dd_p50) : '–'],
      ['সম্ভাব্য সর্বোচ্চ DD (খারাপ ৫%)', inr(M.dd_p95), B ? inr(B.dd_p95) : '–'],
      ['DD ২০%-এর মধ্যে রাখতে মূলধন ≈', inr(M.cap20), B ? inr(B.cap20) : '–']]));
    root.append(h('div', {class: 'note'}, 'ট্রেডের ক্রম এলোমেলো করে বহুবার সাজিয়ে দেখা: ব্যাকটেস্টে যে ড্রডাউন এসেছে সেটা ভাগ্যে কম ছিল; বাস্তবে "খারাপ ৫%" মানের কাছাকাছি ড্রডাউনের জন্য তৈরি থাকুন।'));
  }
  const D = A.diag;
  if (D.mae_w) {
    root.append(h('h3', {}, 'প্রমাণ (SL / টার্গেট নির্বাচনের পেছনের সংখ্যা)'));
    root.append(h('div', {class: 'note', html: 'জেতা ট্রেডের ৯০% MAE = <b>' + D.mae_w[2].toFixed(1) + '%</b> → এর চেয়ে কড়া SL রাখলে ১০%-এর বেশি জেতা ট্রেড কেটে যায়।<br>জেতা ট্রেডে শিখর থেকে লাভ ফেরত যাওয়ার মধ্যম ≈ <b>' + (D.give_med || 0).toFixed(1) + '%</b> → ট্রেইলের দূরত্বের সূত্র।'}));
    const rk = Object.entries(D.reach);
    if (rk.length) root.append(tbl(['প্রিমিয়াম ছুঁয়েছে'].concat(rk.map(([k]) => '+' + k + '%')), [['ট্রেডের %'].concat(rk.map(([, v]) => v.toFixed(0) + '%'))]));
    root.append(h('div', {class: 'note'}, 'এটি পথ-ক্রম ছাড়া (SL আগে লেগেছে কি না ধরা নেই) — T1 কোথায় রাখবেন তার মোটামুটি ধারণা; চূড়ান্ত মান ওপরের আসল-রান টেবিল থেকে।'));
  }
  const bad = D.buckets.filter(b => b.t <= -1.5), good = D.buckets.filter(b => b.t >= 2);
  if (bad.length || good.length) {
    root.append(h('h3', {}, 'যেসব ভাগ উল্লেখযোগ্য ভালো/খারাপ (অন্তত ২০ ট্রেড, t-স্ট্যাট দিয়ে)'));
    root.append(tbl(['ভাগ', 'মান', 'ট্রেড', 'গড় ₹', 'নেট ₹', 't'], bad.concat(good).map(b => [b.g, b.k, b.n, pn(b.avg), pn(b.net), f2(b.t)])));
    root.append(h('div', {class: 'note'}, 'শুধু তথ্য: এগুলো নিজে থেকে প্রয়োগ হয় না। অনেক ভাগ একসাথে দেখলে কিছু "উল্লেখযোগ্য" দেখানো কাকতালীয় হতে পারে, তাই ফিল্টার বসালে আবার যাচাই করুন।'));
  }
  root.append(h('h3', {}, 'ধাপে ধাপে বিস্তারিত (প্রতিটি মান আসল ইঞ্জিনে চালানো)'));
  A.stages.forEach(st => {
    const rws = st.rows.map(r => [(r.pick ? '⭐ ' : '') + (r.cur ? '(এখন) ' : '') + r.v, r.tr.n, pn(r.tr.net), f2(r.tr.pf), inr(r.tr.dd), r.sc == null ? '–' : f2(r.sc), r.te.n, pn(r.te.net), f2(r.te.pf)]);
    root.append(h('details', {class: 'card'}, h('summary', {}, st.label + (st.picked ? ' → ' + st.rows.find(r => r.pick).v : ' (বদল নেই)')),
      h('div', {class: 'body'}, h('div', {style: 'flex:1 1 100%'}, tbl(['মান', 'TRAIN ট্রেড', 'নেট', 'PF', 'DD', 'স্কোর', 'TEST ট্রেড', 'নেট', 'PF'], rws, '320px')),
        h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, (st.note ? st.note + ' | ' : '') + (st.picked ? 'স্থিতিশীলতা: ' + st.plateau : 'বর্তমান মান থেকে স্পষ্ট উন্নতি নেই।')))));
  });
  root.append(h('div', {class: 'note'}, A.score_note));
  root.append(h('h3', {}, 'সতর্কতা'));
  root.append(h('div', {class: 'note', html: A.warnings.map(m => '• ' + m).join('<br>') + '<br>• <i>এটি শিক্ষামূলক তথ্য, আর্থিক পরামর্শ নয়।</i>'}));
}


/* ---------- Fundamental Research ---------- */
const FD = {sym: 'RELIANCE'};
async function renderFund() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-fund'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; const sel = h('select', {on: {change: e => { FD.sym = e.target.value; draw(); }}}, UNI_LIST().map(s => h('option', {value: s, selected: s === FD.sym}, s)));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '📚 Fundamental Research'), sel), box);
    try {
      const r = await mk('fund', {sym: FD.sym}), i = r.info || {}, cr = v => v == null ? '—' : (v / 1e7).toLocaleString('en-IN', {maximumFractionDigits: 0}) + ' Cr', pc = v => v == null ? '—' : (v * 100).toFixed(1) + '%', n2 = v => v == null ? '—' : Number(v).toFixed(2);
      box.innerHTML = ''; const t = (ic, l, v, c) => h('div', {class: 'st ' + (c || '')}, h('span', {class: 'ic'}, ic), h('div', {}, h('small', {}, l), h('b', {}, v)));
      const hold = i.inst_pct != null ? [{n: 'প্রাতিষ্ঠানিক', v: i.inst_pct}, {n: 'ইনসাইডার', v: i.insider_pct || 0}, {n: 'অন্যান্য', v: Math.max(0, 1 - i.inst_pct - (i.insider_pct || 0))}] : null;
      const dn = hold ? donut(hold.map(x => ({v: x.v}))) : null;
      box.append(demoBadge(r.demo, r.error) || '', h('div', {class: 'card', style: 'padding:12px'}, h('b', {}, i.name || FD.sym), h('span', {class: 'chip'}, i.sector || '—'), h('div', {class: 'note', style: 'margin-top:6px'}, i.summary ? i.summary.slice(0, 380) + (i.summary.length > 380 ? '…' : '') : 'বিবরণ নেই')),
        h('div', {class: 'sg'}, t('🏢', 'মার্কেট ক্যাপ', cr(i.mcap)), t('💰', 'রেভিনিউ', cr(i.revenue), 'p'), t('📈', 'রেভিনিউ গ্রোথ', pc(i.rev_g), 'y'), t('🧾', 'প্রফিট মার্জিন', pc(i.margin)), t('🎯', 'ROE', pc(i.roe), 'p'), t('⚖', 'Debt/Equity', n2(i.de), 'r')),
        h('div', {class: 'hgrid'}, h('div', {class: 'card tbl'}, h('table', {}, h('tbody', {}, [['P/E', n2(i.pe)], ['P/B', n2(i.pb)], ['EPS', n2(i.eps)], ['ডিভিডেন্ড ইল্ড', pc(i.div_y)], ['৫২-সপ্তাহ হাই', n2(i.hi52)], ['৫২-সপ্তাহ লো', n2(i.lo52)]].map(([a, b]) => h('tr', {}, h('td', {}, a), h('td', {style: 'text-align:right'}, b)))))),
          h('div', {class: 'card', style: 'padding:10px;display:flex;gap:12px;align-items:center'}, dn ? [dn.cv, h('div', {}, hold.map((x, k) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[k]}, '● ' + x.n), h('span', {}, (x.v * 100).toFixed(1) + '%'))))] : h('div', {class: 'note'}, 'শেয়ারহোল্ডিং তথ্য নেই'))),
        h('div', {class: 'note'}, 'Balance Sheet / P&L / Peer তুলনার জন্য ধারাবাহিক বিনামূল্যের উৎস নেই; এখানে শুধু Yahoo-র সারাংশ সূচক দেখানো হচ্ছে (কুকি/ক্রাম্ব পদ্ধতি — ভাঙতে পারে)।'));
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}
/* ---------- Portfolio + Analytics (হোল্ডিং আসে Profile Hub-এর Portfolio থেকে) ---------- */
const PF = {tab: 'ov'};
async function renderPortAna() {
  const root = $('#t-pf'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; body.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '💼 Portfolio'), h('button', {class: 'btn', on: {click: () => openProfile && openProfile()}}, '＋ হোল্ডিং যোগ')),
      tabs([['ov', 'Overview'], ['hold', 'Holdings'], ['alloc', 'Allocation']], PF.tab, k => { PF.tab = k; draw(); }));
    const box = h('div', {}, h('div', {class: 'note'}, 'লোড হচ্ছে…')); body.append(box);
    try {
      const r = await mk('portfolio'); box.innerHTML = '';
      if (r.empty) { box.append(h('div', {class: 'card', style: 'padding:14px'}, h('b', {}, 'কোনো হোল্ডিং নেই'), h('div', {class: 'note'}, 'প্রোফাইল (👤) → Portfolio থেকে স্টক, পরিমাণ ও গড় দাম যোগ করুন।'))); return; }
      box.append(demoBadge(r.demo) || '');
      const tile = (ic, l, v, sub, c) => h('div', {class: 'st ' + (c || '')}, h('span', {class: 'ic'}, ic), h('div', {}, h('small', {}, l), h('b', {}, v), h('i', {class: sub && sub[0] === '-' ? 'dn' : 'up'}, sub || '')));
      if (PF.tab === 'ov') box.append(h('div', {class: 'sg'}, tile('💼', 'Portfolio Value', inr(r.value), 'বিনিয়োগ ' + inr(r.cost)), tile('📈', 'মোট P&L', inr(r.pnl), pctTxt(r.pnl_pct), 'p'), tile('☀', 'আজকের P&L', inr(r.day), '', 'y'), tile('🛡', 'Max Drawdown', r.maxdd.toFixed(1) + '%', '১ বছর', 'r')),
        h('div', {class: 'h2'}, 'ভ্যালু কার্ভ'), h('div', {class: 'card', style: 'padding:10px'}, (() => { const cv = h('canvas', {class: 'spark'}); setTimeout(() => spark(cv, r.curve.map(v => v - r.curve[0]), '#2cff7d'), 30); return cv; })(), h('div', {class: 'note', style: 'margin:4px 0 0'}, r.curve_note)));
      if (PF.tab === 'hold') box.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['স্টক', 'পরিমাণ', 'গড়', 'দাম', 'P&L', 'ওজন'].map(x => h('th', {}, x)))), h('tbody', {}, r.holdings.map(x => h('tr', {on: {click: () => openMChart(x.sym)}}, h('td', {}, h('b', {}, x.sym), h('small', {}, x.sector)), h('td', {}, x.qty), h('td', {}, fmtP(x.avg)), h('td', {}, fmtP(x.ltp)), h('td', {class: pctCls(x.pnl)}, inr(x.pnl), h('small', {}, pctTxt(x.pnl_pct))), h('td', {}, x.weight.toFixed(1) + '%')))))));
      if (PF.tab === 'alloc') { const dn = donut(r.alloc.map(a => ({v: a.value})), 170); box.append(h('div', {class: 'card', style: 'padding:12px;display:flex;gap:14px;align-items:center;flex-wrap:wrap'}, dn.cv, h('div', {style: 'flex:1;min-width:150px'}, r.alloc.map((a, k) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[k % 8]}, '● ' + a.name), h('span', {}, a.pct.toFixed(1) + '%')))))); }
    } catch (e) { box.innerHTML = ''; box.append(h('div', {class: 'note'}, 'ত্রুটি: ' + e)); }
  };
  draw();
}

/* ---------- Portfolio Analytics (আলাদা পেজ): ঝুঁকি, এক্সপোজার, অ্যাট্রিবিউশন, বেঞ্চমার্ক ---------- */
async function renderPortfolioAnalytics() {
  const root = $('#t-pfa'); root.innerHTML = ''; root.append(ptitle('Portfolio Analytics', 'ঝুঁকি, এক্সপোজার, অবদান ও বেঞ্চমার্ক (বর্তমান হোল্ডিং × ১ বছরের দৈনিক ডেটা)')); const box = h('div', {}, h('div', {class: 'skel', style: 'height:160px'})); root.append(box);
  let r; try { r = await mk('portfolio'); } catch (e) { box.innerHTML = ''; box.append(emptyBox('warn', 'ডেটা আসেনি', String(e))); return; }
  box.innerHTML = ''; if (r.empty) { box.append(emptyBox('wallet', 'কোনো হোল্ডিং নেই', 'Portfolio পেজ থেকে হোল্ডিং যোগ করুন।')); return; }
  const b = r.bench, top3 = r.holdings.slice(0, 3).reduce((a, x) => a + x.weight, 0), hhi = r.holdings.reduce((a, x) => a + (x.weight / 100) ** 2, 0);
  box.append(demoBadge(r.demo) || '', h('div', {class: 'sg'}, kpi('analytics', 'CAGR (আনুমানিক)', r.cagr.toFixed(1) + '%', '১ বছর'), kpi('scale', 'Sharpe', r.sharpe.toFixed(2), 'rf = 0', 'p'), kpi('shield', 'Max Drawdown', r.maxdd.toFixed(1) + '%', 'ভোলাটিলিটি ' + r.vol_ann.toFixed(0) + '%', 'r'), kpi('trophy', 'জেতা দিন', r.win_days.toFixed(0) + '%', '', 'y')));
  const cv = h('canvas', {class: 'spark', style: 'height:150px'});
  setTimeout(() => { const g = cv.getContext('2d'), W = cv.clientWidth, H = 150, dpr = window.devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr; g.scale(dpr, dpr);
    const A = r.curve, B = b ? b.curve : null, all = A.concat(B || []), mn = Math.min(...all), mx = Math.max(...all), Y = v => H - 10 - (v - mn) / ((mx - mn) || 1) * (H - 20), X = (i, n) => i / (n - 1) * (W - 4) + 2;
    [[A, '#39ff8a', 2.2], [B, '#9fb3a8', 1.5]].forEach(([s_, col, w]) => { if (!s_) return; g.strokeStyle = col; g.lineWidth = w; g.beginPath(); s_.forEach((v, i) => i ? g.lineTo(X(i, s_.length), Y(v)) : g.moveTo(X(i, s_.length), Y(v))); g.stroke(); }); }, 30);
  box.append(h('div', {class: 'hgrid'}, panel('পোর্টফোলিও বনাম NIFTY 50 (একই শুরু-মানে)', cv, h('div', {class: 'frow'}, h('span', {class: 'pill-s'}, h('i', {class: 'sdot g'}), 'পোর্টফোলিও ' + pctTxt(r.total_ret_1y)), b ? h('span', {class: 'pill-s'}, h('i', {class: 'sdot'}), 'NIFTY ' + pctTxt(b.ret_pct)) : null, b && b.demo ? badge('বেঞ্চমার্ক DEMO', 'warn') : null), h('div', {class: 'note'}, r.curve_note)),
    panel('বেঞ্চমার্ক মেট্রিক্স', b ? h('div', {class: 'kv'}, h('span', {}, 'Beta'), h('span', {}, b.beta.toFixed(2)), h('span', {}, 'Alpha (বার্ষিক)'), h('span', {class: b.alpha >= 0 ? 'up' : 'dn'}, pctTxt(b.alpha)), h('span', {}, 'কোরিলেশন'), h('span', {}, b.corr.toFixed(2))) : emptyBox('globe', 'বেঞ্চমার্ক ডেটা নেই'), h('div', {class: 'note'}, 'Alpha = (গড় দৈনিক রিটার্ন − Beta × বাজার) × ২৫২; ছোট নমুনায় অনির্ভরযোগ্য হতে পারে।'))));
  const mxp = Math.max(...r.holdings.map(x => Math.abs(x.pnl)), 1);
  box.append(h('div', {class: 'grid2'}, panel('সেক্টর এক্সপোজার', r.alloc.map(a => h('div', {class: 'bar2'}, h('span', {}, a.name), h('div', {class: 'bt'}, h('i', {style: 'width:' + a.pct + '%'})), h('b', {}, a.pct.toFixed(1) + '%'))), h('div', {class: 'kv', style: 'margin-top:10px'}, h('span', {}, 'শীর্ষ ৩ স্টকের ওজন'), h('span', {class: top3 > 60 ? 'dn' : ''}, top3.toFixed(0) + '%'), h('span', {}, 'কনসেন্ট্রেশন (HHI)'), h('span', {}, hhi.toFixed(2)))),
    panel('P&L অবদান (অ্যাট্রিবিউশন)', r.holdings.slice().sort((a, b_) => b_.pnl - a.pnl).map(x => h('div', {class: 'bar2'}, h('span', {}, x.sym), h('div', {class: 'bt'}, h('i', {class: x.pnl < 0 ? 'neg' : '', style: 'width:' + Math.abs(x.pnl) / mxp * 100 + '%'})), h('b', {class: pctCls(x.pnl)}, inr(x.pnl))))))); 
}
/* ---------- Screen AI: Ask Anything / Chart Explainer / Trading Ideas / Strategy Doctor ---------- */
const SAI = {mode: 'ask', sym: '', log: []};
const SAI_MODES = [['ask', 'Ask Anything'], ['chart', 'Chart Explainer'], ['ideas', 'Trading Ideas'], ['doctor', 'Strategy Doctor']];
const SAI_CHIPS = {ask: ['আজ বাজার কেমন?', 'কোন সেক্টর শক্তিশালী?', 'RSI ও MACD কী?'], chart: ['এই চার্ট ব্যাখ্যা করো'], ideas: ['আজকের ২টি আইডিয়া'], doctor: ['শেষ ব্যাকটেস্টের দুর্বলতা']};
async function renderScreenAI() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-sai'); root.innerHTML = ''; const logBox = h('div', {class: 'chat'});
  const ask = async q => { SAI.log.push(['u', q]); paint(); let key = ''; try { key = (document.querySelector('#aikey') || {}).value || ''; } catch (e) {}
    try { const r = await mk('ai', {mode: SAI.mode, q, sym: SAI.sym, key}); SAI.log.push(['a', r.text + (r.rule_based ? '' : '')]); } catch (e) { SAI.log.push(['a', 'ত্রুটি: ' + e]); } paint(); };
  const paint = () => {
    logBox.innerHTML = ''; SAI.log.forEach(([w, t]) => logBox.append(h('div', {class: 'msg ' + w}, t))); if (!SAI.log.length) logBox.append(h('div', {class: 'note'}, 'প্রশ্ন লিখুন বা নিচের চিপ চাপুন। উত্তর গণনা-করা ডেটার ওপর ভিত্তি করে; প্রোফাইলে LLM Key থাকলে ব্যাখ্যা আরও বিস্তারিত, না থাকলে নিয়ম-ভিত্তিক সারাংশ।'));
    logBox.scrollTop = 1e9; chips.innerHTML = ''; (SAI_CHIPS[SAI.mode] || []).forEach(c => chips.append(h('button', {class: 'chipb', on: {click: () => ask(c)}}, c)));
  };
  const chips = h('div', {class: 'chips'}), inp = h('input', {placeholder: 'Ask anything…', style: 'flex:1', on: {keydown: e => { if (e.key === 'Enter' && inp.value.trim()) { ask(inp.value.trim()); inp.value = ''; } }}});
  root.append(h('div', {class: 'mhead'}, h('div', {class: 'h2', style: 'margin:0'}, '🤖 Screen AI')),
    tabs(SAI_MODES, SAI.mode, k => { SAI.mode = k; renderScreenAI(); }),
    h('div', {class: 'frow'}, h('label', {}, 'স্টক (ঐচ্ছিক)', h('select', {on: {change: e => SAI.sym = e.target.value}}, [''].concat(UNI_LIST()).map(s => h('option', {value: s, selected: s === SAI.sym}, s || 'পুরো বাজার'))))),
    h('div', {class: 'card', style: 'padding:10px'}, logBox, chips, h('div', {class: 'frow'}, inp, h('button', {class: 'btn', on: {click: () => { if (inp.value.trim()) { ask(inp.value.trim()); inp.value = ''; } }}}, '➤'))));
  paint();
}
/* ---------- 📄 Paper (রিপ্লে + লাইভ) ---------- */
let PP = {mode: 'replay', from: '', to: '', step: 30, delay: 0, band: 3, timer: null, last: null, test: null, sig: '', run: null, stopping: false};
function ppRun() { return !!(PP.last && PP.last.running); }
function paperPoll() {
  clearInterval(PP.timer);
  const tick = async () => {
    if ($('#t-paper').hidden || (window.PP_ROOT && !PP_ROOT.isConnected)) { clearInterval(PP.timer); return; }
    try {
      const r = await api('/api/paper/status'); PP.last = r.sess;
      const rn = ppRun();
      if (PP.run !== rn) { PP.run = rn; PP.stopping = false; drawPaperForm(); loadPaperList(); }
      drawPaperStat();
      if (!rn) clearInterval(PP.timer);
    } catch (e) {}
  };
  PP.timer = setInterval(tick, PP.stopping ? 600 : 1500); tick();
}
function renderPaper() {
  const root = window.PP_ROOT || $('#t-paper'); root.innerHTML = '';
  root.append(h('div', {class: 'h2'}, '📄 Paper Trading'),
    h('div', {class: 'note'}, 'আপনার বর্তমান স্ট্র্যাটেজি (Strategy ট্যাবের সেটিংস) একই ব্যাকটেস্ট-কোডে চালিয়ে "এখন পর্যন্ত জানা ডেটা" দিয়ে ট্রেড দেখায়; আসল অর্ডার যায় না। রিপ্লে = পুরনো দিন লাইভের মতো চালানো (ফিড ছাড়া); লাইভ = Upstox থেকে আজকের বাজার।'),
    h('div', {class: 'h2'}, '📈 লাইভ চার্ট'), liveChartCard({open: false}),
    h('div', {id: 'pp-form'}), h('div', {id: 'pp-stat'}), h('div', {id: 'pp-list'}));
  api('/api/paper/status').then(r => { PP.last = r.sess; PP.run = ppRun(); drawPaperForm(); drawPaperStat(); loadPaperList(); if (PP.run) paperPoll(); });
}
function drawPaperForm() {
  const f = $('#pp-form'); if (!f) return; f.innerHTML = '';
  if (ppRun()) return;
  const i = META.info, dEnd = i.spot_to, d0 = new Date(dEnd); d0.setDate(d0.getDate() - 28);
  if (!PP.from) PP.from = d0.toISOString().slice(0, 10); if (!PP.to) PP.to = dEnd;
  const ms = h('select', {}, h('option', {value: 'replay'}, '🔁 রিপ্লে (পুরনো দিন)'), h('option', {value: 'live'}, '🟢 লাইভ (আজকের বাজার)')); ms.value = PP.mode;
  ms.addEventListener('change', () => { PP.mode = ms.value; drawPaperForm(); });
  const box = h('div', {class: 'body'}, F('মোড', ms));
  if (PP.mode === 'replay') {
    const a = h('input', {type: 'date', value: PP.from}), b = h('input', {type: 'date', value: PP.to});
    a.addEventListener('change', () => PP.from = a.value); b.addEventListener('change', () => PP.to = b.value);
    const sp = h('select', {}, h('option', {value: 0}, 'তাৎক্ষণিক'), h('option', {value: 0.05}, 'দ্রুত'), h('option', {value: 0.4}, 'ধীরে')); sp.value = PP.delay;
    sp.addEventListener('change', () => PP.delay = parseFloat(sp.value));
    const stp = h('select', {}, h('option', {value: 30}, 'প্রতি ৩০ মিনিটে (দ্রুত)'), h('option', {value: 15}, 'প্রতি ১৫ মিনিটে'), h('option', {value: 0}, 'প্রতি চার্ট-বারে (ধীর)')); stp.value = PP.step;
    stp.addEventListener('change', () => PP.step = parseInt(stp.value));
    box.append(F('শুরু', a), F('শেষ', b), F('টিক-ধাপ', stp), F('গতি', sp));
  } else {
    const pv = h('select', {}, h('option', {value: 'upstox'}, 'Upstox'), h('option', {value: 'zerodha', disabled: true}, 'Zerodha (শীঘ্রই)'), h('option', {value: 'angel', disabled: true}, 'Angel One (শীঘ্রই)'), h('option', {value: 'dhan', disabled: true}, 'Dhan (শীঘ্রই)'));
    const bn = h('input', {type: 'number', value: PP.band, min: 1, max: 8}); bn.addEventListener('change', () => PP.band = parseInt(bn.value) || 3);
    const out = h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'});
    const showTest = () => { out.innerHTML = !PP.test ? '' : PP.test === 'run' ? 'টেস্ট চলছে…' : PP.test.checks.map(c => (c.ok ? '✅ ' : '❌ ') + c.name + ' — ' + String(c.detail).replace(/</g, '&lt;')).join('<br>') + (PP.test.all_ok ? '<br><b>সব ঠিক — লাইভ শুরু করা যায়।</b>' : '<br><b style="color:#f5c542">কিছু ধাপ ব্যর্থ। ছুটি/বাজার বন্ধে ক্যান্ডেল ০ স্বাভাবিক; নয়তো এই লেখা আমাকে পাঠান।</b>'); };
    box.append(F('ব্রোকার ফিড', pv), F('ATM-এর দুই পাশে স্ট্রাইক', bn),
      h('button', {class: 'btn s', on: {click: async () => { PP.test = 'run'; showTest(); try { PP.test = await api('/api/live/test', {inst: (META.info.inst || 'N50')}); } catch (e) { PP.test = {checks: [{name: 'ত্রুটি', ok: false, detail: String(e)}]}; } showTest(); }}}, '🔌 লাইভ কানেকশন টেস্ট'), out);
    showTest();
  }
  const kl = h('input', {type: 'number', min: 0, placeholder: '0 = প্রোফাইল ডিফল্ট', value: PP.kill_loss || ''}); kl.addEventListener('change', () => PP.kill_loss = parseFloat(kl.value) || 0);
  box.append(F('⛔ Kill-Switch: দৈনিক সর্বোচ্চ লস ₹', kl));
  if (PP.mode === 'live') {
    const kf = h('input', {type: 'number', min: 0, placeholder: '0 = বন্ধ', value: PP.kill_feed || ''}); kf.addEventListener('change', () => PP.kill_feed = parseInt(kf.value) || 0);
    box.append(F('ফিড টানা ব্যর্থ হলে বন্ধ (বার)', kf), profStrip());
  }
  box.append(h('button', {class: 'btn g', on: {click: async () => {
    const r = await api('/api/paper/start', {mode: PP.mode, settings: S, from: PP.from, to: PP.to, delay: PP.delay, step: PP.step, band: PP.band, feed: 'upstox', inst: META.info.inst, kill_loss: PP.kill_loss || 0, kill_feed: PP.kill_feed || 0});
    if (r.error) { alert(r.error); return; }
    PP.last = {running: true, status: 'running', msg: 'শুরু হচ্ছে…', stats: {n: 0, win: 0, pf: 0, dd: 0}, trades: [], events: [], live_pnl: 0}; PP.run = true; PP.sig = '';
    drawPaperForm(); drawPaperStat(); paperPoll();
  }}}, '▶ পেপার শুরু'));
  f.append(h('div', {class: 'card'}, box));
}

/* সাধারণ লাইন-চার্ট (মিনিট-অক্ষ, মার্কারসহ) */
function drawSeries(cv, ys, ts, marks, zero) {
  const W = cv.clientWidth || 340, H = cv.clientHeight || 160, dpr = Math.min(window.devicePixelRatio || 1, 2);
  cv.width = W * dpr; cv.height = H * dpr; const g = cv.getContext('2d'); g.scale(dpr, dpr);
  let mn = Math.min(...ys), mx = Math.max(...ys); if (zero) { mn = Math.min(mn, 0); mx = Math.max(mx, 0); } if (mx === mn) { mx += 1; mn -= 1; }
  const L = 6, R = 48, T = 8, B = 16, X = i => L + (W - L - R) * i / Math.max(ys.length - 1, 1), Y = v => T + (H - T - B) * (1 - (v - mn) / (mx - mn));
  g.font = '10px sans-serif'; g.fillStyle = '#7d889b'; g.strokeStyle = '#1c2431';
  for (let k = 0; k <= 3; k++) { const v = mn + (mx - mn) * k / 3, y = Y(v); g.beginPath(); g.moveTo(L, y); g.lineTo(W - R, y); g.stroke(); g.textAlign = 'left'; g.fillText(Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-IN') : v.toFixed(1), W - R + 4, y + 3); }
  if (zero) { g.strokeStyle = '#4d5a70'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(L, Y(0)); g.lineTo(W - R, Y(0)); g.stroke(); g.setLineDash([]); }
  const up = ys[ys.length - 1] >= ys[0]; g.strokeStyle = zero ? (ys[ys.length - 1] >= 0 ? '#26c281' : '#ff5d5d') : (up ? '#26c281' : '#ff5d5d'); g.lineWidth = 1.8; g.beginPath();
  ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke();
  const hmm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
  [0, Math.floor(ys.length / 2), ys.length - 1].forEach(i => { g.fillStyle = '#7d889b'; g.textAlign = i === 0 ? 'left' : i === ys.length - 1 ? 'right' : 'center'; g.fillText(hmm(ts[i]), X(i), H - 4); });
  (marks || []).forEach(m => { const mm = parseInt(m.t.slice(0, 2)) * 60 + parseInt(m.t.slice(3, 5)); let bi = 0, bd = 1e9; ts.forEach((t, i) => { const d = Math.abs(t - mm); if (d < bd) { bd = d; bi = i; } });
    g.fillStyle = m.k === 'ENTRY' ? '#26c281' : m.k === 'EXIT' ? '#ff5d5d' : '#f5c542'; g.beginPath(); g.arc(X(bi), Y(ys[bi]), 5, 0, 7); g.fill(); g.fillStyle = '#fff'; g.font = 'bold 8px sans-serif'; g.textAlign = 'center'; g.fillText(m.k[0], X(bi), Y(ys[bi]) + 3); });
}
function drawPaperStat() {
  const root = $('#pp-stat'); if (!root) return;
  const P = PP.last;
  const sig = JSON.stringify([P && P.status, P && P.msg, P && P.now, P && P.stats && P.stats.n, P && P.live_pnl, P && P.open && P.open.net, P && P.events && P.events.length, P && P.mtm && P.mtm.length, PP.stopping, P && P.days_done]);
  if (sig === PP.sig) return; PP.sig = sig;
  root.innerHTML = '';
  if (!P) return;
  const st = P.stats, run = P.running;
  const col = {running: '#26c281', done: '#8fb7ff', stopped: '#f5c542', error: '#ff5d5d'}[P.status] || '#8b96a8';
  const stopBtn = run ? h('button', {class: 'btn s', on: {click: async e => { PP.stopping = true; e.target.disabled = true; e.target.textContent = '… থামছে'; await api('/api/paper/stop', {}); paperPoll(); }}}, PP.stopping ? '… থামছে' : '■ থামান')
    : h('button', {class: 'btn s', on: {click: async () => { await api('/api/paper/reset', {}); PP.last = null; PP.sig = ''; PP.run = false; drawPaperStat(); loadPaperList(); }}}, '✕ সেশন বন্ধ করুন');
  root.append(h('div', {class: 'card', style: 'border-color:' + col}, h('div', {class: 'body'},
    h('div', {style: 'flex:1 1 100%'}, h('b', {style: 'color:' + col}, PP.stopping ? '… থামছে' : ({running: '● চলছে', done: '✔ শেষ', stopped: '■ থামানো', error: '✖ ত্রুটি'}[P.status] || P.status)), h('span', {class: 'pill'}, P.mode === 'live' ? 'লাইভ' : 'রিপ্লে'),
      h('span', {class: 'pill'}, (P.day || '') + (P.now ? ' ' + String(Math.floor((P.now % 1440) / 60)).padStart(2, '0') + ':' + String(P.now % 60).padStart(2, '0') : ''))),
    h('div', {class: 'note', style: 'flex:1 1 100%;margin:0'}, (P.msg || '') + (P.mode === 'replay' && P.n_days ? ' | দিন ' + P.days_done + '/' + P.n_days : '')), stopBtn)));
  root.append(h('div', {class: 'kpis'},
    h('div', {class: 'kpi hero ' + (P.live_pnl >= 0 ? 'up' : 'dn')}, h('small', {}, 'মোট P&L (খোলা ট্রেড সহ)'), h('b', {class: cls(P.live_pnl)}, inr(P.live_pnl))),
    [['বন্ধ ট্রেড', st.n], ['Win%', st.win.toFixed(0) + '%'], ['PF', f2(st.pf)], ['সর্বোচ্চ DD', inr(st.dd)]].map(([k, v]) => h('div', {class: 'kpi'}, h('small', {}, k), h('b', {}, String(v))))));
  if (P.spot && P.spot.length > 1) {
    root.append(h('h3', {}, '📈 লাইভ স্পট (আজ) ও এন্ট্রি/এক্সিট'));
    const c1 = h('canvas', {style: 'width:100%;height:170px;background:#10151d;border-radius:10px'}); root.append(c1);
    setTimeout(() => drawSeries(c1, P.spot.map(x => x[1]), P.spot.map(x => x[0]), (P.events || []).filter(e => e.day === P.day && (e.k === 'ENTRY' || e.k === 'EXIT' || e.k === 'KILL')).map(e => ({t: e.t, k: e.k})), false), 0);
  }
  if (P.mtm && P.mtm.length > 1) {
    root.append(h('h3', {}, '💹 লাইভ MTM ইকুইটি (বন্ধ + খোলা ট্রেড)'));
    const c2 = h('canvas', {style: 'width:100%;height:150px;background:#10151d;border-radius:10px'}); root.append(c2);
    setTimeout(() => drawSeries(c2, P.mtm.map(x => x[1]), P.mtm.map(x => x[0] % 1440), [], true), 0);
  }
  if (P.open) {
    const o = P.open;
    root.append(h('h3', {}, '🟢 চলমান ট্রেড'));
    root.append(tbl(['ট্রেড', 'ইন', 'এন্ট্রি', 'বাকি লট', 'SL', 'টার্গেট', 'MTM নেট ₹'], [[o.side, o.in, o.entry, o.rem + '/' + o.lots, o.slx == null ? '–' : o.slx.toFixed(1), o.tpx == null ? '–' : o.tpx.toFixed(1), pn(o.net)]]));
    root.append(h('div', {class: 'note'}, 'MTM = এখনই বেরোলে যা হতো (খরচ সহ)। SL/টার্গেট = এই মুহূর্তের স্তর।'));
  }
  if (P.events && P.events.length) {
    root.append(h('h3', {}, 'ঘটনা-লগ'));
    root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('div', {class: 'scroll', style: 'flex:1 1 100%;max-height:230px', html: P.events.slice(-40).reverse().map(e => '<div style="margin:2px 0"><span style="color:var(--mut)">' + e.day.slice(5) + ' ' + e.t + '</span> <b style="color:' + ({ENTRY: '#7fe0a8', EXIT: '#ff9aa4', PARTIAL: '#f5c542'}[e.k] || '#fff') + '">' + e.k + '</b> ' + e.msg + '</div>').join('')}))));
  }
  if (P.trades && P.trades.length) {
    root.append(h('h3', {}, 'বন্ধ হওয়া ট্রেড (' + P.trades.length + ')'));
    root.append(tbl(['তারিখ', 'ট্রেড', 'ইন', 'আউট', 'কারণ', 'নেট ₹'], P.trades.slice(-80).reverse().map(t => [t.date.slice(5), t.side, t.in, t.out, legTxt(t), pn(t.net)]), '320px'));
    if (P.mode === 'replay' && P.status === 'done') {
      const cmp = h('div', {class: 'note'});
      root.append(h('div', {class: 'card'}, h('div', {class: 'body'}, h('button', {class: 'btn p', on: {click: async () => {
        const s2 = JSON.parse(JSON.stringify(S)); s2.general.from = P.from; s2.general.to = P.to;
        const r = await runJob({kind: 'run', settings: s2}, 'ব্যাকটেস্ট (তুলনা)'); if (!r) return;
        const a = r.stats.all, same = a.n === st.n && Math.abs(a.net - st.net) < 1;
        cmp.innerHTML = same ? '✅ <b>পেপার ও ব্যাকটেস্ট হুবহু মিলেছে</b> (' + a.n + ' ট্রেড, নেট ' + inr(a.net) + ')।' : '⚠ মেলেনি: ব্যাকটেস্ট ' + a.n + ' ট্রেড / ' + inr(a.net) + ', পেপার ' + st.n + ' ট্রেড / ' + inr(st.net) + ' (সেটিংস বদলেছে কিনা দেখুন)।';
      }}}, '⚖ ব্যাকটেস্টের সাথে মিলিয়ে দেখুন'), cmp)));
    }
  }
}
async function loadPaperList() {
  const root = $('#pp-list'); if (!root) return; root.innerHTML = '';
  if (ppRun()) return;
  try {
    const l = (await api('/api/paper/list')).list; if (!l || !l.length) return;
    root.append(h('h3', {}, 'আগের সেশন'));
    const box = h('div', {class: 'card'}, h('div', {class: 'body'}));
    l.slice(0, 8).forEach(x => box.firstChild.append(h('div', {style: 'flex:1 1 100%;display:flex;align-items:center;gap:8px;justify-content:space-between'},
      h('div', {style: 'font-size:12.5px'}, h('b', {}, (x.mode === 'live' ? '🟢 ' : '🔁 ') + (x.from || '').slice(5) + ' → ' + (x.to || '').slice(5)), h('div', {class: 'note', style: 'margin:0', html: x.n + ' ট্রেড | ' + pn(x.net)})),
      h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/paper/load', {id: x.id}); if (r.error) alert(r.error); else { PP.sig = ''; const s = await api('/api/paper/status'); PP.last = s.sess; drawPaperStat(); window.scrollTo(0, 0); } }}}, 'খুলুন'))));
    root.append(box);
  } catch (e) {}
}

/* ---------- Paper Trading ওয়ার্কস্টেশন: ম্যানুয়াল ভার্চুয়াল অ্যাকাউন্ট + স্ট্র্যাটেজি রিপ্লে/লাইভ ---------- */
const PM = {tab: 'term', st: null, side: 'BUY', f: {sym: 'RELIANCE', product: 'MIS', otype: 'MARKET', qty: 1, price: '', trigger: '', sl: '', target: ''}, q: null, jr: null, risk: 1};
const PMT = [['term', 'Terminal', 'chart'], ['hist', 'Trade History', 'data'], ['jour', 'Journal', 'paper'], ['perf', 'Analytics', 'analytics'], ['strat', 'Strategy Replay / Live', 'flask']];
const pmApi = (p, b) => api('/api/pm/' + p, b || {});
async function renderPaperPage() {
  const root = $('#t-paper'); root.innerHTML = '';
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const body = h('div', {});
  root.append(h('div', {class: 'simban'}, h('span', {html: ic('shield')}), h('b', {}, 'SIMULATED'), h('span', {}, 'এটি ভার্চুয়াল অ্যাকাউন্ট — এখান থেকে কখনও আসল ব্রোকার-অর্ডার যায় না।')),
    h('div', {class: 'seg'}, PMT.map(([k, l, i]) => h('button', {class: PM.tab === k ? 'on' : '', html: ic(i) + '<span>' + l + '</span>', on: {click: () => { PM.tab = k; renderPaperPage(); }}}))), body);
  if (PM.tab === 'strat') { const box = h('div', {}); body.append(box); window.PP_ROOT = box; renderPaper(); paperPoll(); return; }
  window.PP_ROOT = null;
  body.append(h('div', {class: 'note'}, 'লোড হচ্ছে…'));
  try { PM.st = await pmApi('status'); } catch (e) { body.innerHTML = ''; body.append(emptyState('Paper স্টোর পাওয়া যায়নি', String(e))); return; }
  body.innerHTML = ''; ({term: pmTerm, hist: pmHist, jour: pmJour, perf: pmPerf})[PM.tab](body, PM.st);
}
function emptyState(t, s) { return h('div', {class: 'empty'}, h('b', {}, t), h('span', {}, s || '')); }
const pmInr = v => (v < 0 ? '−' : '') + '₹' + Math.abs(v).toLocaleString('en-IN', {maximumFractionDigits: 0});
function pmKpis(a) {
  const k = (l, v, c) => h('div', {class: 'kpi'}, h('small', {}, l), h('b', {class: c || ''}, v));
  return h('div', {class: 'kpirow'}, k('Equity', pmInr(a.equity)), k('Cash', pmInr(a.cash)), k('Margin used', pmInr(a.margin_used)), k('Available', pmInr(a.available)), k('Unrealized', pmInr(a.unrealized), pctCls(a.unrealized)), k('Realized', pmInr(a.realized), pctCls(a.realized)));
}
function pmTerm(body, st) {
  const a = st.account, F_ = PM.f, side = PM.side, tgt = h('div', {class: 'tgt'});
  body.append(pmKpis(a));
  if (st.src && st.src.pref === 'demo' || (PM.q && PM.q.demo)) body.append(h('div', {class: 'warnb'}, h('span', {class: 'demo'}, 'DEMO ডেটা'), ' বাজার-ডেটা আসল নয়, তাই অর্ডার ডিফল্টে বন্ধ। ',
    h('label', {class: 'tg'}, h('input', {type: 'checkbox', checked: a.allow_demo, on: {change: async e => { await pmApi('settings', {allow_demo: e.target.checked}); renderPaperPage(); }}}), h('i', {}), ' প্র্যাকটিস মোড (ডেমো দামে ফিল, ট্রেডে demo চিহ্ন)')));
  const inp = (k, l, ph) => h('label', {class: 'f'}, l, h('input', {value: F_[k], placeholder: ph || '', inputmode: 'decimal', on: {input: e => { F_[k] = e.target.value; est(); }}}));
  const sel = (k, l, opts) => h('label', {class: 'f'}, l, h('select', {on: {change: e => { F_[k] = e.target.value; renderPaperPage(); }}}, opts.map(o => h('option', {value: o, selected: o === F_[k]}, o))));
  const est = () => { const px = +F_.price || (PM.q ? PM.q.ltp : 0), q = +F_.qty || 0, m = F_.product === 'MIS' ? 0.2 : 1; tgt.textContent = PM.q ? 'LTP ' + fmtP(PM.q.ltp) + ' · আনুমানিক মার্জিন ' + pmInr(px * q * m) + (F_.sl && PM.q ? ' · SL-এ ঝুঁকি ' + pmInr(Math.abs(PM.q.ltp - +F_.sl) * q) : '') : ''; };
  const ticket = h('div', {class: 'card tick2'}, h('div', {class: 'bs'}, ['BUY', 'SELL'].map(s => h('button', {class: (side === s ? 'on ' : '') + s.toLowerCase(), on: {click: () => { PM.side = s; renderPaperPage(); }}}, s))),
    h('label', {class: 'f'}, 'Symbol', h('select', {on: {change: e => { F_.sym = e.target.value; loadQ(); }}}, UNI_LIST().map(s => h('option', {value: s, selected: s === F_.sym}, s)))),
    h('div', {class: 'two'}, sel('product', 'Product', ['MIS', 'CNC']), sel('otype', 'Order type', ['MARKET', 'LIMIT', 'SL', 'SL-M'])),
    h('div', {class: 'two'}, inp('qty', 'পরিমাণ', '1'), F_.otype === 'LIMIT' || F_.otype === 'SL' ? inp('price', 'লিমিট দাম') : h('div', {})),
    F_.otype === 'SL' || F_.otype === 'SL-M' ? inp('trigger', 'ট্রিগার দাম') : null,
    h('div', {class: 'two'}, inp('sl', 'Stop-loss', 'ঐচ্ছিক'), inp('target', 'Target', 'ঐচ্ছিক')),
    h('div', {class: 'two'}, h('label', {class: 'f'}, 'ঝুঁকি % (সাইজিং)', h('input', {value: PM.risk, inputmode: 'decimal', on: {input: e => PM.risk = e.target.value}})),
      h('button', {class: 'btn ghost', on: {click: () => { const px = PM.q ? PM.q.ltp : 0, sl = +F_.sl; if (!px || !sl || px === sl) { toastMsg('আগে SL দিন'); return; } F_.qty = Math.max(1, Math.floor(a.capital * (+PM.risk || 1) / 100 / Math.abs(px - sl))); renderPaperPage(); }}}, 'পজিশন সাইজ হিসাব')),
    tgt, h('button', {class: 'btn p full ' + side.toLowerCase(), on: {click: async () => { try { await pmApi('order', Object.assign({side}, F_)); toastMsg(side + ' অর্ডার নেওয়া হয়েছে (সিমুলেটেড)'); renderPaperPage(); } catch (e) { toastMsg(String(e.message || e)); } }}}, side + ' ' + F_.sym + ' · সিমুলেটেড'));
  async function loadQ() { try { PM.q = await pmApi('quote', {sym: F_.sym}); } catch (e) { PM.q = null; } est(); }
  const pos = st.positions.length ? h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Symbol', 'Qty', 'Avg', 'LTP', 'P&L', 'SL / Tgt', ''].map(x => h('th', {}, x)))), h('tbody', {}, st.positions.map(p => h('tr', {}, h('td', {}, h('b', {}, p.sym), h('small', {}, p.product + (p.demo ? ' · DEMO' : ''))), h('td', {}, p.qty), h('td', {}, fmtP(p.avg)), h('td', {}, fmtP(p.ltp)), h('td', {class: pctCls(p.upnl)}, pmInr(p.upnl)),
    h('td', {}, h('input', {class: 'mini', value: p.sl || '', placeholder: 'SL', on: {change: e => { p.sl = e.target.value; pmApi('setrisk', {sym: p.sym, product: p.product, sl: p.sl, target: p.target}); }}}), h('input', {class: 'mini', value: p.target || '', placeholder: 'Tgt', on: {change: e => { p.target = e.target.value; pmApi('setrisk', {sym: p.sym, product: p.product, sl: p.sl, target: p.target}); }}})),
    h('td', {}, h('button', {class: 'btn ghost danger sm', on: {click: async () => { try { await pmApi('close', {sym: p.sym, product: p.product}); renderPaperPage(); } catch (e) { toastMsg(String(e.message || e)); } }}}, 'Close')))))))
    : emptyState('কোনো ওপেন পজিশন নেই', 'বাঁ দিকের টিকেট থেকে সিমুলেটেড অর্ডার দিন।');
  const od = st.orders.length ? h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Time', 'Order', 'Qty', 'Price', 'Status', ''].map(x => h('th', {}, x)))), h('tbody', {}, st.orders.slice(0, 20).map(o => h('tr', {}, h('td', {}, (o.ts || '').slice(5, 16)), h('td', {}, h('span', {class: 'sig ' + o.side.toLowerCase()}, o.side), ' ' + o.sym, h('small', {}, o.otype + ' · ' + o.product)), h('td', {}, o.qty), h('td', {}, fmtP(o.fill_price || o.price || o.trigger_p)), h('td', {}, h('span', {class: 'st-' + o.status.toLowerCase()}, o.status)),
    h('td', {}, o.status === 'OPEN' ? h('button', {class: 'btn ghost sm', on: {click: async () => { await pmApi('cancel', {id: o.id}); renderPaperPage(); }}}, 'Cancel') : '')))))) : emptyState('অর্ডার বুক ফাঁকা', '');
  body.append(h('div', {class: 'pmgrid'}, ticket, h('div', {}, h('div', {class: 'h2'}, 'Open positions'), pos, h('div', {class: 'h2'}, 'Order book'), od)),
    h('div', {class: 'h2'}, 'অ্যাকাউন্ট'), h('div', {class: 'frow'}, h('button', {class: 'btn ghost danger', on: {click: async () => { const c = prompt('ভার্চুয়াল মূলধন ₹ (রিসেটে সব পজিশন/ট্রেড মুছবে):', a.capital); if (c && +c > 0) { await pmApi('reset', {capital: +c}); renderPaperPage(); } }}}, 'Reset virtual account')));
  loadQ();
}
function pmHist(body, st) {
  if (!st.trades.length) return body.append(emptyState('এখনও কোনো ক্লোজড ট্রেড নেই', 'পজিশন ক্লোজ হলে এখানে আসবে।'));
  body.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['Exit', 'Symbol', 'Side', 'Qty', 'Entry', 'Exit', 'Net P&L', 'কারণ'].map(x => h('th', {}, x)))), h('tbody', {}, st.trades.map(t => h('tr', {}, h('td', {}, (t.exit_ts || '').slice(5, 16)), h('td', {}, h('b', {}, t.sym), t.demo ? h('small', {}, 'DEMO') : ''), h('td', {}, t.side), h('td', {}, t.qty), h('td', {}, fmtP(t.entry)), h('td', {}, fmtP(t.exit_p)), h('td', {class: pctCls(t.pnl)}, pmInr(t.pnl)), h('td', {}, t.reason)))))));
}
function pmJour(body, st) {
  if (!st.trades.length) return body.append(emptyState('জার্নালে লেখার মতো ট্রেড নেই', 'ট্রেড ক্লোজ হলে নোট, ট্যাগ ও রেটিং দিতে পারবেন।'));
  st.trades.slice(0, 30).forEach(t => { let note = t.note || '', tags = t.tags || '', rating = t.rating || 0;
    body.append(h('div', {class: 'card jr'}, h('div', {class: 'jh'}, h('b', {}, t.sym + ' ' + t.side), h('span', {class: pctCls(t.pnl)}, pmInr(t.pnl)), h('small', {}, (t.exit_ts || '').slice(0, 16))),
      h('textarea', {rows: 2, placeholder: 'কেন ঢুকলাম / কী শিখলাম…', on: {input: e => note = e.target.value}}, note), h('div', {class: 'frow'}, h('input', {value: tags, placeholder: 'ট্যাগ (কমা দিয়ে)', on: {input: e => tags = e.target.value}}),
        h('select', {on: {change: e => rating = +e.target.value}}, [0, 1, 2, 3, 4, 5].map(n => h('option', {value: n, selected: n === rating}, n ? '★'.repeat(n) : 'রেটিং'))), h('button', {class: 'btn sm', on: {click: async () => { await pmApi('journal', {id: t.id, note, tags, rating}); toastMsg('সেভ হয়েছে'); }}}, 'সেভ')))); });
}
function pmPerf(body, st) {
  const p = st.perf; if (!p.n) return body.append(emptyState('অ্যানালিটিক্সের জন্য ট্রেড দরকার', ''));
  const k = (l, v, c) => h('div', {class: 'kpi'}, h('small', {}, l), h('b', {class: c || ''}, v));
  const cv = h('canvas', {class: 'spark', style: 'height:140px'}); setTimeout(() => spark(cv, p.curve, '#2cf27c'), 30);
  const dn = st.exposure.length ? donut(st.exposure.map(x => ({v: x.value})), 150) : null;
  body.append(h('div', {class: 'kpirow'}, k('ট্রেড', p.n), k('Win %', p.win.toFixed(1) + '%'), k('Net', pmInr(p.net), pctCls(p.net)), k('PF', p.pf == null ? '—' : p.pf.toFixed(2)), k('Max DD', pmInr(p.maxdd), 'dn'), k('Best / Worst', pmInr(p.best) + ' / ' + pmInr(p.worst))),
    h('div', {class: 'pmgrid'}, h('div', {class: 'card', style: 'padding:10px'}, h('b', {}, 'Realized P&L কার্ভ'), cv),
      h('div', {class: 'card', style: 'padding:12px;display:flex;gap:12px;align-items:center'}, dn ? [dn.cv, h('div', {}, st.exposure.map((x, i) => h('div', {class: 'rowl'}, h('span', {style: 'color:' + dn.cols[i % 8]}, '● ' + x.name), h('span', {}, x.pct.toFixed(0) + '%'))))] : emptyState('Exposure নেই'))));
}
/* ---------- পেজ রেজিস্ট্রি + ট্যাব বদল ---------- */
const PAGES = [
  // id, নাম, গ্রুপ, আইকন, রেন্ডার-ফাংশন, Run-বার লুকাবে?
  ['home', 'Dashboard', 'Market', 'home', 'renderHome', 1],
  ['scan', 'Market Scanner', 'Market', 'scan', 'renderScanner', 1],
  ['stock', 'Stock Analysis', 'Market', 'stock', 'renderStock', 1],
  ['mchart', 'Advanced Charts', 'Market', 'chart', 'renderMChart', 1],
  ['intel', 'Market Intelligence', 'Market', 'globe', 'renderIntel', 1],
  ['sai', 'Screen AI', 'Market', 'ai', 'renderScreenAI', 1],
  ['fund', 'Fundamental Research', 'Market', 'fund', 'renderFund', 1],
  ['pf', 'Portfolio', 'Portfolio', 'wallet', 'renderPortAna', 1],
  ['pfa', 'Portfolio Analytics', 'Portfolio', 'analytics', 'renderPortfolioAnalytics', 1],
  ['build', 'Algo Builder', 'Strategy', 'build', null, 0],
  ['res', 'Backtest Results', 'Strategy', 'flask', null, 0],
  ['tune', 'Strategy Optimizer', 'Strategy', 'tune', null, 0],
  ['ai', 'AI Advisor', 'Strategy', 'bulb', 'renderAI', 1],
  ['paper', 'Paper Trading', 'Strategy', 'paper', 'renderPaperPage', 1],
  ['pre', 'Strategy Library', 'Strategy', 'library', null, 1],
  ['data', 'Data Manager', 'System', 'data', 'renderData', 1],
  ['alerts', 'Alerts Center', 'System', 'bell', 'renderAlerts', 1],
  ['profile', 'Profile', 'System', 'user', 'renderProfilePage', 1],
  ['settings', 'Settings', 'System', 'gear', 'renderSettings', 1],
];
let CUR_TAB = 'home';
const PGHEAD = {
  build: ['Algo Builder', 'স্ট্র্যাটেজির লজিক, এন্ট্রি/এক্সিট শর্ত, অপশন লেগ ও রিস্ক নিয়ম এক জায়গায় সাজান', 'build'],
  res: ['Backtest Results', 'ইকুইটি কার্ভ, ড্রডাউন, ট্রেড-বিশ্লেষণ ও স্ট্র্যাটেজি স্বাস্থ্য-পরীক্ষা', 'flask'],
  tune: ['Strategy Optimizer', 'প্যারামিটার সুইপ, স্ক্যাটার ও Walk-Forward — সেরা প্রোফাইল খুঁজুন', 'tune'],
  ai: ['AI Advisor', 'ট্রেন-ডেটায় নির্বাচন, টেস্ট-ডেটায় যাচাই — লিকেজ ছাড়া', 'bulb'],
  paper: ['Paper Trading', 'ভার্চুয়াল ট্রেডিং — আসল ব্রোকার-অর্ডার কখনও যায় না', 'paper'],
  pre: ['Strategy Library', 'আপনার সংরক্ষিত ও বিল্ট-ইন স্ট্র্যাটেজি', 'library'],
  data: ['Data Manager', 'ডেটাসেট, কভারেজ ও গুণমান', 'data'],
};
function pgHead(t) {
  const e = $('#pghead'), d = PGHEAD[t]; if (!e) return;
  if (!d) { e.hidden = true; return; }
  e.hidden = false; e.innerHTML = ''; e.append(h('span', {class: 'pgic', html: (typeof ic === 'function' ? ic(d[2]) : '')}), h('div', {}, h('h2', {}, d[0]), h('p', {}, d[1])));
}
function showTab(t) {
  const pg = PAGES.find(p => p[0] === t) || PAGES[0]; t = pg[0]; CUR_TAB = t;
  document.querySelectorAll('[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  PAGES.forEach(p => { const el = $('#t-' + p[0]); if (el) el.hidden = p[0] !== t; });
  { const bar = document.querySelector('.bar'); if (bar) bar.style.display = pg[5] ? 'none' : ''; }
  // চার্ট-স্ট্রিম/টাইমার থাকা পেজ ছাড়ার সময় খালি করা হয় (স্ট্রিম বন্ধ হয়)
  ['home', 'mchart', 'stock'].forEach(k => { if (k !== t) { const e = $('#t-' + k); if (e) e.innerHTML = ''; } });
  if (t === 'res') { drawEq(); setTimeout(() => (SCAT_REDRAW || (() => 0))(), 0); }
  if (t === 'paper') renderPaperPage();
  else if (pg[4] && typeof window[pg[4]] === 'function') window[pg[4]]();
  pgHead(t);
  shellClose();
  window.scrollTo(0, 0);
  try { location.hash = t; } catch (e) {}
}
$('#run').addEventListener('click', async () => {
  const res = await runJob({kind: 'run', settings: S}, 'ব্যাকটেস্ট');
  if (res) { LASTRUN = JSON.stringify(S); renderResults(res); showTab('res'); }
});
window.addEventListener('resize', () => { if (!$('#t-res').hidden) { drawEq(); if (SCAT_REDRAW) SCAT_REDRAW(); } });
/* ---------- গ্লোবাল শেল: সাইডবার, ড্রয়ার, নিচের নেভ, সার্চ, বেল, ফুলস্ক্রিন ---------- */
const BNAV = ['home', 'scan', 'sai', 'pf'];            // নিচের নেভ (মাঝে বুল = Screen AI); বাকিটা "Menu" ড্রয়ারে
function navBtn(p, cls) { const b = h('button', {'data-tab': p[0], class: cls || '', on: {click: () => showTab(p[0])}}); b.innerHTML = ic(p[3]) + '<span>' + p[1] + '</span>'; return b; }
function buildShell() {
  const side = $('#side'), dr = $('#drawer .dpn'); side.innerHTML = ''; dr.innerHTML = '';
  const groups = [...new Set(PAGES.map(p => p[2]))];
  const fill = box => groups.forEach(g => { box.append(h('div', {class: 'ngrp'}, g)); PAGES.filter(p => p[2] === g).forEach(p => box.append(navBtn(p, 'ni'))); });
  fill(side);
  side.append(h('div', {class: 'pro'}, h('b', {html: ic('shield') + ' Local Workspace'}), h('span', {}, 'সব ফিচার চালু · ডেটা আপনার ডিভাইসে'), h('button', {class: 'btn p', on: {click: () => showTab('profile')}}, 'Profile খুলুন')));
  dr.append(h('div', {class: 'dhead'}, h('b', {}, 'Green Bull'), h('button', {class: 'ibtn', id: 'dclose', html: ic('close')})));
  fill(dr);
  const bn = $('#bnav'); bn.innerHTML = '';
  const mk_ = id => navBtn(PAGES.find(p => p[0] === id));
  bn.append(mk_('home'), mk_('scan'));
  const bull = h('button', {'data-tab': 'sai', class: 'bull', 'aria-label': 'Screen AI', on: {click: () => showTab('sai')}}); bull.innerHTML = '<svg viewBox="0 0 64 64"><use href="#bull"/></svg>'; bn.append(bull);
  bn.append(mk_('pf'));
  const mb = h('button', {class: 'menu', on: {click: shellOpen}}); mb.innerHTML = ic('menu') + '<span>Menu</span>'; bn.append(mb);
  $('#menubtn').innerHTML = ic('menu'); $('#bellbtn').insertAdjacentHTML('afterbegin', ic('bell')); $('#fsbtn').innerHTML = ic('expand'); $('.gsi').innerHTML = ic('search');
  $('#menubtn').onclick = shellOpen; $('#drawer .dbg').onclick = shellClose; const dc = $('#dclose'); if (dc) dc.onclick = shellClose;
  $('#fsbtn').onclick = () => { try { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(); } catch (e) {} };
  $('#bellbtn').onclick = toggleBell;
  document.addEventListener('keydown', e => { if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || '')) { e.preventDefault(); $('#gs').focus(); } if (e.key === 'Escape') { shellClose(); $('#gsr').hidden = true; } });
  initSearch();
}
function shellOpen() { $('#drawer').hidden = false; }
function shellClose() { const d = $('#drawer'); if (d) d.hidden = true; const b = $('#bellpn'); if (b) b.hidden = true; }
/* সার্চ: পেজের নাম + ইউনিভার্সের স্টক */
function initSearch() {
  const gs = $('#gs'), box = $('#gsr');
  gs.addEventListener('input', async () => {
    const q = gs.value.trim().toLowerCase(); box.innerHTML = ''; if (!q) { box.hidden = true; return; }
    if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
    const pg = PAGES.filter(p => p[1].toLowerCase().includes(q)).slice(0, 4), st = (UNI_CACHE || []).filter(s => s.toLowerCase().includes(q)).slice(0, 6);
    pg.forEach(p => box.append(h('button', {on: {click: () => { showTab(p[0]); gs.value = ''; box.hidden = true; }}}, h('span', {html: ic(p[3])}), p[1], h('small', {}, 'পেজ'))));
    st.forEach(s => box.append(h('button', {on: {click: () => { openMChart(s); gs.value = ''; box.hidden = true; }}}, h('span', {html: ic('stock')}), s, h('small', {}, 'স্টক · চার্ট'))));
    if (!pg.length && !st.length) box.append(h('div', {class: 'note', style: 'padding:8px 12px'}, 'কিছু মেলেনি'));
    box.hidden = false;
  });
  document.addEventListener('click', e => { if (!e.target.closest('.gsearch')) box.hidden = true; if (!e.target.closest('#bellpn') && !e.target.closest('#bellbtn')) $('#bellpn').hidden = true; });
}
/* বেল: অ্যালার্ট ইভেন্ট (ব্যাকএন্ডে /api/alerts/events) */
async function pollBell() {
  try { const r = await api('/api/alerts/events?limit=8'); const c = $('#bellc'); if (!c) return; c.hidden = !r.unread; c.textContent = r.unread > 9 ? '9+' : r.unread; window.BELL = r.items || []; } catch (e) {}
}
function toggleBell() {
  const pn = $('#bellpn'); if (!pn.hidden) { pn.hidden = true; return; } pn.innerHTML = ''; pn.append(h('div', {class: 'bph'}, h('b', {}, 'নোটিফিকেশন'), h('button', {class: 'lnk', on: {click: () => showTab('alerts')}}, 'সব দেখুন →')));
  (window.BELL || []).forEach(e => pn.append(h('div', {class: 'bpi ' + (e.severity || 'info')}, h('i', {class: 'sdot ' + ({critical: 'r', warning: 'y'}[e.severity] || 'g')}), h('div', {}, h('b', {}, e.title), h('small', {}, e.body || ''), h('small', {}, (e.ts || '').replace('T', ' ').slice(0, 16))))));
  if (!(window.BELL || []).length) pn.append(h('div', {class: 'note', style: 'padding:12px'}, 'কোনো নোটিফিকেশন নেই।'));
  pn.hidden = false; api('/api/alerts/ack', {all: true}).then(pollBell);
}
/* ---------- লাইভ চার্ট (SSE + TradingView Lightweight Charts v4.2.3, CDN; ব্যর্থ হলে canvas ফলব্যাক) ---------- */
const LW_URLS = ['https://unpkg.com/lightweight-charts@4.2.3/dist/lightweight-charts.standalone.production.js',
                 'https://cdnjs.cloudflare.com/ajax/libs/lightweight-charts/4.2.3/lightweight-charts.standalone.production.js'];
let LW_P = null;
function loadLW() {
  if (window.LightweightCharts) return Promise.resolve(true);
  if (LW_P) return LW_P;
  LW_P = new Promise(res => {
    let i = 0;
    const next = () => { if (i >= LW_URLS.length) { res(false); return; }
      const sc = document.createElement('script'); sc.src = LW_URLS[i++]; sc.crossOrigin = 'anonymous';
      sc.onload = () => res(!!window.LightweightCharts); sc.onerror = () => { sc.remove(); next(); }; document.head.append(sc); };
    next(); setTimeout(() => res(!!window.LightweightCharts), 12000);
  });
  return LW_P;
}
function fmtP(x) { return x == null ? '—' : Number(x).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
/* অভিন্ন চার্ট-র‍্যাপার: LW বা canvas — দুটোর ইন্টারফেস একই */
const okNum = v => typeof v === 'number' && isFinite(v);
const okBar = b => b && okNum(b.time) && okNum(b.open) && okNum(b.high) && okNum(b.low) && okNum(b.close) && b.high >= b.low;
function makeChartWrap(el, lw) {
  const BARS = new Map(), IND = new Map(); let MK = [];
  const sorted = () => [...BARS.values()].sort((a, b) => a.time - b.time);
  if (lw) {
    const chart = LightweightCharts.createChart(el, {
      layout: {background: {type: 'solid', color: 'transparent'}, textColor: '#9fb7aa', fontSize: 11},
      grid: {vertLines: {color: 'rgba(46,226,125,0.06)'}, horzLines: {color: 'rgba(46,226,125,0.08)'}},
      crosshair: {mode: 1, vertLine: {color: '#2ee27d66', labelBackgroundColor: '#13a352'}, horzLine: {color: '#2ee27d66', labelBackgroundColor: '#13a352'}},
      rightPriceScale: {borderColor: '#1b2c23'}, timeScale: {borderColor: '#1b2c23', timeVisible: true, secondsVisible: false, rightOffset: 4},
      handleScroll: true, handleScale: true, width: el.clientWidth, height: el.clientHeight});
    const cs = chart.addCandlestickSeries({upColor: '#2ee27d', downColor: '#ff5a67', borderUpColor: '#2ee27d', borderDownColor: '#ff5a67', wickUpColor: '#2ee27d', wickDownColor: '#ff5a67'});
    const lines = new Map(); let last = 0;
    const ro = new ResizeObserver(() => { try { chart.applyOptions({width: el.clientWidth, height: el.clientHeight}); } catch (e) {} }); ro.observe(el);
    const line = (id, color) => { if (!lines.has(id)) lines.set(id, chart.addLineSeries({color, lineWidth: id.startsWith('st_') ? 2 : 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false})); return lines.get(id); };
    const api_ = {
      kind: 'lw',
      setData(bars) { BARS.clear(); bars.filter(okBar).forEach(b => BARS.set(b.time, b)); cs.setData(sorted()); last = bars.length ? bars[bars.length - 1].time : 0; chart.timeScale().fitContent(); },
      update(bars) { let dirty = false; bars.filter(okBar).forEach(b => { BARS.set(b.time, b); if (b.time >= last) { try { cs.update(b); last = b.time; } catch (e) { dirty = true; } } else dirty = true; });
        if (dirty) { cs.setData(sorted()); lines.forEach((s, id) => s.setData(indArr(id))); } },
      setInd(id, color, data) { IND.set(id, new Map(data.filter(d => okNum(d.value)).map(d => [d.time, d.value]))); line(id, color).setData(indArr(id)); },
      updInd(id, color, pts) { const m = IND.get(id) || new Map(); IND.set(id, m); const s = line(id, color); let dirty = false;
        pts.forEach(p => { if (!okNum(p.value)) m.delete(p.time); else m.set(p.time, p.value); try { s.update(p.value == null ? {time: p.time} : p); } catch (e) { dirty = true; } }); if (dirty) s.setData(indArr(id)); },
      setMarkers(mk) { MK = mk; cs.setMarkers([...mk].sort((a, b) => a.time - b.time)); },
      addMarkers(mk) { MK = MK.concat(mk); cs.setMarkers([...MK].sort((a, b) => a.time - b.time)); },
      probe() { const b = sorted(); if (!b.length) return true; const y = cs.priceToCoordinate(b[b.length - 1].close); return y != null && isFinite(y); },
      dump() { return {bars: sorted(), ind: new Map([...IND].map(([k, m]) => [k, [...m.entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value}))])), mk: MK}; },
      destroy() { try { ro.disconnect(); chart.remove(); } catch (e) {} }
    };
    const indArr = id => [...(IND.get(id) || new Map()).entries()].sort((a, b) => a[0] - b[0]).map(([time, value]) => ({time, value}));
    return api_;
  }
  /* canvas ফলব্যাক — CDN না এলেও চার্ট দেখায় */
  const cv = document.createElement('canvas'); el.append(cv); let view = 90, off = 0;
  const draw = () => {
    const dpr = window.devicePixelRatio || 1, W = el.clientWidth, H = el.clientHeight; cv.width = W * dpr; cv.height = H * dpr;
    const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H);
    const all = sorted(); if (!all.length) return;
    const end = all.length - off, bars = all.slice(Math.max(0, end - view), end), PW = 56, cw = (W - PW) / Math.max(bars.length, 1);
    let lo = Math.min(...bars.map(b => b.low)), hi = Math.max(...bars.map(b => b.high)); const pad = (hi - lo) * .06 || 1; lo -= pad; hi += pad;
    const y = v => 6 + (hi - v) / (hi - lo) * (H - 28), t0 = bars[0].time, idx = new Map(bars.map((b, i) => [b.time, i]));
    g.strokeStyle = 'rgba(46,226,125,.08)'; g.fillStyle = '#7f948a'; g.font = '10px sans-serif';
    for (let k = 0; k <= 5; k++) { const v = lo + (hi - lo) * k / 5, yy = y(v); g.beginPath(); g.moveTo(0, yy); g.lineTo(W - PW, yy); g.stroke(); g.fillText(v.toFixed(1), W - PW + 4, yy + 3); }
    bars.forEach((b, i) => { const x = i * cw + cw / 2, up = b.close >= b.open; g.strokeStyle = g.fillStyle = up ? '#2ee27d' : '#ff5a67';
      g.beginPath(); g.moveTo(x, y(b.high)); g.lineTo(x, y(b.low)); g.stroke(); const yo = y(b.open), yc = y(b.close); g.fillRect(x - cw * .35, Math.min(yo, yc), cw * .7, Math.max(1, Math.abs(yo - yc))); });
    IND.forEach((m, id) => { g.strokeStyle = id === 'st_up' ? '#2ee27d' : id === 'st_dn' ? '#ff5a67' : (LINE_COL[id] || '#f5c542'); g.beginPath(); let st = false;
      bars.forEach((b, i) => { const v = m.get(b.time); if (v == null) { st = false; return; } const x = i * cw + cw / 2; if (!st) { g.moveTo(x, y(v)); st = true; } else g.lineTo(x, y(v)); }); g.stroke(); });
    MK.forEach(m => { const i = idx.get(m.time); if (i == null) return; const x = i * cw + cw / 2, b = bars[i]; g.fillStyle = m.color;
      if (m.shape === 'arrowUp') { const yy = y(b.low) + 4; g.beginPath(); g.moveTo(x, yy); g.lineTo(x - 5, yy + 9); g.lineTo(x + 5, yy + 9); g.fill(); }
      else if (m.shape === 'arrowDown') { const yy = y(b.high) - 4; g.beginPath(); g.moveTo(x, yy); g.lineTo(x - 5, yy - 9); g.lineTo(x + 5, yy - 9); g.fill(); }
      else { g.beginPath(); g.arc(x, y((b.high + b.low) / 2), 3, 0, 7); g.fill(); } });
    g.fillStyle = '#7f948a'; const fm = t => { const d = new Date(t * 1000); return String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0'); };
    [0, .5, 1].forEach(f => { const b = bars[Math.min(bars.length - 1, Math.floor(f * (bars.length - 1)))]; g.fillText(fm(b.time), Math.max(0, f * (W - PW) - 12), H - 4); });
  };
  const LINE_COL = {}; let dr = 0; const sched = () => { cancelAnimationFrame(dr); dr = requestAnimationFrame(draw); };
  let px = null; cv.addEventListener('pointerdown', e => { px = e.clientX; }); cv.addEventListener('pointerup', () => { px = null; });
  cv.addEventListener('pointermove', e => { if (px == null) return; const dx = e.clientX - px; if (Math.abs(dx) > 6) { off = Math.max(0, off + (dx > 0 ? 1 : -1) * Math.ceil(Math.abs(dx) / 12)); px = e.clientX; sched(); } });
  cv.addEventListener('wheel', e => { e.preventDefault(); view = Math.max(20, Math.min(400, view + (e.deltaY > 0 ? 10 : -10))); sched(); }, {passive: false});
  const ro = new ResizeObserver(sched); ro.observe(el);
  return {kind: 'canvas',
    setData(bars) { BARS.clear(); bars.forEach(b => BARS.set(b.time, b)); sched(); }, update(bars) { bars.forEach(b => BARS.set(b.time, b)); sched(); },
    setInd(id, color, data) { LINE_COL[id] = color; IND.set(id, new Map(data.map(d => [d.time, d.value]))); sched(); },
    updInd(id, color, pts) { LINE_COL[id] = color; const m = IND.get(id) || new Map(); IND.set(id, m); pts.forEach(p => p.value == null ? m.delete(p.time) : m.set(p.time, p.value)); sched(); },
    setMarkers(mk) { MK = mk; sched(); }, addMarkers(mk) { MK = MK.concat(mk); sched(); }, destroy() { ro.disconnect(); cv.remove(); }};
}
function liveChartCard(o) {
  const bs = (META && META.info && META.info.base) || 5, tfs = [...new Set([1, 3, 5, 10, 15, 30, 60].filter(x => x % bs === 0).concat([bs, bs * 2]))].sort((a, b) => a - b);
  o = Object.assign({symbol: (META && META.info && META.info.inst) || 'BN', tf: tfs.find(x => x >= 5) || bs, feed: 'auto', days: 5, open: true}, o || {});
  const ST = {es: null, chart: null, hist: null, prevClose: null, gen: 0};
  const bSym = h('span', {class: 'lbadge'}, o.symbol), bTf = h('span', {class: 'lbadge'}, o.tf + 'm'), bFeed = h('span', {class: 'lbadge'}, '…');
  const ltp = h('span', {class: 'lltp'}, '—'), chg = h('span', {class: 'lchg'}, '');
  const sum = h('summary', {}, h('span', {}, '📈'), bSym, bTf, bFeed, h('span', {style: 'font-size:10px;color:var(--mut)'}, 'IST'), ltp, chg);
  const box = h('div', {class: 'lbox'}), stat = h('div', {class: 'lstat'}, '');
  const selS = h('select', {}, ['BN', 'N50', 'FIN', 'SEN'].map(x => h('option', {value: x, selected: x === o.symbol}, x)));
  const selT = h('select', {}, tfs.map(x => h('option', {value: x, selected: x === +o.tf}, x + ' মিনিট')));
  const selF = h('select', {}, [['auto', 'Auto'], ['upstox', 'Upstox লাইভ'], ['replay', 'রিপ্লে (ডেমো)'], ['db', 'শুধু ডেটাবেস']].map(([v, t]) => h('option', {value: v, selected: v === o.feed}, t)));
  const ovs = {ema20: ['EMA 20', true], ema50: ['EMA 50', true], st: ['Supertrend', true]};
  const ovc = Object.entries(ovs).map(([k, [t, on]]) => { const c = h('input', {type: 'checkbox', checked: on}); c.dataset.k = k; c.addEventListener('change', start); return h('label', {}, c, t); });
  const ctl = h('div', {class: 'lctl'}, selS, selT, selF, ovc, h('button', {class: 'btn s', on: {click: start}}, '↻'));
  const card = h('details', {class: 'lcard', open: o.open}, sum, h('div', {class: 'lbody'}, ctl, box, stat));
  const setStat = (t, on) => { stat.innerHTML = ''; stat.append(h('span', {class: 'lst-dot' + (on ? ' on' : '')}), t || ''); };
  const stop = () => { ST.gen++; if (ST.es) { ST.es.close(); ST.es = null; } };
  const showLtp = (v, pc) => { ltp.textContent = fmtP(v); if (pc && v != null) { const d = v - pc, p = d / pc * 100; chg.textContent = (d >= 0 ? '▲ ' : '▼ ') + Math.abs(d).toFixed(2) + ' (' + (d >= 0 ? '+' : '') + p.toFixed(2) + '%)'; chg.className = 'lchg ' + (d >= 0 ? 'up' : 'dn'); } };
  async function start() {
    stop(); const gen = ST.gen;
    if (ST.chart) { ST.chart.destroy(); ST.chart = null; } box.innerHTML = '';
    setStat('চার্ট লোড হচ্ছে…', false);
    const lw = await loadLW(); if (gen !== ST.gen || !card.isConnected) return;
    ST.chart = makeChartWrap(box, lw);
    let cfg = ''; try { cfg = (await api('/api/chart/cfg', {settings: S})).cfg; } catch (e) {}
    const ov = ['ema:20', 'ema:50', 'st:10:3'].filter((x, i) => ovc[i].querySelector('input').checked).join(',');
    const url = '/api/chart/stream?symbol=' + selS.value + '&tf=' + selT.value + '&feed=' + selF.value + '&days=' + o.days + '&ov=' + encodeURIComponent(ov) + (cfg ? '&cfg=' + cfg : '');
    bSym.textContent = selS.value; bTf.textContent = selT.value + 'm';
    const es = new EventSource(url); ST.es = es; const cols = {};
    es.addEventListener('history', e => { if (gen !== ST.gen) return; const d = JSON.parse(e.data); ST.prevClose = d.prev_close;
      bFeed.textContent = d.feed === 'upstox' ? '🟢 LIVE' : d.feed === 'replay' ? '▶ REPLAY' : '🗄 DB'; bTf.textContent = d.tf + 'm';
      ST.chart.setData(d.bars); d.ind.forEach(i => { cols[i.id] = i.color; ST.chart.setInd(i.id, i.color, i.data); }); showLtp(d.ltp, d.prev_close);
      if (ST.chart.kind === 'lw') setTimeout(() => { if (gen !== ST.gen || !ST.chart || ST.chart.kind !== 'lw') return; let ok = true; try { ok = ST.chart.probe(); } catch (e) { ok = false; }
        if (!ok) { const dm = ST.chart.dump(); ST.chart.destroy(); box.innerHTML = ''; ST.chart = makeChartWrap(box, false); ST.chart.setData(dm.bars); dm.ind.forEach((v, k) => ST.chart.setInd(k, cols[k] || '#2ee27d', v)); if (dm.mk.length) ST.chart.setMarkers(dm.mk); setStat('LW চার্ট আঁকতে পারেনি — ইন-বিল্ট চার্টে দেখানো হচ্ছে', true); } }, 700);
      setStat(d.note || (d.bars.length + ' বার · লাইভ আপডেট চলছে'), d.feed !== 'db'); if (!d.bars.length) setStat(d.note || 'কোনো ডেটা নেই', false); });
    es.addEventListener('bar', e => { if (gen !== ST.gen) return; const d = JSON.parse(e.data); ST.chart.update(d.bars); d.ind.forEach(i => { cols[i.id] = i.color; ST.chart.updInd(i.id, i.color, i.points); }); showLtp(d.ltp, d.prev_close || ST.prevClose); });
    es.addEventListener('signals', e => { if (gen !== ST.gen) return; const d = JSON.parse(e.data); d.append ? ST.chart.addMarkers(d.markers) : ST.chart.setMarkers(d.markers); });
    es.addEventListener('status', e => { if (gen !== ST.gen) return; setStat(JSON.parse(e.data).msg, true); });
    es.onerror = () => { if (gen === ST.gen) setStat('সংযোগ ছিন্ন — আবার চেষ্টা চলছে…', false); };
  }
  const watch = setInterval(() => { if (!card.isConnected) { stop(); if (ST.chart) { ST.chart.destroy(); ST.chart = null; } clearInterval(watch); } }, 3000);
  card.addEventListener('toggle', () => { if (card.open) start(); else stop(); });
  selS.addEventListener('change', start); selT.addEventListener('change', start); selF.addEventListener('change', start);
  card.start = start; card.stop = stop; if (o.open) setTimeout(start, 50);
  return card;
}
function chartCmd(text) {
  const m = String(text || '').trim().match(/^\/?(?:chart|চার্ট)\s*([A-Za-z0-9]+)?\s*(\d+)?\s*(?:m|মি)?/i); if (!m) return null;
  const sym = (m[1] || '').toUpperCase(), a = {BANKNIFTY: 'BN', NIFTY: 'N50', NIFTY50: 'N50', FINNIFTY: 'FIN', SENSEX: 'SEN'}[sym] || sym;
  return liveChartCard({symbol: ['BN', 'N50', 'FIN', 'SEN'].includes(a) ? a : undefined, tf: m[2] ? +m[2] : 5});
}


/* ---------- হোম / ড্যাশবোর্ড + টিকার ---------- */
async function loadTicker() {
  try { const r = await api('/api/ticker'); const box = $('#tick'); if (!box) return; box.innerHTML = '';
    let g = {}; try { const gr = await mk('global'); if (!gr.demo) gr.items.forEach(z => g[z.sym] = z); } catch (e) {}
    const gm = {N50: '^NSEI', BN: '^NSEBANK', SEN: '^BSESN'};
    (r.items || []).forEach(x => { const z = x.ltp == null ? g[gm[x.key || x.sym || '']] : null; if (z) { x.ltp = z.ltp; x.pct = z.pct; x.chg = z.ltp * z.pct / 100; x.src = 'web'; } });
    (r.items || []).forEach(x => box.append(h('div', {class: 'tk'}, h('small', {}, x.name),
      x.ltp == null ? h('b', {style: 'color:var(--mut)'}, '—') : h('b', {}, fmtP(x.ltp), h('i', {class: x.chg >= 0 ? 'up' : 'dn'}, (x.chg >= 0 ? '▲ ' : '▼ ') + (x.pct >= 0 ? '+' : '') + x.pct.toFixed(2) + '%'), h('u', {}, x.src === 'live' ? 'LIVE' : x.src === 'web' ? 'WEB' : 'DB')))));
  } catch (e) {}
}
function spark(cv, ys, col) {
  const W = cv.clientWidth || 300, H = cv.clientHeight || 92, dpr = window.devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.scale(dpr, dpr); g.clearRect(0, 0, W, H); if (!ys || ys.length < 2) return;
  const mn = Math.min(0, ...ys), mx = Math.max(0, ...ys), Y = v => 6 + (mx - v) / ((mx - mn) || 1) * (H - 12), X = i => i / (ys.length - 1) * (W - 2) + 1;
  const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, col + '66'); gr.addColorStop(1, col + '00');
  g.beginPath(); ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.lineTo(W, Y(0)); g.lineTo(0, Y(0)); g.closePath(); g.fillStyle = gr; g.fill();
  g.beginPath(); ys.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.strokeStyle = col; g.lineWidth = 2; g.shadowColor = col; g.shadowBlur = 8; g.stroke();
}
function renderHome() {
  const root = $('#t-home'); root.innerHTML = '';
  const A = LAST && LAST.stats && LAST.stats.all && LAST.stats.all.n ? LAST.stats.all : null;
  root.append(ptitle('Dashboard', 'বাজার, পোর্টফোলিও ও অ্যালগো — এক নজরে', h('button', {class: 'btn', on: {click: () => renderHome()}}, h('span', {html: ic('refresh')}), ' রিফ্রেশ')));
  const idx = h('div', {class: 'idx'}), g = h('div', {class: 'dgrid'}); root.append(idx, h('div', {style: 'height:12px'}), g);
  const cell = (cls, ...k) => { const d = h('div', {class: cls}, ...k); g.append(d); return d; }, skel = () => h('div', {class: 'skel', style: 'height:80px'});
  const sg = h('div', {class: 'sg c12', style: 'grid-column:1/-1'}); cell('c12', sg);
  const pv = {v: '—', sub: 'হোল্ডিং নেই', day: '—', dsub: ''};
  const kp = () => { sg.innerHTML = ''; sg.append(kpi('wallet', 'Portfolio Value', pv.v, pv.sub), kpi('pulse', 'আজকের P&L', pv.day, pv.dsub, 'p'), kpi('trophy', 'Win Rate (শেষ রান)', A ? A.win.toFixed(1) + '%' : '—', A ? A.n + ' ট্রেড' : 'Run দিলে দেখা যাবে', 'y'), kpi('shield', 'Max Drawdown', A ? A.dd_pct.toFixed(1) + '%' : '—', A ? inr(A.dd) : 'Run দিলে দেখা যাবে', 'r')); };
  kp();
  const chartC = cell('c8', h('div', {class: 'h2'}, 'লাইভ চার্ট'), liveChartCard({open: true}));
  const heat = cell('c4', h('div', {class: 'h2'}, 'মার্কেট হিটম্যাপ'), skel());
  const gain = cell('c4', h('div', {class: 'h2'}, 'Top Gainers'), skel()), lose = cell('c4', h('div', {class: 'h2'}, 'Top Losers'), skel());
  const perf = cell('c4', h('div', {class: 'h2'}, 'Strategy Performance'));
  const ai = h('div', {class: 'card aibox'}, h('div', {class: 'airow'}, h('div', {class: 'aiart'}), h('div', {class: 'aitx'}, h('div', {class: 'h2', style: 'margin:0 0 6px'}, 'Green Bull AI Assistant'), h('div', {class: 'skel'}))));
  cell('c8', ai); const aitx = ai.querySelector('.aitx');
  const side = cell('c4'); side.append(h('div', {class: 'h2'}, 'Quick Actions'), h('div', {class: 'qa'},
    h('button', {on: {click: () => showTab('scan')}}, h('span', {html: ic('scan', 22)}), 'Scan Market'), h('button', {on: {click: () => { showTab('build'); setTimeout(() => $('#run').click(), 80); }}}, h('span', {html: ic('bolt', 22)}), 'Run Backtest'),
    h('button', {on: {click: () => showTab('build')}}, h('span', {html: ic('build', 22)}), 'Create Strategy'), h('button', {on: {click: () => showTab('mchart')}}, h('span', {html: ic('chart', 22)}), 'Open Chart')));
  const vol = cell('c4', h('div', {class: 'h2'}, 'হাই-ভলিউম স্টক'), skel()), sig = cell('c4', h('div', {class: 'h2'}, 'সাম্প্রতিক সিগন্যাল'), skel()), wl = cell('c4', h('div', {class: 'h2'}, 'ওয়াচলিস্ট'), skel());
  const algo = cell('c4', h('div', {class: 'h2'}, 'অ্যালগো স্ট্যাটাস'), skel()), evs = cell('c4', h('div', {class: 'h2'}, 'অ্যালার্ট ও ইভেন্ট'), skel());
  const eq = h('canvas', {class: 'spark'}); perf.append(h('div', {class: 'card', style: 'padding:10px 12px'}, eq, h('div', {class: 'note', style: 'margin:4px 0 0'}, A ? 'শেষ রানের ইকুইটি কার্ভ · Sharpe ' + (LAST.an && LAST.an.sharpe != null ? Number(LAST.an.sharpe).toFixed(2) : '—') : 'এখনও কোনো রান নেই — Algo Builder-এ ▶ Run দিন।')));
  setTimeout(() => { if (LAST && LAST.equity) spark(eq, LAST.equity, '#39ff8a'); }, 30);
  const body = (el, ...k) => { while (el.children.length > 1) el.lastChild.remove(); el.append(...k); };
  const rows = (items, f) => h('div', {class: 'card list2', style: 'padding:6px 12px'}, items.length ? items.map(f) : emptyBox('grid', 'কিছু নেই'));
  mk('global').then(r => { const pick = ['^NSEI', '^BSESN', '^NSEBANK', '^INDIAVIX']; idx.innerHTML = '';
    pick.forEach(k => { const x = r.items.find(z => z.sym === k); if (!x) return; const cv = miniSpark(x.spark); cv.style.width = '100%'; idx.append(h('div', {class: 'card icard'}, h('small', {}, x.name), h('b', {}, x.ltp == null ? '—' : fmtP(x.ltp)), h('i', {class: pctCls(x.pct)}, pctTxt(x.pct)), cv)); }); }).catch(() => {});
  mk('scan', {}).then(r => {
    const d = demoBadge(r.demo, r.errors && r.errors[0]); if (d) root.querySelector('.ptitle h2').after(d);
    body(heat, h('div', {class: 'card', style: 'padding:10px'}, heatmap(r.sectors), h('div', {class: 'frow', style: 'margin-top:8px'}, h('span', {class: 'pill-s'}, h('i', {class: 'sdot g'}), r.breadth.adv + ' বাড়তি'), h('span', {class: 'pill-s'}, h('i', {class: 'sdot r'}), r.breadth.dec + ' কমতি'), h('span', {class: 'pill-s'}, r.breadth.buy + ' BUY / ' + r.breadth.sell + ' SELL'))));
    const gl_ = (x, c) => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {class: c}, pctTxt(x.pct)));
    body(gain, h('div', {class: 'card list2', style: 'padding:6px 12px'}, r.gainers.map(x => gl_(x, 'up')))); body(lose, h('div', {class: 'card list2', style: 'padding:6px 12px'}, r.losers.map(x => gl_(x, 'dn'))));
    const hv = r.rows.filter(x => x.vol_ratio).sort((a, b) => b.vol_ratio - a.vol_ratio).slice(0, 5);
    body(vol, rows(hv, x => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {}, h('small', {style: 'color:var(--mut)'}, (x.vol / 1e5).toFixed(1) + 'L '), h('b', {class: x.vol_ratio > 1.5 ? 'up' : ''}, x.vol_ratio.toFixed(1) + '×')))));
    const sg_ = r.rows.filter(x => x.signal === 'BUY' || x.signal === 'SELL').sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct)).slice(0, 6);
    body(sig, rows(sg_, x => h('div', {class: 'rowl', on: {click: () => openMChart(x.sym)}}, h('span', {}, x.sym), h('span', {}, sigPill(x.signal)))));
    aitx.append(h('ul', {}, r.insight.map(t => h('li', {}, t))), h('div', {class: 'frow', style: 'margin-top:10px'}, h('button', {class: 'btn p', on: {click: () => { SAI.mode = 'ask'; showTab('sai'); }}}, h('span', {html: ic('ai')}), ' Screen AI-তে জিজ্ঞেস করুন')), h('div', {class: 'note', style: 'margin:6px 0 0'}, 'গণনা-করা সূচক থেকে নিয়ম-ভিত্তিক সারাংশ; বিনিয়োগ পরামর্শ নয়।'));
    { const q = h('input', {placeholder: 'Ask anything about markets, strategies or analysis…'}), go = () => { if (q.value.trim()) { SAI.mode = 'ask'; SAI.log = SAI.log || []; showTab('sai'); setTimeout(() => { const i2 = $('#t-sai input[placeholder]'); if (i2) { i2.value = q.value; i2.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter'})); } }, 700); } };
      q.addEventListener('keydown', e => { if (e.key === 'Enter') go(); }); aitx.append(h('div', {class: 'aibar'}, q, h('button', {on: {click: go}, 'aria-label': 'Send'}, h('span', {html: ic('send') || '➤'})))); }
    ai.querySelector('.skel') && ai.querySelector('.skel').remove();
    api('/api/watchlist/list', {}).then(w => { const q = {}; r.rows.forEach(x => q[x.sym] = x); const syms = [...new Set((w.items || []).flatMap(l => l.symbols.map(s => (s.symbol || s).toUpperCase())))].slice(0, 8);
      body(wl, syms.length ? rows(syms, s => { const x = q[s]; return h('div', {class: 'rowl', on: {click: () => openMChart(s)}}, h('span', {}, s), x ? h('span', {}, h('small', {style: 'color:var(--mut)'}, fmtP(x.ltp) + ' '), h('b', {class: pctCls(x.pct)}, pctTxt(x.pct))) : h('small', {style: 'color:var(--mut)'}, 'ইউনিভার্সের বাইরে')); }) : h('div', {class: 'card'}, emptyBox('star', 'ওয়াচলিস্ট খালি', 'Settings/Profile → Portfolio ও Watchlist থেকে যোগ করুন।'))); }).catch(() => {});
  }).catch(e => { [heat, gain, lose, vol, sig].forEach(el => body(el, h('div', {class: 'card'}, emptyBox('warn', 'ডেটা আসেনি', String(e))))); });
  mk('portfolio').then(r => { if (r.empty) { kp(); return; } pv.v = inr(r.value); pv.sub = pctTxt(r.pnl_pct) + ' মোট' + (r.demo ? ' · DEMO' : ''); pv.day = inr(r.day); pv.dsub = r.demo ? 'DEMO ডেটা' : ''; kp(); }).catch(() => {});
  Promise.all([api('/api/vault/list', {}), api('/api/paper/status'), api('/api/alerts/events?limit=6'), api('/api/alerts/rules')]).then(([v, p, e, ar]) => {
    const live = p && p.status && p.status !== 'idle';
    body(algo, h('div', {class: 'card', style: 'padding:10px 12px'}, h('div', {class: 'kv'}, h('span', {}, 'পেপার/লাইভ সেশন'), h('span', {}, live ? badge(String(p.status).toUpperCase(), 'ok') : badge('নিষ্ক্রিয়', 'off')), h('span', {}, 'সংরক্ষিত স্ট্র্যাটেজি'), h('span', {}, (v.items || []).length), h('span', {}, 'অ্যালার্ট নিয়ম (সক্রিয়)'), h('span', {}, ar.items.filter(r => r.enabled).length)),
      (v.items || []).slice(0, 3).map(it => h('div', {class: 'rowl'}, h('span', {}, (it.pinned ? '★ ' : '') + it.name), h('small', {style: 'color:var(--mut)'}, it.folder)))));
    body(evs, h('div', {class: 'card', style: 'padding:4px 12px'}, e.items.length ? e.items.map(x => h('div', {class: 'ev'}, h('i', {class: 'sdot ' + ({critical: 'r', warning: 'y'}[x.severity] || 'g')}), h('div', {}, x.title.slice(0, 80), h('small', {}, tsFmt(x.ts))))) : emptyBox('bell', 'কোনো সাম্প্রতিক অ্যালার্ট নেই'), h('div', {class: 'note'}, 'অর্থনৈতিক ইভেন্ট ক্যালেন্ডারের কোনো ডেটা-উৎস নেই; এখানে শুধু আপনার অ্যালার্ট/অ্যালগো ইভেন্ট আসে।')));
  }).catch(() => {});
}
/* ---------- প্রোফাইল হাব ---------- */
let PROF = null, PD = null;
const BROKERS = {
  upstox: ['Upstox', [['client_id', 'Client ID'], ['api_key', 'API Key', 1], ['api_secret', 'API Secret', 1], ['access_token', 'Access Token (দৈনিক)', 1]]],
  flattrade: ['Flattrade', [['user_id', 'User ID'], ['api_key', 'API Key', 1], ['api_secret', 'API Secret', 1], ['token', 'Token', 1]]],
  kotak: ['Kotak Neo', [['consumer_key', 'Consumer Key', 1], ['mobile', 'Mobile'], ['ucc', 'UCC'], ['token', 'Token', 1]]],
  dhan: ['Dhan', [['client_id', 'Client ID'], ['access_token', 'Access Token', 1]]],
  zerodha: ['Zerodha', [['api_key', 'API Key', 1], ['api_secret', 'API Secret', 1], ['access_token', 'Access Token', 1]]],
  angel: ['Angel One', [['client_id', 'Client ID'], ['api_key', 'API Key', 1], ['totp_secret', 'TOTP Secret', 1], ['token', 'Token', 1]]]
};
async function loadProf() { try { PROF = await api('/api/profile/get'); } catch (e) { PROF = null; } renderAvatar(); return PROF; }
function statusItems() {
  const P = PROF && PROF.profile; if (!P) return [];
  const b = P.brokers.upstox || {}, a = P.alerts, l = P.llm;
  const tk = b.has_access_token ? (P.upstox_token_status === 'today' ? 'g' : 'y') : 'o';
  return [['Upstox', tk], ['Telegram', a.telegram.on && a.telegram.has_token && a.telegram.chat_id ? 'g' : 'o'],
    ['WhatsApp', a.whatsapp.on && a.whatsapp.has_apikey && a.whatsapp.phone ? 'g' : 'o'], ['AI Key', l.has_gemini_key || l.has_anthropic_key ? 'g' : 'o']];
}
function profStrip() {
  const d = h('div', {class: 'pstrip'});
  const fill = () => { d.innerHTML = ''; statusItems().forEach(([n, c]) => d.append(h('span', {class: 'it'}, h('span', {class: 'dot ' + (c === 'o' ? '' : c)}), n)));
    d.append(h('button', {class: 'btn s', on: {click: openProfile}}, '⚙ প্রোফাইল')); };
  fill(); if (!PROF) loadProf().then(fill);
  return d;
}
function renderAvatar() {
  const el = $('#avatar'); if (!el) return;
  const u = PROF && PROF.user, it = statusItems();
  el.querySelector('.av').textContent = ((u && u.name) || '?').trim().charAt(0).toUpperCase();
  el.querySelector('.nm').textContent = (u && u.name) || 'প্রোফাইল';
  el.querySelector('.dot').className = 'dot ' + (it.length ? (it[0][1] === 'g' ? 'g' : it[0][1] === 'y' ? 'y' : 'r') : '');
}
function pfield(obj, key, label, secret) {
  const inp = h('input', {type: secret ? 'password' : 'text', value: obj[key] == null ? '' : obj[key], autocomplete: 'off', placeholder: secret && obj['has_' + key] ? '(সেভ করা আছে — বদলাতে নতুনটা লিখুন)' : ''});
  inp.addEventListener('focus', () => { if (String(inp.value).includes('••••')) inp.select(); });
  inp.addEventListener('input', () => { obj[key] = inp.value; });
  const row = h('div', {class: 'row2'}, inp);
  if (secret) row.append(h('button', {class: 'btn s eye', type: 'button', on: {click: () => { inp.type = inp.type === 'password' ? 'text' : 'password'; }}}, '👁'));
  return F(label, row);
}
function pnum(obj, key, label) { const i = h('input', {type: 'number', step: 'any', value: obj[key]}); i.addEventListener('input', () => obj[key] = parseFloat(i.value) || 0); return F(label, i); }
function pchk(obj, key, label) { const i = h('input', {type: 'checkbox', checked: !!obj[key]}); i.addEventListener('change', () => obj[key] = i.checked); return h('label', {class: 'f', style: 'flex-direction:row;align-items:center;gap:8px'}, i, h('span', {}, label)); }
async function saveProf(quiet) {
  const P = PD.profile;
  const r = await api('/api/profile/save', {user: PD.user, prefs: P.prefs, brokers: P.brokers, alerts: P.alerts, llm: P.llm});
  if (r.error) { alert('সেভ ব্যর্থ: ' + r.error); return false; }
  PROF = r; PD = JSON.parse(JSON.stringify(r)); renderAvatar(); if (!quiet) toastMsg('✓ প্রোফাইল সেভ হয়েছে'); return true;
}
function toastMsg(t) { const d = h('div', {style: 'position:fixed;left:50%;bottom:80px;transform:translateX(-50%);background:#12301f;border:1px solid var(--ac);color:#d6f5a3;padding:8px 14px;border-radius:10px;z-index:1000;font-size:13px'}, t); document.body.append(d); setTimeout(() => d.remove(), 2200); }
async function openProfile() {
  await loadProf(); if (!PROF) { alert('প্রোফাইল ডেটা লোড হয়নি — সার্ভার চালু আছে তো?'); return; }
  PD = JSON.parse(JSON.stringify(PROF));
  let ov = $('#profOv'); if (ov) ov.remove();
  ov = h('div', {class: 'pov', id: 'profOv'}); document.body.append(ov);
  const close = () => { ov.remove(); renderAvatar(); const t = document.querySelector('nav button.on, nav button.active'); if (t) showTab(t.dataset.tab); };
  const draw = () => {
    ov.innerHTML = ''; const P = PD.profile, inn = h('div', {class: 'pin'}); ov.append(inn);
    const sw = h('select', {}); PROF.users.forEach(u => sw.append(h('option', {value: u.user_id, selected: u.user_id === PROF.active}, u.name + ' (' + u.user_id + ')')));
    sw.addEventListener('change', async () => { await api('/api/profile/switch', {user_id: sw.value}); await loadProf(); PD = JSON.parse(JSON.stringify(PROF)); draw(); });
    inn.append(h('div', {class: 'ptop'}, sw,
      h('button', {class: 'btn s', on: {click: async () => { const n = prompt('নতুন প্রোফাইলের নাম:'); if (!n) return; const r = await api('/api/profile/create', {name: n}); if (r.error) return alert(r.error); await loadProf(); PD = JSON.parse(JSON.stringify(PROF)); draw(); }}}, '＋ নতুন প্রোফাইল'),
      h('button', {class: 'btn s', on: {click: close}}, '✕')));
    const sec = (title, open, ...k) => { const d = h('details', {class: 'card', open}, h('summary', {}, title), h('div', {class: 'pb'}, ...k)); return d; };
    // ১) ইউজার ও ডিফল্ট
    inn.append(sec('👤 ইউজার ও ডিফল্ট', true, pfield(PD.user, 'name', 'নাম'), pfield(PD.user, 'phone', 'ফোন'), pfield(PD.user, 'email', 'ইমেইল'),
      pnum(P.prefs, 'default_capital', 'ডিফল্ট ক্যাপিটাল ₹'), pnum(P.prefs, 'default_lots', 'ডিফল্ট লট'), pnum(P.prefs, 'daily_kill_switch', '⛔ দৈনিক Kill-Switch লস ₹ (0 = বন্ধ)'),
      pnum(P.prefs, 'feed_fail_stop', 'ফিড টানা ব্যর্থ হলে বন্ধ (বার)'), pnum(P.prefs, 'default_brokerage', 'ডিফল্ট ব্রোকারেজ ₹/অর্ডার'), pnum(P.prefs, 'default_slip', 'ডিফল্ট স্লিপেজ (পয়েন্ট)'), pnum(P.prefs, 'default_charges_pct', 'ডিফল্ট চার্জ %')));
    // ২) ব্রোকার হাব
    const bsel = h('select', {}); Object.keys(BROKERS).forEach(k => bsel.append(h('option', {value: k, selected: P.brokers.active === k}, BROKERS[k][0] + (k === 'upstox' ? '' : ' (শুধু সংরক্ষণ)'))));
    bsel.addEventListener('change', () => P.brokers.active = bsel.value);
    const st = {today: '🟢 আজকের টোকেন', old: '🟡 পুরনো টোকেন — আজ নতুন দিন', missing: '🔴 টোকেন নেই'}[PD.profile.upstox_token_status];
    const bo = h('div', {class: 'note', style: 'margin:0'}, '');
    const bcards = Object.keys(BROKERS).map(k => { const [nm, fl] = BROKERS[k]; const b = P.brokers[k];
      return h('details', {class: 'card', open: k === 'upstox'}, h('summary', {}, nm + (k === 'upstox' ? '  —  ' + st : '') + (b.updated_at ? '' : '')), h('div', {class: 'pb'}, fl.map(f => pfield(b, f[0], f[1], f[2])),
        b.updated_at ? h('div', {class: 'guide'}, 'টোকেন সর্বশেষ বদল: ' + b.updated_at.replace('T', ' ')) : null)); });
    inn.append(sec('🏦 ব্রোকার হাব', false, F('সক্রিয় ব্রোকার (লাইভ ফিড)', bsel), bcards,
      h('button', {class: 'btn s', on: {click: async () => { if (!await saveProf(true)) return; bo.textContent = 'টেস্ট চলছে…'; try { const r = await api('/api/profile/test-broker', {inst: (META.info.inst || 'N50')}); bo.innerHTML = (r.checks || []).map(c => (c.ok ? '✅ ' : '❌ ') + c.name + ' — ' + String(c.detail).replace(/</g, '&lt;')).join('<br>'); } catch (e) { bo.textContent = String(e); } }}}, '🔌 ব্রোকার টেস্ট'), bo,
      h('div', {class: 'guide'}, 'Upstox টোকেন সেভ করলে আপনার upstox_token.txt-ও আপডেট হয়, তাই downloader.py/options.py আগের মতোই চলে।')));
    // ৩) অ্যালার্ট
    const A = P.alerts, ao = h('div', {class: 'note', style: 'margin:0'});
    const tst = ch => h('button', {class: 'btn s', on: {click: async () => { if (!await saveProf(true)) return; ao.textContent = 'পাঠানো হচ্ছে…'; const r = await api('/api/profile/test-alert', {channel: ch}); ao.textContent = r.msg || r.error || ''; }}}, '📨 ' + ch + ' টেস্ট');
    const EV = {entry_exit: 'এন্ট্রি / এক্সিট', partial: 'আংশিক বুকিং', kill_switch: '⛔ Kill-Switch', feed_error: '⚠️ ফিড ত্রুটি', eod_summary: '📊 দিনশেষ সারাংশ'};
    inn.append(sec('🔔 অ্যালার্ট সেন্টার', false,
      h('b', {}, 'Telegram'), pchk(A.telegram, 'on', 'চালু'), pfield(A.telegram, 'token', 'Bot Token', 1), pfield(A.telegram, 'chat_id', 'Chat ID'), tst('telegram'),
      h('div', {class: 'guide'}, '১) Telegram-এ @BotFather → /newbot → Token কপি। ২) নিজের বটকে একটা মেসেজ দিন। ৩) @userinfobot থেকে Chat ID নিন।'),
      h('b', {}, 'WhatsApp (CallMeBot)'), pchk(A.whatsapp, 'on', 'চালু'), pfield(A.whatsapp, 'phone', 'ফোন (+91…)'), pfield(A.whatsapp, 'apikey', 'CallMeBot API Key', 1), tst('whatsapp'),
      h('div', {class: 'guide'}, 'CallMeBot-এর নম্বরে WhatsApp-এ "I allow callmebot to send me messages" পাঠালে API Key উত্তরে আসে।'),
      h('b', {}, 'কোন ঘটনায় অ্যালার্ট'), Object.keys(EV).map(k => pchk(A.events, k, EV[k])), ao));
    // ৪) AI
    const L = P.llm, ps = h('select', {}); [['auto', 'Auto (Key দেখে)'], ['gemini', 'Gemini'], ['anthropic', 'Anthropic']].forEach(([v, t]) => ps.append(h('option', {value: v, selected: L.provider === v}, t)));
    ps.addEventListener('change', () => L.provider = ps.value);
    inn.append(sec('🤖 AI / LLM', false, F('প্রোভাইডার', ps), pfield(L, 'gemini_key', 'Gemini API Key (AIza…)', 1), pfield(L, 'anthropic_key', 'Anthropic API Key (sk-ant-…)', 1), pfield(L, 'model', 'মডেল (ফাঁকা = ডিফল্ট)'),
      h('div', {class: 'guide'}, 'Key এখানে একবার দিলেই AI ট্যাবে আর দিতে হবে না। LLM শুধু আইডিয়া → Case ও ব্যাখ্যা দেয়; গণিত করে আমাদের ইঞ্জিন।')));
    // ৪.৫) পোর্টফোলিও ও ওয়াচলিস্ট
    const hl = h('div', {class: 'guide'}, 'লোড হচ্ছে…'), wl = h('div', {class: 'guide'}, 'লোড হচ্ছে…');
    const HF = {symbol: '', qty: '', avg_price: '', target: '', sl: '', thesis: ''};
    const refreshPW = async () => {
      const hr = await api('/api/portfolio/list', {}), wr = await api('/api/watchlist/list', {});
      hl.innerHTML = ''; (hr.items || []).forEach(x => { const inv = x.qty * x.avg_price;
        hl.append(h('div', {class: 'row2', style: 'justify-content:space-between;border-bottom:1px solid var(--line);padding:4px 0'}, h('span', {}, h('b', {}, x.symbol), ' · ' + x.qty + ' × ₹' + x.avg_price + (x.target ? ' · 🎯' + x.target : '') + (x.sl ? ' · 🛑' + x.sl : '') + '  (₹' + Math.round(inv).toLocaleString('en-IN') + ')'),
          h('button', {class: 'btn d s', on: {click: async () => { if (!confirm(x.symbol + ' মুছবেন?')) return; await api('/api/portfolio/delete', {holding_id: x.holding_id}); refreshPW(); }}}, '✕'))); });
      if (!(hr.items || []).length) hl.textContent = 'কোনো হোল্ডিং নেই।';
      wl.innerHTML = ''; (wr.items || []).forEach(x => wl.append(h('div', {class: 'row2', style: 'justify-content:space-between;border-bottom:1px solid var(--line);padding:4px 0'},
        h('span', {}, h('b', {}, x.name), ' · ' + x.symbols.map(q => q.symbol || q).join(', ')),
        h('button', {class: 'btn d s', on: {click: async () => { if (!confirm(x.name + ' মুছবেন?')) return; await api('/api/watchlist/delete', {list_id: x.list_id}); refreshPW(); }}}, '✕'))));
      if (!(wr.items || []).length) wl.textContent = 'কোনো ওয়াচলিস্ট নেই।';
    };
    const hf = {}; ['symbol:সিম্বল (যেমন TCS)', 'qty:পরিমাণ', 'avg_price:গড় দাম ₹', 'target:টার্গেট ₹', 'sl:স্টপলস ₹'].forEach(kv => { const [k, l] = kv.split(':'); hf[k] = h('input', {type: k === 'symbol' ? 'text' : 'number', step: 'any', placeholder: l, style: 'flex:1 1 90px;min-width:80px'}); });
    const wn = h('input', {type: 'text', placeholder: 'ওয়াচলিস্টের নাম'}), ws = h('textarea', {rows: 2, placeholder: 'সিম্বল, কমা দিয়ে: TCS, INFY, RELIANCE'});
    inn.append(sec('📂 পোর্টফোলিও ও ওয়াচলিস্ট', false, h('b', {}, 'হোল্ডিং'), hl,
      h('div', {class: 'row2', style: 'flex-wrap:wrap'}, Object.values(hf)),
      h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/portfolio/save', Object.fromEntries(Object.entries(hf).map(([k, e]) => [k, e.value]))); if (r.error) return alert(r.error); Object.values(hf).forEach(e => e.value = ''); refreshPW(); }}}, '＋ হোল্ডিং যোগ'),
      h('b', {}, 'ওয়াচলিস্ট'), wl, wn, ws,
      h('button', {class: 'btn s', on: {click: async () => { const r = await api('/api/watchlist/save', {name: wn.value, symbols: ws.value}); if (r.error) return alert(r.error); wn.value = ws.value = ''; refreshPW(); }}}, '＋ ওয়াচলিস্ট সেভ')));
    refreshPW();
    // ৫) ব্যাকআপ
    const dbi = PD.db, inc = h('input', {type: 'checkbox'}), ro = h('div', {class: 'note', style: 'margin:0'});
    const fi = h('input', {type: 'file', accept: '.json', style: 'display:none'});
    fi.addEventListener('change', async () => { const f = fi.files[0]; if (!f) return; try { const b = JSON.parse(await f.text()); const r = await api('/api/profile/restore', {bundle: b, mode: 'merge'}); ro.textContent = r.error ? '⚠ ' + r.error : '✓ ইমপোর্ট: ' + JSON.stringify(r.imported); await loadProf(); } catch (e) { ro.textContent = '⚠ ' + e.message; } });
    inn.append(sec('💾 ডেটা ও ব্যাকআপ', false,
      h('div', {class: 'guide'}, 'ইঞ্জিন: ' + dbi.engine + ' · স্কিমা v' + dbi.schema_ver + '\nফাইল: ' + dbi.path + '\nস্ট্র্যাটেজি ' + dbi.counts.strategies + ' · ট্র্যাশ ' + dbi.counts.trash + ' · হোল্ডিং ' + dbi.counts.holdings + ' · ওয়াচলিস্ট ' + dbi.counts.watchlists + ' · সেশন ' + dbi.counts.sessions, ),
      h('label', {class: 'f', style: 'flex-direction:row;align-items:center;gap:8px'}, inc, h('span', {}, 'ব্যাকআপে API Key/Token রাখুন (ফাইলটা তখন গোপন রাখতে হবে)')),
      h('button', {class: 'btn s', on: {click: async () => { const r = await fetch('/api/profile/backup?include_secrets=' + (inc.checked ? 1 : 0)); const b = await r.blob(); const a = h('a', {href: URL.createObjectURL(b), download: 'greenbull_backup_' + new Date().toISOString().slice(0, 10) + '.json'}); document.body.append(a); a.click(); a.remove(); }}}, '⬇ ব্যাকআপ ডাউনলোড'),
      h('button', {class: 'btn s', on: {click: () => fi.click()}}, '⬆ ব্যাকআপ থেকে রিস্টোর (মার্জ)'), fi, ro));
    ov.append(h('div', {class: 'psave'}, h('button', {class: 'btn g', on: {click: () => saveProf(false)}}, '💾 প্রোফাইল সেভ করুন')));
  };
  draw();
}
$('#avatar').addEventListener('click', openProfile);

/* ---------- Alerts Center ---------- */
const AL = {tab: 'active', rules: null, ev: null, kind: '', draft: null, meta: null};
const AL_DESC = (r) => { const c = r.cond || {}; const m = {price: () => 'দাম ' + (c.op || '>') + ' ' + c.value, rsi: () => 'RSI(' + (c.n || 14) + ') ' + (c.op || '>') + ' ' + c.value, ema_cross: () => 'EMA' + (c.fast || 20) + '/' + (c.slow || 50) + (c.dir === 'down' ? ' নিচে-ক্রস' : ' উপরে-ক্রস'),
  macd: () => 'MACD ' + (c.dir === 'bear' ? 'বেয়ারিশ' : 'বুলিশ') + ' ক্রস', breakout: () => (c.lookback || 20) + '-দিনের ' + (c.dir === 'down' ? 'লো ব্রেকডাউন' : 'হাই ব্রেকআউট'), volume: () => 'ভলিউম > ' + (c.mult || 2) + '× গড়',
  portfolio: () => 'পোর্টফোলিও ' + (c.metric === 'day_pct' ? 'আজকের %' : 'P&L %') + ' ' + (c.op || '<') + ' ' + c.value, sl_target: () => 'হোল্ডিংয়ের SL / টার্গেট ছোঁয়া'}; return (m[r.kind] || (() => r.kind))(); };
const AL_STATUS = {watching: ['পর্যবেক্ষণে', 'ok'], paused_demo: ['DEMO ডেটা — পজ', 'warn'], error: ['মূল্যায়ন সম্ভব নয়', 'bad'], new: ['নতুন — অপেক্ষা', 'info']};
async function alLoad() { const [r, e] = await Promise.all([api('/api/alerts/rules'), api('/api/alerts/events?limit=300')]); AL.rules = r.items; AL.meta = r; AL.ev = e; }
async function renderAlerts() {
  const root = $('#t-alerts'); root.innerHTML = '';
  const body = h('div', {}); root.append(body);
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const draw = async (reload) => {
    if (reload || !AL.rules) { try { await alLoad(); } catch (e) { body.innerHTML = ''; body.append(emptyBox('warn', 'অ্যালার্ট স্টোর লোড হয়নি', String(e))); return; } }
    const R = AL.rules, E = AL.ev.items, fired = E.filter(x => x.rule_id), demo = R.some(r => r.status === 'paused_demo');
    body.innerHTML = '';
    body.append(ptitle('Alerts Center', 'নিয়ম-ভিত্তিক অ্যালার্ট · দৈনিক ডেটায় মূল্যায়ন · প্রতি ২ মিনিটে', h('button', {class: 'btn p', on: {click: () => { AL.tab = 'new'; AL.draft = null; draw(); }}}, h('span', {html: ic('plus')}), ' নতুন অ্যালার্ট'),
      h('button', {class: 'btn', on: {click: async () => { await api('/api/alerts/run', {}); draw(true); }}}, h('span', {html: ic('refresh')}), ' এখনই চেক')));
    body.append(h('div', {class: 'sg'}, kpi('bell', 'সক্রিয় নিয়ম', R.filter(r => r.enabled).length + ' / ' + R.length), kpi('bolt', 'ট্রিগার হয়েছে', fired.length + ' বার', fired[0] ? tsFmt(fired[0].ts) : 'এখনও নয়', 'p'),
      kpi('warn', 'অপঠিত', AL.ev.unread, '', 'y'), kpi('plug', 'ডেটা উৎস', AL.meta.source.pref.toUpperCase(), AL.meta.last_run ? 'শেষ চেক ' + tsFmt(AL.meta.last_run) : 'চেক হয়নি', 'b')));
    if (demo) body.append(h('div', {class: 'card', style: 'padding:10px 14px;border-color:#f4c03e66;margin-bottom:12px'}, h('span', {html: ic('warn')}), ' বাজার-ডেটার আসল উৎস পাওয়া যাচ্ছে না (DEMO ডেটা)। নকল দামে ভুল অ্যালার্ট এড়াতে এই নিয়মগুলো পজ আছে — ইন্টারনেট/Yahoo চালু হলে নিজে থেকে সক্রিয় হবে।'));
    body.append(tabs([['active', 'সক্রিয় (' + R.length + ')'], ['trig', 'ট্রিগার্ড (' + fired.length + ')'], ['new', 'অ্যালার্ট বিল্ডার'], ['hist', 'ইতিহাস (' + E.length + ')'], ['pref', 'নোটিফিকেশন']], AL.tab, k => { AL.tab = k; draw(); }));
    const box = h('div', {}); body.append(box);
    if (AL.tab === 'active') {
      if (!R.length) box.append(emptyBox('bell', 'কোনো অ্যালার্ট নিয়ম নেই', '"নতুন অ্যালার্ট" দিয়ে দাম, RSI, EMA/MACD ক্রস, ব্রেকআউট, ভলিউম স্পাইক, পোর্টফোলিও বা SL/টার্গেট নিয়ম বানান।'));
      else box.append(h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['নিয়ম', 'শর্ত', 'TF', 'তীব্রতা', 'অবস্থা', 'শেষ ট্রিগার', ''].map(x => h('th', {}, x)))),
        h('tbody', {}, R.map(r => { const st = AL_STATUS[r.status] || AL_STATUS.new; return h('tr', {}, h('td', {}, h('b', {}, r.name || AL.meta.kinds[r.kind]), h('small', {}, (r.symbol || 'পোর্টফোলিও') + ' · ' + AL.meta.kinds[r.kind])), h('td', {}, AL_DESC(r)), h('td', {}, r.tf === 'W' ? 'সাপ্তাহিক' : 'দৈনিক'),
          h('td', {}, sevBadge(r.severity)), h('td', {}, r.enabled ? badge(st[0], st[1]) : badge('বন্ধ', 'off'), r.once ? h('small', {}, 'একবারই') : null, r.notify ? h('small', {}, 'Telegram/WhatsApp ✓') : null), h('td', {}, tsFmt(r.last_fired) || '—'),
          h('td', {style: 'white-space:nowrap'}, toggle(!!r.enabled, async v => { await api('/api/alerts/toggle', {id: r.id, enabled: v}); draw(true); }), ' ', h('button', {class: 'ibtn', title: 'সম্পাদনা', html: ic('gear'), on: {click: () => { AL.draft = JSON.parse(JSON.stringify(r)); AL.tab = 'new'; draw(); }}}), ' ',
            h('button', {class: 'ibtn', title: 'মুছুন', html: ic('trash'), on: {click: async () => { if (confirm('মুছবেন?')) { await api('/api/alerts/delete', {id: r.id}); draw(true); } }}}))); })))));
    }
    if (AL.tab === 'trig') box.append(evTable(fired));
    if (AL.tab === 'hist') {
      const ks = ['', ...Object.keys(AL.meta.kinds)];
      box.append(h('div', {class: 'frow'}, selOpt(ks.map(k => [k, k ? AL.meta.kinds[k] : 'সব ধরন']), AL.kind, v => { AL.kind = v; draw(); }), h('button', {class: 'btn danger', on: {click: async () => { if (confirm('সব ইতিহাস মুছবেন?')) { await api('/api/alerts/clear', {}); draw(true); } }}}, 'ইতিহাস মুছুন')), evTable(E.filter(x => !AL.kind || x.kind === AL.kind)));
    }
    if (AL.tab === 'new') box.append(alBuilder(draw));
    if (AL.tab === 'pref') {
      await loadProf(); const A = PROF && PROF.profile.alerts;
      box.append(h('div', {class: 'grid2'}, panel('চ্যানেল', h('div', {class: 'kv'}, h('span', {}, 'Telegram'), h('span', {}, A && A.telegram.on && A.telegram.has_token ? badge('সংযুক্ত', 'ok') : badge('বন্ধ', 'off')), h('span', {}, 'WhatsApp'), h('span', {}, A && A.whatsapp.on && A.whatsapp.has_apikey ? badge('সংযুক্ত', 'ok') : badge('বন্ধ', 'off')), h('span', {}, 'অ্যাপ-ভেতরে (বেল)'), h('span', {}, badge('সবসময় চালু', 'ok'))),
        h('div', {style: 'margin-top:12px'}, h('button', {class: 'btn', on: {click: () => { SET.sec = 'notif'; showTab('settings'); }}}, 'Settings → Notifications'))),
        panel('মূল্যায়ক', h('div', {class: 'kv'}, h('span', {}, 'শেষ চেক'), h('span', {}, tsFmt(AL.meta.last_run) || '—'), h('span', {}, 'ডেটা উৎস'), h('span', {}, AL.meta.source.pref), h('span', {}, 'শেষ ত্রুটি'), h('span', {}, AL.meta.last_err || 'নেই')),
          h('div', {class: 'note'}, 'অ্যালার্ট শুধু বন্ধ-দামের (দৈনিক/সাপ্তাহিক) ডেটায় চলে — ইন্ট্রাডে টিক-ভিত্তিক নয়। শর্ত false→true হওয়ার মুহূর্তে একবার ফায়ার করে।'))));
    }
  };
  draw(true);
}
function evTable(items) {
  if (!items.length) return emptyBox('bell', 'কিছু নেই', 'ট্রিগার হলে এখানে সময়সহ দেখা যাবে।');
  return h('div', {class: 'card tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['সময়', 'ধরন', 'তীব্রতা', 'বিবরণ'].map(x => h('th', {}, x)))), h('tbody', {}, items.map(e => h('tr', {}, h('td', {}, tsFmt(e.ts)), h('td', {}, AL.meta.kinds[e.kind] || e.kind), h('td', {}, sevBadge(e.severity)), h('td', {style: 'white-space:normal'}, h('b', {}, e.title), e.body ? h('small', {}, e.body) : null))))));
}
function alBuilder(redraw) {
  const d = AL.draft = AL.draft || {kind: 'price', symbol: 'RELIANCE', tf: 'D', cond: {op: '>', value: ''}, severity: 'info', enabled: 1, notify: 0, once: 0, name: ''};
  const form = h('div', {class: 'card', style: 'padding:14px'}), set = (o, k, v) => { o[k] = v; };
  const defs = {price: {op: '>', value: ''}, rsi: {op: '>', value: 70, n: 14}, ema_cross: {fast: 20, slow: 50, dir: 'up'}, macd: {dir: 'bull'}, breakout: {lookback: 20, dir: 'up'}, volume: {mult: 2}, portfolio: {metric: 'pnl_pct', op: '<', value: -5}, sl_target: {}};
  const num = (o, k) => h('input', {type: 'number', step: 'any', value: o[k] == null ? '' : o[k], on: {input: e => o[k] = e.target.value === '' ? '' : +e.target.value}});
  const paint = () => {
    form.innerHTML = ''; const c = d.cond, k = d.kind, g = h('div', {class: 'grid3'});
    g.append(fld('ধরন', selOpt(Object.keys(defs).map(x => [x, AL.meta.kinds[x]]), k, v => { d.kind = v; d.cond = JSON.parse(JSON.stringify(defs[v])); paint(); })));
    if (k !== 'portfolio') g.append(fld(k === 'sl_target' ? 'সিম্বল (ফাঁকা = সব হোল্ডিং)' : 'স্টক', selOpt((k === 'sl_target' ? [''] : []).concat(UNI_CACHE || ['RELIANCE']), d.symbol, v => d.symbol = v)));
    if (!['portfolio', 'sl_target'].includes(k)) g.append(fld('টাইমফ্রেম', selOpt([['D', 'দৈনিক'], ['W', 'সাপ্তাহিক']], d.tf, v => d.tf = v)));
    const ops = [['>', '> বড়'], ['<', '< ছোট']];
    if (k === 'price') g.append(fld('শর্ত', selOpt(ops, c.op, v => c.op = v)), fld('দাম ₹', num(c, 'value')));
    if (k === 'rsi') g.append(fld('শর্ত', selOpt(ops, c.op, v => c.op = v)), fld('RSI মান', num(c, 'value')), fld('পিরিয়ড', num(c, 'n')));
    if (k === 'ema_cross') g.append(fld('দ্রুত EMA', num(c, 'fast')), fld('ধীর EMA', num(c, 'slow')), fld('দিক', selOpt([['up', 'উপরে-ক্রস (বুলিশ)'], ['down', 'নিচে-ক্রস (বেয়ারিশ)']], c.dir, v => c.dir = v)));
    if (k === 'macd') g.append(fld('দিক', selOpt([['bull', 'বুলিশ ক্রস'], ['bear', 'বেয়ারিশ ক্রস']], c.dir, v => c.dir = v)));
    if (k === 'breakout') g.append(fld('লুকব্যাক (বার)', num(c, 'lookback')), fld('দিক', selOpt([['up', 'ব্রেকআউট (হাই ভাঙা)'], ['down', 'ব্রেকডাউন (লো ভাঙা)']], c.dir, v => c.dir = v)));
    if (k === 'volume') g.append(fld('গড়ের কত গুণ', num(c, 'mult')));
    if (k === 'portfolio') g.append(fld('মেট্রিক', selOpt([['pnl_pct', 'মোট P&L %'], ['day_pct', 'আজকের পরিবর্তন %']], c.metric, v => c.metric = v)), fld('শর্ত', selOpt(ops, c.op, v => c.op = v)), fld('মান %', num(c, 'value')));
    if (k === 'sl_target') g.append(h('div', {class: 'note'}, 'Portfolio-তে যে হোল্ডিংয়ে SL বা টার্গেট দেওয়া আছে, দাম সেটা ছুঁলে ট্রিগার হবে।'));
    form.append(g, h('div', {class: 'grid3', style: 'margin-top:10px'}, fld('নাম (ঐচ্ছিক)', h('input', {value: d.name || '', on: {input: e => d.name = e.target.value}})), fld('তীব্রতা', selOpt([['info', 'Info'], ['warning', 'Warning'], ['critical', 'Critical']], d.severity, v => d.severity = v))),
      h('div', {class: 'frow', style: 'margin-top:10px'}, h('label', {class: 'pill-s'}, toggle(!!d.notify, v => d.notify = v ? 1 : 0), ' Telegram/WhatsApp-এও পাঠান'), h('label', {class: 'pill-s'}, toggle(!!d.once, v => d.once = v ? 1 : 0), ' একবার ট্রিগার হলে বন্ধ')),
      h('div', {class: 'frow', style: 'margin-top:12px'}, h('button', {class: 'btn p', on: {click: async () => { const r = await api('/api/alerts/save', d); if (r.error) return alert(r.error); AL.draft = null; AL.tab = 'active'; toastMsg('অ্যালার্ট সেভ হয়েছে'); redraw(true); }}}, 'সেভ করুন'), h('button', {class: 'btn ghost', on: {click: () => { AL.draft = null; AL.tab = 'active'; redraw(); }}}, 'বাতিল')));
  };
  paint(); return form;
}
/* ---------- Settings (প্রোফাইল-API + লোকাল UI পছন্দ) ---------- */
const SET = {sec: 'general'};
const LPK = 'gb_ui_prefs';
const LP = (() => { let o = {}; try { o = JSON.parse(localStorage.getItem(LPK)) || {}; } catch (e) {} return Object.assign({lang: 'bn', market: 'NSE', tf: 'D', theme: 'emerald', density: 'cozy', ind: {ema20: true, ema50: true, rsi: true, macd: true}, order: {type: 'MARKET', product: 'MIS', slippage: 0.5}, risk: {max_loss_pct: 2, max_pos_pct: 20, rr_min: 1.5}}, o); })();
function lpSave() { try { localStorage.setItem(LPK, JSON.stringify(LP)); } catch (e) {} applyLP(); }
function applyLP() { document.documentElement.dataset.theme = LP.theme; document.documentElement.dataset.density = LP.density; MC.lang = LP.lang; }
applyLP();
const SET_SECS = [['general', 'General', 'gear'], ['appear', 'Theme & Language', 'sun'], ['market', 'Market & Chart', 'chart'], ['trade', 'Trading & Risk', 'scale'], ['notif', 'Notifications', 'bell'], ['broker', 'Broker', 'building'], ['api', 'API & AI', 'ai'], ['dsrc', 'Data Source', 'data'], ['sec', 'Privacy & Security', 'lock'], ['backup', 'Backup & Export', 'save'], ['about', 'About', 'bulb']];
async function renderSettings() {
  await loadProf(); const root = $('#t-settings'); root.innerHTML = '';
  if (!PROF) { root.append(emptyBox('warn', 'প্রোফাইল-ডেটা লোড হয়নি', 'সার্ভার চালু আছে কি?')); return; }
  PD = JSON.parse(JSON.stringify(PROF)); const P = PD.profile;
  const side = h('div', {class: 'setnav'}), pane = h('div', {class: 'setpane'});
  SET_SECS.forEach(([k, l, i]) => { const b = h('button', {class: 'ni' + (SET.sec === k ? ' on' : ''), on: {click: () => { SET.sec = k; renderSettings(); }}}); b.innerHTML = ic(i) + '<span>' + l + '</span>'; side.append(b); });
  const save = h('button', {class: 'btn p', on: {click: () => saveProf(false)}}, h('span', {html: ic('save')}), ' সেভ করুন');
  const lpRow = (label, el, hint) => h('div', {class: 'srow'}, h('div', {}, h('b', {}, label), hint ? h('small', {}, hint) : null), el);
  const S_ = SET.sec; pane.append(ptitle(SET_SECS.find(x => x[0] === S_)[1], null, ['trade', 'notif', 'broker', 'api', 'general'].includes(S_) ? save : null));
  if (S_ === 'general') pane.append(panel('প্রোফাইল-ভিত্তিক ডিফল্ট', h('div', {class: 'grid2'}, pfield(PD.user, 'name', 'নাম'), pfield(PD.user, 'email', 'ইমেইল'), pfield(PD.user, 'phone', 'ফোন'), pnum(P.prefs, 'default_capital', 'ডিফল্ট ক্যাপিটাল ₹'), pnum(P.prefs, 'default_lots', 'ডিফল্ট লট'))));
  if (S_ === 'appear') pane.append(panel('ভাষা', lpRow('চার্ট-ডায়াগনসিস ও AI উত্তরের ভাষা', selOpt([['bn', 'বাংলা'], ['en', 'English'], ['hi', 'हिन्दी']], LP.lang, v => { LP.lang = v; lpSave(); }), 'ইন্টারফেসের লেবেল এখন বাংলা/English মিশ্র; পুরো UI অনুবাদ এখনও হয়নি।')),
    panel('থিম ও ঘনত্ব', lpRow('অ্যাকসেন্ট', selOpt([['emerald', 'Emerald (ডিফল্ট)'], ['cyan', 'Cyan'], ['amber', 'Amber']], LP.theme, v => { LP.theme = v; lpSave(); })), lpRow('ঘনত্ব', selOpt([['cozy', 'আরামদায়ক'], ['compact', 'কমপ্যাক্ট (বেশি ডেটা)']], LP.density, v => { LP.density = v; lpSave(); }))));
  if (S_ === 'market') pane.append(panel('ডিফল্ট', lpRow('মার্কেট', selOpt(['NSE', 'BSE'], LP.market, v => { LP.market = v; lpSave(); })), lpRow('টাইমফ্রেম', selOpt([['D', 'দৈনিক'], ['W', 'সাপ্তাহিক']], LP.tf, v => { LP.tf = v; lpSave(); }))),
    panel('Advanced Charts-এ ডিফল্ট ইন্ডিকেটর', ...[['ema20', 'EMA 20'], ['ema50', 'EMA 50'], ['sma50', 'SMA 50'], ['bb', 'Bollinger'], ['rsi', 'RSI'], ['macd', 'MACD'], ['adx', 'ADX']].map(([k, l]) => lpRow(l, toggle(!!LP.ind[k], v => { LP.ind[k] = v; Object.assign(MC.on, LP.ind); lpSave(); })))));
  if (S_ === 'trade') pane.append(panel('পেপার/লাইভ ডিফল্ট (প্রোফাইলে সেভ হয়)', h('div', {class: 'grid2'}, pnum(P.prefs, 'default_brokerage', 'ব্রোকারেজ ₹/অর্ডার'), pnum(P.prefs, 'default_slip', 'স্লিপেজ'), pnum(P.prefs, 'default_charges_pct', 'চার্জ %'), pnum(P.prefs, 'daily_kill_switch', 'দৈনিক Kill-Switch ₹ (0 = বন্ধ)'), pnum(P.prefs, 'feed_fail_stop', 'ফিড টানা ব্যর্থ হলে বন্ধ (বার)'))),
    panel('অর্ডার-প্যানেল ডিফল্ট (Paper Trading UI)', lpRow('অর্ডার টাইপ', selOpt(['MARKET', 'LIMIT', 'SL', 'SL-M'], LP.order.type, v => { LP.order.type = v; lpSave(); })), lpRow('প্রোডাক্ট', selOpt(['MIS', 'CNC', 'NRML'], LP.order.product, v => { LP.order.product = v; lpSave(); }))),
    panel('রিস্ক-নিয়ম (পজিশন-সাইজ ক্যালকুলেটরে)', lpRow('প্রতি ট্রেডে সর্বোচ্চ ঝুঁকি % (ক্যাপিটালের)', h('input', {type: 'number', step: '0.1', value: LP.risk.max_loss_pct, on: {change: e => { LP.risk.max_loss_pct = +e.target.value; lpSave(); }}})), lpRow('এক স্টকে সর্বোচ্চ % ', h('input', {type: 'number', value: LP.risk.max_pos_pct, on: {change: e => { LP.risk.max_pos_pct = +e.target.value; lpSave(); }}})), lpRow('ন্যূনতম RR', h('input', {type: 'number', step: '0.1', value: LP.risk.rr_min, on: {change: e => { LP.risk.rr_min = +e.target.value; lpSave(); }}}))));
  if (S_ === 'notif') { const A = P.alerts, ao = h('div', {class: 'note'}); const tst = ch => h('button', {class: 'btn', on: {click: async () => { if (!await saveProf(true)) return; ao.textContent = 'পাঠানো হচ্ছে…'; const r = await api('/api/profile/test-alert', {channel: ch}); ao.textContent = r.ok ? 'পাঠানো হয়েছে ✓' : 'ব্যর্থ: ' + (r.error || ''); }}}, 'টেস্ট পাঠান');
    const EV = {entry_exit: 'এন্ট্রি / এক্সিট', partial: 'আংশিক বুকিং', kill_switch: 'Kill-Switch', feed_error: 'ফিড ত্রুটি', eod_summary: 'দিনশেষ সারাংশ', alert_rule: 'Alerts Center-এর নিয়ম'};
    pane.append(panel('Telegram', pchk(A.telegram, 'on', 'চালু'), pfield(A.telegram, 'token', 'Bot Token', 1), pfield(A.telegram, 'chat_id', 'Chat ID'), tst('telegram')), panel('WhatsApp (CallMeBot)', pchk(A.whatsapp, 'on', 'চালু'), pfield(A.whatsapp, 'phone', 'ফোন (+91…)'), pfield(A.whatsapp, 'apikey', 'API Key', 1), tst('whatsapp')),
      panel('কোন ঘটনায় বার্তা', ...Object.keys(EV).map(k => pchk(A.events, k, EV[k])), ao)); }
  if (S_ === 'broker') { const st = {today: ['আজকের টোকেন', 'ok'], old: ['পুরনো টোকেন', 'warn'], missing: ['টোকেন নেই', 'bad']}[P.upstox_token_status] || ['—', 'off'], bo = h('div', {class: 'note'});
    pane.append(panel('সক্রিয় ব্রোকার (লাইভ ফিড)', fld('ব্রোকার', selOpt(Object.keys(BROKERS).map(k => [k, BROKERS[k][0] + (k === 'upstox' ? '' : ' (শুধু সংরক্ষণ)')]), P.brokers.active, v => P.brokers.active = v)), h('div', {class: 'frow'}, 'Upstox: ', badge(st[0], st[1]), h('button', {class: 'btn', on: {click: async () => { if (!await saveProf(true)) return; bo.textContent = 'টেস্ট চলছে…'; try { const r = await api('/api/profile/test-broker', {}); bo.textContent = JSON.stringify(r).slice(0, 300); } catch (e) { bo.textContent = String(e); } }}}, 'সংযোগ টেস্ট')), bo,
      h('div', {class: 'note'}, 'এই অ্যাপ ব্রোকারে আসল অর্ডার পাঠায় না। ব্রোকার-কী শুধু লাইভ ডেটা/পেপার ট্রেডিংয়ের জন্য এনক্রিপ্টেড সংরক্ষিত।')),
      ...Object.keys(BROKERS).map(k => { const [nm, fl] = BROKERS[k], b = P.brokers[k]; return h('details', {class: 'card', open: k === P.brokers.active}, h('summary', {style: 'padding:10px 14px'}, nm), h('div', {style: 'padding:0 14px 12px'}, fl.map(f => pfield(b, f[0], f[1], f[2])))); })); }
  if (S_ === 'api') { const L = P.llm; pane.append(panel('AI / LLM কী', fld('প্রোভাইডার', selOpt([['auto', 'Auto'], ['gemini', 'Gemini'], ['anthropic', 'Anthropic']], L.provider, v => L.provider = v)), pfield(L, 'gemini_key', 'Gemini API Key', 1), pfield(L, 'anthropic_key', 'Anthropic API Key', 1), pfield(L, 'model', 'মডেল (ঐচ্ছিক)'), h('div', {class: 'note'}, 'কী সার্ভারে এনক্রিপ্টেড থাকে; ব্রাউজারে কখনো প্লেইন দেখানো হয় না।'))); }
  if (S_ === 'dsrc') { const box = h('div', {}); pane.append(panel('বাজার-ডেটা উৎস (Scanner, Charts, Intel, Alerts)', box)); api('/api/mkt/source', {}).then(r => { box.append(fld('পছন্দের উৎস', selOpt(r.sources.map(s => [s, s === 'yahoo' ? 'Yahoo Finance (ইন্টারনেট)' : s === 'demo' ? 'DEMO (নকল, শুধু পরীক্ষা)' : s]), r.pref, async v => { await api('/api/mkt/source', {pref: v}); renderSettings(); })), h('div', {class: 'note'}, 'Yahoo ব্যর্থ হলে সিস্টেম স্বয়ংক্রিয়ভাবে DEMO-তে নামে এবং প্রতিটি পেজে "DEMO ডেটা" ব্যাজ দেখায়। শেষ ত্রুটি: ' + (Object.values(r.last_errors)[0] || 'নেই'))); }); }
  if (S_ === 'sec') pane.append(panel('এনক্রিপশন ও অ্যাক্সেস', h('div', {class: 'kv'}, h('span', {}, 'কী/টোকেন সংরক্ষণ'), h('span', {}, badge('AES-স্টাইল স্ট্রিম + HMAC', 'ok')), h('span', {}, 'ডাটাবেস ফাইল'), h('span', {}, badge('chmod 600', 'ok')), h('span', {}, 'সার্ভার বাইন্ড'), h('span', {}, location.hostname), h('span', {}, 'টু-ফ্যাক্টর (2FA)'), h('span', {}, badge('সমর্থিত নয়', 'off'))),
    h('div', {class: 'note'}, 'অ্যাপটি আপনার ডিভাইসে লোকাল চলে (127.0.0.1); লগইন-সিস্টেম নেই, তাই 2FA প্রযোজ্য নয়। হোস্ট বদলে নেটওয়ার্কে খুললে নিজে প্রক্সি/পাসওয়ার্ড বসান। মাস্টার-কী: GB_MASTER_KEY বা app_data/.master.key — এটা ব্যাকআপে রাখুন।')));
  if (S_ === 'backup') { const inc = h('input', {type: 'checkbox'}), fi = h('input', {type: 'file', accept: '.json', style: 'display:none'}), ro = h('div', {class: 'note'});
    fi.addEventListener('change', async () => { const f = fi.files[0]; if (!f) return; try { const r = await api('/api/profile/restore', {bundle: JSON.parse(await f.text()), mode: 'merge'}); ro.textContent = JSON.stringify(r).slice(0, 300); } catch (e) { ro.textContent = 'ব্যর্থ: ' + e; } });
    pane.append(panel('প্রোফাইল ব্যাকআপ / রিস্টোর', h('label', {class: 'pill-s'}, inc, ' API Key/Token সহ (ফাইল গোপন রাখুন)'), h('div', {class: 'frow', style: 'margin-top:10px'}, h('button', {class: 'btn', on: {click: async () => { const r = await fetch('/api/profile/backup?include_secrets=' + (inc.checked ? 1 : 0)); const bl = await r.blob(); const a = h('a', {href: URL.createObjectURL(bl), download: 'greenbull_backup.json'}); document.body.append(a); a.click(); a.remove(); }}}, h('span', {html: ic('download')}), ' ব্যাকআপ নামান'), h('button', {class: 'btn', on: {click: () => fi.click()}}, h('span', {html: ic('upload')}), ' রিস্টোর (মার্জ)'), fi), ro),
      panel('UI সেটিংস এক্সপোর্ট', h('button', {class: 'btn', on: {click: () => { const a = h('a', {href: URL.createObjectURL(new Blob([JSON.stringify(LP, null, 2)], {type: 'application/json'})), download: 'greenbull_ui_settings.json'}); document.body.append(a); a.click(); a.remove(); }}}, 'ui-settings.json'))); }
  if (S_ === 'about') pane.append(panel('Green Bull — The Quant Analysis Lab', h('div', {class: 'kv'}, h('span', {}, 'ডেটা-ইঞ্জিন'), h('span', {}, PD.db.engine), h('span', {}, 'স্কিমা'), h('span', {}, 'v' + PD.db.schema_ver), h('span', {}, 'ডেটা ফাইল'), h('span', {style: 'word-break:break-all'}, PD.db.path), h('span', {}, 'স্ট্র্যাটেজি / হোল্ডিং'), h('span', {}, PD.db.counts.strategies + ' / ' + PD.db.counts.holdings)), h('div', {class: 'note'}, 'আসল ব্রোকার-অর্ডার এই অ্যাপে তৈরি করা হয়নি। পেপার ট্রেডিং সম্পূর্ণ সিমুলেটেড।')));
  root.append(h('div', {class: 'setwrap'}, side, pane));
}
/* ---------- Profile পেজ ---------- */
async function renderProfilePage() {
  await loadProf(); const root = $('#t-profile'); root.innerHTML = '';
  if (!PROF) { root.append(emptyBox('warn', 'প্রোফাইল লোড হয়নি')); return; }
  const U = PROF.user || {}, P = PROF.profile, C = PROF.db.counts, ev = await api('/api/alerts/events?limit=8').catch(() => ({items: []})), rl = await api('/api/alerts/rules').catch(() => ({items: []}));
  const name = U.name || 'Local Trader', tk = {today: ['আজকের টোকেন ✓', 'ok'], old: ['পুরনো টোকেন', 'warn'], missing: ['টোকেন নেই', 'bad']}[P.upstox_token_status] || ['—', 'off'];
  root.append(ptitle('Profile', 'অ্যাকাউন্ট, ব্যবহার ও সংযোগের সারসংক্ষেপ', h('button', {class: 'btn', on: {click: () => { SET.sec = 'general'; showTab('settings'); }}}, h('span', {html: ic('gear')}), ' Settings')));
  root.append(h('div', {class: 'card prof-hero'}, h('div', {class: 'bigav'}, name.trim().charAt(0).toUpperCase()), h('div', {class: 'ph'}, h('h3', {}, name), h('div', {class: 'frow', style: 'margin:4px 0'}, badge('LOCAL ACCOUNT', 'ok'), badge('SELF-HOSTED', 'info'), badge(P.upstox_token_status === 'today' ? 'Upstox সংযুক্ত' : 'Upstox অসংযুক্ত', P.upstox_token_status === 'today' ? 'ok' : 'off')),
    h('small', {}, [U.email, U.phone].filter(Boolean).join(' · ') || 'ইমেইল/ফোন দেওয়া নেই — Settings থেকে যোগ করুন'))));
  root.append(h('div', {class: 'sg'}, kpi('library', 'স্ট্র্যাটেজি', C.strategies, 'ট্র্যাশে ' + C.trash), kpi('wallet', 'হোল্ডিং', C.holdings, C.watchlists + ' ওয়াচলিস্ট', 'p'), kpi('paper', 'পেপার সেশন', C.sessions, '', 'y'), kpi('bell', 'অ্যালার্ট নিয়ম', rl.items.length, rl.items.filter(r => r.enabled).length + ' সক্রিয়', 'b')));
  const brk = Object.keys(BROKERS).map(k => { const b = P.brokers[k], f = BROKERS[k][1], have = f.filter(x => x[2] && b['has_' + x[0]]).length, tot = f.filter(x => x[2]).length; return h('tr', {}, h('td', {}, h('b', {}, BROKERS[k][0]), P.brokers.active === k ? h('small', {}, 'সক্রিয় ফিড') : null), h('td', {}, have ? badge(have + '/' + tot + ' কী সংরক্ষিত', k === 'upstox' ? tk[1] : 'info') : badge('খালি', 'off')), h('td', {}, b.updated_at ? tsFmt(b.updated_at) : '—')); });
  root.append(h('div', {class: 'grid2'},
    panel('সংযুক্ত ব্রোকার ও API', h('div', {class: 'tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['ব্রোকার', 'অবস্থা', 'শেষ বদল'].map(x => h('th', {}, x)))), h('tbody', {}, brk))), h('div', {class: 'kv', style: 'margin-top:10px'}, h('span', {}, 'Gemini'), h('span', {}, P.llm.has_gemini_key ? badge('Key আছে', 'ok') : badge('নেই', 'off')), h('span', {}, 'Anthropic'), h('span', {}, P.llm.has_anthropic_key ? badge('Key আছে', 'ok') : badge('নেই', 'off')), h('span', {}, 'Telegram'), h('span', {}, P.alerts.telegram.on && P.alerts.telegram.has_token ? badge('সংযুক্ত', 'ok') : badge('বন্ধ', 'off')), h('span', {}, 'WhatsApp'), h('span', {}, P.alerts.whatsapp.on && P.alerts.whatsapp.has_apikey ? badge('সংযুক্ত', 'ok') : badge('বন্ধ', 'off'))), h('div', {class: 'note'}, 'কী কখনো প্লেইন টেক্সটে দেখানো হয় না — শুধু আছে/নেই।')),
    panel('ট্রেডিং পছন্দ', h('div', {class: 'kv'}, h('span', {}, 'ডিফল্ট ক্যাপিটাল'), h('span', {}, inr(P.prefs.default_capital)), h('span', {}, 'ডিফল্ট লট'), h('span', {}, P.prefs.default_lots), h('span', {}, 'দৈনিক Kill-Switch'), h('span', {}, P.prefs.daily_kill_switch ? inr(P.prefs.daily_kill_switch) : 'বন্ধ'), h('span', {}, 'ডিফল্ট মার্কেট'), h('span', {}, LP.market), h('span', {}, 'ডিফল্ট টাইমফ্রেম'), h('span', {}, LP.tf === 'W' ? 'সাপ্তাহিক' : 'দৈনিক'), h('span', {}, 'ভাষা'), h('span', {}, {bn: 'বাংলা', en: 'English', hi: 'हिन्दी'}[LP.lang]))),
    panel('সাবস্ক্রিপশন', h('div', {class: 'kv'}, h('span', {}, 'প্ল্যান'), h('span', {}, 'লোকাল (বিনামূল্যে)'), h('span', {}, 'বিলিং'), h('span', {}, 'নেই'), h('span', {}, 'সীমা'), h('span', {}, 'নেই')), h('div', {class: 'note'}, 'এটি আপনার নিজের ডিভাইসে চলা সফটওয়্যার — কোনো পেইড মেম্বারশিপ সিস্টেম এতে নেই, তাই নকল "Pro" দাবি দেখানো হয়নি।')),
    panel('নিরাপত্তা', h('div', {class: 'kv'}, h('span', {}, 'কী এনক্রিপশন'), h('span', {}, badge('চালু', 'ok')), h('span', {}, 'DB ফাইল অনুমতি'), h('span', {}, badge('600', 'ok')), h('span', {}, 'লগইন'), h('span', {}, badge('লোকাল — নেই', 'off')), h('span', {}, '2FA'), h('span', {}, badge('প্রযোজ্য নয়', 'off'))), h('div', {class: 'frow', style: 'margin-top:8px'}, h('button', {class: 'btn', on: {click: () => { SET.sec = 'sec'; showTab('settings'); }}}, 'বিস্তারিত'))),
    panel('প্রোফাইল বদল', ...(PROF.users || []).map(u => h('div', {class: 'rowl'}, h('span', {}, u.name + ' ', h('small', {style: 'color:var(--mut)'}, '(' + u.user_id + ')')), u.user_id === PROF.active ? badge('সক্রিয়', 'ok') : h('button', {class: 'btn', on: {click: async () => { await api('/api/profile/switch', {user_id: u.user_id}); renderProfilePage(); loadProf(); }}}, 'বদলান'))),
      h('div', {class: 'frow', style: 'margin-top:8px'}, h('button', {class: 'btn', on: {click: async () => { const n = prompt('নতুন প্রোফাইলের নাম:'); if (!n) return; const r = await api('/api/profile/create', {name: n}); if (r.error) return alert(r.error); renderProfilePage(); }}}, h('span', {html: ic('plus')}), ' নতুন প্রোফাইল'))),
    panel('সাম্প্রতিক কার্যকলাপ', ev.items.length ? ev.items.map(e => h('div', {class: 'rowl'}, h('span', {}, h('i', {class: 'sdot ' + ({critical: 'r', warning: 'y'}[e.severity] || 'g')}), e.title.slice(0, 60)), h('small', {style: 'color:var(--mut)'}, tsFmt(e.ts)))) : emptyBox('clock', 'কোনো কার্যকলাপ নেই', 'লগইন/সেশন-ইতিহাস নেই (লোকাল অ্যাপ); অ্যালার্ট ও অ্যালগো ইভেন্ট এখানে আসে।'))));
}
/* ---------- Stock Analysis: টেকনিক্যাল + SMC + ফান্ডামেন্টাল + খবর এক ওয়ার্কস্পেসে ---------- */
const SK = {sym: 'RELIANCE', tab: 'tech'};
async function renderStock() {
  if (!UNI_CACHE) { try { UNI_CACHE = (await mk('universe')).items.map(x => x.sym); } catch (e) {} }
  const root = $('#t-stock'); root.innerHTML = ''; const body = h('div', {}); root.append(body);
  const draw = async () => {
    body.innerHTML = ''; const sel = selOpt(UNI_LIST(), SK.sym, v => { SK.sym = v; draw(); });
    body.append(ptitle('Stock Analysis', 'টেকনিক্যাল · SMC · ফান্ডামেন্টাল · খবর', sel, h('button', {class: 'btn', on: {click: () => openMChart(SK.sym)}}, h('span', {html: ic('chart')}), ' ফুল চার্ট'), h('button', {class: 'btn', on: {click: () => { AL.draft = {kind: 'price', symbol: SK.sym, tf: 'D', cond: {op: '>', value: ''}, severity: 'info', enabled: 1, notify: 0, once: 0, name: ''}; AL.tab = 'new'; showTab('alerts'); }}}, h('span', {html: ic('bell')}), ' অ্যালার্ট')));
    const box = h('div', {}, h('div', {class: 'skel', style: 'height:220px'})); body.append(box);
    let D; try { D = await mk('chart', {sym: SK.sym, lang: LP.lang}); } catch (e) { box.innerHTML = ''; box.append(emptyBox('warn', 'ডেটা আসেনি', String(e))); return; }
    const st = D.stats, c = D.candles, prev = c[c.length - 2].c, last = c[c.length - 1].c, pr = v => v == null ? '—' : (v >= 0 ? '+' : '') + v.toFixed(1) + '%';
    box.innerHTML = '';
    box.append(h('div', {class: 'card shead'}, h('div', {}, h('div', {class: 'frow', style: 'margin:0'}, h('b', {style: 'font-size:20px'}, SK.sym), badge(D.sector, 'info'), demoBadge(D.demo, D.error)), h('div', {class: 'ltp'}, h('b', {}, fmtP(last)), h('i', {class: pctCls(last - prev)}, pctTxt((last / prev - 1) * 100)))),
      h('div', {class: 'sig-big'}, sigPill(D.diag.signal), h('small', {}, 'EMA+RSI+MACD সিগন্যাল')),
      h('div', {class: 'rng'}, h('small', {}, '৫২-সপ্তাহ'), h('div', {class: 'rbar'}, h('i', {style: 'left:' + Math.max(0, Math.min(100, (last - st.lo52) / (st.hi52 - st.lo52 || 1) * 100)) + '%'})), h('div', {class: 'rlab'}, h('span', {}, fmtP(st.lo52)), h('span', {}, fmtP(st.hi52))))));
    box.append(h('div', {class: 'sg'}, kpi('pulse', '১ মাস', pr(st.r1m), '৩ মাস ' + pr(st.r3m), st.r1m >= 0 ? '' : 'r'), kpi('bolt', 'ATR (14)', fmtP(st.atr), st.atr_pct.toFixed(1) + '% দামের', 'p'), kpi('stock', 'ভলিউম', (st.avg_vol / 1e5).toFixed(1) + 'L', st.vol_ratio ? 'আজ ' + st.vol_ratio.toFixed(1) + '× গড়' : '', 'y'), kpi('scale', 'বার্ষিক ভোলাটিলিটি', st.vol_ann.toFixed(0) + '%', '১২০ দিন', 'b')));
    box.append(tabs([['tech', 'Technical'], ['smc', 'SMC & Levels'], ['fund', 'Fundamentals'], ['news', 'News']], SK.tab, k => { SK.tab = k; draw(); }));
    const pane = h('div', {}); box.append(pane);
    if (SK.tab === 'tech') { const cv = h('canvas', {style: 'width:100%;display:block'}), dg = D.diag, L = dg.labels;
      pane.append(h('div', {class: 'hgrid'}, h('div', {class: 'card', style: 'padding:6px'}, cv), h('div', {class: 'card diag'}, h('div', {class: 'dh'}, h('b', {}, L.say), sigPill(dg.signal)), h('ul', {}, dg.say.map(x => h('li', {}, x))), h('b', {class: 'up'}, '✔ ' + L.good), h('ul', {}, dg.good.length ? dg.good.map(x => h('li', {}, x)) : h('li', {}, '—')), h('b', {class: 'dn'}, '✖ ' + L.bad), h('ul', {}, dg.bad.length ? dg.bad.map(x => h('li', {}, x)) : h('li', {}, '—')))));
      setTimeout(() => drawMChart(cv, D, null), 0); }
    if (SK.tab === 'smc') { const z = D.smc, row = (t, a, b, c_) => h('tr', {}, h('td', {}, t), h('td', {class: 'num'}, a), h('td', {class: 'num'}, b), h('td', {}, c_ || ''));
      pane.append(h('div', {class: 'grid2'}, panel('সাপোর্ট / রেজিস্ট্যান্স (৫-বার সুইং)', h('div', {class: 'tbl'}, h('table', {}, h('tbody', {}, z.resistance.slice().reverse().map(x => row('রেজিস্ট্যান্স', fmtP(x.p), ((x.p / last - 1) * 100).toFixed(1) + '%')), row('বর্তমান', fmtP(last), '', badge('LTP', 'info')), z.support.map(x => row('সাপোর্ট', fmtP(x.p), ((x.p / last - 1) * 100).toFixed(1) + '%')))))),
        panel('Fair Value Gap (অপূর্ণ)', z.fvg.length ? h('div', {class: 'tbl'}, h('table', {}, h('thead', {}, h('tr', {}, ['দিক', 'নিচ', 'উপর', 'গ্যাপ %'].map(x => h('th', {}, x)))), h('tbody', {}, z.fvg.slice().reverse().map(f => h('tr', {}, h('td', {}, badge(f.dir === 'bull' ? 'BULL' : 'BEAR', f.dir === 'bull' ? 'ok' : 'bad')), h('td', {class: 'num'}, fmtP(f.lo)), h('td', {class: 'num'}, fmtP(f.hi)), h('td', {class: 'num'}, ((f.hi / f.lo - 1) * 100).toFixed(2) + '%')))))) : emptyBox('grid', 'কোনো অপূর্ণ FVG নেই')),
        h('div', {class: 'note'}, 'FVG = ৩-কান্ডেলের ইমব্যালান্স (বন্ধ-দামে কখনো পূরণ হয়নি)। লিকুইডিটি-সুইপ/অর্ডার-ব্লক ডিটেকশন এই দৈনিক ডেটা-লেয়ারে এখনও যোগ হয়নি।')));
    }
    if (SK.tab === 'fund') { const r = await mk('fund', {sym: SK.sym}), i = r.info || {}, cr = v => v == null ? '—' : (v / 1e7).toLocaleString('en-IN', {maximumFractionDigits: 0}) + ' Cr', pc = v => v == null ? '—' : (v * 100).toFixed(1) + '%', n2 = v => v == null ? '—' : Number(v).toFixed(2);
      pane.append(demoBadge(r.demo, r.error) || '', h('div', {class: 'sg'}, kpi('building', 'মার্কেট ক্যাপ', cr(i.mcap)), kpi('coin', 'P/E', n2(i.pe), 'P/B ' + n2(i.pb), 'p'), kpi('target', 'ROE', pc(i.roe), 'মার্জিন ' + pc(i.margin), 'y'), kpi('scale', 'Debt/Equity', n2(i.de), 'গ্রোথ ' + pc(i.rev_g), 'r')), h('div', {class: 'note'}, i.summary ? i.summary.slice(0, 420) : '')); }
    if (SK.tab === 'news') { const r = await mk('news', {q: SK.sym + ' share NSE'}); pane.append(demoBadge(r.demo, r.error) || '', h('div', {class: 'card', style: 'padding:4px 12px'}, r.items.length ? r.items.map(n => h('div', {class: 'news'}, n.url ? h('a', {href: n.url, target: '_blank', rel: 'noopener'}, n.title) : h('span', {}, n.title), h('small', {}, [n.src, n.time].filter(Boolean).join(' · ')))) : emptyBox('news', 'খবর পাওয়া যায়নি'))); }
  };
  draw();
}
(async function init() {
  buildShell(); pollBell(); setInterval(pollBell, 30000);
  try {
    META = await api('/api/meta');
    const i = META.info; setBase(i.base || 5);
    setHeader(i);
    let saved = null; try { saved = JSON.parse(localStorage.getItem('ab_S2')); } catch (e) {}
    S = fixSettings(saved || META.defaults);
    if (S.general.tf % (i.base || 5)) S.general.tf = i.base || 5;
    renderBuild(); renderPresets(); loadProf(); loadTicker(); setInterval(loadTicker, 20000); showTab((location.hash || '').slice(1) || 'home');
  } catch (e) {
    $('#dinfo').innerHTML = '<span class="pl" style="color:#ff8a8a">ত্রুটি: ' + e.message + '</span>';
  }
})();
</script>
</body>
</html>
'''

if __name__ == "__main__":
    main()

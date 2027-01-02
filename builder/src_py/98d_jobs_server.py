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



def backtest_job_report(D, raw, src, result):
    """Replay receipt for a result. Never put workspace paths or auth in exports."""
    import hashlib
    normalized = norm_settings(raw, source_interval=D.base)

    # Retain only settings consumed by the engine. The web form's deep
    # merger preserves extra fields, which are not report inputs.
    def select(values, schema):
        return {key: (select(values[key], shape) if isinstance(shape, dict)
                      and isinstance(values[key], dict) else values[key])
                for key, shape in schema.items() if key in values}

    settings = select(normalized, {k:v for k,v in default_settings().items() if k!="cases"})
    settings["cases"] = []
    case_schema = {k:v for k,v in default_case(1).items() if k not in ("entry","exit","legs")}
    leg_schema = leg_from_case(default_case(1))
    # Group boundaries are engine inputs, not presentation-only metadata.
    condition_schema = dict(slot(), group_open=0, group_close=0, left_formula="", right_formula="")
    for case in normalized["cases"]:
        kept = select(case, case_schema)
        for name in ("entry","exit"):
            kept[name] = [select(row,condition_schema) for row in case[name]]
        kept["legs"] = [select(leg,leg_schema) for leg in case["legs"]]
        settings["cases"].append(kept)
    settings = clean(settings)
    raw_settings = json.dumps(settings, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False)
    try:
        with open(__file__, "rb") as f:
            engine_sha = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        engine_sha = None
    m = result.get("meta") or {}
    return dict(
        schema_version=1, engine_sha256=engine_sha,
        settings=settings, settings_canonical_json=raw_settings,
        settings_sha256=hashlib.sha256(raw_settings.encode("utf-8")).hexdigest(),
        archive=dict(instrument=src.get("inst") or None, base_minutes=D.base,
                     dataset_sha256=replay_dataset_digest(D),
                     coverage=getattr(D,"historical_input",None)),
        outcome={k:m[k] for k in ("days","from","to","split_date","skipped","warn") if k in m},
        coverage_certified=False, live_certified=False,
        limitations=["hash_identifies_loaded_archive_not_embedded_candles",
                     "no_point_in_time_exchange_universe_attestation",
                     "historical_fill_model_not_broker_execution",
                     "model_float_count_precision_not_raw_source_attestation"],
    )


def backtest_export_document(result):
    """Build the existing download envelope from the authoritative Python result."""
    if not isinstance(result,dict) or not isinstance(result.get("report"),dict) or not isinstance(result.get("trades"),list):
        raise ValueError("Completed historical report unavailable")
    receipt=result["report"]
    document=dict(receipt=receipt,stats=result["stats"],analytics=result.get("an"),
                  equity=result.get("equity",[]),trades=result["trades"])
    if result.get("saved_run"):
        document.update(saved_run=result["saved_run"],complete_result=result,
            chart_archive="Owner-scoped snapshots in Strategy Library; raw full input archive not embedded.")
    return document


def reproduce_backtest_export(D, document, *, instrument):
    """Independently replay an exported normal model report against supplied archive.

    No provider/DB acquisition, saved-report mutation, or trading. An archive
    identity hash identifies observed rows, not exchange coverage or fills.
    """
    import hashlib
    def canonical(value):
        return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    if not isinstance(document,dict):
        raise ValueError("Invalid exported backtest report")
    if "receipt" not in document and isinstance(document.get("result"),dict):
        # Desk exports the owner-scoped persisted HTTP envelope, retaining
        # both the saved revision settings and the normalized model settings.
        if (document.get("instrument")!=instrument or document.get("backtest_performed") is not True or
                document.get("live_orders_enabled") is not False or document.get("execution_eligible") is not False):
            raise ValueError("Invalid saved historical report scope")
        snapshot=document.get("input_snapshot")
        saved_raw=document.get("input_snapshot_canonical_json")
        if (not isinstance(saved_raw,str) or canonical(snapshot)!=saved_raw or
                hashlib.sha256(saved_raw.encode("utf-8")).hexdigest()!=document.get("snapshot_hash")):
            raise ValueError("Saved revision input digest differs")
        r=document["result"]
        document=dict(receipt=r.get("report"),stats=r.get("stats"),analytics=r.get("an"),trades=r.get("trades"),equity=r.get("equity"),complete_result=r)
    if not isinstance(document.get("receipt"),dict):
        raise ValueError("Invalid exported backtest report")
    receipt=document["receipt"]
    if receipt.get("schema_version")!=1 or receipt.get("live_certified") is not False:
        raise ValueError("Unsupported historical model receipt")
    raw=receipt.get("settings_canonical_json")
    if raw is None:
        # Legacy server receipts can still be checked if exact numeric types
        # survived transport. Never reconstruct a failed hash heuristically.
        raw=canonical(receipt.get("settings"))
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>4*1024*1024:
        raise ValueError("Invalid canonical model inputs")
    settings=json.loads(raw)
    if canonical(settings)!=raw or canonical(receipt.get("settings"))!=raw or hashlib.sha256(raw.encode("utf-8")).hexdigest()!=receipt.get("settings_sha256"):
        raise ValueError("Exported settings digest differs")
    with open(__file__,"rb") as f:
        engine_sha=hashlib.sha256(f.read()).hexdigest()
    if receipt.get("engine_sha256")!=engine_sha:
        raise ValueError("Exact backtest engine revision unavailable")
    archive=receipt.get("archive")
    if (not isinstance(archive,dict) or archive.get("instrument")!=instrument or
            archive.get("base_minutes")!=D.base or archive.get("dataset_sha256")!=replay_dataset_digest(D) or
            archive.get("coverage")!=getattr(D,"historical_input",None)):
        raise ValueError("Exact supplied historical archive differs")
    if getattr(D,"_strict_paper",False):
        raise ValueError("Historical archive required, not Paper session")
    global BASE_TF
    # The normal model uses module caches and a source timeframe. Isolate
    # these from the active Builder workspace; restore even on failure.
    with RUN_LOCK:
        previous=BASE_TF
        old_src,old_adv=SRC_CACHE.copy(),ADV_CACHE.copy()
        old_bars,old_cache=D._bars,D._cache
        try:
            BASE_TF=D.base
            SRC_CACHE.clear();ADV_CACHE.clear();D._bars={};D._cache={}
            result=clean(backtest(D,settings))
        finally:
            BASE_TF=previous
            SRC_CACHE.clear();SRC_CACHE.update(old_src);ADV_CACHE.clear();ADV_CACHE.update(old_adv)
            D._bars,D._cache=old_bars,old_cache
    for exported,field in (("stats","stats"),("analytics","an"),("trades","trades"),("equity","equity")):
        if exported not in document or document[exported]!=result[field]:
            raise ValueError("Independent backtest reproduction differs: "+field)
    meta=result["meta"]
    if receipt.get("outcome")!={k:meta[k] for k in ("days","from","to","split_date","skipped","warn") if k in meta}:
        raise ValueError("Independent backtest reproduction differs: outcome")
    if "complete_result" in document:
        complete=document["complete_result"]
        if not isinstance(complete,dict) or canonical(complete.get("report"))!=canonical(receipt) or any(complete.get(k)!=v for k,v in result.items()):
            raise ValueError("Independent backtest reproduction differs: complete result")
    return result


# Retain chart evidence at evaluation time, never rebuild it from a later dataset.
# Explicitly bound the snapshot; an oversized run must be narrowed rather than
# silently saving just part of its report.
def completed_backtest_charts(D, settings, result):
    charts, total = {}, 0
    for i, trade in enumerate(result.get("trades", [])):
        legs = trade.get("legs", []) if trade.get("basket") else [trade]
        for j, leg in enumerate(legs):
            body = dict(leg)
            if trade.get("basket"):
                body.update(date=trade["date"], case=trade.get("case"), basket_leg=True,
                            side=" ".join(str(leg[k]) for k in ("act","opt","strike")),
                            legs=[dict(t=e["time"], px=e["price"], q=e["lots"], why=e.get("why",""))
                                  for e in leg.get("exit_details",[])
                                  if all(k in e for k in ("time","price","lots"))])
            body["case_index"] = trade.get("case_index")
            try:
                if (not trade.get("basket") and not trade.get("open") and
                        isinstance(body.get("legs"), list) and len(body["legs"]) > 1):
                    # The single-leg report's exit is the quantity-weighted
                    # average of all exits. The last chart marker instead
                    # belongs to the terminal modeled event on that candle.
                    # Both existing event fields must agree; keep the report
                    # immutable and do not fabricate a marker from an average.
                    events = body.get("exit_details")
                    last_leg = body["legs"][-1]
                    if not isinstance(events, list) or len(events) != len(body["legs"]):
                        raise ValueError("recorded terminal exit unavailable")
                    last_event = events[-1]
                    if type(last_event) is not dict or type(last_leg) is not dict:
                        raise ValueError("recorded terminal exit unavailable")
                    final_price = last_event.get("price")
                    if (last_event.get("kind") != "exit" or
                            type(last_event.get("minute")) is not int or
                            last_event["minute"] != day_int(body["date"])*1440 + hm(body["out"]) or
                            last_event.get("time") != body["out"] or last_leg.get("t") != body["out"] or
                            type(final_price) not in (int, float) or not math.isfinite(final_price) or
                            final_price != last_leg.get("px") or last_event.get("lots") != last_leg.get("q")):
                        raise ValueError("recorded terminal exit identity mismatch")
                    body["exit"] = final_price
                chart = clean(chart_data(D, settings, body))
                if not chart.get("spot") or not chart.get("prem"):
                    chart = {"state":"unavailable","reason":"recorded chart candles unavailable"}
            except (KeyError,TypeError,ValueError,IndexError):
                chart = {"state":"unavailable","reason":"recorded chart identity or candles unavailable"}
            total += len(json.dumps(chart,ensure_ascii=False,allow_nan=False).encode("utf-8"))
            if total > 64*1024*1024:
                raise ValueError("Completed chart archive exceeds limit; narrow the backtest range")
            charts[f"{i}:{j}"] = chart
    return charts


_JOB_LOCK = threading.Lock()
_BACKTEST_JOB_KINDS = {"run","sell","sellprev","portfolio","stress","advise_v4","advise2","advise","multi","sweep"}


class BacktestQueueFull(Exception):
    pass


def start_job(kind, payload, *, owner=None):
    if kind not in _BACKTEST_JOB_KINDS:
        raise ValueError("Unknown backtest job")
    # Reject a workspace switch rather than quietly replaying a different
    # dataset, even when running outside the mobile deployment.
    expected_data = DATA["D"]
    job_src = dict(DATA.get("src") or {})
    payload = copy.deepcopy(payload)
    store=STORE
    owner=owner if owner is not None else (get_current_user() if store is not None else None)
    run_id=uuid.uuid4().hex if kind=="run" else None
    with _JOB_LOCK:
        while len(JOBS) >= 20:
            terminal = next((jid for jid,job in JOBS.items() if job["status"] in ("done","error")),None)
            if terminal is None:
                raise BacktestQueueFull("Backtest queue is full; retry after jobs finish")
            JOBS.pop(terminal)
        JOB_N[0] += 1
        jid = str(JOB_N[0])
        JOBS[jid] = {"status": "queued", "progress": 0.0, "_owner":owner}

    def work():
        with RUN_LOCK:
            JOBS[jid]["status"] = "running"
            t0 = dt.datetime.now()
            try:
                prog = lambda p: JOBS[jid].__setitem__("progress", float(p))
                if (DATA.get("src") or {}).get("market_only"):
                    raise ValueError("Backtest workspace is not loaded")
                if expected_data is not DATA["D"]:
                    raise ValueError("Workspace changed before job started; rerun")
                if (DATA.get("src") or {}).get("mobile_runtime") and kind=="multi":
                    raise ValueError("Multi-dataset job requires standard mode")
                D = DATA["D"]
                if D is None:
                    raise ValueError("Backtest workspace is not loaded")
                if kind == "run":
                    res = backtest(D, payload["settings"], progress=prog)
                    res["report"] = backtest_job_report(D, payload["settings"], job_src, res)
                    if store is not None:
                        if not owner:raise ValueError("Authenticated backtest owner required")
                        snapshot=res["report"]["settings"]
                        charts=completed_backtest_charts(D,snapshot,res)
                        res=store.save_completed_backtest(owner,run_id,job_src.get("inst",""),
                            clean(res),charts,payload.get("save_folder"))
                    elif owner is not None:
                        raise ValueError("Backtest persistence unavailable")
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
                    res = sell_preview(D, cfg_, o_.get("date"), o_.get("expiry"))
                elif kind == "portfolio":
                    res = portfolio_run(D, payload["settings"], progress=prog)
                elif kind == "stress":
                    opts = payload.get("opts") or {}
                    res = (tc_backtest_scenarios(D, payload["settings"], opts["scenarios"], progress=prog)
                           if "scenarios" in opts else stress_test(D, payload["settings"]))
                elif kind == "advise_v4":
                    res = advise_v4(D, payload["settings"], payload.get("opts", {}), progress=prog)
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


MOBILE_OPTION_LIMIT=1000000
MOBILE_MAX_DAYS=31

def mobile_workspace_load(src, inst, d0, d1, workspace):
    # Caller owns RUN_LOCK; keep current workspace intact if the load fails.
    global BASE_TF
    if workspace not in ('market','backtest'):
        raise ValueError('Unknown workspace')
    if inst not in INSTR_NAMES:
        raise ValueError('Unknown index')
    if not d0 or not d1 or not 0<=day_int(d1)-day_int(d0)<MOBILE_MAX_DAYS:
        raise ValueError('Select an explicit date range of at most 31 calendar days')
    old_base=BASE_TF
    try:
        new=load_db(src['db_dir'],inst,d0,d1,spot_only=workspace=='market',
                    option_limit=MOBILE_OPTION_LIMIT if workspace=='backtest' else None)
        if workspace=='backtest' and not new.opt:
            raise ValueError('No option candles in the selected range')
    except Exception:
        BASE_TF=old_base
        raise
    updated=dict(src,inst=inst,name=INSTR_NAMES[inst],market_only=workspace=='market',
                 mobile_runtime=True,**{'from':day_str(new.du[0]),'to':day_str(new.du[-1])})
    DATA.update(D=new,src=updated)
    # SRC_CACHE holds a strong reference to the old Data and computed arrays.
    SRC_CACHE.clear()
    ADV_CACHE.clear()
    LAST_RUN_SUMMARY["txt"]=""
    return new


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
            "from": src.get("from", ""), "to": src.get("to", ""), "market_only": bool(src.get("market_only")), "mobile_runtime": bool(src.get("mobile_runtime")),
            "vol_days": int(len(np.unique(D.day[D.v > 0])))}


class BuilderRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, (bytes, bytearray)) else body.encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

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
                return self._json(clean(paper_status(parse_qs(u.query).get("id",[None])[0])))
            if u.path.startswith("/api/profile/"):
                bd = {k: v[0] for k, v in parse_qs(u.query).items()}
                if bd.get("include_secrets") == "1":
                    return self._json({"error": "Secret export disabled until secure authentication is available"}, 403)
                bd["include_secrets"] = False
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
            if u.path in ("/api/job","/api/job/export"):
                jid = parse_qs(u.query).get("id", [""])[0]
                j = JOBS.get(jid)
                if not j or j.get("_owner")!=get_current_user(self):
                    return self._json({"status": "error", "error": "job নেই"})
                if u.path=="/api/job/export":
                    if j.get("status")!="done":
                        return self._json({"error":"Completed historical report unavailable"},404)
                    return self._json(backtest_export_document(j.get("result")))
                return self._json({k:v for k,v in j.items() if k!="_owner"})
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
                if (DATA.get("src") or {}).get("mobile_runtime") or (DATA.get("src") or {}).get("market_only"):
                    return self._json({"error":"Market-only mode: restart without --market-only and choose a bounded backtest range"},409)
                return self._json({"id": paper_start(body)})
            if u.path.startswith("/api/ai/"):
                res, code = ai_api(u.path, body, get_current_user())
                return self._json(res, code)
            if u.path == "/api/copilot":
                key = llm_key(body.get("key"))
                LLM_OPTS["model"] = (body.get("model") or "").strip() or profile_model(key)
                if body.get("mode") == "constraints":               # কী ছাড়াও চলে (নিয়ম-ভিত্তিক ফলব্যাক)
                    try:
                        return self._json(copilot_parse_constraints(body.get("text", ""), key or None))
                    except Exception as e:
                        return self._json({"error": str(e)})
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
            if u.path in ("/api/paper/stop", "/api/paper/reset", "/api/paper/load"):
                result, status = paper_control(u.path.rsplit("/", 1)[1], body.get("id"))
                return self._json(result, status)
            if u.path == "/api/start":
                src=DATA.get("src") or {}
                if src.get("market_only"):
                    return self._json({"error":"Load a bounded backtest workspace in Data Manager first"},409)
                if src.get("mobile_runtime") and body.get("kind")=="multi":
                    return self._json({"error":"Multi-dataset job requires standard mode"},409)
                try:
                    return self._json({"id": start_job(body.get("kind"), body, owner=get_current_user(self))})
                except ValueError as exc:
                    return self._json({"error":str(exc)},400)
                except BacktestQueueFull as exc:
                    return self._json({"error":str(exc)},429)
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
                if src.get("mobile_runtime"):
                    if not RUN_LOCK.acquire(blocking=False):
                        return self._json({"error":"Another job is running; retry after it finishes"},409)
                    try:
                        if any(j.get('status') in ('queued','running') for j in list(JOBS.values())):
                            return self._json({"error":"A job is queued or running"},409)
                        if any(slot.get("thread") and slot["thread"].is_alive()
                               for slot in [PAPER, *REPLAY_SLOTS.copy().values()]):
                            return self._json({"error":"Stop paper trading before changing workspace"},409)
                        workspace=body.get("workspace") or "market"
                        d0,d1=body.get("from"),body.get("to")
                        if workspace=="market" and not d0 and not d1:
                            d1=src.get("to")
                            d0=day_str(day_int(d1)-29)
                        try:
                            mobile_workspace_load(src,inst,d0,d1,workspace)
                        except (ValueError,OSError,_db_sql.Error) as exc:
                            return self._json({"error":str(exc)},400)
                    finally:
                        RUN_LOCK.release()
                    src=DATA["src"]
                else:
                    with RUN_LOCK:
                        DATA["D"] = load_db(src["db_dir"], inst, body.get("from") or None, body.get("to") or None, spot_only=bool(src.get("market_only")))
                        d = DATA["D"]
                        src.update(inst=inst, name=INSTR_NAMES.get(inst, inst), **{"from": day_str(d.du[0]), "to": day_str(d.du[-1])})
                info = data_info()
                if src.get("market_only"):
                    info["warn"] = "Market-only: option history not loaded; choose backtest workspace to run."
                elif not info["expiries"]:
                    info["warn"] = "এই ইনডেক্সে অপশন ডেটা এখনো নেই (ডাউনলোড বাকি)। ব্যাকটেস্ট চলবে না।"
                return self._json({"info": info})
            if u.path == "/api/payoff/current-expiries":
                if not isinstance(body, dict) or set(body) != {"source", "instrument"}:
                    return self._json({"error":"Select the public catalog and instrument explicitly"},400)
                if not isinstance(body["instrument"], str) or body["instrument"] != (DATA.get("src") or {}).get("inst"):
                    return self._json({"error":"Selected instrument changed"},409)
                try:
                    result = current_payoff_catalog(body["instrument"], body["source"])
                except (ValueError, ImportError) as exc:
                    return self._json({"error":"Current expiry catalog unavailable"},400)
                if result["instrument"] != (DATA.get("src") or {}).get("inst"):
                    return self._json({"error":"Selected instrument changed"},409)
                return self._json(result)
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
                if body.get("include_secrets"):
                    return self._json({"error": "Secret export disabled until secure authentication is available"}, 403)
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



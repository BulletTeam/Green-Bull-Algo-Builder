"""Green Bull API (Starlette — FastAPI-র ভিত্তি; Termux-এ Rust ছাড়াই ইনস্টল হয়)।

চালানো (Termux-এ, backend ফোল্ডার থেকে):
  uvicorn app:app --host 127.0.0.1 --port 8000
"""
import datetime as dt
import os
import threading

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Route

import downloader
import store
from config import INSTR, OPT_DB_FILE

_state = {"running": False, "last": None}


def _opt_summary():
    """অপশন ডেটার সারাংশ। শুধু ছোট টেবিল পড়ে, তাই দ্রুত।"""
    if not os.path.exists(OPT_DB_FILE):
        return {}
    c = store.opt_conn()
    try:
        out = {}
        for code in INSTR:
            n, done, bars = c.execute(
                "SELECT COUNT(*), COALESCE(SUM(s.done),0), COALESCE(SUM(s.rows),0) "
                "FROM contracts k LEFT JOIN ostate s ON s.cid=k.cid WHERE k.instr=?", (code,)).fetchone()
            out[code] = {"contracts": n, "done": int(done), "bars": int(bars)}
        return out
    finally:
        c.close()


async def health(request):
    return JSONResponse({"ok": True})


def _status_snapshot():
    c = store.conn()
    try:
        spot = {code: store.summary(c, code) for code in INSTR}
    finally:
        c.close()
    return {"spot": spot, "options": _opt_summary(), "update": dict(_state)}


def _local_market_request(request):
    origin = request.headers.get("origin")
    expected = f"{request.url.scheme}://{request.headers['host']}"
    return (request.client is not None and request.client.host in ("127.0.0.1", "::1")
            and origin in (None, expected)
            and request.headers.get("sec-fetch-site") != "cross-site")


async def status(request):
    if not _local_market_request(request):
        return JSONResponse({"error": "local_request_required"}, status_code=403)
    return JSONResponse(await run_in_threadpool(_status_snapshot), headers={"Cache-Control": "no-store"})


def _run_update():
    try:
        results = {}
        for code in INSTR:
            try:
                results[code] = downloader.update_spot(code)
            except Exception as e:
                results[code] = "ত্রুটি: %s" % type(e).__name__
        _state["last"] = {"at": dt.datetime.now().isoformat(timespec="seconds"), "results": results}
    finally:
        _state["running"] = False


async def update(request):
    if not _local_market_request(request):
        return JSONResponse({"error": "local_request_required"}, status_code=403)
    if _state["running"]:
        return JSONResponse({"started": False, "message": "আপডেট আগে থেকেই চলছে"})
    _state["running"] = True
    try:
        threading.Thread(target=_run_update, daemon=True).start()
    except RuntimeError:
        _state["running"] = False
        return JSONResponse({"error": "worker_unavailable"}, status_code=503)
    return JSONResponse({"started": True, "message": "আপডেট শুরু হলো"})


app = Starlette(
    routes=[
        Route("/health", health),
        Route("/status", status),
        Route("/update", update, methods=["POST"]),
    ],
    middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])],
)

"""Opt-in hosted callback bridge; the normal Desk cookie remains Strict."""
import base64
from hashlib import sha256
import json
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from ..brokers.upstox.hosted_oauth import CALLBACK, OAuthDenied
from ..workspace.shared import Denied

BEGIN = "/api/workspace/brokers/upstox/begin"
COMPLETE = "/api/workspace/brokers/upstox/complete"
COOKIE = "__Host-gb_session"
BRIDGE_JS = r"""(()=>{
'use strict';
const query=new URLSearchParams(location.search);
history.replaceState(null,'',location.pathname);
const code=query.getAll('code'),state=query.getAll('state');
const button=document.getElementById('finish'),msg=document.getElementById('status');
if(code.length!==1||state.length!==1||code[0].length>1024||state[0].length!==43||query.has('error')){
 button.disabled=true;msg.textContent='Authorization was cancelled or is incomplete.';return;
}
button.onclick=async()=>{
 button.disabled=true;
 try{
  const r=await fetch('/api/workspace/brokers/upstox/complete',{method:'POST',credentials:'same-origin',
   headers:{'Content-Type':'application/json'},body:JSON.stringify({code:code[0],state:state[0]})});
  if(!r.ok)throw Error();
  msg.textContent='Upstox account verified and saved. No trading was enabled.';
 }catch(e){msg.textContent='Could not finish authorization in this session. Return to Profile and start again.';}
 finally{code[0]='';state[0]='';}
};
})();"""
SCRIPT_SHA = base64.b64encode(sha256(BRIDGE_JS.encode()).digest()).decode()
HEADERS = {"Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff",
           "Content-Security-Policy":f"default-src 'none'; script-src 'sha256-{SCRIPT_SHA}'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
           "X-Frame-Options":"DENY"}
BRIDGE = ("<!doctype html><html lang=en><meta charset=utf-8><title>Finish Upstox connection</title>"
          "<h1>Finish Upstox connection</h1><p>Only continue if you started this from your Green Bull Profile.</p>"
          "<button id=finish type=button>Verify and save account</button><p id=status role=status></p>"
          '<p><a href="/quant-lab">Return to Green Bull</a></p>'
          f"<script>{BRIDGE_JS}</script></html>")


def routes(auth, origin, flow, make_session):
    host = urlsplit(origin).netloc

    def same_host(q):
        return q.url.scheme == "https" and q.headers.get("host") == host

    def response(value,status=200):
        return JSONResponse(value,status_code=status,headers=HEADERS)

    async def bridge(q):
        if not same_host(q):
            return response({"error":"https_origin_required"},403)
        # Never read, echo or persist the callback query server-side.
        return HTMLResponse(BRIDGE,headers=HEADERS)

    async def mutate(q):
        if (not same_host(q) or q.headers.get("origin") != origin
                or q.headers.get("sec-fetch-site") == "cross-site"):
            return response({"error":"same_origin_required"},403)
        token=q.cookies.get(COOKIE,"")
        try:
            actor=await run_in_threadpool(auth.me,token)
            if actor.get("role")!="owner":
                return response({"error":"forbidden"},403)
            if flow is None or auth.accounts is None or auth.broker_key is None:
                return response({"error":"upstox_oauth_not_configured"},503)
            if q.headers.get("content-type","").split(";",1)[0].strip().lower()!="application/json":
                raise ValueError
            body=bytearray()
            async for chunk in q.stream():
                if len(body)+len(chunk)>4096:
                    raise ValueError
                body.extend(chunk)
            obj=json.loads(body)
            if not isinstance(obj,dict):
                raise ValueError
            if q.url.path == BEGIN:
                if obj:raise ValueError
                return response({"authorize_url":flow.begin(actor["uid"],token)})
            if set(obj)!={"state","code"}:raise ValueError
            flow.consume(actor["uid"],token,obj["state"])
            def complete():
                with make_session() as session:
                    session.trust_env=False
                    subject,access=flow.exchange(session,obj["code"])
                return auth._enroll_hosted_upstox(token,actor["uid"],subject,access)
            return response(await run_in_threadpool(complete),201)
        except OAuthDenied as exc:
            return response({"error":str(exc)},400)
        except Denied as exc:
            return response({"error":exc.code},401 if exc.code=="authentication_required" else 403)
        except (ValueError,TypeError,KeyError,RecursionError):
            return response({"error":"invalid_request"},400)
        except Exception:
            return response({"error":"upstox_oauth_unavailable"},503)

    endpoints=[Route(BEGIN,mutate,methods=["POST"])]
    if flow is not None:
        endpoints.extend([Route(CALLBACK,bridge,methods=["GET"]),Route(COMPLETE,mutate,methods=["POST"])])
    return endpoints

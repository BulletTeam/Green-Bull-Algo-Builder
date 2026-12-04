# Local installable app shell. No cached portfolio, credentials, or market data.
import functools as _app_functools
import struct as _app_struct
import zlib as _app_zlib

APP_MANIFEST={
    "id":"/","name":"Green Bull Algo Builder","short_name":"Green Bull",
    "start_url":"/#home","scope":"/","display":"standalone",
    "background_color":"#08130d","theme_color":"#0a1710","lang":"bn",
    "icons":[{"src":"/app-icon-%d.png"%n,"sizes":"%dx%d"%(n,n),"type":"image/png","purpose":"any"} for n in (192,512)]
}
APP_SW="""'use strict';
// No CacheStorage or offline market snapshots. Fetch live server state.
self.addEventListener('install',e=>e.waitUntil(self.skipWaiting()));
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{
  const u=new URL(e.request.url);
  if(e.request.mode!=='navigate'||u.origin!==self.location.origin||!['/','/index.html'].includes(u.pathname))return;
  e.respondWith(fetch(e.request,{cache:'no-store'}).catch(()=>new Response(
    '<!doctype html><html><meta name="viewport" content="width=device-width,initial-scale=1"><title>Green Bull unavailable</title><body style="background:#08130d;color:white;font-family:sans-serif;padding:24px"><h1>Green Bull server unavailable</h1><p>Start the local Termux server and reopen the app. No market prices or orders are available offline.</p><a style="color:#43e88a" href="/">Retry</a></body></html>',
    {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}})));
});
"""

@_app_functools.lru_cache(maxsize=2)
def app_icon(n):
    # Small vector-style bull mark rasterised with standard-library PNG encoding.
    if n not in (192,512):raise ValueError("Invalid icon size")
    buf=bytearray(bytes((8,25,15))*n*n)
    def line(a,b,width,color):
        x,y=[v*n/64 for v in a]; X,Y=[v*n/64 for v in b]
        steps=max(1,int(max(abs(X-x),abs(Y-y))*1.5))
        r=max(1,int(width*n/64))
        for i in range(steps+1):
            cx=int(x+(X-x)*i/steps);cy=int(y+(Y-y)*i/steps)
            for py in range(max(0,cy-r),min(n,cy+r+1)):
                for px in range(max(0,cx-r),min(n,cx+r+1)):
                    if (px-cx)**2+(py-cy)**2<=r*r:
                        off=(py*n+px)*3;buf[off:off+3]=color
    green=bytes((42,244,118))
    for points in [[(10,12),(12,23),(19,29),(25,32),(32,29),(39,32),(45,29),(52,23),(54,12)],
                   [(25,32),(21,41),(24,52),(32,56),(40,52),(43,41),(39,32)],
                   [(25,40),(28,42)],[(36,42),(39,40)],[(28,49),(36,49)]]:
        for a,b in zip(points,points[1:]):line(a,b,1.6,green)
    def chunk(kind,data):
        return _app_struct.pack(">I",len(data))+kind+data+_app_struct.pack(">I",_app_zlib.crc32(kind+data)&0xffffffff)
    raw=b"".join(b"\0"+buf[i*n*3:(i+1)*n*3] for i in range(n))
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",_app_struct.pack(">IIBBBBB",n,n,8,2,0,0,0))+chunk(b"IDAT",_app_zlib.compress(raw))+chunk(b"IEND",b"")

def app_status():
    src=DATA.get("src") or {}
    # Configuration is not proof of a live connection; no network calls here.
    uid=get_current_user()
    return {"app":"Green Bull","local_only":True,"live_orders_enabled":False,
            "live_connection_verified":False,"upstox_configured":bool(profile_token(uid,"upstox")),
            "dhan_configured":bool(profile_token(uid,"dhan")),
            "market_only":bool(src.get("market_only")),"mobile_runtime":bool(src.get("mobile_runtime")),
            "market_hours":_chart_meta("db",[],1)["market_status"],
            "reason":"Real order routing is not implemented or authorized in this local workspace."}

class Handler(BrokerRequestHandler):
    def do_GET(self):
        path=_dc_urlsplit(self.path).path
        host=self.headers.get("Host","")
        if not dc_local_request(self.client_address[0],host):
            return self._json({"error":"localhost only"},403)
        if self.headers.get("Sec-Fetch-Site")=="cross-site":
            return self._json({"error":"Cross-site request denied"},403)
        if self.headers.get("Origin") not in (None,"http://"+host):
            return self._json({"error":"Cross-origin request denied"},403)
        if path.startswith("/api/pm/") or (path.startswith("/api/alerts/") and path not in ("/api/alerts/rules","/api/alerts/events")):
            return self._json({"error":"POST required"},405)
        if path=="/api/mkt/source" and _dc_urlsplit(self.path).query:
            return self._json({"error":"POST required for source changes"},405)
        if path not in ("/app.webmanifest","/app-sw.js","/app-icon-192.png","/app-icon-512.png","/api/app/status"):
            return super().do_GET()
        if not dc_local_request(self.client_address[0],self.headers.get("Host","")):
            return self._json({"error":"localhost only"},403)
        if path=="/app.webmanifest":
            return self._send(200,json.dumps(APP_MANIFEST),"application/manifest+json")
        if path=="/app-sw.js":
            return self._send(200,APP_SW,"application/javascript")
        if path.startswith("/app-icon-"):
            return self._send(200,app_icon(192 if "192" in path else 512),"image/png")
        return self._json(app_status())


    def do_POST(self):
        host=self.headers.get("Host","")
        if not dc_local_request(self.client_address[0],host,self.headers.get("Origin"),True) or self.headers.get("Sec-Fetch-Site")=="cross-site":
            return self._json({"error":"same-origin localhost POST required"},403)
        if self.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json":
            return self._json({"error":"JSON required"},415)
        try:
            n=int(self.headers.get("Content-Length","0"))
        except ValueError:
            return self._json({"error":"Invalid content length"},400)
        if not 0<n<=24*1024*1024:
            return self._json({"error":"Invalid or oversized request"},413)
        return super().do_POST()


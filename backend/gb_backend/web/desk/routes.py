"""Existing HTTPS desk routes and security headers."""
from hashlib import sha256
from starlette.responses import HTMLResponse,Response
from starlette.routing import Route
from desk_chart_view import CHART_JS,CHART_CSS
from desk_instrument_view import INSTRUMENT_CSS
from desk_gb_ai import AI_CSS
from .markup import HTML
from .styles import CSS
from .client import JS


# Encode and hash the public, versioned program once at process startup.
# No personalized API response, broker data, or authenticated page is cached.
def static_asset(content,media_type):
    raw=content.encode("utf-8")
    return raw,media_type,'"'+sha256(raw).hexdigest()+'"'


ASSETS={
    "/desk.js":static_asset(CHART_JS+'\n'+JS,"application/javascript"),
    "/desk.css":static_asset(CSS+CHART_CSS+INSTRUMENT_CSS+AI_CSS,"text/css"),
}


def panel_routes(origin):
    from urllib.parse import urlsplit
    host=urlsplit(origin).netloc
    async def serve(request):
        if request.url.scheme!="https" or request.headers.get("host")!=host:
            return Response("HTTPS origin required",403,headers={"Cache-Control":"no-store"})
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}
        asset=ASSETS.get(request.url.path)
        if asset is not None:
            content,media,etag=asset
            # Revalidate against this exact build; never serve an old JS/CSS
            # contract after a backend update. Only static source is retained.
            headers.update({"Cache-Control":"private, no-cache, must-revalidate","ETag":etag})
            candidates=request.headers.get("if-none-match","").split(",")
            if any(tag.strip().removeprefix("W/") in ("*",etag) for tag in candidates):
                return Response(status_code=304,headers=headers)
            return Response(content,media_type=media,headers=headers)
        return HTMLResponse(HTML,headers=headers)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css")]

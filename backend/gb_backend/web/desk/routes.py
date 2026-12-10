"""Existing HTTPS Desk shell and assets; private data stays in the identity API."""
from urllib.parse import urlsplit
from starlette.responses import HTMLResponse,Response
from starlette.routing import Route
from desk_chart_view import CHART_JS,CHART_CSS
from desk_instrument_view import INSTRUMENT_CSS
from desk_gb_ai import AI_CSS
from .markup import HTML
from .styles import CSS
from .client import JS

# Immutable public shell only. Compose once, not on every navigation.
DESK_ASSETS={
    "/desk.js":(CHART_JS+'\n'+JS,"application/javascript"),
    "/desk.css":(CSS+CHART_CSS+INSTRUMENT_CSS+AI_CSS,"text/css"),
}
SECURITY_HEADERS={
    "Cache-Control":"no-store",
    "X-Content-Type-Options":"nosniff",
    "Referrer-Policy":"no-referrer",
    "X-Frame-Options":"DENY",
    "Cross-Origin-Resource-Policy":"same-origin",
    "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
}

def panel_routes(origin):
    parsed=urlsplit(origin)
    if (parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Exact HTTPS desk origin required")
    # Validate malformed/out-of-range ports at configuration time.
    _=parsed.port
    host=parsed.netloc
    async def serve(request):
        if request.url.scheme!="https" or request.headers.get("host")!=host:
            return Response("HTTPS origin required",403,headers=SECURITY_HEADERS)
        path=request.url.path
        if path in DESK_ASSETS:
            if (request.headers.get("sec-fetch-site")=="cross-site"
                    or request.headers.get("origin") not in (None,origin)):
                return Response("Same-origin asset required",403,headers=SECURITY_HEADERS)
            body,media_type=DESK_ASSETS[path]
            return Response(body,media_type=media_type,headers=SECURITY_HEADERS)
        # A direct link may open the public sign-in shell. It carries no
        # authenticated snapshot, user identity or implicit execution action.
        return HTMLResponse(HTML,headers=SECURITY_HEADERS)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css")]

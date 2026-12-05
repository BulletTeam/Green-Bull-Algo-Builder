"""Existing HTTPS desk routes and security headers."""
from starlette.responses import HTMLResponse,Response
from starlette.routing import Route
from desk_chart_view import CHART_JS,CHART_CSS
from desk_instrument_view import INSTRUMENT_CSS
from desk_gb_ai import AI_CSS
from .markup import HTML
from .styles import CSS
from .client import JS

def panel_routes(origin):
    from urllib.parse import urlsplit
    host=urlsplit(origin).netloc
    async def serve(request):
        if request.url.scheme!="https" or request.headers.get("host")!=host:
            return Response("HTTPS origin required",403)
        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer",
                 "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}
        if request.url.path=="/desk.js":return Response(CHART_JS+'\n'+JS,media_type="application/javascript",headers=headers)
        if request.url.path=="/desk.css":return Response(CSS+CHART_CSS+INSTRUMENT_CSS+AI_CSS,media_type="text/css",headers=headers)
        return HTMLResponse(HTML,headers=headers)
    return [Route(p,serve,methods=["GET"]) for p in ("/","/desk.js","/desk.css")]

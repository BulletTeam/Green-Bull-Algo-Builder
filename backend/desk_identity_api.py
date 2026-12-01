"""HTTPS-only identity API. Intentionally does not mount the legacy trading app."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from desk_auth import DEFAULT_DB, DeskAuth, Denied, SESSION_TTL

COOKIE = '__Host-gb_session'
MAX_BODY = 8192


def create_app(db, origin, clock=None):
    parsed = urlsplit(origin)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError('Set an exact HTTPS origin, with no trailing slash')
    auth = DeskAuth(db, **({'clock': clock} if clock else {}))

    def response(body, status=200):
        return JSONResponse(body, status, headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    async def dispatch(request):
        if request.url.scheme != 'https' or request.headers.get('host') != parsed.netloc:
            return response({'error':'https_origin_required'},403)
        path = request.url.path
        token = request.cookies.get(COOKIE, '')
        try:
            if request.method == 'GET':
                return response(await run_in_threadpool(auth.me, token))
            if request.headers.get('origin') != origin:
                return response({'error':'same_origin_required'},403)
            if request.headers.get('content-type','').split(';')[0].strip().lower() != 'application/json':
                return response({'error':'json_required'},415)
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw)+len(chunk)>MAX_BODY:
                    return response({'error':'body_too_large'},413)
                raw.extend(chunk)
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError('invalid body')
            if path == '/api/auth/login' and set(body)=={'username','password'}:
                raw_token = await run_in_threadpool(auth.login,body['username'],body['password'],request.client.host if request.client else 'unknown')
                user = await run_in_threadpool(auth.me,raw_token)
                res = response(user)
                res.set_cookie(COOKIE,raw_token,max_age=SESSION_TTL,path='/',secure=True,httponly=True,samesite='strict')
                return res
            if path == '/api/auth/signup' and set(body)=={'username','password','invite'}:
                return response(await run_in_threadpool(auth.signup,body['username'],body['password'],body['invite']),201)
            if path == '/api/admin/invites' and set(body)=={'username','role'}:
                invite = await run_in_threadpool(auth.invite,token,body['username'],body['role'])
                return response({'invite':invite},201)
            if path in ('/api/auth/logout','/api/auth/logout-all') and not body:
                await run_in_threadpool(auth.logout,token,path.endswith('logout-all'))
                res = response({'ok':True})
                res.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
                return res
            return response({'error':'invalid_request'},400)
        except Denied as exc:
            code = exc.code
            if code in ('invalid_token','authentication_required','invalid_credentials'):
                return response({'error':'authentication_required'},401)
            return response({'error':code},429 if code=='rate_limited' else 403 if code=='forbidden' else 400)
        except (ValueError,TypeError):
            return response({'error':'invalid_request'},400)
        except Exception:
            return response({'error':'identity_service_unavailable'},503)

    routes = [Route('/api/auth/me',dispatch,methods=['GET'])]
    routes += [Route(p,dispatch,methods=['POST']) for p in ('/api/auth/login','/api/auth/signup','/api/auth/logout','/api/auth/logout-all','/api/admin/invites')]
    return Starlette(routes=routes,debug=False)


def app_factory():
    return create_app(Path(os.environ.get('GB_AUTH_DB', DEFAULT_DB)),os.environ['GB_AUTH_ORIGIN'])

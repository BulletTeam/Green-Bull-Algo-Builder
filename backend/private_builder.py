"""Serve one operator's standalone Builder through its own authenticated TLS origin."""
import argparse
from http.cookies import CookieError, SimpleCookie
from http.server import ThreadingHTTPServer
import importlib.util
import fcntl
import ipaddress
import json
import sqlite3
import os
from pathlib import Path
import ssl
import sys
from urllib.parse import parse_qs, urlsplit

from desk_auth import Denied, DeskAuth, SESSION_TTL

COOKIE = "__Host-gb_builder"
ACCOUNT = "/_session"
LOGIN = """<!doctype html><html lang="bn"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Green Bull লগইন</title>
<h1>Green Bull লগইন</h1><form method="post" action="/_session/login">
<label>ব্যবহারকারী <input name="username" autocomplete="username" required></label>
<label>পাসওয়ার্ড <input type="password" name="password" autocomplete="current-password" required></label>
<button>লগইন</button></form></html>"""
SIGNED_IN = """<!doctype html><html lang="bn"><meta charset="utf-8"><title>Green Bull অ্যাকাউন্ট</title>
<a href="/">Builder খুলুন</a><form method="post" action="/_session/logout"><button>লগআউট</button></form></html>"""


def handler_for(base, auth, owner, origin, *, review_session=None):
    authority = urlsplit(origin).netloc

    class PrivateHandler(base):
        def reply(self, status, body=b"", content_type="text/plain", *, location=None, cookie=None):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            if location:
                self.send_header("Location", location)
            if cookie is not None:
                token, age = cookie
                self.send_header("Set-Cookie", f"{COOKIE}={token}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={age}")
            self.end_headers()
            self.wfile.write(data)

        def dispatch(self, post):
            path = urlsplit(self.path).path
            origins = self.headers.get_all("Origin") or []
            if (self.headers.get_all("Host") != [authority]
                    or origins not in ([], [origin]) or (post and origins != [origin])
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                return self.reply(403, "Origin denied")
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get("Cookie", ""))
            except CookieError:
                pass
            token = cookies[COOKIE].value if COOKIE in cookies else ""
            if post and path == ACCOUNT + "/login":
                try:
                    if (self.headers.get_content_type() != "application/x-www-form-urlencoded"
                            or self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length") or []) != 1):
                        return self.reply(400, "Invalid login form")
                    length = int(self.headers["Content-Length"])
                    if not 0 < length <= 4096:
                        return self.reply(413)
                    form = parse_qs(self.rfile.read(length).decode(), strict_parsing=True, max_num_fields=2)
                    if set(form) != {"username", "password"} or form["username"][0].lower() != owner["username"]:
                        return self.reply(401, "Invalid login")
                    raw = auth.login(owner["username"], form["password"][0], self.client_address[0])
                    if auth.me(raw)["uid"] != owner["uid"]:
                        auth.logout(raw)
                        return self.reply(403)
                except Denied as exc:
                    return self.reply(429 if exc.code == "rate_limited" else 401, "Login unavailable")
                except (ValueError, UnicodeError):
                    return self.reply(400, "Invalid login form")
                return self.reply(303, location="/", cookie=(raw, SESSION_TTL))
            try:
                signed_in = auth.me(token)["uid"] == owner["uid"] if token else False
            except Denied:
                signed_in = False
            if not post and path == ACCOUNT:
                return self.reply(200, SIGNED_IN if signed_in else LOGIN, "text/html")
            if not signed_in:
                if not post and path in ("/", "/index.html"):
                    return self.reply(303, location=ACCOUNT)
                return self.reply(401, '{"error":"authentication_required"}', "application/json")
            if post and path == ACCOUNT + "/logout":
                try:
                    auth.logout(token)
                except Denied:
                    pass
                return self.reply(303, location=ACCOUNT, cookie=("", 0))
            if post and path == "/api/strategy/mapped-session" and review_session is not None:
                if (self.headers.get_content_type() != "application/json"
                        or self.headers.get("Transfer-Encoding")
                        or len(self.headers.get_all("Content-Length") or []) != 1):
                    return self.reply(400, b'{"error":"Expected a JSON draft"}', "application/json")
                try:
                    length = int(self.headers["Content-Length"])
                    if not 0 < length <= 132000:
                        return self.reply(413, b'{"error":"Draft size outside limit"}', "application/json")
                    result = review_session(json.loads(self.rfile.read(length)))
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
                    return self.reply(400, b'{"error":"Invalid instrument, date, timeframe or draft settings"}', "application/json")
                except sqlite3.Error:
                    return self.reply(503, b'{"error":"Historical archive read failed"}', "application/json")
                return self.reply(200, json.dumps(result, allow_nan=False), "application/json")
            # The legacy handlers have independent loopback Host/Origin checks.
            # Translate only after TLS authority, browser origin and session checks.
            del self.headers["Cookie"]
            self.headers.replace_header("Host", "127.0.0.1")
            if origins:
                self.headers.replace_header("Origin", "http://127.0.0.1")
            return super().do_POST() if post else super().do_GET()

        def do_GET(self):
            return self.dispatch(False)

        def do_POST(self):
            return self.dispatch(True)

    return PrivateHandler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--port", default=8443, type=int)
    parser.add_argument("--inst", default="N50")
    parser.add_argument("--market-only", action="store_true")
    parser.add_argument("--from", dest="start")
    parser.add_argument("--to", dest="end")
    args = parser.parse_args(argv)
    root = args.workspace.expanduser().resolve(strict=True)
    if not root.is_dir() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        parser.error("The workspace must be a private directory owned by this OS account")
    for name in ("auth", "market", "app", "vault"):
        folder = root / name
        if folder.is_symlink():
            parser.error("Workspace directories must not be symlinks")
    identity_db = root / "auth" / "identity.db"
    if not (root / "market" / "gb.db").is_file():
        parser.error("Provide the owner's market/gb.db snapshot before startup")
    if os.environ.get("GB_MONGO_URI"):
        parser.error("The private workspace requires its own SQLite store")
    if not identity_db.is_file():
        parser.error("Bootstrap the private workspace owner before starting the Builder")
    auth = DeskAuth(identity_db)
    with auth.tx() as connection:
        row = connection.execute("SELECT uid, username FROM identities WHERE role='owner' AND active=1").fetchone()
        if row is None:
            parser.error("An active workspace owner is required")
        owner = dict(row)
    if not 1 <= args.port <= 65535:
        parser.error("Invalid TLS port")
    host = owner["username"].replace("_", "-") + ".localhost"
    origin = "https://" + host + ((":" + str(args.port)) if args.port != 443 else "")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.cert, args.key)

    def private_server(address, base):
        if not ipaddress.ip_address(address[0]).is_loopback or address[1] != args.port:
            raise ValueError("The private Builder requires its configured loopback address")
        from gb_backend.strategy.mapped_session import review

        def review_session(request):
            return review(builder, root / "market", request)

        server = ThreadingHTTPServer(address, handler_for(base, auth, owner, origin, review_session=review_session))
        try:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        except BaseException:
            server.server_close()
            raise
        return server

    source = Path(__file__).resolve().parents[1] / "builder" / "algo_builder.py"
    spec = importlib.util.spec_from_file_location("gb_private_builder", source)
    # Legacy workers use HOME, cwd and process globals in addition to GB_DATA_DIR.
    # Bind them before executing module-level initialization.
    os.umask(0o077)
    os.chdir(root)
    os.environ.update(HOME=str(root), GB_HOME=str(root / "market"), GB_DATA_DIR=str(root / "app"),
                      GB_VAULT_DIR=str(root / "vault"))
    with (root / ".builder.lock").open("a") as workspace_lock:
        fcntl.flock(workspace_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        builder = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = builder
        spec.loader.exec_module(builder)
        builder.HTML = builder.HTML.replace("<body>", '<body data-private-builder="true">', 1).replace("</body>", '<a href="/_session">অ্যাকাউন্ট / লগআউট</a></body>', 1)
        forwarded = ["--db", str(root / "market"), "--inst", args.inst, "--port", str(args.port)]
        if args.market_only:
            forwarded.append("--market-only")
        if args.start:
            forwarded.extend(["--from", args.start])
        if args.end:
            forwarded.extend(["--to", args.end])
        builder.main(private_server, origin, forwarded)


if __name__ == "__main__":
    main()

"""Manual workspace and write-only credential configuration; no orders or quotes."""
import re
import uuid
from decimal import Decimal, localcontext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from contextlib import contextmanager
from desk_auth import Denied,username
from broker_vault import encrypt_token,decrypt_token,encrypt_profile,decrypt_profile
from groww_auth import exchange as groww_exchange,totp_code
import time
from kotak_readonly import authenticate,fetch_reports,NeoError,login_inputs
from threading import Lock
from kotak_quotes import attach_quotes
from groww_readonly import fetch_reports as groww_reports,client_code
from groww_quotes import attach as attach_groww_quotes,attach_holding_quotes
from kotak_portfolio_report import portfolio_totals
GROWW_FETCH_LOCK=Lock()

def groww_saved_fetch_once(profile,ucc,cached=None,*,valuation_exchange=None):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        expiry=None
        access=cached
        if access is None:
            access,expiry=groww_exchange(session,profile["access_token"],"totp-secret",profile["totp_secret"],return_expiry=True)
        report=attach_groww_quotes(session,access,groww_reports(session,access,ucc))
        if valuation_exchange:attach_holding_quotes(session,access,report,valuation_exchange)
        return report,access,expiry

def groww_fetch_once(access_token,ucc,*,valuation_exchange=None):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        report=attach_groww_quotes(session,access_token,groww_reports(session,access_token,ucc))
        if valuation_exchange:attach_holding_quotes(session,access_token,report,valuation_exchange)
        return report

from execution_safety import describe,assess
from order_intents import same_intent,public_intent
from routing_preferences import parse as parse_routing, public as public_routing, resolve_probe_route
from dedicated_feed_worker import FeedKey
from groww_chart_transport import chart_factory, market_chart_factory
from groww_market_window import market_window_seconds
from chart_sessions import CHART_INTERVALS
from groww_stream import GrowwLtpSnapshots
from paper_feed_probe import selected_source, sample_groww
from groww_paper_candles import bounds as paper_candle_bounds, fetch as fetch_paper_candles
from groww_paper_mapping import resolve_options
from groww_builder_feed import GrowwPaperFeed
from groww_instruments import download as download_groww_catalog, parse as parse_groww_catalog

def groww_paper_probe_once(access,ucc,exchange,spot_symbol,spot_token,now,min_dte,*,credential_reader=None):
    import requests
    paper_candle_bounds(now)
    with requests.Session() as session:
        session.trust_env=False
        catalog,_=parse_groww_catalog(download_groww_catalog(session))
        def read(ex,seg,symbol):
            if credential_reader is not None and credential_reader()!=(access,ucc):
                raise ValueError("paper source changed")
            sample=fetch_paper_candles(session,access,ucc,exchange=ex,segment=seg,groww_symbol=symbol,now=now)
            if credential_reader is not None and credential_reader()!=(access,ucc):
                raise ValueError("paper source changed")
            return sample
        return sample_groww(catalog,exchange=exchange,spot_symbol=spot_symbol,spot_token=spot_token,
            now=now,min_dte=min_dte,read=read,resolve=resolve_options,bounds=paper_candle_bounds)

import json

# One interactive broker fetch at a time per process; no queued retries.
KOTAK_FETCH_LOCK=Lock()

def kotak_fetch_once(consumer,mobile,ucc,totp,mpin):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        base,headers=authenticate(session,consumer,mobile,ucc,totp,mpin)
        return attach_quotes(session,base,consumer,fetch_reports(session,base,headers))


def kotak_open_read_session(consumer,mobile,ucc,totp,mpin):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        base,headers=authenticate(session,consumer,mobile,ucc,totp,mpin)
        return base,headers,attach_quotes(session,base,consumer,fetch_reports(session,base,headers))

def kotak_refresh_read_session(base,headers,consumer):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        return attach_quotes(session,base,consumer,fetch_reports(session,base,headers))


PROVIDERS=("upstox","dhan","angel","fyers","breeze","shoonya","kotak","zerodha","flattrade","groww")
def q(c,s,/,**p):return c.execute(text(s),p)
def uid(value):
    try:return uuid.UUID(value)
    except (ValueError,TypeError,AttributeError):raise Denied("invalid_id") from None
def ticker(symbol,exchange):
    if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol) or exchange not in ("NSE","BSE"):
        raise Denied("invalid_instrument")
    return symbol,exchange
def positive(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,6})?",value):
        raise Denied("invalid_number")
    n=Decimal(value)
    if n<=0:raise Denied("invalid_number")
    return n
def revision(value):
    if type(value) is not int or not 1<=value<2147483647:raise Denied("invalid_revision")
    return value

class WorkspaceMixin:
    def holdings(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"SELECT id,symbol,exchange,quantity,average_price,revision FROM gb_private.manual_holdings ORDER BY exchange,symbol LIMIT 101").mappings().all()
            result={"source":"manual_unverified","items":[{**dict(r),"id":str(r["id"]),"quantity":str(r["quantity"]),"average_price":str(r["average_price"])} for r in rows[:100]],"truncated":len(rows)>100}
            # Owner-scoped holdings and their stored-price evidence share one response.
            if hasattr(self,"manual_holding_valuation"):
                result["valuation"]=self.manual_holding_valuation(rows[:100],result["truncated"])
            return result
    def save_holding(self,token,b):
        sym,ex=ticker(b["symbol"],b["exchange"])
        qty,px=positive(b["quantity"]),positive(b["average_price"])
        try:
            with self.workspace(token) as (c,u):
                # Serialize additions per trader, so list size cannot grow without bound.
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="holdings:"+str(u))
                if "id" in b:
                    mid=uid(b["id"]);rev=revision(b["revision"])
                    result=q(c,"""UPDATE gb_private.manual_holdings SET symbol=:s,exchange=:e,quantity=:q,average_price=:p,
                    revision=revision+1,updated_at=clock_timestamp() WHERE id=:i AND revision=:r""",s=sym,e=ex,q=qty,p=px,i=mid,r=rev)
                    if result.rowcount!=1:raise Denied("stale_or_missing")
                else:
                    if q(c,"SELECT count(*) FROM gb_private.manual_holdings").scalar_one()>=100:raise Denied("workspace_limit")
                    mid=uuid.uuid4()
                    q(c,"INSERT INTO gb_private.manual_holdings(owner_id,id,symbol,exchange,quantity,average_price) VALUES(:u,:i,:s,:e,:q,:p)",u=u,i=mid,s=sym,e=ex,q=qty,p=px)
                    rev=0
        except IntegrityError:raise Denied("duplicate_instrument") from None
        return {"id":str(mid),"revision":rev+1}
    def remove_holding(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.manual_holdings WHERE id=:i AND revision=:r",i=uid(b["id"]),r=revision(b["revision"])).rowcount!=1:raise Denied("stale_or_missing")
        return {"ok":True}
    def watchlist(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"SELECT id,symbol,exchange FROM gb_private.watch_items ORDER BY exchange,symbol LIMIT 100").mappings().all()
            return {"items":[{**dict(r),"id":str(r["id"])} for r in rows]}
    def add_watch(self,token,b):
        s,e=ticker(b["symbol"],b["exchange"])
        with self.workspace(token) as (c,u):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="watch:"+str(u))
            existing=q(c,"SELECT id FROM gb_private.watch_items WHERE symbol=:s AND exchange=:e",s=s,e=e).scalar()
            if existing:return {"id":str(existing)}
            if q(c,"SELECT count(*) FROM gb_private.watch_items").scalar_one()>=100:raise Denied("workspace_limit")
            mid=uuid.uuid4()
            q(c,"INSERT INTO gb_private.watch_items(owner_id,id,symbol,exchange) VALUES(:u,:i,:s,:e)",u=u,i=mid,s=s,e=e)
        return {"id":str(mid)}
    def remove_watch(self,token,b):
        with self.workspace(token) as (c,u):
            if q(c,"DELETE FROM gb_private.watch_items WHERE id=:i",i=uid(b["id"])).rowcount!=1:raise Denied("not_found")
        return {"ok":True}
    def assign_broker(self,token,b):
        if self.accounts is None:raise Denied("account_service_unavailable")
        name=username(b["username"]);provider=b["provider"];account=b["account"]
        if provider not in PROVIDERS or not isinstance(account,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,127}",account):
            raise Denied("invalid_account")
        if provider=="groww":
            try:client_code(account)
            except NeoError:raise Denied("invalid_account") from None
        mid=uuid.uuid4()
        with self.mutate() as i:
            actor=self.principal(i,token)
            if actor["role"]!="owner":raise Denied("forbidden")
            target=q(i,"SELECT uid FROM gb_identity.users WHERE username=:n AND active AND role IN ('owner','trader','team_lead') FOR SHARE",n=name).scalar()
            if target is None:raise Denied("invalid_account_owner")
            try:
                with self.accounts.transaction() as c:
                    q(c,"""INSERT INTO gb_private.broker_accounts(account_id,owner_id,provider,canonical_account_id,assigned_by,assigned_at)
                      VALUES(:i,:u,:p,:a,:actor,clock_timestamp())""",i=mid,u=target,p=provider,a=account,actor=actor["uid"])
            except IntegrityError:raise Denied("account_already_assigned") from None
        return {"id":str(mid),"verified":False}
    def broker_accounts(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"""SELECT a.account_id,a.provider,a.canonical_account_id,a.verified_at,
              EXISTS(SELECT 1 FROM gb_private.broker_credentials v WHERE v.account_id=a.account_id AND v.owner_id=a.owner_id) AS configured
              FROM gb_private.broker_accounts a ORDER BY a.provider,a.account_id LIMIT 100""").mappings().all()
            return {"items":[{"id":str(r["account_id"]),"provider":r["provider"],"account":r["canonical_account_id"],"configured":r["configured"],"verified":False,"live_orders_enabled":False} for r in rows],
                    "vault_available":self.broker_key is not None}
    def routing_preferences(self,token):
        with self.workspace(token) as (c,u):
            row=q(c,"""SELECT data_mode,data_account_id,backup_account_id,execution_account_id,revision
                FROM gb_private.routing_preferences WHERE owner_id=:u""",u=u).mappings().first()
            return public_routing(row)

    def save_routing_preferences(self,token,b):
        p=parse_routing(b)
        with self.workspace(token) as (c,u):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="routing:"+str(u))
            for account in (p["data_account_id"],p["backup_account_id"],p["execution_account_id"]):
                if account is not None and q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",u=u,i=account).scalar() is None:
                    raise Denied("not_found")
            old=q(c,"SELECT revision FROM gb_private.routing_preferences WHERE owner_id=:u",u=u).scalar()
            if (old or 0)!=p["revision"] or old==2147483647:
                raise Denied("stale_or_missing")
            row=q(c,"""INSERT INTO gb_private.routing_preferences
                (owner_id,data_mode,data_account_id,backup_account_id,execution_account_id,revision)
                VALUES(:u,:data_mode,:data_account_id,:backup_account_id,:execution_account_id,1)
                ON CONFLICT(owner_id) DO UPDATE SET data_mode=excluded.data_mode,
                  data_account_id=excluded.data_account_id,backup_account_id=excluded.backup_account_id,
                  execution_account_id=excluded.execution_account_id,
                  revision=gb_private.routing_preferences.revision+1
                RETURNING data_mode,data_account_id,backup_account_id,execution_account_id,revision""",
                u=u,**{k:v for k,v in p.items() if k!="revision"}).mappings().one()
            return public_routing(row)

    def safety_policies(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"""SELECT a.account_id,s.max_quantity,s.max_gross,s.emergency_latched
              FROM gb_private.broker_accounts a LEFT JOIN gb_private.execution_safety s
              ON s.owner_id=a.owner_id AND s.account_id=a.account_id
              WHERE a.owner_id=:u ORDER BY a.account_id LIMIT 100""",u=u).mappings().all()
            return {"items":[{"id":str(r["account_id"]),**describe(r)} for r in rows],"live_orders_enabled":False}

    def save_safety_policy(self,token,b):
        mid=uid(b["id"])
        qty=b["max_quantity"]
        if type(qty) is not int or not 1<=qty<=999999999:raise Denied("invalid_quantity_limit")
        gross=positive(b["max_gross"])
        with self.workspace(token) as (c,u):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",u=u,i=mid).scalar() is None:
                raise Denied("not_found")
            row=q(c,"""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
              VALUES(:u,:i,:n,:g) ON CONFLICT(owner_id,account_id) DO UPDATE
              SET max_quantity=excluded.max_quantity,max_gross=excluded.max_gross,updated_at=clock_timestamp()
              RETURNING max_quantity,max_gross,emergency_latched""",u=u,i=mid,n=qty,g=gross).mappings().one()
            return describe(row)

    def latch_emergency(self,token,b):
        mid=uid(b["id"])
        with self.workspace(token) as (c,u):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",u=u,i=mid).scalar() is None:
                raise Denied("not_found")
            row=q(c,"""INSERT INTO gb_private.execution_safety(owner_id,account_id,emergency_latched)
              VALUES(:u,:i,true) ON CONFLICT(owner_id,account_id) DO UPDATE
              SET emergency_latched=true,updated_at=clock_timestamp()
              RETURNING max_quantity,max_gross,emergency_latched""",u=u,i=mid).mappings().one()
            return describe(row)

    def preview_order(self, token, body):
        with self.workspace(token) as (connection, owner):
            return self._preview_order(connection,owner,body)

    def _preview_order(self,connection,owner,body):
        account_id = uid(body["account_id"])
        provider = q(connection, """SELECT provider FROM gb_private.broker_accounts
            WHERE account_id=:account AND owner_id=:owner""",
            account=account_id, owner=owner).scalar()
        if provider is None:
            raise Denied("not_found")
        symbol, exchange = ticker(body["symbol"], body["exchange"])
        side = body["side"]
        quantity = body["quantity"]
        if side not in ("buy", "sell") or type(quantity) is not int or not 1 <= quantity <= 999999999:
            raise Denied("invalid_order")
        price = positive(body["limit_price"])
        with localcontext() as ctx:
            ctx.prec = 32
            gross = price * quantity
        policy=describe(q(connection,"""SELECT max_quantity,max_gross,emergency_latched FROM gb_private.execution_safety
            WHERE owner_id=:owner AND account_id=:account""",owner=owner,account=account_id).mappings().first())
        return {"safety":assess(policy,quantity,gross),"mode": "preview", "account_id": str(account_id), "provider": provider,
                "symbol": symbol, "exchange": exchange, "side": side, "quantity": quantity,
                "limit_price": str(price), "gross_value": format(gross, "f"),
                "live_orders_enabled": False}

    def record_order_intent(self,token,body):
        request_id=uid(body["request_id"])
        with self.workspace(token) as (c,u):
            # Serialize journal appends per owner across server processes.
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="intent:"+str(u))
            preview=self._preview_order(c,u,body)
            row=q(c,"SELECT * FROM gb_private.order_intents WHERE owner_id=:u AND request_id=:r",
                  u=u,r=request_id).mappings().first()
            if row:
                if not same_intent(row,preview):raise Denied("idempotency_conflict")
                return public_intent(row)
            if q(c,"SELECT count(*) FROM gb_private.order_intents WHERE owner_id=:u",u=u).scalar_one()>=1000:
                raise Denied("intent_journal_limit")
            row=q(c,"""INSERT INTO gb_private.order_intents(owner_id,request_id,account_id,symbol,exchange,side,
                  quantity,limit_price,safety_at_record) VALUES(:u,:r,:a,:s,:e,:side,:n,:p,CAST(:safety AS jsonb))
                  RETURNING *""",u=u,r=request_id,a=uid(preview["account_id"]),s=preview["symbol"],
                  e=preview["exchange"],side=preview["side"],n=preview["quantity"],p=Decimal(preview["limit_price"]),
                  safety=json.dumps(preview["safety"])).mappings().one()
            return public_intent(row)

    def order_intents(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"""SELECT * FROM gb_private.order_intents WHERE owner_id=:u
                         ORDER BY created_at DESC,request_id LIMIT 101""",u=u).mappings().all()
            return {"items":[public_intent(row) for row in rows[:100]],"truncated":len(rows)>100,
                    "live_orders_enabled":False}

    def kotak_snapshot(self,token,b):
        return self._kotak_snapshot(token,b,"once")

    def kotak_session_start(self,token,b):
        return self._kotak_snapshot(token,b,"start")

    def kotak_session_refresh(self,token,b):
        return self._kotak_snapshot(token,b,"refresh")

    def kotak_session_stop(self,token,b):
        mid=uid(b["id"])
        if not KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                self.kotak_sessions.discard(account=mid,owner=owner)
            return {"ok":True,"live_orders_enabled":False}
        finally:KOTAK_FETCH_LOCK.release()

    def _kotak_snapshot(self,token,b,mode):
        """Owner-scoped read-only fetch, optional short memory-only reuse."""
        mid=uid(b["id"])
        if self.broker_key is None:raise Denied("broker_vault_unavailable")

        def account(c,owner):
            return q(c,"""SELECT a.canonical_account_id,v.envelope
                FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                ON v.owner_id=a.owner_id AND v.account_id=a.account_id
                WHERE a.account_id=:i AND a.owner_id=:u AND a.provider='kotak'""",
                i=mid,u=owner).mappings().first()

        with self.workspace(token) as (c,owner):
            row=account(c,owner)
            if row is None:raise Denied("not_found")
            ucc=row["canonical_account_id"]
            envelope=bytes(row["envelope"])
        # Never hold database transactions during broker network I/O.
        if not KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            entry=None
            renewed=False
            if mode=="auto":
                # Check retained status under the same fetch lock as authentication.
                with self.workspace(token) as (c,after):
                    current=account(c,after)
                    if (after!=owner or current is None or
                        current["canonical_account_id"]!=ucc or bytes(current["envelope"])!=envelope):
                        raise Denied("stale_or_missing")
                    remaining=self.kotak_sessions.auto_remaining(owner,mid,envelope)
                    if remaining is not None:
                        return {"session_retained":True,"remaining_seconds":remaining,"refresh_available":True}
            if mode=="refresh":
                try:entry=self.kotak_sessions.take(token,mid,owner,envelope)
                except Denied as exc:
                    if exc.code!="kotak_session_required":
                        raise
                    # Recheck the authenticated account under the fetch lock
                    # before consuming the marker or attempting a broker login.
                    with self.workspace(token) as (c,after):
                        current=account(c,after)
                        if (after!=owner or current is None or
                            current["canonical_account_id"]!=ucc or bytes(current["envelope"])!=envelope):
                            raise Denied("stale_or_missing")
                        if not self.kotak_sessions.claim_expired_auto(owner,mid,envelope):
                            raise Denied("kotak_session_required")
                    # Only a naturally expired, previously opted-in automatic
                    # session gets one reauthentication attempt. No blind retry.
                    mode="auto"
                    renewed=True
            if mode=="refresh":
                try:consumer=decrypt_token(self.broker_key,owner,mid,"kotak",envelope)
                except (ValueError,KeyError):
                    self.kotak_sessions.discard(owner=owner,account=mid)
                    raise Denied("broker_vault_unavailable") from None
            else:
                self.kotak_sessions.discard(owner=owner,account=mid)
                try:
                    profile=decrypt_profile(self.broker_key,owner,mid,"kotak",envelope)
                    consumer=profile["access_token"]
                    if mode=="auto":
                        if not profile.get("auto_connect"):raise Denied("broker_setup_required")
                        args=login_inputs(consumer,profile["mobile"],ucc,totp_code(profile["totp_secret"],time.time()),profile["mpin"])
                    else:args=login_inputs(consumer,b["mobile"],ucc,b["totp"],b["mpin"])
                except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
                except NeoError as exc:raise Denied(str(exc)) from None
            try:
                if mode in ("start","auto"):base,headers,report=kotak_open_read_session(*args)
                elif mode=="refresh":report=kotak_refresh_read_session(entry.base,entry.headers,consumer)
                else:report=kotak_fetch_once(*args)
            except NeoError as exc:
                self.kotak_sessions.discard(owner=owner,account=mid)
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("kotak_"+str(exc)) from None
            session_ok=not any(not item["ok"] and item.get("error") in
                ("authentication_denied","rate_limited","transport_or_response_failure","broker_http_failure","response_timeout")
                for item in report["reports"].values())
            if report.get("market_quotes",{}).get("error") in ("authentication_denied","rate_limited"):
                session_ok=False
            if mode=="auto" and report.get("complete") is not True:session_ok=False
            try:
                with self.workspace(token) as (c,owner_after):
                    current=account(c,owner_after)
                    if (owner_after!=owner or current is None or
                        current["canonical_account_id"]!=ucc or bytes(current["envelope"])!=envelope):
                        raise Denied("stale_or_missing")
                    if mode=="refresh" and not self.kotak_sessions.valid(token,mid,entry):
                        raise Denied("kotak_session_required")
                    if mode in ("start","auto") and session_ok:
                        self.kotak_sessions.put(token,mid,owner,envelope,base,headers,auto=mode=="auto")
            except Exception:
                self.kotak_sessions.discard(owner=owner,account=mid)
                raise
            if not session_ok:self.kotak_sessions.discard(owner=owner,account=mid)
            report["refresh_available"]=mode in ("start","refresh","auto") and session_ok
            report["session_renewed"]=renewed and session_ok
            report["account_id"]=str(mid)
            report["portfolio_totals"]=portfolio_totals(report)
            for kind,item in report["reports"].items():
                if item["ok"] and kind!="limits":
                    item["count"]=len(item["data"])
                    item["truncated"]=item["count"]>200
                    item["data"]=item["data"][:200]
            return report
        finally:
            KOTAK_FETCH_LOCK.release()

    def _chart_account(self,c,owner,account):
        return q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
            FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
            ON a.owner_id=v.owner_id AND a.account_id=v.account_id
            WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'
            FOR SHARE OF v""",u=owner,i=account).mappings().first()

    @staticmethod
    @contextmanager
    def _paper_transport_guard():
        # Same process-wide authenticated broker budget as existing read probes.
        if not GROWW_FETCH_LOCK.acquire(blocking=False):
            raise ValueError("Groww paper transport busy")
        try:yield
        finally:GROWW_FETCH_LOCK.release()

    def _paper_route_selection(self,c,owner,mid,rev,role,override):
        saved=q(c,"""SELECT data_mode,data_account_id,backup_account_id,execution_account_id,revision
            FROM gb_private.routing_preferences WHERE owner_id=:u""",u=owner).mappings().first()
        if saved is None:raise Denied("select_own_data_account_first")
        if saved["revision"]!=rev:raise Denied("stale_or_missing")
        route=resolve_probe_route(saved,rev,override)
        try:selected_source(route,mid,role)
        except ValueError:raise Denied("select_own_data_account_first") from None
        # Validate every account in the explicit route, even the accounts
        # not contacted during this read-only preflight.
        providers={}
        for field in ("data_account_id","backup_account_id","execution_account_id"):
            account=route[field]
            if account is None:continue
            provider=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",
                u=owner,i=account).scalar()
            if provider is None:raise Denied("not_found")
            providers[field]=provider
        binding={**public_routing(route),"source_role":role,"scope":"temporary_override" if override is not None else "saved_default",
                 "providers":providers}
        provider=providers["data_account_id" if role=="primary" else "backup_account_id"]
        if provider!="groww":raise Denied("paper_feed_probe_unsupported")
        row=self._chart_account(c,owner,mid)
        if row is None:raise Denied("connect_saved_broker_first")
        envelope=bytes(row["envelope"])
        status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
        if status is None:raise Denied("connect_saved_broker_first")
        return row["canonical_account_id"],envelope,bytes(row["groww_session"]),status,binding


    def _bound_paper_credentials(self,owner,mid,ucc,envelope,issued):
        """Trusted in-process callback. No browser token or persisted plaintext.
        A replaced/expired/revoked issued session requires explicit rebind;
        never silently switch to another session after a revocation.
        """
        guard=Lock()
        invalid=False
        def credentials():
            nonlocal invalid
            with guard:
                if invalid:raise ValueError("paper credential binding invalidated")
                try:
                    with self.paper_worker_workspace(owner) as c:
                        row=self._chart_account(c,owner,mid)
                        if (row is None or row["canonical_account_id"]!=ucc
                                or bytes(row["envelope"])!=envelope
                                or row["groww_session"] is None
                                or bytes(row["groww_session"])!=issued):
                            raise ValueError("paper credential binding changed")
                        status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
                        if status is None:raise ValueError("paper broker session expired")
                        return status.access,ucc
                except (Denied,SQLAlchemyError,ValueError):
                    invalid=True
                    raise ValueError("paper credential binding invalidated; reconcile before rebind") from None
        return credentials

    def _bind_paper_worker(self,token,b):
        """Resolve the authenticated owner and pinned feed together."""
        if not isinstance(b,dict) or not {"id","routing_revision"}<=set(b)<={"id","routing_revision","source_role","route_override"}:
            raise ValueError("invalid paper binding fields")
        mid=uid(b["id"]);rev=revision(b["routing_revision"])
        role=b.get("source_role","primary");override=b.get("route_override")
        if role not in ("primary","backup") or ("route_override" in b and override is None):
            raise Denied("invalid_route_override")
        with self.workspace(token) as (c,owner):
            ucc,envelope,issued,_,binding=self._paper_route_selection(c,owner,mid,rev,role,override)
        credentials=self._bound_paper_credentials(owner,mid,ucc,envelope,issued)
        return owner,binding,GrowwPaperFeed(credentials,transport_guard=self._paper_transport_guard)

    def bind_paper_worker_feed(self,token,b):
        _,binding,feed=self._bind_paper_worker(token,b)
        return binding,feed

    def start_bound_paper_run(self,token,b,*,engine,dataset,instrument,strategy_id,settings,name=None,band=3,
                              clock=None,sleeper=None):
        """Trusted host call, not an HTTP route. Dataset/settings supplied by the host."""
        from pg_paper_checkpoints import PgPaperCheckpoints
        owner,binding,feed=self._bind_paper_worker(token,b)
        store=PgPaperCheckpoints(self,owner,binding)
        run_id=engine.start_bound_paper_run(str(owner),binding,feed,store,dataset,instrument,
            str(uid(strategy_id)),settings,name=name,band=band,clock=clock,sleeper=sleeper)
        return {"run_id":run_id,"execution_mode":"paper","route_binding":binding,"live_orders_enabled":False}

    def paper_strategy_templates(self,token):
        from pg_paper_start import templates
        with self.workspace(token) as (c,owner):
            return {**templates(c,owner),"warmup_configured":callable(getattr(self,"paper_warmup",None)),
                    "live_orders_enabled":False}

    def start_paper_template(self,token,b):
        from pg_paper_start import selected_template
        # Resolve the explicitly selected immutable strategy under owner RLS.
        with self.workspace(token) as (c,owner):
            template=selected_template(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"])
            if q(c,"SELECT 1 FROM gb_private.strategy_runs WHERE owner_id=:u AND status='running'",u=owner).scalar():
                raise Denied("paper_run_already_active")
        loader=getattr(self,"paper_warmup",None)
        if not callable(loader):raise Denied("warmup_unavailable")
        route=b["route"]
        if not isinstance(route,dict):raise Denied("invalid_route_override")
        # Validate selected broker before loading history; start revalidates it.
        self._bind_paper_worker(token,route)
        engine,dataset=loader(template["instrument"])
        try:
            return self.start_bound_paper_run(token,route,engine=engine,dataset=dataset,**template)
        except IntegrityError:
            raise Denied("paper_run_already_active") from None

    def recover_bound_paper_run(self,token,b,*,clock=None,sleeper=None):
        from pg_paper_checkpoints import recovery_candidate,PgPaperCheckpoints
        run_id=uid(b["run_id"]);version=b["version"]
        with self.workspace(token) as (c,owner):
            row=recovery_candidate(c,owner,run_id,version)
        if row["stop_requested"]:raise Denied("recovery_not_available")
        loader=getattr(self,"paper_warmup",None)
        if not callable(loader):raise Denied("warmup_unavailable")
        route=row["route_binding"];role=route["source_role"]
        request={"id":route["data_account_id" if role=="primary" else "backup_account_id"],
                 "routing_revision":route["revision"],"source_role":role}
        if route["scope"]=="temporary_override":
            request["route_override"]={k:route[k] for k in ("data_account_id","backup_account_id","execution_account_id")}
        actual_owner,binding,feed=self._bind_paper_worker(token,request)
        if actual_owner!=owner or binding!=route:raise Denied("recovery_not_available")
        engine,dataset=loader(row["instrument"])
        store=PgPaperCheckpoints(self,owner,binding)
        sid=engine.recover_bound_paper_run(str(owner),binding,feed,store,dataset,row["snapshot"],version,
                                          clock=clock,sleeper=sleeper)
        return {"run_id":sid,"execution_mode":"paper","live_orders_enabled":False}

    def interrupt_bound_paper_run(self,token,b):
        from pg_paper_checkpoints import interrupt_expired
        with self.workspace(token) as (c,owner):
            return interrupt_expired(c,owner,uid(b["run_id"]),b["version"])

    def bound_paper_runs(self,token):
        from pg_paper_checkpoints import list_runs
        with self.workspace(token) as (c,owner):
            return list_runs(c,owner)

    def stop_bound_paper_run(self,token,b):
        from pg_paper_checkpoints import request_stop
        with self.workspace(token) as (c,owner):
            return request_stop(c,owner,uid(b["run_id"]))

    def _run_observation_scope(self,c,owner,run_id):
        from datetime import date
        from hashlib import sha256
        from groww_paper_candles import IST
        row=q(c,"""SELECT instrument,route_binding,snapshot,execution_mode
            FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r""",
            u=owner,r=run_id).mappings().first()
        if row is None:raise Denied("not_found")
        s=row["snapshot"];route=row["route_binding"];role=route["source_role"]
        now=self.groww_sessions.clock()
        day=(now.astimezone(IST).date()-date(1970,1,1)).days
        if row["execution_mode"]!="paper" or s.get("feed_day")!=day:
            raise Denied("run_observation_unavailable")
        spot=s.get("chart_spot")
        identity={"N50":("NSE","NIFTY"),"BN":("NSE","BANKNIFTY"),"SEN":("BSE","SENSEX")}.get(row["instrument"])
        if (not isinstance(spot,dict) or identity is None or
                (spot.get("exchange"),spot.get("trading_symbol"))!=identity
                or spot.get("segment")!="CASH" or spot.get("groww_symbol")!="-".join(identity)):
            raise Denied("run_observation_unavailable")
        sub={k:spot[k] for k in ("exchange","segment","exchange_token")}
        GrowwLtpSnapshots([sub])
        mid=uid(route["data_account_id" if role=="primary" else "backup_account_id"])
        override={k:route[k] for k in ("data_account_id","backup_account_id","execution_account_id")} if route["scope"]=="temporary_override" else None
        ucc,envelope,issued,status,binding=self._paper_route_selection(c,owner,mid,route["revision"],role,override)
        if binding!=route:raise Denied("stale_or_missing")
        rev=sha256(issued+run_id.bytes).hexdigest()
        instrument=tuple(sub[k] for k in ("exchange","segment","exchange_token"))
        return FeedKey(owner,mid,"groww"),rev,instrument,status,ucc,now

    def start_run_observation(self,token,b):
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            key,rev,inst,status,ucc,now=self._run_observation_scope(c,owner,run_id)
            seconds=market_window_seconds(now,status.expires_at)
            factory=market_chart_factory(status.access,ucc,seconds=seconds)
            started=self.chart_sessions.start(key,rev,inst,60,factory,mode="strategy_run_observation")
        return {"run_id":str(run_id),"started":started,"max_session_seconds":seconds,
                "data_account_id":str(key.account),"execution_eligible":False,"live_orders_enabled":False}

    def read_run_observation(self,token,b):
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            key,rev,_,_,_,_=self._run_observation_scope(c,owner,run_id)
            result=self.chart_sessions.snapshot(key,rev)
        return {**result,"run_id":str(run_id),"data_account_id":str(key.account),
                "execution_eligible":False,"live_orders_enabled":False}

    def stop_run_observation(self,token,b):
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            key,rev,_,_,_,_=self._run_observation_scope(c,owner,run_id)
            stopped=self.chart_sessions.stop(key,rev)
        return {"run_id":str(run_id),"stopped":stopped,"live_orders_enabled":False}

    def bound_paper_chart(self,token,b):
        from pg_paper_checkpoints import read_chart
        with self.workspace(token) as (c,owner):
            return read_chart(c,owner,uid(b["run_id"]))

    def bound_paper_run(self,token,run_id):
        from pg_paper_checkpoints import read_run
        with self.workspace(token) as (c,owner):
            return read_run(c,owner,uid(run_id))

    def paper_feed_probe(self,token,b):
        mid=uid(b["id"])
        rev=revision(b["routing_revision"])
        role=b.get("source_role","primary")
        override=b.get("route_override")
        if role not in ("primary","backup") or ("route_override" in b and override is None):
            raise Denied("invalid_route_override")
        exchange,spot_symbol,spot_token,min_dte=(b[k] for k in ("exchange","spot_symbol","spot_token","min_dte"))
        if (exchange not in ("NSE","BSE") or not isinstance(spot_symbol,str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,79}",spot_symbol)
                or not isinstance(spot_token,str) or not re.fullmatch(r"[0-9]{1,20}",spot_token)
                or type(min_dte) is not int or not 0<=min_dte<=365):
            raise Denied("invalid_instrument")
        if self.broker_key is None:raise Denied("broker_vault_unavailable")

        def selected(c,owner):
            return self._paper_route_selection(c,owner,mid,rev,role,override)

        if not GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                ucc,envelope,issued,status,binding=selected(c,owner)
                now=self.groww_sessions.clock()
            try:
                credentials=self._bound_paper_credentials(owner,mid,ucc,envelope,issued)
                result=groww_paper_probe_once(status.access,ucc,exchange,spot_symbol,spot_token,now,min_dte,
                    credential_reader=credentials)
            except NeoError as exc:
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("paper_feed_broker_unavailable") from None
            except ValueError:raise Denied("paper_feed_sample_invalid") from None
            with self.workspace(token) as (c,after):
                if after!=owner:raise Denied("stale_or_missing")
                current=selected(c,after)
                if current[:3]!=(ucc,envelope,issued) or current[4]!=binding:raise Denied("stale_or_missing")
            return {**result,"data_account_id":str(mid),"routing_revision":rev,"route_binding":binding,
                "sample_requested_at":now.isoformat(),"paper_ready":False,"execution_eligible":False,"live_orders_enabled":False}
        finally:GROWW_FETCH_LOCK.release()

    def start_groww_chart(self,token,b):
        return self._start_groww_chart(token,b,market_window=False)

    def start_groww_market_chart(self,token,b):
        return self._start_groww_chart(token,b,market_window=True)

    def _start_groww_chart(self,token,b,*,market_window):
        mid=uid(b["id"])
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        subscription={k:b[k] for k in ("exchange","segment","exchange_token")}
        instrument=tuple(subscription[k] for k in ("exchange","segment","exchange_token"))
        GrowwLtpSnapshots([subscription])
        interval=b["interval_seconds"]
        if type(interval) is not int or interval not in CHART_INTERVALS:
            raise Denied("invalid_interval")
        with self.workspace(token) as (c,owner):
            row=self._chart_account(c,owner,mid)
            if row is None:raise Denied("not_found")
            envelope=bytes(row["envelope"])
            try:profile=decrypt_profile(self.broker_key,owner,mid,"groww",envelope)
            except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
            seconds=120
            if profile.get("auto_connect") is True:
                status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
                if status is None:raise Denied("connect_saved_broker_first")
                access=status.access
                now=self.groww_sessions.clock()
                if market_window:
                    try:seconds=market_window_seconds(now,status.expires_at)
                    except ValueError as exc:raise Denied(str(exc)) from None
                else:
                    seconds=min(seconds,int((status.expires_at-now).total_seconds()))
                    if seconds<5:raise Denied("connect_saved_broker_first")
            else:
                if market_window:raise Denied("verified_saved_session_required")
                access=profile["access_token"]
            key=FeedKey(owner,mid,"groww")
            rev=self.groww_sessions.revision(bytes(row["groww_session"] or envelope))
            mode="market_window_observation" if market_window else "bounded_diagnostic"
            transport=market_chart_factory if market_window else chart_factory
            factory=transport(access,row["canonical_account_id"],seconds=seconds)
            started=self.chart_sessions.start(key,rev,instrument,interval,factory,mode=mode)
        return {"started":started,"mode":mode,"max_session_seconds":seconds,
                "execution_eligible":False,"live_orders_enabled":False}

    def groww_chart_snapshot(self,token,b):
        mid=uid(b["id"])
        with self.workspace(token) as (c,owner):
            row=self._chart_account(c,owner,mid)
            if row is None:raise Denied("not_found")
            result=self.chart_sessions.snapshot(FeedKey(owner,mid,"groww"),
                self.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"])))
            return {"mode":"bounded_diagnostic",**result,"live_orders_enabled":False}

    def stop_groww_chart(self,token,b):
        mid=uid(b["id"])
        with self.workspace(token) as (c,owner):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i AND provider='groww'",
                 u=owner,i=mid).scalar() is None:raise Denied("not_found")
            stopped=self.chart_sessions.stop(FeedKey(owner,mid,"groww"))
        return {"stopped":stopped,"live_orders_enabled":False}

    def groww_snapshot(self,token,b):
        mid=uid(b["id"])
        exchange=b.get("valuation_exchange")
        if "valuation_exchange" in b and exchange not in ("NSE","BSE"):raise ValueError("invalid valuation exchange")
        options={"valuation_exchange":exchange} if exchange else {}
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        def account(c,u):
            return q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
              FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
              ON a.owner_id=v.owner_id AND a.account_id=v.account_id
              WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'""",
              u=u,i=mid).mappings().first()
        if not GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                row=account(c,owner)
                if row is None:raise Denied("not_found")
                envelope=bytes(row["envelope"]);ucc=row["canonical_account_id"]
            try:profile=decrypt_profile(self.broker_key,owner,mid,"groww",envelope)
            except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
            saved=profile.get("auto_connect") is True
            prior = row["groww_session"]
            def replace_session(c, value):
                changed = q(c, """UPDATE gb_private.broker_credentials SET groww_session=:v
                    WHERE owner_id=:u AND account_id=:i AND envelope=:e
                    AND groww_session IS NOT DISTINCT FROM CAST(:prior AS bytea)""",
                    v=value, u=owner, i=mid, e=envelope, prior=prior)
                if changed.rowcount != 1:
                    raise Denied("stale_or_missing")
                # Stop the old revision before releasing the credential row lock.
                self.chart_sessions.invalidate(owner=owner,account=mid)
            access=expiry=None
            try:
                if saved:
                    retained=self.groww_sessions.read(owner,mid,envelope,prior)
                    cached=retained.access if retained else None
                    report,access,expiry=groww_saved_fetch_once(profile,ucc,cached,**options)
                else:report=groww_fetch_once(profile["access_token"],ucc,**options)
            except (ValueError,KeyError):
                if prior is not None:
                    with self.workspace(token) as (c,_):replace_session(c,None)
                raise Denied("broker_vault_unavailable") from None
            except NeoError as exc:
                if prior is not None:
                    with self.workspace(token) as (c,_):replace_session(c,None)
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("groww_"+str(exc)) from None
            # Never expose a result unless the original owner/session/credential remain valid.
            with self.workspace(token) as (c,after):
                row=account(c,after)
                if after!=owner or row is None or row["canonical_account_id"]!=ucc or bytes(row["envelope"])!=envelope:
                    raise Denied("stale_or_missing")
                if saved:
                    if (report.get("account_ucc_matched") is True and report.get("complete") is True
                            and not report.get("holdings_valuation",{}).get("broker_failure")):
                        if cached is None:
                            replace_session(c,self.groww_sessions.encode(owner,mid,envelope,access,expiry))
                        elif row["groww_session"] != prior:
                            raise Denied("stale_or_missing")
                    else:replace_session(c,None)
            report["account_id"]=str(mid)
            report["portfolio_totals"]=portfolio_totals(report)
            for item in report["reports"].values():
                if item["ok"] and isinstance(item["data"],list):
                    item["count"]=len(item["data"])
                    item["truncated"]=item["count"]>200
                    item["data"]=item["data"][:200]
            return report
        finally:GROWW_FETCH_LOCK.release()

    def connect_saved_broker(self,token,b):
        """One owner-scoped read-only activation; never return secrets or full reports."""
        mid=uid(b["id"])
        with self.workspace(token) as (c,u):
            row=q(c,"""SELECT a.provider,v.envelope,v.groww_session FROM gb_private.broker_accounts a
                LEFT JOIN gb_private.broker_credentials v ON a.account_id=v.account_id AND a.owner_id=v.owner_id
                WHERE a.account_id=:i AND a.owner_id=:u""",i=mid,u=u).mappings().first()
            if row is None:raise Denied("not_found")
            provider=row["provider"]
            if provider=="groww" and row["envelope"] is not None:
                status=self.groww_sessions.read(u,mid,bytes(row["envelope"]),row["groww_session"])
                if status is not None:
                    return {"id":str(mid),"provider":provider,"status":"session_retained",
                            "last_verified_at":status.verified_at.isoformat(),"expires_at":status.expires_at.isoformat(),
                            "account_verified":True,"refresh_available":False,
                            "live_orders_enabled":False,"execution_eligible":False}
        if provider=="groww":
            report=self.groww_snapshot(token,{"id":str(mid)})
            verified=report.get("account_ucc_matched") is True
            connected=verified and report.get("complete") is True
        elif provider=="kotak":
            report=self._kotak_snapshot(token,{"id":str(mid)},"auto")
            if report.get("session_retained") is True:
                return {"id":str(mid),"provider":provider,"status":"session_retained",
                        "remaining_seconds":report["remaining_seconds"],"account_verified":False,
                        "refresh_available":True,"live_orders_enabled":False,"execution_eligible":False}
            verified=False
            connected=report.get("refresh_available") is True and report.get("complete") is True
        else:raise Denied("broker_adapter_unavailable")
        return {"id":str(mid),"provider":provider,
                "status":"connected_read_only" if connected else "partial_or_unavailable",
                "account_verified":verified,"refresh_available":report.get("refresh_available") is True,
                "live_orders_enabled":False,"execution_eligible":False}

    def save_broker_profile(self,token,b):
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        mid=uid(b["id"])
        if b["auto_connect"] is not True:raise Denied("invalid_request")
        with self.workspace(token) as (c,u):
            p=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE account_id=:i AND owner_id=:u",i=mid,u=u).scalar()
            if p is None:raise Denied("not_found")
            if p not in ("groww","kotak"):raise Denied("broker_adapter_unavailable")
            envelope=encrypt_profile(self.broker_key,u,mid,p,b["access_token"],b["totp_secret"],b["mobile"],b["mpin"])
            q(c,"""INSERT INTO gb_private.broker_credentials(owner_id,account_id,envelope) VALUES(:u,:i,:v)
              ON CONFLICT(owner_id,account_id) DO UPDATE SET envelope=excluded.envelope,groww_session=NULL,updated_at=clock_timestamp()""",u=u,i=mid,v=envelope)
        self.kotak_sessions.discard(account=mid)
        self.chart_sessions.invalidate(account=mid)
        return {"configured":True,"auto_connect":True,"verified":False,"live_orders_enabled":False}

    def set_broker_token(self,token,b):
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        mid=uid(b["id"])
        with self.workspace(token) as (c,u):
            p=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE account_id=:i",i=mid).scalar()
            if p is None:raise Denied("not_found")
            envelope=encrypt_token(self.broker_key,u,mid,p,b["access_token"])
            q(c,"""INSERT INTO gb_private.broker_credentials(owner_id,account_id,envelope) VALUES(:u,:i,:v)
              ON CONFLICT(owner_id,account_id) DO UPDATE SET envelope=excluded.envelope,groww_session=NULL,updated_at=clock_timestamp()""",u=u,i=mid,v=envelope)
        self.kotak_sessions.discard(account=mid)
        self.chart_sessions.invalidate(account=mid)
        return {"configured":True,"verified":False,"live_orders_enabled":False}
    def clear_broker_token(self,token,b):
        with self.workspace(token) as (c,u):
            mid=uid(b["id"])
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE account_id=:i",i=mid).scalar() is None:raise Denied("not_found")
            q(c,"DELETE FROM gb_private.broker_credentials WHERE account_id=:i",i=mid)
        self.kotak_sessions.discard(account=mid)
        self.chart_sessions.invalidate(account=mid)
        return {"configured":False,"verified":False,"live_orders_enabled":False}

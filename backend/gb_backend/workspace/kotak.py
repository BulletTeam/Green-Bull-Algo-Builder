"""Owner-scoped kotak workspace operations."""
from . import shared
from .shared import (
    Denied,
    decrypt_token,
    decrypt_profile,
    time,
    NeoError,
    login_inputs,
    portfolio_totals,
    q,
    uid,
)


class KotakMixin:
    def review_bound_kotak_candidate(self,owner,account_id,*,observations,terms,policy,catalog=None,canonical_contract=None,clock=None):
        """Trusted worker only: read-only review for an exact saved Kotak account.

        No browser credentials, no silent login or renewal, and no order
        permission. Persisted account ownership and the leased session must
        remain unchanged throughout the broker reads.
        """
        from datetime import datetime,timezone
        from uuid import UUID
        import requests
        from gb_backend.execution.kotak_readiness import IST,review_flat_limit_candidate
        from gb_backend.brokers.kotak.kotak_instruments import read_strategy_contract_mapping
        if not isinstance(owner,UUID) or not isinstance(account_id,UUID):
            raise ValueError("trusted Kotak execution account required")
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        if (catalog is None)==(canonical_contract is None):
            raise ValueError("select exactly one Kotak contract evidence source")
        current=clock or (lambda:datetime.now(timezone.utc))
        if canonical_contract is not None:
            if (not isinstance(canonical_contract,dict) or not isinstance(terms,dict)
                    or canonical_contract.get("exchange")!=terms.get("exchange")
                    or canonical_contract.get("trading_symbol")!=terms.get("symbol")
                    or not isinstance(terms.get("symbol"),str)):
                raise Denied("kotak_strategy_contract_mismatch")

        def binding():
            with self.paper_worker_workspace(owner) as c:
                row=q(c,"""SELECT a.canonical_account_id,v.envelope
                    FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                    ON a.owner_id=v.owner_id AND a.account_id=v.account_id
                    WHERE a.owner_id=:u AND a.account_id=:a AND a.provider='kotak'""",
                    u=owner,a=account_id).mappings().first()
                if row is None or row["envelope"] is None:raise Denied("connect_saved_broker_first")
                return row["canonical_account_id"],bytes(row["envelope"])

        if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            ucc,envelope=binding()
            lease=self.kotak_sessions.borrow_verified_worker(owner,account_id,envelope)
            try:consumer=decrypt_token(self.broker_key,owner,account_id,"kotak",envelope)
            except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
            with requests.Session() as session:
                session.trust_env=False

                def verify(client,base,headers,account):
                    return (client is session and base==lease.base and account==ucc
                            and all(headers.get(k)==lease.headers.get(k) for k in ("Auth","Sid"))
                            and binding()==(ucc,envelope)
                            and self.kotak_sessions.verified_worker_valid(owner,account_id,envelope,lease))

                if canonical_contract is not None:
                    stamp=current()
                    if (not isinstance(stamp,datetime) or stamp.utcoffset() is None
                            or stamp.astimezone(IST).date().isoformat()!=terms.get("session_day")):
                        raise Denied("kotak_strategy_session_changed")
                    if not verify(session,lease.base,lease.headers,ucc):
                        raise Denied("stale_or_missing")
                    native=read_strategy_contract_mapping(session,lease.base,consumer,canonical_contract,
                        today=stamp.astimezone(IST).date())
                    if not verify(session,lease.base,lease.headers,ucc):
                        raise Denied("stale_or_missing")
                    catalog={(terms["exchange"],terms["symbol"]):native}
                result=review_flat_limit_candidate(session,lease.base,consumer,dict(lease.headers),
                    account_id=account_id,account_ucc=ucc,observations=observations,catalog=catalog,
                    terms=terms,policy=policy,verify_account=verify,clock=current,
                    **({"select_bounded_limit":True} if canonical_contract is not None else {}))
                if not verify(session,lease.base,lease.headers,ucc):raise Denied("stale_or_missing")
            return dict(result,broker_whitelist_verified=False,execution_eligible=False,live_orders_enabled=False)
        except NeoError as exc:
            raise Denied("kotak_"+str(exc)) from None
        finally:
            shared.KOTAK_FETCH_LOCK.release()

    def kotak_snapshot(self,token,b):
        return self._kotak_snapshot(token,b,"once")


    def kotak_session_start(self,token,b):
        return self._kotak_snapshot(token,b,"start")


    def kotak_session_refresh(self,token,b):
        return self._kotak_snapshot(token,b,"refresh")


    def kotak_session_stop(self,token,b):
        mid=uid(b["id"])
        if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                self.kotak_sessions.discard(account=mid,owner=owner)
            return {"ok":True,"live_orders_enabled":False}
        finally:shared.KOTAK_FETCH_LOCK.release()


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
        if not shared.KOTAK_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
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
                    retained=self.kotak_sessions.auto_status(owner,mid,envelope)
                    if retained is not None:
                        remaining,verified=retained
                        return {"session_retained":True,"remaining_seconds":remaining,"refresh_available":True,
                                "account_independently_verified":verified}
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
                        args=login_inputs(consumer,profile["mobile"],ucc,shared.totp_code(profile["totp_secret"],time.time()),profile["mpin"])
                    else:args=login_inputs(consumer,b["mobile"],ucc,b["totp"],b["mpin"])
                except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
                except NeoError as exc:raise Denied(str(exc)) from None
            try:
                if mode in ("start","auto"):base,headers,report=shared.kotak_open_read_session(*args)
                elif mode=="refresh":report=shared.kotak_refresh_read_session(entry.base,entry.headers,consumer)
                else:report=shared.kotak_fetch_once(*args)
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
                    verified=(entry.account_verified if mode=="refresh" else
                              report.get("account_independently_verified") is True) and session_ok
                    if mode in ("start","auto") and session_ok:
                        self.kotak_sessions.put(token,mid,owner,envelope,base,headers,auto=mode=="auto",
                                               account_verified=verified)
            except Exception:
                self.kotak_sessions.discard(owner=owner,account=mid)
                raise
            if not session_ok:self.kotak_sessions.discard(owner=owner,account=mid)
            report["account_independently_verified"]=verified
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
            shared.KOTAK_FETCH_LOCK.release()

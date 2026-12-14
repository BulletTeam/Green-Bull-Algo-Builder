"""Owner-scoped accounts workspace operations."""
from . import shared
from .shared import (
    re,
    uuid,
    IntegrityError,
    Denied,
    username,
    encrypt_token,
    encrypt_profile,
    NeoError,
    client_code,
    parse_routing,
    public_routing,
    PROVIDERS,
    q,
    uid,
    revision,
)


ENROLL_PROVIDERS = frozenset(("groww", "kotak", "dhan", "upstox"))
# Only fixed, adapter-owned reasons cross the signed-in enrollment boundary.
_UPSTOX_ENROLL_FAILURES = {
    "authentication_denied": "upstox_verification_authorization_rejected",
    "native_order_identity_mismatch": "upstox_verification_identity_unmatched",
    "invalid_credential": "upstox_verification_token_format_invalid",
    "rate_limited": "rate_limited",
    "broker_http_failure": "upstox_verification_provider_unavailable",
    "broker_response_unavailable": "upstox_verification_provider_unavailable",
    "invalid_broker_response": "upstox_verification_provider_unavailable",
    "transport_or_response_failure": "upstox_verification_provider_unavailable",
    "response_timeout": "upstox_verification_provider_unavailable",
    "response_too_large": "upstox_verification_provider_unavailable",
    "invalid_response": "upstox_verification_provider_unavailable",
}


def _upstox_expiry_access_after_profile_denial(session, headers):
    """One metadata-only GET. It cannot substitute for broker identity proof."""
    from datetime import date
    from gb_backend.brokers.common.native_execution import UPSTOX, request

    try:
        receipt=request(session,"GET",UPSTOX+"/v2/expired-instruments/expiries",headers,
                        params={"instrument_key":"NSE_INDEX|Nifty Bank"})
    except NeoError as exc:
        if str(exc)=="authentication_denied":
            return "upstox_profile_and_expiry_access_rejected"
        if str(exc)=="rate_limited":
            return "upstox_profile_rejected_expiry_check_rate_limited"
        return "upstox_profile_rejected_expiry_access_unverified"
    expiries=receipt.get("data")
    if receipt.get("status")!="success" or not isinstance(expiries,list) or not 1<=len(expiries)<=256:
        return "upstox_profile_rejected_expiry_access_unverified"
    try:
        for value in expiries:
            if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
                raise ValueError("invalid expiry")
            date.fromisoformat(value)
    except ValueError:
        return "upstox_profile_rejected_expiry_access_unverified"
    return "upstox_profile_rejected_expiry_list_available"


def _prove_broker_owner(provider, subject, credential):
    """Obtain only provider-issued identity evidence on allowlisted adapters."""
    import requests
    from gb_backend.brokers.common.native_execution import NativeExecution
    from gb_backend.brokers.groww.groww_readonly import _matched_profile
    with requests.Session() as session:
        session.trust_env=False
        access=credential["access_token"]
        if provider in ("dhan", "upstox"):
            adapter=NativeExecution(provider,session,subject,token=access)
            try:
                return adapter.verify() is True
            except NeoError as exc:
                if provider=="upstox" and str(exc)=="authentication_denied":
                    raise Denied(_upstox_expiry_access_after_profile_denial(session,adapter.headers)) from None
                raise
        if provider=="groww":
            if credential["totp_secret"]:
                access=shared.groww_exchange(session,access,"totp-secret",credential["totp_secret"])
            _matched_profile(session,{"Authorization":"Bearer "+access,"Accept":"application/json",
                                      "X-API-VERSION":"1.0"},subject)
            return True
        if provider=="kotak":
            _,_,proof=shared.authenticate(session,access,credential["mobile"],subject,
                    shared.totp_code(credential["totp_secret"],shared.time.time()),credential["mpin"],
                    with_account_proof=True)
            return proof is True
        return False


class AccountsMixin:
    def enroll_my_broker(self,token,body):
        if not self.accounts or self.broker_key is None:
            raise Denied("broker_enrollment_unavailable")
        keys={"provider","subject","access_token","totp_secret","mobile","mpin"}
        if not isinstance(body,dict) or set(body)!=keys or any(not isinstance(v,str) for v in body.values()):
            raise ValueError("invalid registration")
        provider=body["provider"];subject=body["subject"]
        if (provider not in ENROLL_PROVIDERS or
            not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,127}",subject) or
            len(body["totp_secret"])>256 or len(body["mobile"])>32 or len(body["mpin"])>16):
            raise ValueError("invalid registration")
        extra=(body["totp_secret"],body["mobile"],body["mpin"])
        if (provider=="kotak" and not all(extra) or provider=="groww" and any(extra[1:]) or
            provider in ("dhan","upstox") and any(extra)):
            raise ValueError("invalid registration")
        # Never accept a browser-selected owner or forward an existing binding.
        with self.identity.transaction() as i:
            owner=self.principal(i,token)["uid"]
        new=uuid.uuid4()
        try:
            if provider=="groww":client_code(subject)
            if provider=="kotak":shared.login_inputs(body["access_token"],body["mobile"],subject,"000000",body["mpin"])
            encrypted=(encrypt_profile(self.broker_key,owner,new,provider,body["access_token"],*extra)
                       if extra[0] else encrypt_token(self.broker_key,owner,new,provider,body["access_token"]))
            if _prove_broker_owner(provider,subject,body) is not True:
                raise Denied("broker_account_verification_failed")
        except NeoError as exc:
            reason=(_UPSTOX_ENROLL_FAILURES.get(str(exc)) if provider=="upstox" else None)
            raise Denied(reason or "broker_account_verification_failed") from None
        except ValueError as exc:
            reason=("upstox_verification_token_format_invalid"
                    if provider=="upstox" and str(exc)=="Invalid access token"
                    else "broker_account_verification_failed")
            raise Denied(reason) from None
        # Revalidate the exact unrevoked actor before one atomic insert. Do not
        # allow claiming, replacing or learning who owns an existing binding.
        with self.identity.transaction() as i:
            if self.principal(i,token)["uid"]!=owner:raise Denied("authentication_required")
            try:
                with self.accounts.transaction() as c:
                    q(c,"SELECT gb_private.register_verified_broker(:u,:id,:p,:a,:v)",
                      u=owner,id=new,p=provider,a=subject,v=encrypted)
            except IntegrityError:
                raise Denied("broker_enrollment_unavailable") from None
        return {"id":str(new),"provider":provider,"account_verified":True,"configured":True,
                "execution_eligible":False,"live_orders_enabled":False}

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
              FROM gb_private.broker_accounts a WHERE a.owner_id=:u ORDER BY a.provider,a.account_id LIMIT 100""",u=u).mappings().all()
            slots=q(c,"SELECT slot,provider,display_name,reserved FROM gb_private.broker_slots ORDER BY slot").mappings().all()
            if len(slots)!=6 or [r["slot"] for r in slots]!=list(range(1,7)):raise Denied("broker_slots_unavailable")
            return {"items":[{"id":str(r["account_id"]),"provider":r["provider"],"account":r["canonical_account_id"],"configured":r["configured"],"verified":False,"live_orders_enabled":False} for r in rows],
                    "slots":[dict(r) for r in slots],"vault_available":self.broker_key is not None,
                    "self_enrollment_available":self.accounts is not None and self.broker_key is not None}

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
                        "remaining_seconds":report["remaining_seconds"],
                        "account_verified":report.get("account_independently_verified") is True,
                        "refresh_available":True,"live_orders_enabled":False,"execution_eligible":False}
            verified=report.get("account_independently_verified") is True
            connected=report.get("refresh_available") is True and report.get("complete") is True
        elif provider in ("dhan","upstox"):
            from broker_vault import decrypt_token
            from gb_backend.brokers.common.native_execution import NativeExecution
            import requests
            if self.broker_key is None:raise Denied("broker_vault_unavailable")
            def binding(c,owner):
                row=q(c,"""SELECT a.canonical_account_id,v.envelope FROM gb_private.broker_accounts a
                    JOIN gb_private.broker_credentials v ON a.account_id=v.account_id AND a.owner_id=v.owner_id
                    WHERE a.owner_id=:u AND a.account_id=:i AND a.provider=:p""",u=owner,i=mid,p=provider).mappings().first()
                if row is None:raise Denied("connect_saved_broker_first")
                return row["canonical_account_id"],bytes(row["envelope"])
            with self.workspace(token) as (c,owner):
                canonical,envelope=binding(c,owner)
            try:
                access=decrypt_token(self.broker_key,owner,mid,provider,envelope)
                with requests.Session() as session:
                    session.trust_env=False
                    NativeExecution(provider,session,canonical,token=access).verify()
            except (NeoError,ValueError):raise Denied("broker_account_verification_failed") from None
            with self.workspace(token) as (c,principal):
                if principal!=owner or binding(c,principal)!=(canonical,envelope):
                    raise Denied("stale_or_missing")
            report={};verified=connected=True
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
            p=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE account_id=:i AND owner_id=:u",i=mid,u=u).scalar()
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
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE account_id=:i AND owner_id=:u",i=mid,u=u).scalar() is None:raise Denied("not_found")
            q(c,"DELETE FROM gb_private.broker_credentials WHERE account_id=:i AND owner_id=:u",i=mid,u=u)
        self.kotak_sessions.discard(account=mid)
        self.chart_sessions.invalidate(account=mid)
        return {"configured":False,"verified":False,"live_orders_enabled":False}


    def native_account_snapshot(self,token,b):
        """Explicit owner-selected Dhan/Upstox account, no route substitution."""
        if not isinstance(b,dict) or set(b)!={"id"}:raise ValueError("invalid account request")
        mid=uid(b["id"])
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        def binding(c,owner):
            row=q(c,"""SELECT a.provider,a.canonical_account_id,v.envelope
                FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                ON v.owner_id=a.owner_id AND v.account_id=a.account_id
                WHERE a.owner_id=:u AND a.account_id=:i AND a.provider IN ('dhan','upstox')""",
                u=owner,i=mid).mappings().first()
            if row is None:raise Denied("not_found")
            return row["provider"],row["canonical_account_id"],bytes(row["envelope"])
        with self.workspace(token) as (c,owner):
            selected=binding(c,owner)
        provider,canonical,envelope=selected
        from broker_vault import decrypt_token
        from gb_backend.brokers.dhan.dhan_account import DhanAccount
        from gb_backend.brokers.upstox.upstox import account_snapshot
        import requests
        try:
            access=decrypt_token(self.broker_key,owner,mid,provider,envelope)
            with requests.Session() as session:
                session.trust_env=False
                if provider=="dhan":result=DhanAccount(session,owner,mid,canonical,access).snapshot()
                else:result=account_snapshot(session,owner,mid,canonical,access)
        except (ValueError,NeoError):raise Denied("broker_account_verification_failed") from None
        with self.workspace(token) as (c,principal):
            if principal!=owner or binding(c,principal)!=selected:raise Denied("stale_or_missing")
        return dict(result,provider=provider,account_id=str(mid),execution_eligible=False,live_orders_enabled=False)

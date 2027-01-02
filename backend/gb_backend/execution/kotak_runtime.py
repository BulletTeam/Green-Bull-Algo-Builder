"""Host-owned Kotak session and exact approval intake. No order calls here.

The approval file is provisioned outside the application after a human verifies
the broker-side allowlist and account entitlement. This module never creates
that evidence or treats a successful IP echo as allowlist proof.
"""
import datetime as dt
import json
import os
import re
import stat
from contextlib import suppress
from hashlib import sha256
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from desk_auth import Denied
from .order_intents import execution_binding

IST=ZoneInfo("Asia/Kolkata")
FILENAME="kotak-live-approval.json"
MAX_APPROVAL_BYTES=16*1024
MAX_WINDOW_SECONDS=900
FIELDS={"owner_id","account_id","strategy_id","strategy_revision","registered_ip","approval_source",
        "broker_whitelist_verified","operator_approved","approved_at","expires_at","orders"}
OPTION_FIELDS={"exchange","segment","underlying_symbol","expiry","strike","option_type","lot_size",
               "tick_size","trading_symbol"}
RELEASE_PROOFS=frozenset(("entry","partial_fill","risk_reducing_exit","timeout_no_resend","emergency_stop"))


def _json_object(pairs):
    result={}
    for name,value in pairs:
        if name in result:raise ValueError("duplicate approval key")
        result[name]=value
    return result


def _reject_json_constant(value):
    raise ValueError("nonfinite approval number")


def _read_private(path):
    try:
        parent=path.parent
        info=parent.stat()
        if parent.is_symlink() or info.st_uid!=os.geteuid() or info.st_mode & 0o077:
            raise OSError("untrusted directory")
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as handle:
            info=os.fstat(handle.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
                    or info.st_mode & 0o077 or info.st_size>MAX_APPROVAL_BYTES):
                raise OSError("untrusted file")
            raw=handle.read(MAX_APPROVAL_BYTES+1)
    except OSError:
        raise Denied("kotak_operator_approval_unavailable") from None
    if not raw or len(raw)>MAX_APPROVAL_BYTES:
        raise Denied("kotak_operator_approval_invalid")
    return raw


def _quote_reference(run_id,terms):
    # Handoff reference for estimates only; broker mutation uses ledger ID.
    identity=(str(run_id),terms["exchange"],terms["symbol"],terms["side"],terms["quantity"],terms["session_day"])
    return "GBQ"+sha256(json.dumps(identity,separators=(",",":")).encode()).hexdigest()[:17].upper()


def _checked_operator_order(option,original,now):
    if (not isinstance(option,dict) or set(option)!=OPTION_FIELDS or option["exchange"]!="NSE"
            or option["segment"]!="FNO" or option["underlying_symbol"] not in ("NIFTY","BANKNIFTY")
            or option["option_type"] not in ("CE","PE") or option["tick_size"]!="0.05"
            or type(option["lot_size"]) is not int or option["lot_size"]<=0
            or dt.date.fromisoformat(option["expiry"])<now.astimezone(IST).date()
            or not isinstance(original,dict) or "order_id" in original):
        raise ValueError()
    from decimal import Decimal
    from .execution_safety import valid_contract_price,valid_contract_size
    strike=Decimal(option["strike"])
    if not strike.is_finite() or strike<=0:raise ValueError()
    terms=execution_binding(dict(original,order_id="UNRESOLVED"));terms.pop("order_id")
    if (terms["exchange"]!=option["exchange"] or terms["segment"]!=option["segment"]
            or terms["symbol"]!=option["trading_symbol"] or terms["product"]!="MIS"
            or terms["session_day"]!=now.astimezone(IST).date().isoformat()
            or not valid_contract_size(terms["quantity"],option["lot_size"])
            or not valid_contract_price(Decimal(terms["limit_price"]),Decimal(option["tick_size"]))):
        raise ValueError()
    return dict(option=dict(option),terms=terms)

def _read_operator_document(runtime_dir,now,*,recovery_grant=None):
    """Decode original host metadata; only the strict public reader grants entry validity.

    Recovery-only metadata requires the separate current immutable grant and
    exact original file digest. It cannot mint/extend entry authority.
    """
    from gb_backend.brokers.kotak.kotak_egress import _public_ip
    from kotak_readonly import NeoError
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:
        raise ValueError("aware Kotak runtime clock required")
    path=Path(runtime_dir)/FILENAME
    raw=_read_private(path)
    try:
        value=json.loads(raw,object_pairs_hook=_json_object,parse_constant=_reject_json_constant)
        if (not isinstance(value,dict) or set(value) not in (FIELDS,FIELDS|{"position_lifecycle"})
                or value["approval_source"]!="operator_verified_broker_allowlist"
                or value["broker_whitelist_verified"] is not True or value["operator_approved"] is not True):
            raise ValueError()
        for key in ("owner_id","account_id","strategy_id"):
            identity=UUID(value[key])
            if str(identity)!=value[key]:raise ValueError()
            value[key]=identity
        if not isinstance(value["strategy_revision"],str) or not re.fullmatch(r"[0-9a-f]{64}",value["strategy_revision"]):
            raise ValueError()
        _public_ip(value["registered_ip"])
        start=dt.datetime.fromisoformat(value["approved_at"]);end=dt.datetime.fromisoformat(value["expires_at"])
        if (start.utcoffset() is None or end.utcoffset() is None
                or not 0<(end-start).total_seconds()<=MAX_WINDOW_SECONDS
                or start.astimezone(IST).date()!=now.astimezone(IST).date()
                or end.astimezone(IST).date()!=now.astimezone(IST).date()):
            raise ValueError()
        if recovery_grant is None:
            if not start<=now<end:raise ValueError()
        else:
            from .kotak_recovery_grant import RecoveryGrant
            if (not isinstance(recovery_grant,RecoveryGrant)
                    or not start<=recovery_grant.issued_at<=now<recovery_grant.recover_until
                    or end!=recovery_grant.entry_until
                    or (value["owner_id"],value["account_id"],value["strategy_id"],value["strategy_revision"])!=
                       (recovery_grant.owner_id,recovery_grant.account_id,recovery_grant.strategy_id,recovery_grant.strategy_revision)
                    or sha256(raw).hexdigest()!=recovery_grant.entry_hash):
                raise ValueError()
        if "position_lifecycle" in value:
            cert=value["position_lifecycle"]
            if (not isinstance(cert,dict) or set(cert)!={"source","build_revision","verified_at","proofs"}
                    or cert["source"]!="operator_verified_same_release"
                    or not isinstance(cert["build_revision"],str) or not re.fullmatch(r"[0-9a-f]{40}",cert["build_revision"])
                    or not isinstance(cert["proofs"],list) or len(cert["proofs"])!=len(RELEASE_PROOFS)
                    or set(cert["proofs"])!=RELEASE_PROOFS):
                raise ValueError()
            stamp=dt.datetime.fromisoformat(cert["verified_at"])
            if (stamp.utcoffset() is None or not 0<=(now-stamp).total_seconds()<=86400):
                raise ValueError()
        orders=value["orders"]
        if not isinstance(orders,list) or not 1<=len(orders)<=16:raise ValueError()
        checked=[]
        for order in orders:
            if not isinstance(order,dict) or set(order)!={"option","terms"}:raise ValueError()
            checked.append(_checked_operator_order(order["option"],order["terms"],now))
        keys=[(o["terms"]["exchange"],o["terms"]["symbol"],o["terms"]["side"],o["terms"]["quantity"]) for o in checked]
        names={}
        for o in checked:
            option=o["option"];key=(option["exchange"],option["trading_symbol"])
            if key in names and names[key]!=option:raise ValueError()
            names[key]=option
        if len(set(keys))!=len(keys) or len(names)>8:raise ValueError()
        value["orders"]=checked
    except (TypeError,ValueError,KeyError,ArithmeticError,NeoError,UnicodeError):
        raise Denied("kotak_operator_approval_invalid") from None
    return value,sha256(raw).digest()


def read_operator_approval(runtime_dir,now):
    """Strict unexpired 15-minute entry authority. No recovery exceptions."""
    return _read_operator_document(runtime_dir,now)


class KotakExecutorRuntime:
    """Single operator-approved account/session; credentials stay in the vault."""

    def __init__(self,auth,runtime_dir,*,clock=None,session_factory=None):
        self.auth=auth
        self.runtime_dir=Path(runtime_dir)
        self.clock=clock or (lambda:dt.datetime.now(dt.timezone.utc))
        self.session_factory=session_factory
        self._session=None
        self._lease=None
        self._approval_digest=None
        self._credential_digest=None
        self._mapping=None
        self._recovery_build=None
        self._recovery_grant_hash=None

    def configure_recovery_authority(self,build_revision):
        """Trusted host only, before priming an authorized executor."""
        if self._session is not None or not isinstance(build_revision,str) or not re.fullmatch(r"[0-9a-f]{40}",build_revision):
            raise Denied("kotak_recovery_build_unverified")
        self._recovery_build=build_revision
        self._pair()

    def _pair(self,c=None,owner=None):
        from .kotak_recovery_grant import read_recovery_grant,read_bound_recovery_grant,mapping_fingerprint
        from .pg_order_lifecycle import q
        if self._recovery_build is None:raise Denied("kotak_recovery_grant_required")
        now=self.clock()
        grant=read_recovery_grant(self.runtime_dir,now)
        approval,digest=_read_operator_document(self.runtime_dir,now,recovery_grant=grant)
        cert=approval.get("position_lifecycle")
        if (grant.build_revision!=self._recovery_build or not isinstance(cert,dict)
                or cert.get("build_revision")!=self._recovery_build
                or self._recovery_grant_hash is not None and grant.permit_hash!=self._recovery_grant_hash
                or self._mapping is not None and mapping_fingerprint(self._mapping)!=grant.mapping_hash):
            raise Denied("kotak_recovery_grant_scope_changed")
        # Recovery-only restart before any login must locate the exact already
        # bound run. No persisted run means no expired-entry startup authority.
        if now>=grant.entry_until:
            def verify_bound(conn):
                run_id=q(conn,"SELECT run_id FROM gb_private.kotak_recovery_grants WHERE owner_id=:u AND grant_id=:g",u=grant.owner_id,g=grant.grant_id).scalar()
                if run_id is None:raise Denied("kotak_recovery_grant_unavailable")
                read_bound_recovery_grant(conn,grant.owner_id,run_id,grant,now,entry_hash=digest.hex(),mapping_hash=grant.mapping_hash,build_revision=self._recovery_build)
                from .kotak_recovery_policy import require_current_horizon
                require_current_horizon(conn,self.auth.market_reader,grant.owner_id,run_id,grant,now,entry=False)
            if c is not None:
                if owner!=grant.owner_id:raise Denied("kotak_recovery_grant_scope_changed")
                verify_bound(c)
            else:
                with self.auth.paper_worker_workspace(grant.owner_id) as conn:verify_bound(conn)
        return grant,approval,digest

    def require_position_release_proof(self,build_revision,*,primed=False):
        """Require real operator review of this deployed build, not a flag."""
        if not isinstance(build_revision,str) or not re.fullmatch(r"[0-9a-f]{40}",build_revision):
            raise Denied("kotak_position_release_build_unverified")
        if self._recovery_build is not None:_,approval,digest=self._pair()
        else:approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        entry=approval.get("position_lifecycle")
        if not isinstance(entry,dict) or entry.get("build_revision")!=build_revision:
            raise Denied("kotak_position_release_evidence_required")
        if primed and (self._session is None or digest!=self._approval_digest):
            raise Denied("kotak_executor_approval_changed")
        return True

    def _account(self,owner,account):
        from gb_backend.workspace.kotak import _saved_execution_identity
        with self.auth.paper_worker_workspace(owner) as c:
            return _saved_execution_identity(c,owner,account)

    def prime(self):
        """Open exactly once, directly from the declared production executor."""
        from broker_vault import decrypt_profile
        from gb_backend.brokers.groww.groww_auth import totp_code
        from gb_backend.brokers.kotak.kotak_egress import open_executor_session
        from gb_backend.brokers.kotak.kotak_instruments import read_strategy_contract_mappings
        if self._session is not None:raise Denied("kotak_executor_already_primed")
        if self.auth.broker_key is None:raise Denied("broker_vault_unavailable")
        grant=None
        if self._recovery_build is not None:grant,approval,digest=self._pair()
        else:approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        owner,account=approval["owner_id"],approval["account_id"]
        ucc,envelope=self._account(owner,account)
        try:
            profile=decrypt_profile(self.auth.broker_key,owner,account,"kotak",envelope)
            if profile.get("auto_connect") is not True:raise Denied("kotak_executor_not_opted_in")
            auth_args=(profile["access_token"],profile["mobile"],ucc,
                       totp_code(profile["totp_secret"],self.clock().timestamp()),profile["mpin"])
        except (KeyError,TypeError,ValueError):
            raise Denied("kotak_executor_profile_unavailable") from None
        factory=self.session_factory
        if factory is None:
            import requests
            factory=requests.Session
        session=factory();session.trust_env=False
        try:
            lease=open_executor_session(session,*auth_args,approval["registered_ip"],clock=self.clock)
            canonicals={}
            for order in approval["orders"]:
                opt=order["option"]
                canonicals[(opt["exchange"],opt["trading_symbol"])]=opt
            mapping=read_strategy_contract_mappings(session,lease.base,auth_args[0],list(canonicals.values()),
                today=self.clock().astimezone(IST).date())
            if set(mapping)!=set(canonicals):raise Denied("kotak_executor_contract_coverage_invalid")
            if grant is not None:
                from .kotak_recovery_grant import mapping_fingerprint
                current,_,latest_digest=self._pair()
                if current!=grant or mapping_fingerprint(mapping)!=grant.mapping_hash:
                    raise Denied("kotak_recovery_grant_scope_changed")
            else:latest_digest=read_operator_approval(self.runtime_dir,self.clock())[1]
            if self._account(owner,account)!=(ucc,envelope) or latest_digest!=digest:
                raise Denied("kotak_executor_approval_changed")
        except Exception:
            with suppress(Exception):session.close()
            raise
        finally:
            del auth_args,profile
        self._session=session
        self._lease=lease
        self._approval_digest=digest
        self._credential_digest=sha256(envelope).digest()
        self._mapping=dict(mapping)
        if grant is not None:self._recovery_grant_hash=grant.permit_hash

    def context(self,owner,account):
        # Strict entry context; the recovery-only reader is an independent port.
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        if self._recovery_build is not None:
            grant,_,current_digest=self._pair()
            if current_digest!=digest or self.clock()>=grant.entry_until:
                raise Denied("kotak_entry_approval_expired")
        return self._context(owner,account,approval,digest)

    def _context(self,owner,account,approval,digest):
        if (owner!=approval["owner_id"] or account!=approval["account_id"]
                or self._session is None or digest!=self._approval_digest):
            raise Denied("kotak_executor_approval_changed")
        _,envelope=self._account(owner,account)
        if sha256(envelope).digest()!=self._credential_digest:
            raise Denied("kotak_executor_approval_changed")
        return dict(owner_id=owner,account_id=account,session=self._session,lease=self._lease,
            registered_ip=approval["registered_ip"],contract_mappings={key:dict(value) for key,value in self._mapping.items()},
            broker_whitelist_verified=True,operator_approved=True)

    def check_bound_grant(self,c,owner,run_id,*,entry_action=False,recovery_action=False):
        from .kotak_recovery_grant import read_bound_recovery_grant,mapping_fingerprint
        from .kotak_recovery_policy import require_current_horizon
        grant,_,digest=self._pair(c,owner)
        now=self.clock()
        result=read_bound_recovery_grant(c,owner,run_id,grant,now,entry_hash=digest.hex(),
            mapping_hash=mapping_fingerprint(self._mapping),build_revision=self._recovery_build)
        if entry_action:
            if not result["entry_window_open"]:raise Denied("kotak_entry_approval_expired")
            require_current_horizon(c,self.auth.market_reader,owner,run_id,grant,now,entry=True)
        if recovery_action:
            require_current_horizon(c,self.auth.market_reader,owner,run_id,grant,now,entry=False)
        return result

    def pin_entry_grant(self,c,owner,run_id,template):
        from .kotak_recovery_grant import pin_recovery_grant,mapping_fingerprint
        from .kotak_recovery_policy import pin_reviewed_horizon
        from gb_backend.workspace.kotak import _saved_execution_identity
        grant,approval,digest=self._pair(c,owner)
        now=self.clock()
        if (owner!=grant.owner_id or now>=grant.entry_until or self._session is None
                or self._approval_digest!=digest or self._recovery_grant_hash!=grant.permit_hash
                or sha256(_saved_execution_identity(c,owner,grant.account_id)[1]).digest()!=self._credential_digest):
            raise Denied("kotak_entry_approval_expired")
        pin_recovery_grant(c,owner,run_id,grant,now,entry_hash=digest.hex(),
            mapping_hash=mapping_fingerprint(self._mapping),build_revision=self._recovery_build)
        pin_reviewed_horizon(c,self.auth.market_reader,owner,run_id,grant,template,[order["option"] for order in approval["orders"]],now)

    def recovery_context(self,owner,account,run_id):
        with self.auth.paper_worker_workspace(owner) as c:
            grant,approval,digest=self._pair(c,owner)
            if (owner,account)!=(grant.owner_id,grant.account_id):raise Denied("kotak_recovery_grant_scope_changed")
            self.check_bound_grant(c,owner,run_id,recovery_action=True)
        return self._context(owner,account,approval,digest)

    def _strategy_approval(self,owner,account,run_id):
        from .pg_order_lifecycle import q,_live_run
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        if owner!=approval["owner_id"] or account!=approval["account_id"] or digest!=self._approval_digest:
            raise Denied("kotak_executor_approval_changed")
        with self.auth.paper_worker_workspace(owner) as c:
            if self._recovery_build is not None:self.check_bound_grant(c,owner,run_id,entry_action=True)
            run=_live_run(c,owner,run_id)
            row=q(c,"""SELECT strategy_id,strategy_revision FROM gb_private.strategy_runs
               WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id).mappings().first()
        if (run["execution_account_id"]!=account or row is None or row["strategy_id"]!=approval["strategy_id"]
                or row["strategy_revision"]!=approval["strategy_revision"]):
            raise Denied("kotak_operator_strategy_not_approved")
        return approval

    def recovery_terms(self,owner,account,run_id,candidate):
        """Prepare only exact known residual identity; no stale price or send permit."""
        from .kotak_recovery_policy import exact_recovery_candidate
        with self.auth.paper_worker_workspace(owner) as c:
            self.check_bound_grant(c,owner,run_id,recovery_action=True)
            known=exact_recovery_candidate(c,owner,run_id,candidate)
            if known["account"]!=account:raise Denied("kotak_recovery_scope_changed")
            contract=known["contract"];key=(contract["exchange"],contract["trading_symbol"])
            if not isinstance(self._mapping,dict) or key not in self._mapping:
                raise Denied("kotak_recovery_mapping_changed")
            terms=dict(symbol=contract["trading_symbol"],exchange=contract["exchange"],segment="FNO",product="MIS",
                side=known["side"],quantity=known["quantity"],session_day=self.clock().astimezone(IST).date().isoformat())
            terms["reference"]=_quote_reference(run_id,terms)
            return terms

    def approved_terms(self,owner,account,run_id,candidate):
        approval=self._strategy_approval(owner,account,run_id)
        current=candidate.get("contract") if isinstance(candidate,dict) else None
        if not isinstance(current,dict) or type(candidate.get("quantity")) is not int:
            raise Denied("kotak_candidate_not_operator_approved")
        matches=[order for order in approval["orders"]
            if all(current.get(key)==order["option"][key] for key in OPTION_FIELDS)
            and order["terms"]["side"]==candidate.get("side") and order["terms"]["quantity"]==candidate["quantity"]]
        if len(matches)!=1:raise Denied("kotak_candidate_not_operator_approved")
        terms=dict(matches[0]["terms"])
        # Estimate/orderbook correlation is deliberately not the live broker
        # reference. The shared ledger assigns the immutable live reference.
        terms["reference"]=_quote_reference(run_id,terms)
        return terms

    def certify(self,*,owner,account,run_id,attempt_id,claim_id,action,terms,contract,evidence,egress,now):
        from decimal import Decimal
        if (not all(isinstance(value,UUID) for value in (attempt_id,claim_id))
                or not isinstance(now,dt.datetime) or now.utcoffset() is None
                or not 0<=(self.clock()-now).total_seconds()<=5):
            return None
        if self._recovery_build is not None:
            from .pg_order_lifecycle import read_live_attempt
            with self.auth.paper_worker_workspace(owner) as c:
                row=read_live_attempt(c,owner,attempt_id)
                if row["run_id"]!=run_id or row["account_id"]!=account:return None
                recovery=action=="cancel" or row["event_index"]>0
            if recovery:
                return self._certify_recovery(owner,account,run_id,attempt_id,claim_id,action,terms,contract,evidence,egress,now)
        approval=self._strategy_approval(owner,account,run_id)
        self.context(owner,account)
        if (action not in ("submit","cancel") or not isinstance(terms,dict) or not isinstance(contract,dict)
                or not isinstance(egress,dict) or egress.get("configured_ip_matches") is not True
                or egress.get("session_opened_by_this_executor") is not True):
            return None
        options=[order["terms"] for order in approval["orders"]
            if all(terms.get(k)==v for k,v in order["terms"].items() if k not in ("reference","limit_price"))]
        if len(options)!=1:return None
        approved=options[0]
        mapping=self._mapping.get((approved["exchange"],approved["symbol"]))
        if mapping is None or any(contract.get(k)!=mapping.get(k) for k in ("provider","instrument_key","trading_symbol")):
            return None
        if action=="submit":
            preflight=evidence.get("preflight") if isinstance(evidence,dict) else None
            if (not isinstance(preflight,dict) or preflight.get("reference") not in
                    (terms["reference"],_quote_reference(run_id,approved))):
                return None
        try:
            limit=Decimal(terms["limit_price"]);bound=Decimal(approved["limit_price"])
            if (not limit.is_finite() or limit<=0 or (approved["side"]=="buy" and limit>bound)
                    or (approved["side"]=="sell" and limit<bound)):return None
        except (ArithmeticError,KeyError,TypeError,ValueError):
            return None
        proof=dict(claim_id=claim_id,broker_whitelist_verified=True,operator_approved=True)
        if self._recovery_build is not None:
            grant,_,_=self._pair()
            if self.clock()>=grant.entry_until:return None
            proof.update(authority="entry",permit_until=grant.entry_until.isoformat())
        return proof

    def _certify_recovery(self,owner,account,run_id,attempt_id,claim_id,action,terms,native,evidence,egress,now):
        from decimal import Decimal
        from .kotak_recovery_policy import exact_recovery_candidate,exact_cancel_order
        from .pg_order_lifecycle import q,read_live_attempt,live_account_risk_scope
        from gb_backend.workspace.kotak import _saved_execution_identity
        from .kotak_readiness import kotak_broker_evidence_fresh
        if (action not in ("submit","cancel") or not isinstance(terms,dict) or not isinstance(native,dict)
                or not isinstance(evidence,dict) or not isinstance(egress,dict)
                or egress.get("configured_ip_matches") is not True
                or egress.get("session_opened_by_this_executor") is not True):
            return None
        with self.auth.paper_worker_workspace(owner) as c:
            grant,_,_=self._pair(c,owner)
            self.check_bound_grant(c,owner,run_id,recovery_action=True)
            if (self._session is None or sha256(_saved_execution_identity(c,owner,account)[1]).digest()!=self._credential_digest):
                return None
            item=read_live_attempt(c,owner,attempt_id)
            if item["run_id"]!=run_id or item["account_id"]!=account:return None
            if action=="cancel":
                known=exact_cancel_order(c,owner,run_id,attempt_id,self.clock(),claim_id=claim_id)
                if known["terms"]!=terms:return None
            else:
                candidate=dict(leg_id=str(item["leg_id"]),contract=item["contract"],side=terms.get("side"),quantity=terms.get("quantity"))
                known=exact_recovery_candidate(c,owner,run_id,candidate,attempt_id=attempt_id)
                if item["terms"]!=terms:return None
                claimed=q(c,"""SELECT d.claimed_at FROM gb_private.broker_dispatch_claims d
                    WHERE d.owner_id=:u AND d.attempt_id=:a AND d.claim_id=:claim
                    AND NOT EXISTS(SELECT 1 FROM gb_private.broker_dispatch_outcomes o
                        WHERE o.owner_id=d.owner_id AND o.attempt_id=d.attempt_id)""",
                    u=owner,a=attempt_id,claim=claim_id).scalar()
                if not isinstance(claimed,dt.datetime) or not 0<=(self.clock()-claimed).total_seconds()<=5:return None
                risk=evidence.get("risk");preflight=evidence.get("preflight")
                if (evidence.get("recovery_only") is not True or evidence.get("state")!="review_passed"
                        or evidence.get("account_id")!=str(account) or evidence.get("run_id")!=str(run_id)
                        or not isinstance(risk,dict) or risk.get("blockers")!=[]
                        or risk.get("risk_reducing") is not True or risk.get("new_exposure_quantity")!=0
                        or not isinstance(preflight,dict) or preflight.get("side")!=terms["side"]
                        or type(preflight.get("quantity")) is not int or preflight.get("quantity")!=terms["quantity"]
                        or Decimal(preflight.get("limit_price"))!=Decimal(terms["limit_price"])
                        or preflight.get("reference") not in (terms["reference"],_quote_reference(run_id,terms))
                        or not kotak_broker_evidence_fresh(evidence,self.clock())):
                    return None
                scope=live_account_risk_scope(c,owner,account,run_id,terms["session_day"],ignore_attempt=attempt_id)
                if scope["digest"]!=evidence.get("account_risk_digest"):return None
            mapping=self._mapping.get((terms["exchange"],terms["symbol"]))
            if (mapping is None or any(native.get(k)!=mapping.get(k) for k in ("provider","instrument_key","trading_symbol"))):
                return None
        return dict(claim_id=claim_id,broker_whitelist_verified=True,operator_approved=True,
                    authority="recovery",permit_until=grant.recover_until.isoformat())

    def permit_recovery_claim(self,c,owner,run_id,attempt_id,report,now):
        from decimal import Decimal
        from .kotak_recovery_policy import RecoveryClaimProof,exact_recovery_candidate
        from .pg_order_lifecycle import read_live_attempt,live_account_risk_scope
        from .kotak_readiness import kotak_broker_evidence_fresh
        grant,_,_=self._pair(c,owner)
        self.check_bound_grant(c,owner,run_id,recovery_action=True)
        item=read_live_attempt(c,owner,attempt_id)
        terms=item["terms"]
        candidate=dict(leg_id=str(item["leg_id"]),contract=item["contract"],side=terms["side"],quantity=terms["quantity"])
        exact_recovery_candidate(c,owner,run_id,candidate,attempt_id=attempt_id)
        if not isinstance(report,dict):raise Denied("kotak_recovery_claim_proof_invalid")
        risk=report.get("risk");preflight=report.get("preflight")
        if (report.get("recovery_only") is not True or report.get("state")!="review_passed"
                or report.get("account_id")!=str(item["account_id"]) or report.get("run_id")!=str(run_id)
                or not isinstance(risk,dict) or risk.get("blockers")!=[]
                or risk.get("risk_reducing") is not True or risk.get("new_exposure_quantity")!=0
                or not isinstance(preflight,dict) or preflight.get("side")!=terms["side"]
                or type(preflight.get("quantity")) is not int or preflight.get("quantity")!=terms["quantity"]
                or Decimal(preflight.get("limit_price"))!=Decimal(terms["limit_price"])
                or not kotak_broker_evidence_fresh(report,now)):
            raise Denied("kotak_recovery_claim_proof_invalid")
        scope=live_account_risk_scope(c,owner,item["account_id"],run_id,terms["session_day"],ignore_attempt=attempt_id)
        if scope["digest"]!=report.get("account_risk_digest"):raise Denied("kotak_recovery_claim_basis_changed")
        return RecoveryClaimProof(owner,item["account_id"],run_id,attempt_id,grant.permit_hash,
            scope["digest"],dt.datetime.fromisoformat(report["oldest_broker_observed_at"]))

    def permit_recovery_cancel(self,c,owner,run_id,attempt_id,now):
        from .kotak_recovery_policy import exact_cancel_order
        self.check_bound_grant(c,owner,run_id,recovery_action=True)
        exact_cancel_order(c,owner,run_id,attempt_id,now)

    def finish_verified_flat(self,owner,run_id):
        """Read the actual same-account books independently; publish only exact flat evidence."""
        from .pg_order_lifecycle import require_active_live_run,read_live_run_state,live_account_risk_scope
        from .kotak_recovery_policy import commit_verified_flat
        from .kotak_readiness import review_executor_flat
        from gb_backend.workspace.kotak import _saved_execution_identity
        from broker_vault import decrypt_token
        with self.auth.paper_worker_workspace(owner) as c:
            grant,approval,digest=self._pair(c,owner)
            self.check_bound_grant(c,owner,run_id,recovery_action=True)
            run=require_active_live_run(c,owner,run_id)
            state=read_live_run_state(c,owner,run_id)
            account=run["execution_account_id"]
            if not run["stop_requested"] or state["pending_bindings"] or any(leg["remaining_quantity"] for leg in state["legs"]):
                raise Denied("kotak_recovery_grant_not_flat")
            basis=live_account_risk_scope(c,owner,account,run_id,state["session_day"])
            ucc,envelope=_saved_execution_identity(c,owner,account)
            if self._session is None or sha256(envelope).digest()!=self._credential_digest:
                raise Denied("kotak_recovery_grant_scope_changed")
            mapping={key:dict(value) for key,value in self._mapping.items()}
        try:
            consumer=decrypt_token(self.auth.broker_key,owner,account,"kotak",envelope)
            proof=review_executor_flat(self._lease,self._session,consumer,approval["registered_ip"],
                account_id=account,account_ucc=ucc,observations=basis["observations"],catalog=mapping,clock=self.clock)
        except Exception as exc:
            from kotak_readonly import NeoError
            if isinstance(exc,(NeoError,ValueError,TypeError,KeyError)):
                raise Denied("kotak_broker_flat_evidence_required") from None
            raise
        with self.auth.paper_worker_workspace(owner) as c:
            self.check_bound_grant(c,owner,run_id,recovery_action=True)
            if _saved_execution_identity(c,owner,account)!=(ucc,envelope):
                raise Denied("kotak_recovery_grant_scope_changed")
            return commit_verified_flat(c,owner,run_id,dict(proof,run_id=str(run_id),basis_digest=basis["digest"]),self.clock())

    def recovery_exit_catalog(self,owner,run_id):
        from .live_dispatch import _groww_exit_catalog
        with self.auth.paper_worker_workspace(owner) as c:
            self.check_bound_grant(c,owner,run_id,recovery_action=True)
        return _groww_exit_catalog()

    def canonical_exit_catalog(self,owner):
        """Return the designated canonical data catalog, never an execution fallback."""
        from .live_dispatch import _groww_exit_catalog
        approval,_=read_operator_approval(self.runtime_dir,self.clock())
        self.context(owner,approval["account_id"])
        return _groww_exit_catalog()

    def close(self):
        session=self._session
        self._session=self._lease=self._approval_digest=self._credential_digest=self._mapping=None
        if session is not None:session.close()

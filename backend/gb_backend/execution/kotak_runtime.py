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

def read_operator_approval(runtime_dir,now):
    """Read one immutable, time-bounded operator approval for a saved strategy."""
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
                or not 0<(end-start).total_seconds()<=MAX_WINDOW_SECONDS or not start<=now<end
                or start.astimezone(IST).date()!=now.astimezone(IST).date()
                or end.astimezone(IST).date()!=now.astimezone(IST).date()):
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

    def require_position_release_proof(self,build_revision,*,primed=False):
        """Require real operator review of this deployed build, not a flag."""
        if not isinstance(build_revision,str) or not re.fullmatch(r"[0-9a-f]{40}",build_revision):
            raise Denied("kotak_position_release_build_unverified")
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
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
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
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
            if (self._account(owner,account)!=(ucc,envelope)
                    or read_operator_approval(self.runtime_dir,self.clock())[1]!=digest):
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

    def context(self,owner,account):
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        if (owner!=approval["owner_id"] or account!=approval["account_id"]
                or self._session is None or digest!=self._approval_digest):
            raise Denied("kotak_executor_approval_changed")
        _,envelope=self._account(owner,account)
        if sha256(envelope).digest()!=self._credential_digest:
            raise Denied("kotak_executor_approval_changed")
        return dict(owner_id=owner,account_id=account,session=self._session,lease=self._lease,
            registered_ip=approval["registered_ip"],contract_mappings={key:dict(value) for key,value in self._mapping.items()},
            broker_whitelist_verified=True,operator_approved=True)

    def require_saved_strategy(self,owner,account,strategy,revision):
        """Read the exact current operator approval without broker I/O."""
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        if (self._session is None or digest!=self._approval_digest or owner!=approval["owner_id"]
                or account!=approval["account_id"] or strategy!=approval["strategy_id"]
                or revision!=approval["strategy_revision"]):
            raise Denied("kotak_operator_strategy_not_approved")
        self.context(owner,account)
        return True

    def _strategy_approval(self,owner,account,run_id):
        from .pg_order_lifecycle import q,_live_run
        approval,digest=read_operator_approval(self.runtime_dir,self.clock())
        if owner!=approval["owner_id"] or account!=approval["account_id"] or digest!=self._approval_digest:
            raise Denied("kotak_executor_approval_changed")
        with self.auth.paper_worker_workspace(owner) as c:
            run=_live_run(c,owner,run_id)
            row=q(c,"""SELECT strategy_id,strategy_revision FROM gb_private.strategy_runs
               WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id).mappings().first()
        if (run["execution_account_id"]!=account or row is None or row["strategy_id"]!=approval["strategy_id"]
                or row["strategy_revision"]!=approval["strategy_revision"]):
            raise Denied("kotak_operator_strategy_not_approved")
        return approval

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
        return dict(claim_id=claim_id,broker_whitelist_verified=True,operator_approved=True)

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

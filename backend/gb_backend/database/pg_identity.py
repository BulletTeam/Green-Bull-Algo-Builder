"""PostgreSQL private-desk identity and authenticated notes.
The caller never supplies a workspace owner UUID. No legacy app or broker access.
"""
import argparse
import getpass
import hashlib
import hmac
import secrets
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from desk_auth import Denied,ROLES,ITERATIONS,SESSION_TTL,INVITE_TTL,username,password_bytes,digest,derive
from pg_runtime import RuntimePool
from pg_provision import DEFAULT_DIR,credentials
from credential_vault import LocalVault
from pg_workspace import WorkspaceMixin
from pg_market import MarketMixin
from .lab_attachments import AttachmentMixin
from broker_vault import load_key
from kotak_sessions import KotakSessions
from groww_session_cache import GrowwSessionCache
from chart_sessions import ChartSessions

AUTH_LOCK=573418683

def query(connection,statement,/,**params):return connection.execute(text(statement),params)
def token_digest(token):return bytes.fromhex(digest(token))

def public(row):
    return {"uid":str(row["uid"]),"username":row["username"],"role":row["role"]}

class PgIdentity(WorkspaceMixin,MarketMixin,AttachmentMixin):
    def __init__(self,identity,workspace,accounts=None,broker_key=None,market_reader=None):
        if identity.service!="identity" or workspace.service!="workspace":
            raise ValueError("Incorrect identity pools")
        self.identity=identity
        self.workspaces=workspace
        if accounts is not None and accounts.service!='account':raise ValueError('Incorrect account pool')
        if broker_key is not None and (not isinstance(broker_key,bytes) or len(broker_key)!=32):raise ValueError('Invalid broker key')
        self.accounts=accounts
        self.broker_key=broker_key
        self.kotak_sessions=KotakSessions()
        self.groww_sessions=GrowwSessionCache(broker_key)
        self.chart_sessions=ChartSessions()
        if market_reader is not None and market_reader.service!='reader':raise ValueError('Incorrect market reader pool')
        self.market_reader=market_reader

    @contextmanager
    def mutate(self):
        # Serialize small identity writes across all server workers. PBKDF2
        # for login is outside the lock; the hash is rechecked before session creation.
        with self.identity.transaction() as c:
            query(c,"SELECT pg_advisory_xact_lock(:key)",key=AUTH_LOCK)
            yield c

    def audit(self,c,actor,action,target=None):
        query(c,"INSERT INTO gb_identity.audit(event_id,actor,action,target) VALUES(:e,:a,:act,:t)",
              e=uuid.uuid4(),a=actor,act=action,t=target)

    def insert_user(self,c,name,pw,role):
        uid=uuid.uuid4()
        salt=secrets.token_bytes(32)
        try:
            query(c,"""INSERT INTO gb_identity.users(uid,username,password_hash,password_salt,password_iterations,role)
                VALUES(:u,:n,:h,:s,:i,:r)""",u=uid,n=name,h=derive(pw,salt),s=salt,i=ITERATIONS,r=role)
        except IntegrityError:
            raise Denied("username_unavailable") from None
        return {"uid":str(uid),"username":name,"role":role}

    def bootstrap_owner(self,name,password):
        name,pw=username(name),password_bytes(password,True)
        with self.mutate() as c:
            if query(c,"SELECT 1 FROM gb_identity.users LIMIT 1").first():
                raise Denied("already_initialized")
            user=self.insert_user(c,name,pw,"owner")
            self.audit(c,uuid.UUID(user["uid"]),"owner_created")
            return user

    def principal(self,c,token):
        row=query(c,"""SELECT i.uid,i.username,i.role
            FROM gb_identity.sessions s JOIN gb_identity.users i ON i.uid=s.uid
            WHERE s.digest=:d AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp()
            AND i.active FOR SHARE OF s,i""",d=token_digest(token)).mappings().first()
        if not row:raise Denied("authentication_required")
        return row

    def review_strategy_revision(self,token,body):
        from gb_backend.strategy.revision_review import review
        with self.workspace(token) as (c,owner):
            return review(c,owner,body["strategy_id"],body["snapshot_hash"])

    def market_stress_preview(self,token,body):
        from gb_backend.reliability.stress import evaluate_snapshot,DEFAULT_WARNING,DEFAULT_CRITICAL
        warning,critical=getattr(self,"stress_thresholds",(DEFAULT_WARNING,DEFAULT_CRITICAL))
        snapshot=self.groww_chart_snapshot(token,body)
        return dict(evaluate_snapshot(snapshot,warning=warning,critical=critical),
                    instrument=snapshot.get("instrument"),source_scope="existing_chart_diagnostic",
                    observer_enabled=hasattr(self,"stress_thresholds"),live_orders_enabled=False)

    def guardian_status(self,token):
        with self.identity.transaction() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
            health=query(c,"""SELECT check_id,state,evidence,sampled_at,
                GREATEST(0,extract(epoch FROM clock_timestamp()-sampled_at))::bigint AS age_seconds
                FROM gb_identity.guardian_health ORDER BY check_id""").mappings().all()
            incidents=query(c,"""SELECT incident_id,check_id,severity,evidence,first_seen,last_seen,
                occurrences,acknowledged_at,resolved_at,opened_delivery,resolved_delivery,critical_seen,critical_delivery
                FROM gb_identity.guardian_incidents
                ORDER BY (resolved_at IS NULL) DESC,last_seen DESC,incident_id LIMIT 100""").mappings().all()
            pending=query(c,"""SELECT count(*) FROM gb_identity.guardian_incidents
                WHERE NOT opened_delivery OR (critical_seen AND NOT critical_delivery) OR (resolved_at IS NOT NULL AND NOT resolved_delivery)""").scalar_one()
            samples=query(c,"""SELECT check_id,bucket,state,evidence FROM gb_identity.guardian_samples
                WHERE check_id IN ('disk','memory','load') AND bucket>=clock_timestamp()-interval '6 hours'
                ORDER BY bucket,check_id LIMIT 220""").mappings().all()
            reports=query(c,"""SELECT report_day,evidence,created_at,delivered FROM gb_identity.guardian_daily_reports
                ORDER BY report_day DESC LIMIT 7""").mappings().all()
        heartbeat=None
        if hasattr(self,"guardian_runtime_dir"):
            from gb_backend.reliability.heartbeat import inspect_heartbeat
            heartbeat=inspect_heartbeat(self.guardian_runtime_dir,require_lock=True)
            heartbeat.pop("pid",None)
        def serialize(row):
            return {k:(str(v) if isinstance(v,uuid.UUID) else v.isoformat() if hasattr(v,"isoformat") else v)
                    for k,v in row.items()}
        checks=[dict(serialize(r),stale=r["age_seconds"]>max(120,3*int(r["evidence"].get("interval_seconds",30)))) for r in health]
        from gb_backend.ai.prepared_math import PUBLIC_MATH
        return dict(prepared_math=PUBLIC_MATH.stats(),checks=checks,incidents=[serialize(r) for r in incidents],pending_delivery=pending,
                    heartbeat=heartbeat,resource_samples=[serialize(r) for r in samples],daily_reports=[serialize(r) for r in reports],
                    supervisor_state="not_observed" if not checks else "stale" if any(r["stale"] for r in checks) else "observed",
                    recovery_authority=False)

    def guardian_acknowledge(self,token,body):
        if not isinstance(body["incident_id"],str):raise ValueError("invalid incident")
        incident=uuid.UUID(body["incident_id"])
        with self.identity.transaction() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
            row=query(c,"""UPDATE gb_identity.guardian_incidents
                SET acknowledged_at=COALESCE(acknowledged_at,clock_timestamp())
                WHERE incident_id=:i RETURNING acknowledged_at""",i=incident).scalar()
            if row is None:raise Denied("not_found")
        return dict(incident_id=str(incident),acknowledged_at=row.isoformat())

    def notification_list(self,token,body):
        before=body["before"]
        if before is not None and (not isinstance(before,str) or not 1<=len(before)<=160):
            raise ValueError("invalid notification cursor")
        with self.workspace(token) as (c,owner):
            params=dict(u=owner)
            clause=""
            if before is not None:
                cursor=query(c,"""SELECT recorded_at,event_id FROM gb_private.notifications
                    WHERE owner_id=:u AND event_id=:id""",u=owner,id=before).mappings().first()
                if cursor is None:raise Denied("not_found")
                params.update(at=cursor["recorded_at"],id=cursor["event_id"])
                clause=" AND (recorded_at,event_id)<(:at,:id)"
            rows=query(c,"""SELECT event_id,category,severity,execution_mode,run_id,message,recorded_at,read_at
                FROM gb_private.notifications WHERE owner_id=:u"""+clause+
                " ORDER BY recorded_at DESC,event_id DESC LIMIT 51",**params).mappings().all()
            unread=query(c,"SELECT count(*) FROM gb_private.notifications WHERE owner_id=:u AND read_at IS NULL",u=owner).scalar_one()
        items=[dict(event_id=r["event_id"],category=r["category"],severity=r["severity"],
                    execution_mode=r["execution_mode"],run_id=str(r["run_id"]) if r["run_id"] else None,
                    message=r["message"],recorded_at=r["recorded_at"].isoformat(),
                    read_at=r["read_at"].isoformat() if r["read_at"] else None) for r in rows[:50]]
        return dict(items=items,unread=unread,next=items[-1]["event_id"] if len(rows)>50 else None)

    def notification_mark(self,token,body):
        event_id,read=body["event_id"],body["read"]
        if not isinstance(event_id,str) or not 1<=len(event_id)<=160 or type(read) is not bool:
            raise ValueError("invalid notification acknowledgement")
        with self.workspace(token) as (c,owner):
            row=query(c,"""UPDATE gb_private.notifications
                SET read_at=CASE WHEN :read THEN COALESCE(read_at,clock_timestamp()) ELSE NULL END
                WHERE owner_id=:u AND event_id=:id RETURNING read_at""",u=owner,id=event_id,read=read).mappings().first()
            if row is None:raise Denied("not_found")
        return dict(event_id=event_id,read_at=row["read_at"].isoformat() if row["read_at"] else None)

    def me(self,token):
        with self.identity.transaction() as c:return public(self.principal(c,token))

    @staticmethod
    def _central_data_status(row):
        return {"provider":"groww","requested":row["requested"] if row else False,
                "revision":row["revision"] if row else 0,"active":False,
                "live_orders_enabled":False}

    def central_data_sharing(self,token):
        with self.identity.transaction() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
            row=query(c,"SELECT requested,revision FROM gb_identity.central_data_sharing WHERE singleton").mappings().first()
            return self._central_data_status(row)

    def save_central_data_sharing(self,token,body):
        with self.mutate() as c:
            actor=self.principal(c,token)
            if actor["role"]!="owner":raise Denied("forbidden")
            if (not isinstance(body,dict) or set(body)!={"requested","revision"} or
                    type(body["requested"]) is not bool or type(body["revision"]) is not int or
                    not 0<=body["revision"]<2147483647):
                raise Denied("invalid_request")
            previous=query(c,"SELECT revision FROM gb_identity.central_data_sharing WHERE singleton").scalar()
            if (previous or 0)!=body["revision"]:raise Denied("stale_or_missing")
            row=query(c,"""INSERT INTO gb_identity.central_data_sharing(singleton,requested,revision,updated_by)
                VALUES(true,:requested,1,:actor)
                ON CONFLICT(singleton) DO UPDATE SET requested=excluded.requested,
                  revision=gb_identity.central_data_sharing.revision+1,
                  updated_by=excluded.updated_by,updated_at=clock_timestamp()
                RETURNING requested,revision""",
                requested=body["requested"],actor=actor["uid"]).mappings().one()
            return self._central_data_status(row)

    def invite(self,token,name,role="trader"):
        name=username(name)
        if role not in ROLES:raise Denied("invalid_role")
        raw=secrets.token_urlsafe(32)
        with self.mutate() as c:
            actor=self.principal(c,token)
            if actor["role"]!="owner":raise Denied("forbidden")
            if query(c,"SELECT 1 FROM gb_identity.users WHERE username=:n",n=name).first():
                raise Denied("username_unavailable")
            query(c,"UPDATE gb_identity.invites SET consumed_at=clock_timestamp() WHERE username=:n AND consumed_at IS NULL",n=name)
            query(c,"""INSERT INTO gb_identity.invites(digest,username,role,expires_at)
                VALUES(:d,:n,:r,clock_timestamp()+make_interval(secs=>:ttl))""",
                d=token_digest(raw),n=name,r=role,ttl=INVITE_TTL)
            self.audit(c,actor["uid"],"invite_created",name)
        return raw

    def signup(self,name,password,invite):
        name,pw=username(name),password_bytes(password,True)
        key=token_digest(invite)
        with self.mutate() as c:
            row=query(c,"""SELECT role FROM gb_identity.invites
                WHERE digest=:d AND username=:n AND consumed_at IS NULL AND expires_at>clock_timestamp()
                FOR UPDATE""",d=key,n=name).first()
            if not row:raise Denied("invalid_invite")
            user=self.insert_user(c,name,pw,row[0])
            query(c,"UPDATE gb_identity.invites SET consumed_at=clock_timestamp() WHERE digest=:d",d=key)
            self.audit(c,uuid.UUID(user["uid"]),"signup")
            return user

    def reserve_login(self,name,source):
        with self.mutate() as c:
            bucket=query(c,"SELECT floor(extract(epoch FROM clock_timestamp())/300)::bigint").scalar_one()
            keys=[(hashlib.sha256(("user:"+name).encode()).hexdigest(),8),
                  (hashlib.sha256(("source:"+str(source)[:128]).encode()).hexdigest(),30)]
            query(c,"DELETE FROM gb_identity.attempts WHERE bucket<:b",b=bucket-1)
            for key,limit in keys:
                count=query(c,"SELECT count FROM gb_identity.attempts WHERE key=:k AND bucket=:b",k=key,b=bucket).scalar()
                if count is not None and count>=limit:raise Denied("rate_limited")
            for key,_ in keys:
                query(c,"""INSERT INTO gb_identity.attempts(key,bucket,count) VALUES(:k,:b,1)
                    ON CONFLICT(key) DO UPDATE SET count=CASE WHEN attempts.bucket=excluded.bucket THEN attempts.count+1 ELSE 1 END,bucket=excluded.bucket""",k=key,b=bucket)
            return query(c,"SELECT uid,password_hash,password_salt,password_iterations,active FROM gb_identity.users WHERE username=:n",n=name).mappings().first()

    def login(self,name,password,source):
        name,pw=username(name),password_bytes(password)
        row=self.reserve_login(name,source)
        # Existing schema permits higher iteration counts. Bound CPU for invalid DB records.
        iterations=row["password_iterations"] if row else ITERATIONS
        if not ITERATIONS<=iterations<=2000000:raise Denied("invalid_credentials")
        actual=hashlib.pbkdf2_hmac("sha256",pw,bytes(row["password_salt"]) if row else bytes(32),iterations)
        valid=hmac.compare_digest(actual,bytes(row["password_hash"]) if row else bytes(32))
        if not valid or not row or not row["active"]:raise Denied("invalid_credentials")
        raw=secrets.token_urlsafe(32)
        with self.mutate() as c:
            match=query(c,"""SELECT uid FROM gb_identity.users WHERE uid=:u AND active
                 AND password_hash=:h AND password_salt=:s AND password_iterations=:i FOR SHARE""",
                 u=row["uid"],h=row["password_hash"],s=row["password_salt"],i=iterations).first()
            if not match:raise Denied("invalid_credentials")
            query(c,"""INSERT INTO gb_identity.sessions(digest,uid,expires_at)
                VALUES(:d,:u,clock_timestamp()+make_interval(secs=>:ttl))""",
                d=token_digest(raw),u=row["uid"],ttl=SESSION_TTL)
            self.audit(c,row["uid"],"login")
        return raw

    def logout(self,token,all_sessions=False):
        with self.mutate() as c:
            actor=self.principal(c,token)
            if all_sessions:
                query(c,"UPDATE gb_identity.sessions SET revoked_at=clock_timestamp() WHERE uid=:u AND revoked_at IS NULL",u=actor["uid"])
            else:
                query(c,"UPDATE gb_identity.sessions SET revoked_at=clock_timestamp() WHERE digest=:d",d=token_digest(token))
            if all_sessions:
                self.clear_issued_sessions(actor["uid"])
            self.audit(c,actor["uid"],"logout_all" if all_sessions else "logout")
        self.kotak_sessions.discard(owner=actor["uid"]) if all_sessions else self.kotak_sessions.discard(token=token)
        if all_sessions:
            self.chart_sessions.invalidate(owner=actor["uid"])

    def deactivate(self,token,name):
        name=username(name)
        with self.mutate() as c:
            actor=self.principal(c,token)
            if actor["role"]!="owner":raise Denied("forbidden")
            row=query(c,"SELECT uid FROM gb_identity.users WHERE username=:n AND role<>'owner' FOR UPDATE",n=name).first()
            if not row:raise Denied("forbidden")
            query(c,"UPDATE gb_identity.users SET active=false WHERE uid=:u",u=row[0])
            query(c,"UPDATE gb_identity.sessions SET revoked_at=clock_timestamp() WHERE uid=:u AND revoked_at IS NULL",u=row[0])
            self.clear_issued_sessions(row[0])
            self.audit(c,actor["uid"],"deactivate",name)
        self.kotak_sessions.discard(owner=row[0])
        self.chart_sessions.invalidate(owner=row[0])
        return {"ok":True}

    def clear_issued_sessions(self, owner):
        with self.workspaces.workspace(owner) as c:
            query(c, """UPDATE gb_private.broker_credentials SET groww_session=NULL
                WHERE owner_id=:u AND groww_session IS NOT NULL""", u=owner)

    def admin_users(self,token,after=""):
        if after:after=username(after)
        with self.identity.transaction() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
            rows=query(c,"""SELECT username,role,active,created_at FROM gb_identity.users
                WHERE username>:a ORDER BY username LIMIT 101""",a=after).mappings().all()
            return {"items":[{"username":r["username"],"role":r["role"],"active":r["active"],"created_at":r["created_at"].isoformat()} for r in rows[:100]],
                    "next":rows[99]["username"] if len(rows)>100 else None}

    def reactivate(self,token,name):
        name=username(name)
        with self.mutate() as c:
            actor=self.principal(c,token)
            if actor["role"]!="owner":raise Denied("forbidden")
            row=query(c,"SELECT uid FROM gb_identity.users WHERE username=:n AND role<>'owner' FOR UPDATE",n=name).first()
            if not row:raise Denied("forbidden")
            # Old sessions remain revoked; fresh password login required.
            query(c,"UPDATE gb_identity.sessions SET revoked_at=clock_timestamp() WHERE uid=:u AND revoked_at IS NULL",u=row[0])
            query(c,"UPDATE gb_identity.users SET active=true WHERE uid=:u",u=row[0])
            self.audit(c,actor["uid"],"reactivate",name)
        return {"ok":True}

    def imports(self,token):
        with self.workspace(token) as (c,uid):
            rows=query(c,"""SELECT source_id,legacy_user,snapshot_hash,created_at,
                jsonb_array_length(payload->'records'->'portfolios') AS holdings,
                jsonb_array_length(payload->'records'->'watchlists') AS watchlists
                FROM gb_private.legacy_imports ORDER BY created_at DESC LIMIT 100""").mappings().all()
            return {"items":[{**dict(r),"source_id":str(r["source_id"]),"created_at":r["created_at"].isoformat()} for r in rows]}

    def import_snapshot(self,token,source_id):
        try:s=uuid.UUID(source_id)
        except (TypeError,ValueError,AttributeError):raise Denied("not_found") from None
        with self.workspace(token) as (c,uid):
            row=query(c,"SELECT payload FROM gb_private.legacy_imports WHERE source_id=:s",s=s).scalar()
            if row is None:raise Denied("not_found")
            return row

    def adopt_legacy_portfolio(self,token,body):
        from gb_backend.workspace.portfolio import adopt_legacy_portfolio
        try:
            with self.workspace(token) as (c,owner):
                return adopt_legacy_portfolio(c,owner,body)
        except IntegrityError:
            raise Denied("duplicate_instrument") from None

    def history_imports(self,token):
        with self.workspace(token) as (c,uid):
            rows=query(c,"""SELECT source_id,category,snapshot_hash,created_at,
                payload->'reconciliation' AS reconciliation
                FROM gb_private.legacy_history ORDER BY created_at DESC LIMIT 100""").mappings().all()
            return {"items":[{**dict(r),"source_id":str(r["source_id"]),"created_at":r["created_at"].isoformat()} for r in rows]}

    def history_snapshot(self,token,source_id,category):
        try:s=uuid.UUID(source_id)
        except (TypeError,ValueError,AttributeError):raise Denied("not_found") from None
        from legacy_history import CATEGORIES
        if not isinstance(category,str) or category not in CATEGORIES:raise Denied("not_found")
        with self.workspace(token) as (c,uid):
            row=query(c,"SELECT payload FROM gb_private.legacy_history WHERE source_id=:s AND category=:k",s=s,k=category).scalar()
            if row is None:raise Denied("not_found")
            return row

    @contextmanager
    def workspace(self,token):
        # Keep the identity row/session share lock until the workspace
        # transaction finishes. Revocation waits for in-flight authorized work.
        with self.identity.transaction() as c:
            actor=self.principal(c,token)
            with self.workspaces.workspace(actor["uid"]) as w:
                yield w,actor["uid"]

    @contextmanager
    def paper_worker_workspace(self,owner):
        """Server-trusted owner only, not an HTTP principal or user-supplied ID.
        Ordinary logout does not revoke an existing worker binding; account
        deactivation and explicit issued-session revocation still take effect.
        """
        if not isinstance(owner,uuid.UUID):raise ValueError("trusted owner required")
        with self.identity.transaction() as c:
            active=query(c,"SELECT uid FROM gb_identity.users WHERE uid=:u AND active FOR SHARE",
                         u=owner).scalar()
            if active is None:raise Denied("authentication_required")
            with self.workspaces.workspace(owner) as w:yield w


    PROFILE_SHARE_CATEGORIES = ("profile","portfolio","watchlist","strategies","runs")

    @staticmethod
    def _profile_share_uuid(value):
        if not isinstance(value,str):
            raise Denied("invalid_request")
        try:return uuid.UUID(value)
        except (ValueError,TypeError,AttributeError):raise Denied("invalid_request") from None

    def profile_sharing_status(self,token,body=None):
        after=None if body is None or body["after"] is None else self._profile_share_uuid(body["after"])
        # The session and active identity remain locked during the scoped read.
        with self.identity.transaction() as c:
            actor=self.principal(c,token)
            uid=actor["uid"]
            with self.workspaces.workspace(uid) as w:
                enabled=query(w,"SELECT enabled FROM gb_private.profile_share_settings WHERE owner_id=:u",u=uid).scalar_one_or_none() is True
                rows=query(w,"""SELECT grant_id,recipient_id,category,created_at,data_consent_version
                    FROM gb_private.profile_share_grants
                    WHERE owner_id=:u AND revoked_at IS NULL
                    AND (CAST(:after AS uuid) IS NULL OR grant_id>CAST(:after AS uuid))
                    ORDER BY grant_id LIMIT 101""",u=uid,after=after).mappings().all() if enabled else []
            ids=list({str(row["recipient_id"]) for row in rows[:100]})
            names={row["uid"]:row["username"] for row in query(c,
                "SELECT uid,username FROM gb_identity.users WHERE uid=ANY(CAST(:ids AS uuid[]))",
                ids=ids).mappings().all()} if ids else {}
            return {"enabled":enabled,"reader_state":"ready","categories":list(self.PROFILE_SHARE_CATEGORIES),
                    "items":[{"grant_id":str(row["grant_id"]),"recipient_id":str(row["recipient_id"]),
                              "username":names.get(row["recipient_id"]),"category":row["category"],
                              "data_published":row["data_consent_version"]==1,
                              "created_at":row["created_at"].isoformat()} for row in rows[:100]],
                    "next":str(rows[99]["grant_id"]) if len(rows)>100 else None}

    def profile_sharing_toggle(self,token,body):
        value=body["enabled"]
        if type(value) is not bool:raise Denied("invalid_request")
        with self.workspace(token) as (c,uid):
            enabled=query(c,"SELECT gb_private.profile_share_toggle(:value)",value=value).scalar_one()
        return {"enabled":enabled,"reader_state":"ready"}

    def profile_sharing_search(self,token,body):
        prefix=username(body["prefix"])
        with self.workspace(token) as (c,uid):
            if query(c,"SELECT enabled FROM gb_private.profile_share_settings WHERE owner_id=:u",u=uid).scalar_one_or_none() is not True:
                raise Denied("forbidden")
            rows=query(c,"SELECT recipient_id,username FROM gb_private.profile_share_search(:prefix)",prefix=prefix).mappings().all()
            return {"items":[{"recipient_id":str(row["recipient_id"]),"username":row["username"]} for row in rows]}

    def profile_sharing_grant(self,token,body):
        recipient=self._profile_share_uuid(body["recipient_id"])
        categories=body["categories"]
        if (not isinstance(categories,list) or not 1<=len(categories)<=len(self.PROFILE_SHARE_CATEGORIES)
                or any(not isinstance(kind,str) or kind not in self.PROFILE_SHARE_CATEGORIES for kind in categories)
                or len(set(categories))!=len(categories)):
            raise Denied("invalid_request")
        from sqlalchemy.exc import DBAPIError
        try:
            with self.workspace(token) as (c,uid):
                if recipient==uid:raise Denied("forbidden")
                grants=[str(query(c,"SELECT gb_private.profile_share_grant(:id,:recipient,:kind)",
                    id=uuid.uuid4(),recipient=recipient,kind=kind).scalar_one()) for kind in categories]
        except DBAPIError as exc:
            if getattr(exc.orig,"sqlstate",None)=="42501" or getattr(exc.orig,"pgcode",None)=="42501":
                raise Denied("forbidden") from None
            raise
        return {"grant_ids":grants,"reader_state":"ready"}

    def profile_sharing_revoke(self,token,body):
        grant=self._profile_share_uuid(body["grant_id"])
        with self.workspace(token) as (c,uid):
            if query(c,"SELECT gb_private.profile_share_revoke(:id)",id=grant).scalar_one() is not True:
                raise Denied("not_found")
        return {"revoked":True,"reader_state":"ready"}

    def profile_sharing_publish(self,token,body):
        grant=self._profile_share_uuid(body["grant_id"])
        version=body["consent_version"]
        if type(version) is not int or version!=1:raise Denied("invalid_request")
        with self.workspace(token) as (c,_):
            if query(c,"SELECT gb_private.profile_share_publish(:id,:version)",id=grant,version=version).scalar_one() is not True:
                raise Denied("not_found")
        return {"published":True,"reader_state":"ready"}

    def profile_sharing_incoming(self,token,body):
        after=None if body["after"] is None else self._profile_share_uuid(body["after"])
        with self.workspace(token) as (c,_):
            rows=query(c,"SELECT grant_id,username,category FROM gb_private.profile_share_incoming(:after)",
                       after=after).mappings().all()
        return {"items":[{"grant_id":str(row["grant_id"]),"username":row["username"],"category":row["category"]}
                         for row in rows[:100]],"next":str(rows[99]["grant_id"]) if len(rows)>100 else None}

    def profile_sharing_read(self,token,body):
        grant=self._profile_share_uuid(body["grant_id"])
        offset=body["offset"]
        if type(offset) is not int or not 0<=offset<=100000:raise Denied("invalid_request")
        with self.workspace(token) as (c,_):
            data=query(c,"SELECT gb_private.profile_share_read(:id,:offset)",id=grant,offset=offset).scalar_one()
            if data is None:raise Denied("not_found")
        rows=data["items"]
        return {**data,"items":rows[:50],"next":offset+50 if len(rows)>50 and offset+50<=100000 else None}

    def notes(self,token):
        with self.workspace(token) as (c,uid):
            rows=query(c,"""SELECT memory_id,payload,created_at FROM gb_private.ai_memory
                WHERE kind='note' ORDER BY created_at DESC,memory_id LIMIT 100""").mappings().all()
            return {"items":[{"id":str(r["memory_id"]),"text":r["payload"].get("text"),"created_at":r["created_at"].isoformat()} for r in rows]}

    def add_note(self,token,value):
        if not isinstance(value,str) or not 1<=len(value.strip())<=2000 or "\x00" in value:
            raise Denied("invalid_note")
        import json
        mid=uuid.uuid4()
        with self.workspace(token) as (c,uid):
            query(c,"""INSERT INTO gb_private.ai_memory(owner_id,memory_id,kind,payload)
                VALUES(:u,:m,'note',CAST(:p AS jsonb))""",u=uid,m=mid,p=json.dumps({"text":value.strip()}))
        return {"id":str(mid)}

    def delete_note(self,token,note):
        try:mid=uuid.UUID(note)
        except (ValueError,TypeError,AttributeError):raise Denied("invalid_note") from None
        with self.workspace(token) as (c,uid):
            result=query(c,"DELETE FROM gb_private.ai_memory WHERE memory_id=:m AND kind='note'",m=mid)
            if result.rowcount!=1:raise Denied("not_found")
        return {"ok":True}

    def check_database_ready(self):
        """Canonical HTTPS runtime must have every required DB connection."""
        required={"identity":self.identity,"workspace":self.workspaces,
                  "account":self.accounts,"reader":self.market_reader}
        for service,pool in required.items():
            if pool is None or pool.service!=service:
                raise RuntimeError("Required database service unavailable: "+service)
            pool.check_ready()
        return True

    def dispose(self):
        self.chart_sessions.close()
        self.kotak_sessions.discard()
        self.identity.dispose();self.workspaces.dispose()
        if self.accounts:self.accounts.dispose()
        if self.market_reader:self.market_reader.dispose()

def from_vault(directory=DEFAULT_DIR,port=5433):
    pw=credentials(LocalVault(directory),port)
    try:key=load_key(directory)
    except FileNotFoundError:key=None
    pools={}
    try:
        for service in ("identity","workspace","account","reader"):
            pools[service]=RuntimePool(service,pw[service],port=port)
        return PgIdentity(pools["identity"],pools["workspace"],pools["account"],key,pools["reader"])
    except Exception:
        for pool in pools.values():pool.dispose()
        raise

def main():
    p=argparse.ArgumentParser(description="Bootstrap PostgreSQL owner (no default password)")
    p.add_argument("command",choices=["bootstrap-owner"])
    p.add_argument("--username",required=True)
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--port",type=int,default=5433)
    a=p.parse_args()
    pw=getpass.getpass("Owner password: ")
    if pw!=getpass.getpass("Confirm password: "):p.error("Passwords do not match")
    auth=None
    try:
        auth=from_vault(a.directory,a.port)
        u=auth.bootstrap_owner(a.username,pw)
        print("Owner created:",u["username"])
    except Denied as exc:
        print("BOOTSTRAP FAILED:",exc.code,file=sys.stderr);return 1
    except Exception as exc:
        print("BOOTSTRAP FAILED:",type(exc).__name__,file=sys.stderr);return 1
    finally:
        if auth:auth.dispose()
    return 0

if __name__=="__main__":raise SystemExit(main())

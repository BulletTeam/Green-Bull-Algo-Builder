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
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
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


def _notification_key(value):
    if (not isinstance(value,str) or not 1<=len(value)<=160
            or any(not char.isprintable() or char.isspace() for char in value)):
        raise ValueError("invalid notification event ID")
    return value


def _guardian_evidence_row(row,serialize,*,report=False):
    from gb_backend.reliability.guardian import validate_probe_evidence,validate_report_evidence
    clean=serialize({k:v for k,v in row.items() if k!="evidence"})
    try:
        evidence=(validate_report_evidence if report else validate_probe_evidence)(row["evidence"])
    except ValueError:
        return dict(clean,evidence={"samples":{},"scope":"unavailable"} if report else {},evidence_state="invalid_evidence")
    return dict(clean,evidence=evidence,evidence_state="observed")


def _guardian_sample(row, serialize):
    clean=_guardian_evidence_row(row,serialize)
    evidence=row["evidence"]
    interval=evidence.get("interval_seconds",30) if isinstance(evidence,dict) else None
    if type(interval) is not int or not 15<=interval<=300:
        return dict(clean,stale=True,evidence_state="invalid_interval")
    if clean["evidence_state"]!="observed":return dict(clean,stale=True)
    return dict(clean,stale=row["age_seconds"]>max(120,3*interval),
                evidence_state="observed" if "interval_seconds" in evidence else "interval_unreported")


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

    def market_stress_bundle(self,token,body):
        if body != {}:raise ValueError("unexpected diagnostic scope")
        from gb_backend.reliability.stress import collect_owner_diagnostic_scopes,DEFAULT_WARNING,DEFAULT_CRITICAL
        from gb_backend.reliability.retained_index_stress import stress_clock,collect_retained_index_stress,add_retained_index_scope
        warning,critical=getattr(self,"stress_thresholds",(DEFAULT_WARNING,DEFAULT_CRITICAL))
        clock=stress_clock()
        with self.identity.transaction() as c:
            owner=self._guardian_owner(c,token)
            with self.workspaces.workspace(owner) as workspace:
                charts=collect_owner_diagnostic_scopes(self,workspace,owner,now_ms=int(clock.timestamp()*1000),
                                                        warning=warning,critical=critical)
        # Existing canonical market reader only; no new subscriptions or
        # provider requests. Do not hold identity/workspace locks for reads.
        indices=collect_retained_index_stress(self.market_reader,now=clock,warning=warning,critical=critical)
        with self.identity.transaction() as c:
            if self._guardian_owner(c,token)!=owner:raise Denied("stale_or_missing")
        return add_retained_index_scope(charts,indices)

    def historical_stress_replay(self,token,body):
        from gb_backend.reliability.historical_stress import read_historical_stress
        from gb_backend.reliability.stress import DEFAULT_WARNING,DEFAULT_CRITICAL
        warning,critical=getattr(self,"stress_thresholds",(DEFAULT_WARNING,DEFAULT_CRITICAL))
        with self.identity.transaction() as c:
            owner=self.principal(c,token)["uid"]
        result=read_historical_stress(self.market_reader,body,warning=warning,critical=critical)
        with self.identity.transaction() as c:
            if self.principal(c,token)["uid"]!=owner:raise Denied("stale_or_missing")
        return result

    def guardian_status(self,token):
        with self.identity.transaction() as c:
            owner=self._guardian_owner(c,token)
            health=query(c,"""SELECT check_id,state,evidence,sampled_at,
                GREATEST(0,extract(epoch FROM clock_timestamp()-sampled_at))::bigint AS age_seconds
                FROM gb_identity.guardian_health ORDER BY check_id""").mappings().all()
            incidents=query(c,"""SELECT i.incident_id,i.check_id,i.severity,i.evidence,i.first_seen,i.last_seen,
                i.occurrences,i.acknowledged_at,i.resolved_at,i.opened_delivery,i.resolved_delivery,
                i.critical_seen,i.critical_delivery,i.workflow_resolved_at,
                CASE WHEN u.active THEN u.username END AS assigned_username
                FROM gb_identity.guardian_incidents i
                LEFT JOIN gb_identity.users u ON u.uid=i.assigned_to
                ORDER BY (i.resolved_at IS NULL) DESC,i.last_seen DESC,i.incident_id LIMIT 100""").mappings().all()
            controls=query(c,"""SELECT playbook,(enabled AND COALESCE(updated_by=:a,false)) AS enabled,
                updated_at FROM gb_identity.guardian_playbook_policy ORDER BY playbook""",a=owner).mappings().all()
            actions=query(c,"""SELECT action,incident_id,playbook,created_at,actor,assignee FROM (
                (SELECT e.event_id,e.action,e.incident_id,e.playbook,e.created_at,
                    COALESCE(actor.username,'Guardian watchdog') AS actor, assignee.username AS assignee
                 FROM gb_identity.guardian_actions e LEFT JOIN gb_identity.users actor ON actor.uid=e.actor
                 LEFT JOIN gb_identity.users assignee ON assignee.uid=e.assignee
                 ORDER BY e.created_at DESC,e.event_id LIMIT 50)
                UNION ALL
                (SELECT r.run_id,'notice_retry_started',r.incident_id,'retry_idempotent_job',r.started_at,
                    'Guardian journal',NULL::text FROM gb_identity.guardian_notice_recovery r
                 ORDER BY r.started_at DESC,r.run_id LIMIT 50)
                UNION ALL
                (SELECT r.run_id,'notice_retry_'||f.outcome,r.incident_id,'retry_idempotent_job',f.finished_at,
                    'Guardian journal',NULL::text FROM gb_identity.guardian_notice_recovery_result f
                 JOIN gb_identity.guardian_notice_recovery r ON r.run_id=f.run_id
                 ORDER BY f.finished_at DESC,r.run_id LIMIT 50)
                UNION ALL
                (SELECT r.generation,'stress_restart_claimed',NULL::uuid,'restart_worker',r.claimed_at,
                    u.username,NULL::text FROM gb_identity.guardian_stress_restart r
                 JOIN gb_identity.users u ON u.uid=r.actor
                 ORDER BY r.claimed_at DESC,r.generation DESC LIMIT 50)
                UNION ALL
                (SELECT f.generation,'stress_restart_'||f.outcome,NULL::uuid,'restart_worker',f.finished_at,
                    u.username,NULL::text FROM gb_identity.guardian_stress_restart_result f
                 JOIN gb_identity.guardian_stress_restart r ON r.generation=f.generation
                 JOIN gb_identity.users u ON u.uid=r.actor
                 ORDER BY f.finished_at DESC,f.generation DESC LIMIT 50)
                ) events ORDER BY created_at DESC,event_id LIMIT 50""").mappings().all()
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
        checks=[_guardian_sample(r,serialize) for r in health]
        from gb_backend.ai.prepared_math import PUBLIC_MATH
        from gb_backend.reliability.domain_health import collect_desk_domain_health
        return dict(domain_workers=collect_desk_domain_health(self),prepared_math=PUBLIC_MATH.stats(),checks=checks,incidents=[dict(_guardian_evidence_row(r,serialize),root_cause="unverified",diagnostic_scope="recorded_probe_symptom") for r in incidents],pending_delivery=pending,
                    heartbeat=heartbeat,resource_samples=[_guardian_evidence_row(r,serialize) for r in samples],daily_reports=[_guardian_evidence_row(r,serialize,report=True) for r in reports],
                    supervisor_state="not_observed" if not checks else "stale" if any(r["stale"] for r in checks) else "observed",
                    playbooks=[dict(serialize(r),runtime={"restart_worker":"guardian_watchdog",
                        "retry_idempotent_job":"guardian_notice_journal",
                        "invalidate_cache":"public_math_cache",
                        "recover_checkpoint":"guardian_paper_checkpoint",
                        "resume_missing_data_fetch":"guardian_gap_repair_operator",
                        "reconnect_feed":"guardian_bounded_chart"}.get(r["playbook"]))
                               for r in controls],action_history=[serialize(r) for r in actions],
                    recovery_authority=False)

    def _guardian_owner(self,c,token):
        actor=self.principal(c,token)
        if actor["role"]!="owner":raise Denied("forbidden")
        return actor["uid"]

    def _guardian_policy_enabled(self,c,actor,name):
        # The principal is already locked as current owner. Match the exact
        # author of the persisted enable receipt as well, not just a flag.
        # Do not inherit stale, missing or foreign authorization.
        enabled=query(c,"""SELECT p.enabled FROM gb_identity.guardian_playbook_policy p
            JOIN gb_identity.users u ON u.uid=p.updated_by
            WHERE p.playbook=:p AND u.uid=:a AND u.active AND u.role='owner'
            FOR SHARE OF p,u""",p=name,a=actor).scalar_one_or_none()
        if enabled is not True:raise Denied("forbidden")

    def _guardian_audit(self,c,actor,action,*,incident=None,assignee=None,playbook=None):
        query(c,"""INSERT INTO gb_identity.guardian_actions
            (event_id,actor,action,incident_id,assignee,playbook)
            VALUES(:e,:a,:op,:i,:u,:p)""",e=uuid.uuid4(),a=actor,op=action,i=incident,u=assignee,p=playbook)

    def _guardian_incident(self,c,body):
        value=body["incident_id"]
        if not isinstance(value,str) or len(value)!=36:raise ValueError("invalid incident")
        incident=uuid.UUID(value)
        row=query(c,"""SELECT assigned_to,acknowledged_at,workflow_resolved_at
            FROM gb_identity.guardian_incidents WHERE incident_id=:i FOR UPDATE""",i=incident).mappings().first()
        if row is None:raise Denied("not_found")
        return incident,row

    def guardian_acknowledge(self,token,body):
        with self.identity.transaction() as c:
            actor=self._guardian_owner(c,token)
            incident,row=self._guardian_incident(c,body)
            when=row["acknowledged_at"]
            if when is None:
                when=query(c,"""UPDATE gb_identity.guardian_incidents SET acknowledged_at=clock_timestamp()
                    WHERE incident_id=:i RETURNING acknowledged_at""",i=incident).scalar_one()
                self._guardian_audit(c,actor,"acknowledge",incident=incident)
        return dict(incident_id=str(incident),acknowledged_at=when.isoformat())

    def guardian_assign(self,token,body):
        with self.identity.transaction() as c:
            actor=self._guardian_owner(c,token)
            name=body["username"]
            assignee=None
            if name is not None:
                name=username(name)
                assignee=query(c,"""SELECT uid FROM gb_identity.users WHERE username=:n AND active
                    FOR SHARE""",n=name).scalar_one_or_none()
                if assignee is None:raise Denied("not_found")
            incident,row=self._guardian_incident(c,body)
            if row["workflow_resolved_at"] is not None:raise Denied("not_found")
            if assignee!=row["assigned_to"]:
                query(c,"UPDATE gb_identity.guardian_incidents SET assigned_to=:u WHERE incident_id=:i",u=assignee,i=incident)
                self._guardian_audit(c,actor,"assign",incident=incident,assignee=assignee)
        return dict(incident_id=str(incident),assigned_username=name)

    def guardian_resolve(self,token,body):
        # Operator workflow closure must never mark a failed probe healthy or
        # suppress its alerts. The observer alone manages resolved_at.
        with self.identity.transaction() as c:
            actor=self._guardian_owner(c,token)
            incident,row=self._guardian_incident(c,body)
            when=row["workflow_resolved_at"]
            if when is None:
                when=query(c,"""UPDATE gb_identity.guardian_incidents
                    SET workflow_resolved_at=clock_timestamp(),workflow_resolved_by=:a
                    WHERE incident_id=:i RETURNING workflow_resolved_at""",a=actor,i=incident).scalar_one()
                self._guardian_audit(c,actor,"resolve",incident=incident)
        return dict(incident_id=str(incident),workflow_resolved_at=when.isoformat())

    def guardian_playbook_policy(self,token,body):
        from gb_backend.reliability.playbooks import APPROVED
        with self.identity.transaction() as c:
            actor=self._guardian_owner(c,token)
            name,enabled=body["playbook"],body["enabled"]
            if name not in APPROVED or type(enabled) is not bool:raise ValueError("invalid playbook policy")
            current=query(c,"""SELECT enabled,updated_by FROM gb_identity.guardian_playbook_policy
                WHERE playbook=:p FOR UPDATE""",p=name).mappings().first()
            if current is None:raise Denied("not_found")
            if current["enabled"]!=enabled or (enabled and current["updated_by"]!=actor):
                query(c,"""UPDATE gb_identity.guardian_playbook_policy SET enabled=:v,
                    updated_at=clock_timestamp(),updated_by=:a WHERE playbook=:p""",v=enabled,a=actor,p=name)
                self._guardian_audit(c,actor,"enable" if enabled else "disable",playbook=name)
        return dict(playbook=name,enabled=enabled,recovery_authority=False)

    def guardian_invalidate_public_cache(self,token,body):
        # Fixed disposable cache only, never credentials, account data, live
        # infrastructure, files, or arbitrary targets. Permission is checked
        # again under a persisted lock at the exact side-effect boundary.
        from gb_backend.ai.prepared_math import PUBLIC_MATH
        if body != {}:raise ValueError("unexpected recovery target")
        with self.identity.transaction() as c:
            self._guardian_owner(c,token)
        def authorize_and_record(outcome,apply):
            with self.identity.transaction() as c:
                actor=self._guardian_owner(c,token)
                self._guardian_policy_enabled(c,actor,"invalidate_cache")
                self._guardian_audit(c,actor,"cache_"+outcome,playbook="invalidate_cache")
                apply()
        outcome=PUBLIC_MATH.invalidate_idle(authorize_and_record)
        return dict(playbook="invalidate_cache",target="public_math_cache",outcome=outcome,
                    recovery_authority=False,live_orders_enabled=False)

    def guardian_restart_stress_observer(self,token,body):
        """One explicit recovery for an already-configured dead diagnostic thread."""
        from gb_backend.reliability.stress_observer_recovery import recover_failed_stress_observer
        if body!={}:raise ValueError("unexpected observer recovery target")
        observer=getattr(self,"stress_observer",None)
        def authorize(c):
            actor=self._guardian_owner(c,token)
            version=query(c,"""SELECT p.updated_at FROM gb_identity.guardian_playbook_policy p
                JOIN gb_identity.users u ON u.uid=p.updated_by
                WHERE p.playbook='restart_worker' AND p.enabled AND u.uid=:actor
                  AND u.active AND u.role='owner' FOR SHARE OF p,u""",actor=actor).scalar_one_or_none()
            if version is None:raise Denied("forbidden")
            return actor,version
        # Authenticate before revealing whether the fixed observer exists.
        with self.identity.transaction() as c:authorize(c)
        return recover_failed_stress_observer(self.identity,observer,authorize,
            lambda:getattr(self,"stress_observer",None) is observer)

    def guardian_recover_checkpoint(self,token,body,*,clock=None,sleeper=None):
        """Explicit owner-only opt-in for the existing expired Paper CAS.

        Not the ordinary Paper supervisor or manual recovery endpoint. No
        automatic action is registered, and no account switch or Live scope.
        The first gate precedes even feed binding; policy and owner session
        are checked again at claim, which cannot be retried under a stale lock.
        """
        if not isinstance(body,dict) or set(body)!={"run_id","version"}:
            raise ValueError("invalid checkpoint action")
        def allowed(c):
            actor=self._guardian_owner(c,token)
            self._guardian_policy_enabled(c,actor,"recover_checkpoint")
            return actor
        with self.identity.transaction() as c:
            actor=allowed(c)
        @contextmanager
        def claim_workspace(owner):
            with self.identity.transaction() as c:
                if allowed(c)!=actor or owner!=actor:raise Denied("forbidden")
                # Do not record a claimed checkpoint if the CAS fails. The
                # workspace commit precedes the identity journal commit; if the
                # latter fails the worker never launches, and its fenced
                # retained checkpoint must expire before a new recovery.
                self._guardian_audit(c,actor,"checkpoint_claimed",playbook="recover_checkpoint")
                with self.workspaces.workspace(owner) as w:yield w
        return self.recover_bound_paper_run(token,body,clock=clock,sleeper=sleeper,
                                          claim_workspace=claim_workspace)

    def guardian_reconnect_chart(self,token,body):
        """Explicit owner-only read-only bounded diagnostic reconnect."""
        from gb_backend.workspace import shared
        from gb_backend.workspace.shared import FeedKey,decrypt_profile,uid
        if not isinstance(body,dict) or set(body)!={"id"}:raise ValueError("unexpected reconnect scope")
        mid=uid(body["id"]);result=None
        try:
            with self.identity.transaction() as c:
                owner=self._guardian_owner(c,token)
                self._guardian_policy_enabled(c,owner,"reconnect_feed")
                with self.workspaces.workspace(owner) as w:
                    row=self._chart_account(w,owner,mid)
                    if row is None:raise Denied("not_found")
                    key=FeedKey(owner,mid,"groww")
                    envelope=bytes(row["envelope"])
                    rev=self.groww_sessions.revision(bytes(row["groww_session"] or envelope))
                    lease=self.chart_sessions.recovery_lease(key,rev)
                    if self.broker_key is None:raise Denied("broker_vault_unavailable")
                    try:profile=decrypt_profile(self.broker_key,owner,mid,"groww",envelope)
                    except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
                    status=None
                    if profile.get("auto_connect") is True:
                        status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
                        if status is None:raise Denied("connect_saved_broker_first")
                        access=status.access
                    else:access=profile["access_token"]
                    def make_factory(deadline,remaining):
                        if status is not None:
                            remaining=min(remaining,int((status.expires_at-self.groww_sessions.clock()).total_seconds()))
                        if remaining<5:raise Denied("connect_saved_broker_first")
                        return shared.chart_factory(access,row["canonical_account_id"],seconds=remaining,absolute_deadline=deadline)
                    self._guardian_audit(c,owner,"reconnect_started",playbook="reconnect_feed")
                    result=self.chart_sessions.reconnect_failed(key,rev,lease,make_factory)
        except SQLAlchemyError:
            if result is not None:
                # Authorized bounded worker already started; never invite an
                # automatic repeat because only the journal commit failed.
                return dict(result,audit_state="outcome_unavailable")
            raise
        return dict(result,audit_state="recorded")

    def notification_list(self,token,body):
        if not isinstance(body,dict) or set(body)!={"before"}:
            raise ValueError("invalid notification cursor")
        before=body["before"]
        if before is not None:before=_notification_key(before)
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
        if not isinstance(body,dict) or set(body)!={"event_id","read"} or type(body["read"]) is not bool:
            raise ValueError("invalid notification acknowledgement")
        event_id,read=_notification_key(body["event_id"]),body["read"]
        with self.workspace(token) as (c,owner):
            row=query(c,"""UPDATE gb_private.notifications
                SET read_at=CASE WHEN :read THEN COALESCE(read_at,clock_timestamp()) ELSE NULL END,
                        acknowledged_at=CASE WHEN :read THEN COALESCE(acknowledged_at,clock_timestamp()) ELSE acknowledged_at END
                WHERE owner_id=:u AND event_id=:id RETURNING read_at""",u=owner,id=event_id,read=read).mappings().first()
            if row is None:raise Denied("not_found")
        return dict(event_id=event_id,read_at=row["read_at"].isoformat() if row["read_at"] else None)

    def notification_delivery_claim(self,token,body):
        """Claim bounded due Android deliveries for the authenticated workspace only."""
        with self.workspace(token) as (c,owner):
            # One device per workspace owns the initial attempt. A different
            # device may redeliver after lease expiry; the inbox always remains.
            query(c,"SELECT pg_advisory_xact_lock(hashtextextended(CAST(:u AS text), 419087))",u=owner)
            query(c,"""WITH due AS (
                    SELECT event_id FROM gb_private.notifications
                    WHERE owner_id=:u AND severity='critical' AND read_at IS NULL
                      AND acknowledged_at IS NULL AND escalated_at IS NULL
                      AND event_id NOT LIKE 'delivery-reminder:%'
                      AND recorded_at<=statement_timestamp()-interval '30 minutes'
                    ORDER BY recorded_at,event_id LIMIT 20 FOR UPDATE SKIP LOCKED
                  ), flagged AS (
                    UPDATE gb_private.notifications n SET escalated_at=statement_timestamp() FROM due
                    WHERE n.owner_id=:u AND n.event_id=due.event_id RETURNING n.event_id
                  )
                  INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                    SELECT :u,'delivery-reminder:'||encode(sha256(convert_to(event_id,'UTF8')),'hex'),
                    'system','critical','informational','An earlier critical notice is still unacknowledged. Check your private inbox.'
                    FROM flagged ON CONFLICT DO NOTHING""",u=owner)
            rows=query(c,"""WITH recent AS (
                    SELECT count(*) AS attempts FROM gb_private.notifications
                    WHERE owner_id=:u AND severity<>'critical'
                      AND (delivered_at>=statement_timestamp()-interval '10 minutes' OR
                        (delivered_at IS NULL AND next_attempt_at-gb_private.notice_backoff(delivery_attempts)
                           >=statement_timestamp()-interval '10 minutes'))
                  ), ordinary AS (
                    SELECT event_id FROM gb_private.notifications
                    WHERE owner_id=:u AND severity<>'critical' AND read_at IS NULL
                      AND delivered_at IS NULL AND delivery_attempts<8
                      AND (next_attempt_at IS NULL OR next_attempt_at<=statement_timestamp())
                      AND gb_private.notice_allowed(category,severity,statement_timestamp())
                    ORDER BY recorded_at,event_id LIMIT (SELECT greatest(0,6-attempts) FROM recent)
                  ), due AS (
                    SELECT event_id FROM gb_private.notifications n
                    WHERE owner_id=:u AND read_at IS NULL AND delivered_at IS NULL
                      AND delivery_attempts<8 AND (next_attempt_at IS NULL OR next_attempt_at<=statement_timestamp())
                      AND (severity='critical' OR event_id IN (SELECT event_id FROM ordinary))
                    ORDER BY (severity='critical') DESC, recorded_at,event_id LIMIT 20 FOR UPDATE SKIP LOCKED
                  )
                  UPDATE gb_private.notifications n
                  SET delivery_attempts=n.delivery_attempts+1,
                      next_attempt_at=statement_timestamp()+gb_private.notice_backoff(n.delivery_attempts+1)
                  FROM due WHERE n.owner_id=:u AND n.event_id=due.event_id
                  RETURNING n.event_id,n.severity,n.delivery_attempts""",u=owner).mappings().all()
        scope=hashlib.sha256(str(owner).encode("ascii")).hexdigest()
        return dict(scope=scope,items=[dict(event_id=r["event_id"],severity=r["severity"],
                    attempt=r["delivery_attempts"]) for r in rows])

    def notification_delivery_receipt(self,token,body):
        """Accept only the active claim generation, including idempotent repeats."""
        items=body["items"]
        if not isinstance(items,list) or not 1<=len(items)<=20:raise ValueError("invalid delivery receipt")
        seen=set()
        for row in items:
            if not isinstance(row,dict) or set(row)!={"event_id","attempt"}:raise ValueError("invalid delivery receipt")
            ident,attempt=row["event_id"],row["attempt"]
            if (not isinstance(ident,str) or not 1<=len(ident)<=160 or "\x00" in ident or
                ident in seen or type(attempt) is not int or not 1<=attempt<=8):
                raise ValueError("invalid delivery receipt")
            seen.add(ident)
        accepted=[]
        with self.workspace(token) as (c,owner):
            for row in sorted(items,key=lambda item:item["event_id"]):
                matched=query(c,"""UPDATE gb_private.notifications
                    SET delivered_at=COALESCE(delivered_at,statement_timestamp()),next_attempt_at=NULL
                    WHERE owner_id=:u AND event_id=:e AND delivery_attempts=:a
                      AND (next_attempt_at IS NOT NULL OR delivered_at IS NOT NULL)
                    RETURNING event_id""",u=owner,e=row["event_id"],a=row["attempt"]).scalar()
                if matched is not None:accepted.append(matched)
        return dict(accepted=accepted)

    NOTICE_CATEGORIES=("strategy","order","system","market")

    def notice_preferences(self,token):
        """Owner-scoped. Critical notices ignore every preference; disclosed here."""
        with self.workspace(token) as (c,owner):
            prefs={r["category"]:r["enabled"] for r in query(c,"SELECT category,enabled FROM gb_private.notice_preferences WHERE owner_id=:u",u=owner).mappings()}
            quiet=query(c,"SELECT start_minute,end_minute,tz FROM gb_private.notice_quiet_hours WHERE owner_id=:u",u=owner).mappings().first()
        return dict(categories=[dict(category=k,enabled=prefs.get(k,True)) for k in self.NOTICE_CATEGORIES],
                    quiet_hours=dict(quiet) if quiet else None,critical_always_delivered=True,
                    channels=dict(in_app="available",android_background="requires_permission_and_signed_in_session",external="builder_profile_only"))

    def save_notice_preference(self,token,body):
        category,enabled=body["category"],body["enabled"]
        if category not in self.NOTICE_CATEGORIES or type(enabled) is not bool:raise ValueError("invalid notice preference")
        with self.workspace(token) as (c,owner):
            query(c,"""INSERT INTO gb_private.notice_preferences(owner_id,category,enabled) VALUES(:u,:c,:e)
                ON CONFLICT(owner_id,category) DO UPDATE SET enabled=excluded.enabled""",u=owner,c=category,e=enabled)
        return dict(category=category,enabled=enabled)

    def save_quiet_hours(self,token,body):
        start,end=body["start_minute"],body["end_minute"]
        if start is None and end is None:
            with self.workspace(token) as (c,owner):
                query(c,"DELETE FROM gb_private.notice_quiet_hours WHERE owner_id=:u",u=owner)
            return dict(quiet_hours=None)
        for v in (start,end):
            if type(v) is not int or not 0<=v<=1439:raise ValueError("invalid quiet hours")
        if start==end:raise ValueError("invalid quiet hours")
        with self.workspace(token) as (c,owner):
            query(c,"""INSERT INTO gb_private.notice_quiet_hours(owner_id,start_minute,end_minute) VALUES(:u,:s,:e)
                ON CONFLICT(owner_id) DO UPDATE SET start_minute=excluded.start_minute,end_minute=excluded.end_minute""",u=owner,s=start,e=end)
        return dict(quiet_hours=dict(start_minute=start,end_minute=end,tz="Asia/Kolkata"))

    def announcements(self,token):
        with self.identity.transaction() as c:
            self.principal(c,token)
            rows=query(c,"""SELECT announcement_id,message,severity,created_at,expires_at FROM gb_identity.announcements
                WHERE withdrawn_at IS NULL AND (expires_at IS NULL OR expires_at>clock_timestamp())
                ORDER BY created_at DESC LIMIT 20""").mappings().all()
        return dict(items=[dict(id=str(r["announcement_id"]),message=r["message"],severity=r["severity"],
                    created_at=r["created_at"].isoformat(),expires_at=r["expires_at"].isoformat() if r["expires_at"] else None) for r in rows])

    def announcement_create(self,token,body):
        message,severity,hours=body["message"],body["severity"],body["expires_hours"]
        if not isinstance(message,str) or not 1<=len(message.strip())<=500 or severity not in ("info","warning"):
            raise ValueError("invalid announcement")
        if hours is not None and (type(hours) is not int or not 1<=hours<=720):raise ValueError("invalid announcement")
        with self.mutate() as c:
            actor=self.principal(c,token)
            if actor["role"]!="owner":raise Denied("forbidden")
            ident=uuid.uuid4()
            query(c,"""INSERT INTO gb_identity.announcements(announcement_id,created_by,message,severity,expires_at)
                VALUES(:i,:u,:m,:s,CASE WHEN CAST(:h AS integer) IS NULL THEN NULL ELSE clock_timestamp()+make_interval(hours=>CAST(:h AS integer)) END)""",
                i=ident,u=actor["uid"],m=message.strip(),s=severity,h=hours)
        return dict(id=str(ident))

    def announcement_withdraw(self,token,body):
        if not isinstance(body["announcement_id"],str):raise ValueError("invalid announcement")
        ident=uuid.UUID(body["announcement_id"])
        with self.mutate() as c:
            if self.principal(c,token)["role"]!="owner":raise Denied("forbidden")
            done=query(c,"""UPDATE gb_identity.announcements SET withdrawn_at=clock_timestamp()
                WHERE announcement_id=:i AND withdrawn_at IS NULL RETURNING 1""",i=ident).scalar()
            if done is None:raise Denied("not_found")
        return dict(id=str(ident),withdrawn=True)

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
                WHERE owner_id=:u AND kind='note' ORDER BY created_at DESC,memory_id LIMIT 100""",u=uid).mappings().all()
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
            result=query(c,"DELETE FROM gb_private.ai_memory WHERE owner_id=:u AND memory_id=:m AND kind='note'",u=uid,m=mid)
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

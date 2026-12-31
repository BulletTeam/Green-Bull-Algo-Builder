"""Contract tests for notification delivery (GB-14-04/05/06).

These are offline source-contract checks of the SQL migrations, the Android
service/permission wiring and the Flutter controls. Behaviour on a real
PostgreSQL cluster and on a physical device is certified separately by the
owner; nothing here claims a delivered push."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V = ROOT / "backend" / "pg_migrations" / "core" / "versions"
M087 = (V / "087_notification_delivery.py").read_text(encoding="utf-8")
M088 = (V / "088_notification_prefs.py").read_text(encoding="utf-8")
SERVICE = (ROOT / "flutter_app" / "android_src" / "NotificationService.kt").read_text(encoding="utf-8")
DESK = (ROOT / "flutter_app" / "android_src" / "SecureDeskActivity.kt").read_text(encoding="utf-8")
MAIN = (ROOT / "flutter_app" / "android_src" / "MainActivity.kt").read_text(encoding="utf-8")
BUILD = (ROOT / "flutter_app" / "build.sh").read_text(encoding="utf-8")
DART = (ROOT / "flutter_app" / "lib" / "main.dart").read_text(encoding="utf-8")


class Migrations(unittest.TestCase):
    def test_chain_is_linear_and_heads_match(self):
        self.assertIn('down_revision = "core_089"', M087)
        self.assertIn('down_revision = "core_087"', M088)
        self.assertIn('revision = "core_088"', M088)

    def test_delivery_columns_bounded_and_granted_narrowly(self):
        for col in ("delivery_attempts", "next_attempt_at", "delivered_at", "acknowledged_at", "escalated_at"):
            self.assertIn(col, M087)
        self.assertIn("BETWEEN 0 AND 8", M087)
        self.assertIn("GRANT UPDATE(delivery_attempts,next_attempt_at,delivered_at,acknowledged_at,escalated_at)", M087)
        self.assertNotIn("GRANT ALL", M087)

    def test_backoff_is_exponential_and_capped_at_one_hour(self):
        self.assertIn("least(3600, 30*power(2,", M087)
        # reference model of the same schedule
        def backoff(n):
            return min(3600, int(30 * 2 ** max(0, min(n, 10))))
        self.assertEqual([backoff(n) for n in (1, 2, 3, 7, 8)], [60, 120, 240, 3600, 3600])

    def test_attempts_exhaust_without_further_retry(self):
        self.assertIn("delivery_attempts+1>=8 THEN NULL", M087)
        self.assertIn("'exhausted'", M087)

    def test_critical_is_never_rate_limited_or_preference_suppressed(self):
        self.assertIn("p_severity='critical' OR", M087)   # rate limit
        self.assertIn("p_severity='critical' OR", M088)   # preferences and quiet hours
        self.assertIn("AND severity<>'critical'", M088)   # retention keeps critical

    def test_critical_escalation_requires_unacknowledged_and_once(self):
        self.assertIn("severity='critical'", M087)
        self.assertIn("acknowledged_at IS NULL AND escalated_at IS NULL", M087)

    def test_everything_is_owner_scoped(self):
        for text in (M087, M088):
            self.assertNotIn("SECURITY DEFINER", text)     # RLS of the caller always applies
        self.assertEqual(M088.count("FORCE ROW LEVEL SECURITY"), 1)  # loop covers both tables
        self.assertIn("current_setting('gb.user_id',true)", M088)
        self.assertIn("REVOKE ALL ON gb_identity.announcements FROM PUBLIC", M088)

    def test_quiet_hours_validate_and_wrap_midnight(self):
        self.assertIn("end_minute<>start_minute", M088)
        self.assertIn("m.minute>=q.start_minute OR m.minute<q.end_minute", M088)

    def test_retention_has_floor_and_keeps_unread(self):
        self.assertIn("read_at IS NOT NULL", M088)
        self.assertIn("interval '7 days'", M088)

    def test_destructive_downgrade_disabled(self):
        for text in (M087, M088):
            self.assertIn('raise RuntimeError("Destructive downgrade disabled")', text)


class AndroidDelivery(unittest.TestCase):
    def test_lock_screen_text_is_generic(self):
        self.assertIn("VISIBILITY_PRIVATE", SERVICE)
        self.assertIn("setPublicVersion", SERVICE)
        self.assertNotRegex(SERVICE, r'getString\("message"\)|optString\("message"\)')
        self.assertNotIn("run_id", SERVICE)

    def test_silent_when_unsigned_unpermitted_or_unreachable(self):
        self.assertIn("if (!canPost(this)) return", SERVICE)
        self.assertIn("?: return", SERVICE)
        self.assertIn("catch (_: Exception)", SERVICE)
        self.assertIn("instanceFollowRedirects = false", SERVICE)

    def test_delivery_uses_only_the_signed_desk_https_origin(self):
        # The APK builder validates the one origin before embedding it; the
        # worker must not pick another host or accept redirect/TLS overrides.
        self.assertIn("vps_https_origin(configured)", BUILD)
        self.assertIn('"https://127.0.0.1:8443"', DESK)
        self.assertIn("getString(R.string.gb_private_desk_origin)", DESK)
        self.assertIn("private val origin by lazy { SecureDeskActivity.origin(this) }", SERVICE)
        self.assertIn('getCookie("$origin/")', SERVICE)
        self.assertIn('URL("$origin/api/workspace/notifications/delivery/$action")'
                      '.openConnection() as HttpsURLConnection', SERVICE)
        self.assertIn('setRequestProperty("Origin", origin)', SERVICE)
        self.assertIn("instanceFollowRedirects = false", SERVICE)
        self.assertNotRegex(SERVICE, r"https?://|[Hh]ostnameVerifier|[Ss]slSocketFactory")

    def test_critical_has_high_importance_channel_and_is_not_deduped_away_by_rate_limit(self):
        self.assertIn("IMPORTANCE_HIGH", SERVICE)
        self.assertIn("post(fresh.size, critical)", SERVICE)   # no critical-specific skip

    def test_seen_set_is_bounded(self):
        self.assertIn("takeLast(MAX_SEEN)", SERVICE)
        self.assertIn("bytes.size() + read > MAX_REPLY", SERVICE)
        self.assertIn("sessionCookie() != cookie", SERVICE)
        self.assertNotIn("putString(SEEN, remember(seen, fresh)", SERVICE)

    def test_android_posts_before_receipt_and_persists_scoped_dedupe(self):
        poll=SERVICE[SERVICE.index("private fun poll()"):SERVICE.index("private fun post(")]
        self.assertLess(poll.index('request("claim"'),poll.index("post(fresh.size, critical)"))
        self.assertLess(poll.index("post(fresh.size, critical)"),poll.index(".commit()"))
        self.assertLess(poll.index(".commit()"),poll.index('request("receipt"'))
        self.assertIn('if (SecureDeskActivity.isVps(this)) "$origin|$scope" else scope', poll)
        self.assertIn("prefs.getString(SCOPE, null) == localScope", poll)
        self.assertIn("putString(SCOPE, localScope)", poll)
        self.assertNotIn("putString(SCOPE, scope)", poll)

    def test_permission_flow_and_manifest(self):
        for token in ("POST_NOTIFICATIONS", "enableNotifications", "disableNotifications", "notificationState"):
            self.assertIn(token, MAIN)
        for token in ("android.permission.POST_NOTIFICATIONS", "RECEIVE_BOOT_COMPLETED",
                      ".NotificationService", "android.permission.BIND_JOB_SERVICE"):
            self.assertIn(token, BUILD)
        self.assertRegex(BUILD, r"\.NotificationService.*\n?.*exported.*'false'")

    def test_flutter_discloses_unavailable_state(self):
        self.assertIn("Android অনুমতি দেওয়া হয়নি", DART)
        self.assertIn("লক স্ক্রিনে কোনো ট্রেডিং তথ্য দেখায় না", DART)


class DeskWiring(unittest.TestCase):
    API = (ROOT / "backend" / "gb_backend" / "web" / "desk_identity_api.py").read_text(encoding="utf-8")
    IDENT = (ROOT / "backend" / "gb_backend" / "database" / "pg_identity.py").read_text(encoding="utf-8")
    MARK = (ROOT / "backend" / "gb_backend" / "web" / "desk" / "markup.py").read_text(encoding="utf-8")
    CLIENT = (ROOT / "backend" / "gb_backend" / "web" / "desk" / "client.py").read_text(encoding="utf-8")

    def test_every_route_has_a_backend_method(self):
        for route, method in [("/api/workspace/notifications/preferences", "notice_preferences"),
                              ("/api/workspace/notifications/preferences/save", "save_notice_preference"),
                              ("/api/workspace/notifications/quiet-hours/save", "save_quiet_hours"),
                              ("/api/workspace/notifications/delivery/claim", "notification_delivery_claim"),
                              ("/api/workspace/notifications/delivery/receipt", "notification_delivery_receipt"),
                              ("/api/announcements", "announcements"),
                              ("/api/admin/announcements/create", "announcement_create"),
                              ("/api/admin/announcements/withdraw", "announcement_withdraw"),
                              ("/api/workspace/stress/policies", "stress_policies"),
                              ("/api/workspace/stress/policies/save", "save_stress_policy")]:
            self.assertIn(route, self.API)
            self.assertIn("def " + method, self.IDENT + (ROOT / "backend" / "gb_backend" / "workspace" / "execution.py").read_text(encoding="utf-8"))

    def test_announcement_writes_are_owner_only_and_validated(self):
        self.assertEqual(self.IDENT.count('if actor["role"]!="owner":raise Denied("forbidden")') >= 1, True)
        self.assertIn("1<=len(message.strip())<=500", self.IDENT)
        self.assertIn("1<=hours<=720", self.IDENT)

    def test_owner_announcement_uses_native_principal_uuid(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        import uuid

        from gb_backend.database import pg_identity
        identity=object.__new__(pg_identity.PgIdentity)
        uid=uuid.uuid4()
        transaction=object()
        identity.mutate=lambda: nullcontext(transaction)
        identity.principal=lambda conn,token: {"uid":uid,"role":"owner"}
        with patch.object(pg_identity,"query") as query:
            result=identity.announcement_create("disposable-session",{
                "message":"  Scheduled desk maintenance  ", "severity":"warning", "expires_hours":2})
        conn,sql=query.call_args.args
        self.assertIs(conn,transaction)
        self.assertIn("INSERT INTO gb_identity.announcements",sql)
        self.assertEqual(query.call_args.kwargs,dict(
            i=uuid.UUID(result["id"]),u=uid,m="Scheduled desk maintenance",s="warning",h=2))

    def test_quiet_hours_validation_rejects_equal_or_out_of_range(self):
        self.assertIn("if start==end:raise ValueError", self.IDENT)
        self.assertIn("0<=v<=1439", self.IDENT)

    def test_ui_controls_exist_and_every_element_id_is_defined(self):
        for ident in ("noticeCategories", "quietStart", "quietEnd", "quietSave", "quietClear", "noticePrefStatus",
                      "announcementItems", "announceForm", "stressPolicies", "noticePrefs"):
            self.assertIn('id="%s"' % ident, self.MARK)
            self.assertIn("$('%s')" % ident, self.CLIENT)

    def test_ui_states_critical_is_never_suppressed(self):
        self.assertIn("Critical notices ignore every preference", self.MARK)
        self.assertIn("Default is alert-only", self.MARK)


def load_store_alerts():
    import json, os, threading, time
    code = (ROOT / "builder" / "src_py" / "97d_store_alerts.py").read_text(encoding="utf-8")
    ns = dict(os=os, json=json, threading=threading, time=time)
    exec(compile(code, "97d_store_alerts.py", "exec"), ns)
    return ns


class ExternalChannels(unittest.TestCase):
    def setUp(self):
        self.m = load_store_alerts()
        self.m["_RECENT"].clear()

    def test_quiet_hours_wrap_midnight_and_invalid_is_not_quiet(self):
        q = {"start": "22:00", "end": "07:00"}
        f = self.m["in_quiet_hours"]
        self.assertTrue(f(q, "23:30") and f(q, "06:59") and f(q, "00:00"))
        self.assertFalse(f(q, "07:00") or f(q, "12:00") or f(q, "21:59"))
        self.assertFalse(f(None, "23:00") or f({"start": "25:00", "end": "07:00"}, "23:00"))
        self.assertFalse(f({"start": "10:00", "end": "10:00"}, "10:00"))

    def test_duplicate_noncritical_event_is_skipped_within_window_only(self):
        d = self.m["is_duplicate"]
        self.assertFalse(d("k", 1000.0))
        self.assertTrue(d("k", 1030.0))
        self.assertFalse(d("k", 1200.0))

    def test_recent_memory_is_bounded(self):
        d = self.m["is_duplicate"]
        for i in range(self.m["MAX_RECENT"] + 50):
            d(i, float(i))
        self.assertLessEqual(len(self.m["_RECENT"]), self.m["MAX_RECENT"])

    def test_retry_is_bounded_and_reports_exhaustion(self):
        calls, naps = [], []
        def telegram(al, text):
            calls.append(1)
            return 500, ""
        out = self.m["deliver"]([telegram], {}, "x", sleep=naps.append)
        self.assertEqual(out, {"telegram": None})
        self.assertEqual((len(calls), naps), (3, [1.0, 3.0]))

    def test_retry_stops_after_success_and_survives_exceptions(self):
        n = {"i": 0}
        def whatsapp(al, text):
            n["i"] += 1
            if n["i"] == 1:
                raise OSError("net")
            return 200, "ok"
        out = self.m["deliver"]([whatsapp], {}, "x", sleep=lambda s: None)
        self.assertEqual(out, {"whatsapp": 2})

    def test_critical_events_bypass_quiet_hours_and_dedupe(self):
        self.assertEqual(self.m["CRITICAL_EVENTS"], ("KILL", "FEED_ERROR"))
        src = (ROOT / "builder" / "src_py" / "97d_store_alerts.py").read_text(encoding="utf-8")
        self.assertIn("if not critical:", src)
        block = src.split("if not critical:")[1].split("text =")[0]
        self.assertIn("in_quiet_hours", block)
        self.assertIn("is_duplicate", block)


if __name__ == "__main__":
    unittest.main()


def exercise_delivery(pools, directory):
    """Real migrated PG18 + authenticated HTTPS transport with synthetic notices."""
    from uuid import UUID
    from sqlalchemy import text
    from starlette.testclient import TestClient
    from broker_vault import load_key
    from desk_identity_api import create_app
    from pg_identity import PgIdentity

    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    origin="https://desk.example"
    app=create_app(None,origin,auth=auth)
    def client():
        return TestClient(app,base_url=origin,headers={"Origin":origin})
    def request(client,path,body,status=200):
        response=client.post(path,json=body)
        assert response.status_code==status,(path,response.status_code,response.text)
        return response.json()
    password="ci-fixture-password-123"
    prefix="/api/workspace/notifications"
    claim=prefix+"/delivery/claim"
    receipt=prefix+"/delivery/receipt"
    with client() as admin,client() as a,client() as b,client() as guest:
        request(admin,"/api/auth/login",dict(username="owner",password=password))
        for username,person in (("delivery_alice",a),("delivery_bob",b)):
            invite=request(admin,"/api/admin/invites",dict(username=username,role="trader"),201)["invite"]
            request(person,"/api/auth/signup",dict(username=username,password=password,invite=invite),201)
        owner=UUID(request(a,"/api/auth/login",dict(username="delivery_alice",password=password))["uid"])
        request(b,"/api/auth/login",dict(username="delivery_bob",password=password))
        request(guest,claim,{},401)
        request(a,claim,{"owner_id":str(owner)},400)

        with pools["workspace"].workspace(owner) as c:
            c.execute(text("""INSERT INTO gb_private.notifications
                (owner_id,event_id,category,severity,execution_mode,message,recorded_at)
                VALUES(:u,'critical-fixture','system','critical','informational','Private receipt fixture',
                    clock_timestamp()-interval '1 hour'),
                (:u,'quiet-fixture','market','info','informational','Not for background delivery',clock_timestamp())
                ON CONFLICT DO NOTHING"""),dict(u=owner))
            c.execute(text("""INSERT INTO gb_private.notifications
                (owner_id,event_id,category,severity,execution_mode,message)
                SELECT :u,'ordinary-'||n,'order','warning','paper','Private test notice'
                FROM generate_series(1,9) n"""),dict(u=owner))
        request(a,prefix+"/preferences/save",dict(category="market",enabled=False))
        first=request(a,claim,{})
        items=first["items"]
        original=next(i for i in items if i["event_id"]=="critical-fixture")
        reminders=[i for i in items if i["event_id"].startswith("delivery-reminder:")]
        assert len(reminders)==1 and reminders[0]["severity"]=="critical",items
        assert len(items)==8 and len([i for i in items if i["severity"]=="warning"])==6,items
        assert original["attempt"]==1 and set(original)=={"event_id","severity","attempt"}
        assert request(a,claim,{})["items"]==[]
        other=request(b,claim,{})
        assert other["items"]==[] and other["scope"]!=first["scope"]
        def only(item):
            return {key:item[key] for key in ("event_id","attempt")}
        assert request(b,receipt,{"items":[only(original)]})=={"accepted":[]}
        request(a,receipt,{"items":[dict(event_id="critical-fixture",attempt=True)]},400)
        request(a,receipt,{"items":[only(original),only(original)]},400)
        with pools["workspace"].workspace(owner) as c:
            c.execute(text("""UPDATE gb_private.notifications
                SET delivery_attempts=7,next_attempt_at=clock_timestamp()-interval '1 second'
                WHERE event_id='critical-fixture'"""))
        final=request(a,claim,{})["items"]
        assert final==[dict(event_id="critical-fixture",severity="critical",attempt=8)],final
        assert request(a,claim,{})["items"]==[]
        assert request(a,receipt,{"items":[only(original)]})=={"accepted":[]}
        assert request(a,receipt,{"items":[only(final[0])]})=={"accepted":["critical-fixture"]}
        assert request(a,receipt,{"items":[only(final[0])]})=={"accepted":["critical-fixture"]}
        # Device delivery is not human acknowledgement: only the user action marks read.
        with pools["workspace"].workspace(owner) as c:
            state=c.execute(text("""SELECT delivered_at,acknowledged_at,read_at,escalated_at,delivery_attempts
                FROM gb_private.notifications WHERE event_id='critical-fixture'""")).one()
            assert state.delivered_at and state.escalated_at and not state.acknowledged_at and not state.read_at
            assert state.delivery_attempts==8
        request(a,prefix+"/mark",{"event_id":"critical-fixture","read":True})
        request(a,prefix+"/mark",{"event_id":"critical-fixture","read":False})
        with pools["workspace"].workspace(owner) as c:
            row=c.execute(text("""SELECT acknowledged_at,read_at FROM gb_private.notifications
                WHERE event_id='critical-fixture'""")).one()
            assert row.acknowledged_at and row.read_at is None
        # GB-14-03 inbox category/mode scope, not actual broker or device delivery.
        # Distinct fixture events represent each listed family within the four
        # supported notification categories. No real order/fill is submitted.
        families=(
            ("order-ack","order","paper"),("order-fill","order","paper"),
            ("order-reject","order","paper"),("strategy-start","strategy","paper"),
            ("strategy-stop","strategy","paper"),("sl-tp","strategy","paper"),
            ("risk","system","informational"),("broker-session","system","informational"),
            ("data-freshness","market","informational"),("market","market","informational"),
            ("system","system","informational"),("admin","system","informational"),
        )
        with pools["workspace"].workspace(owner) as c:
            for event,category,mode in families:
                c.execute(text("""INSERT INTO gb_private.notifications
                    (owner_id,event_id,category,severity,execution_mode,message)
                    VALUES(:u,:event,:category,'info',:mode,:message)
                    ON CONFLICT DO NOTHING"""),
                    dict(u=owner,event="family:"+event,category=category,mode=mode,message="Synthetic "+event))
                c.execute(text("""INSERT INTO gb_private.notifications
                    (owner_id,event_id,category,severity,execution_mode,message)
                    VALUES(:u,:event,:category,'info',:mode,:message)
                    ON CONFLICT DO NOTHING"""),
                    dict(u=owner,event="family:"+event,category=category,mode=mode,message="Duplicate"))
        inbox=request(a,prefix+"/list",{"before":None})
        by_id={item["event_id"]:item for item in inbox["items"] if item["event_id"].startswith("family:")}
        assert len(by_id)==len(families),by_id
        assert len([i for i in inbox["items"] if i["event_id"].startswith("family:")])==len(families)
        for event,category,mode in families:
            ident="family:"+event
            row=by_id[ident]
            assert (row["category"],row["execution_mode"],row["message"])==(category,mode,"Synthetic "+event),row
            assert row["read_at"] is None and row["run_id"] is None
            request(b,prefix+"/mark",{"event_id":ident,"read":True},404)
            request(b,prefix+"/list",{"before":ident},404)
        assert request(b,prefix+"/list",{"before":None})=={"items":[],"unread":0,"next":None}
        assert not any(i["event_id"].startswith("family:") for i in request(admin,prefix+"/list",{"before":None})["items"])
        request(a,prefix+"/mark",{"event_id":"family:order-fill","read":True})
        after=request(a,prefix+"/list",{"before":None})
        assert after["unread"]==inbox["unread"]-1
        assert next(i for i in after["items"] if i["event_id"]=="family:order-fill")["read_at"]
        print("NOTICE FAMILY INBOX PG PASS: 12 synthetic families, exact category/mode, dedup, owner-only cursor/mark, unread count",flush=True)
    print("ANDROID DELIVERY PG PASS: scoped claims, rate/debounce, escalation, bounded retry, stale/duplicate receipt, explicit acknowledgement",flush=True)

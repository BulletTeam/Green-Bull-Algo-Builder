"""Notice preferences, quiet hours, admin announcements and retention (GB-14-06).

Critical notices ignore every preference. Preferences are owner-scoped (RLS);
announcements are written by the identity runtime (admin path) and are readable
by authenticated users; retention only deletes the caller's own read notices.
"""
from alembic import op

revision = "core_088"
down_revision = "core_087"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE gb_private.notice_preferences(
        owner_id uuid NOT NULL REFERENCES gb_identity.users(uid),
        category text NOT NULL CHECK(category IN ('strategy','order','system','market')),
        enabled boolean NOT NULL DEFAULT true,
        PRIMARY KEY(owner_id,category))""")
    op.execute("""CREATE TABLE gb_private.notice_quiet_hours(
        owner_id uuid PRIMARY KEY REFERENCES gb_identity.users(uid),
        start_minute smallint NOT NULL CHECK(start_minute BETWEEN 0 AND 1439),
        end_minute smallint NOT NULL,
        tz text NOT NULL DEFAULT 'Asia/Kolkata',
        CONSTRAINT notice_quiet_end_range CHECK(end_minute BETWEEN 0 AND 1439),
        CONSTRAINT notice_quiet_distinct CHECK(end_minute<>start_minute),
        CONSTRAINT notice_quiet_tz_len CHECK(length(tz) BETWEEN 1 AND 64))""")
    for table in ("notice_preferences", "notice_quiet_hours"):
        op.execute("REVOKE ALL ON gb_private." + table + " FROM PUBLIC")
        op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON gb_private." + table + " TO gb_core_runtime")
        op.execute("ALTER TABLE gb_private." + table + " ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE gb_private." + table + " FORCE ROW LEVEL SECURITY")
        op.execute("CREATE POLICY scoped_owner ON gb_private." + table + """ TO gb_core_runtime
            USING(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)
            WITH CHECK(owner_id=nullif(current_setting('gb.user_id',true),'')::uuid)""")
    op.execute("""CREATE TABLE gb_identity.announcements(
        announcement_id uuid PRIMARY KEY,
        created_by uuid NOT NULL REFERENCES gb_identity.users(uid),
        message text NOT NULL CHECK(length(message) BETWEEN 1 AND 500),
        severity text NOT NULL CHECK(severity IN ('info','warning')),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        expires_at timestamptz,
        withdrawn_at timestamptz,
        CONSTRAINT announcement_expiry_after_create CHECK(expires_at IS NULL OR expires_at>created_at))""")
    op.execute("REVOKE ALL ON gb_identity.announcements FROM PUBLIC")
    op.execute("GRANT SELECT,INSERT ON gb_identity.announcements TO gb_identity_runtime")
    op.execute("GRANT UPDATE(withdrawn_at) ON gb_identity.announcements TO gb_identity_runtime")
    # Critical always passes. Otherwise: category enabled (default on) and outside quiet hours.
    op.execute("""CREATE FUNCTION gb_private.notice_allowed(p_category text, p_severity text, p_at timestamptz)
      RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
        SELECT p_severity='critical' OR (
          coalesce((SELECT enabled FROM gb_private.notice_preferences
            WHERE owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND category=p_category),true)
          AND NOT coalesce((SELECT CASE WHEN q.start_minute<q.end_minute
              THEN m.minute>=q.start_minute AND m.minute<q.end_minute
              ELSE m.minute>=q.start_minute OR m.minute<q.end_minute END
            FROM gb_private.notice_quiet_hours q,
              LATERAL (SELECT (extract(hour FROM p_at AT TIME ZONE q.tz)*60
                              +extract(minute FROM p_at AT TIME ZONE q.tz))::integer AS minute) m
            WHERE q.owner_id=nullif(current_setting('gb.user_id',true),'')::uuid),false)) $$""")
    op.execute("""CREATE FUNCTION gb_private.purge_read_notices(p_retain interval) RETURNS integer
      LANGUAGE sql SET search_path=pg_catalog AS $$
        WITH gone AS (DELETE FROM gb_private.notifications
          WHERE owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND read_at IS NOT NULL
            AND severity<>'critical' AND recorded_at<clock_timestamp()-greatest(p_retain,interval '7 days')
          RETURNING 1)
        SELECT count(*)::integer FROM gone $$""")
    op.execute("GRANT DELETE ON gb_private.notifications TO gb_core_runtime")
    for fn in ("notice_allowed(text,text,timestamptz)", "purge_read_notices(interval)"):
        op.execute("REVOKE ALL ON FUNCTION gb_private." + fn + " FROM PUBLIC")
        op.execute("GRANT EXECUTE ON FUNCTION gb_private." + fn + " TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")

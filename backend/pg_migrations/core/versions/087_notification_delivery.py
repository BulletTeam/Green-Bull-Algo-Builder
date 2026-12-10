"""Durable delivery state for owner notices (GB-14-05).

Event ids are already durable and de-duplicated by the (owner_id,event_id)
primary key. This adds attempt/backoff/ack/escalation state and SQL functions
with fixed semantics. Critical notices are never rate-limited or suppressed.
"""
from alembic import op

revision = "core_087"
down_revision = "core_089"  # chained on the head at creation; numbers are labels
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE gb_private.notifications
        ADD COLUMN delivery_attempts smallint NOT NULL DEFAULT 0,
        ADD COLUMN next_attempt_at timestamptz,
        ADD COLUMN delivered_at timestamptz,
        ADD COLUMN acknowledged_at timestamptz,
        ADD COLUMN escalated_at timestamptz,
        ADD CONSTRAINT notice_attempts_range CHECK(delivery_attempts BETWEEN 0 AND 8)""")
    op.execute("""CREATE INDEX notification_pending_delivery ON gb_private.notifications(owner_id,recorded_at)
        WHERE delivered_at IS NULL AND delivery_attempts<8""")
    op.execute("""GRANT UPDATE(delivery_attempts,next_attempt_at,delivered_at,acknowledged_at,escalated_at)
        ON gb_private.notifications TO gb_core_runtime""")
    # 30s,60s,120s ... capped at one hour; deterministic.
    op.execute("""CREATE FUNCTION gb_private.notice_backoff(attempts integer) RETURNS interval
      LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog AS $$
        SELECT make_interval(secs=>least(3600, 30*power(2,greatest(0,least(attempts,10))))::integer) $$""")
    op.execute("""CREATE FUNCTION gb_private.record_notice_attempt(p_event text, p_delivered boolean) RETURNS text
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      DECLARE cur gb_private.notifications%ROWTYPE;
      BEGIN
        SELECT * INTO cur FROM gb_private.notifications
          WHERE owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND event_id=p_event FOR UPDATE;
        IF NOT FOUND THEN RETURN 'not_found'; END IF;
        IF cur.delivered_at IS NOT NULL THEN RETURN 'already_delivered'; END IF;
        IF p_delivered THEN
          UPDATE gb_private.notifications SET delivered_at=clock_timestamp(),delivery_attempts=delivery_attempts+1,
            next_attempt_at=NULL WHERE owner_id=cur.owner_id AND event_id=p_event;
          RETURN 'delivered';
        END IF;
        UPDATE gb_private.notifications SET delivery_attempts=least(8,delivery_attempts+1),
          next_attempt_at=CASE WHEN delivery_attempts+1>=8 THEN NULL
                               ELSE clock_timestamp()+gb_private.notice_backoff(delivery_attempts+1) END
          WHERE owner_id=cur.owner_id AND event_id=p_event;
        RETURN CASE WHEN cur.delivery_attempts+1>=8 THEN 'exhausted' ELSE 'retry_scheduled' END;
      END $$""")
    op.execute("""CREATE FUNCTION gb_private.acknowledge_notice(p_event text) RETURNS boolean
      LANGUAGE sql SET search_path=pg_catalog AS $$
        WITH done AS (UPDATE gb_private.notifications SET acknowledged_at=coalesce(acknowledged_at,clock_timestamp()),
            read_at=coalesce(read_at,clock_timestamp())
          WHERE owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND event_id=p_event RETURNING 1)
        SELECT EXISTS(SELECT 1 FROM done) $$""")
    op.execute("""CREATE FUNCTION gb_private.escalate_unacknowledged_critical(p_grace interval) RETURNS integer
      LANGUAGE sql SET search_path=pg_catalog AS $$
        WITH due AS (UPDATE gb_private.notifications SET escalated_at=clock_timestamp()
          WHERE owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND severity='critical'
            AND acknowledged_at IS NULL AND escalated_at IS NULL AND recorded_at<clock_timestamp()-p_grace
          RETURNING 1)
        SELECT count(*)::integer FROM due $$""")
    # Non-critical rate limit: critical always passes.
    op.execute("""CREATE FUNCTION gb_private.notice_rate_allowed(p_category text, p_severity text,
          p_window interval, p_limit integer) RETURNS boolean
      LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
        SELECT p_severity='critical' OR (SELECT count(*) FROM gb_private.notifications
          WHERE owner_id=nullif(current_setting('gb.user_id',true),'')::uuid AND category=p_category
            AND severity<>'critical' AND recorded_at>clock_timestamp()-p_window)<p_limit $$""")
    for fn in ("notice_backoff(integer)", "record_notice_attempt(text,boolean)", "acknowledge_notice(text)",
               "escalate_unacknowledged_critical(interval)", "notice_rate_allowed(text,text,interval,integer)"):
        op.execute("REVOKE ALL ON FUNCTION gb_private." + fn + " FROM PUBLIC")
        op.execute("GRANT EXECUTE ON FUNCTION gb_private." + fn + " TO gb_core_runtime")


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")

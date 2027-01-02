"""Read-only compatibility evidence regressions; never production or provider data."""
from datetime import datetime,timezone
from unittest import TestCase
from unittest.mock import Mock
from uuid import UUID
from gb_backend.database import private_upstox_active_preflight as preflight
from pg_migrate import HEADS

NOW=datetime(2027,1,2,14,tzinfo=timezone.utc)

def migration(revision,parent,name,sha):
    return dict(revision=revision,parents=[] if parent is None else [parent],filename=name,sha256=sha)

def fork_lineage():
    # Read-only migration source hashes witnessed for the deployed fork. Do
    # not copy, execute, or stamp these alternative revisions into Main.
    return {
        "core":[
            migration("core_101","core_100","101_strategy_library_organization.py",
                      "66aa37b908c8666d13c6e7cc125f4a582a13451ec4c0084f2c2124460403f2c9"),
            migration("core_105","core_101","105_backtest_runs.py",
                      "7a07f5d8d7ed52281048a1fbbc4728b40c07a315fdaa6fe0bd07cf41facdc376"),
            migration("core_113_upstox_live_witness","core_112_order_policy","113_upstox_live_witness_review.py",
                      "fe7f051957faa21ed6d7508f7389e35203319405409b16d8a438c288f503b346"),
        ],
        "market":[
            migration("market_013","market_011","013_live_market_coverage.py",
                      "a84889030e3c3ba94ee251f798203ab54b7c6ab14de464e52d8c601030d61cf6"),
            migration("market_014","market_013","014_packed_option_archive.py",
                      "45d397ad33d49ef699d65ac8aba8a3f8b74e708f9a85b2cd2b040a998a0123fe"),
            migration("market_015_official_fo_eod","market_014","015_official_fo_eod.py",
                      "c600646c6ec59a849d012efb4a67daf7920048348924b4e29674ef443736dfbc"),
        ],
    }

def fork_catalogue():
    # Bounded witnessed old CHECK, PK/FK and RLS metadata only: the new table
    # is absent. Partial witness is not an exact disposable reference.
    old=dict(kind="r",rls=True,forced=True,constraints=[
        ["upx_batch_kind","c",True,"CHECK ((kind = ANY (ARRAY['spot'::text, 'expired_option'::text, 'expired_future'::text])))"],
        ["upstox_minute_batches_pkey","p",True,"PRIMARY KEY (owner_id, account_id, instrument, kind, series_key, trade_day)"],
        ["upstox_minute_batches_owner_id_account_id_fkey","f",True,
         "FOREIGN KEY (owner_id, account_id) REFERENCES gb_private.broker_accounts(owner_id, account_id) ON DELETE CASCADE"],
    ])
    old["sha256"]=preflight.digest(old)
    return dict(core=dict(target="core",revision="core_113_upstox_live_witness",legacy=old,active=None),
                market=dict(target="market",revision="market_015_official_fo_eod",packed={"present":True}))

def synthetic_artifact():
    day="2027-01-01"
    return dict(response_scope="raw_exact_day",trade_day=day,source_key="NSE_FO|990001",
        request_url="https://api.upstox.com/v3/historical-candle/NSE_FO%7C990001/minutes/1/"+day+"/"+day,
        bod_sha256="1"*64,raw_response_sha256="2"*64,profile_receipt_sha256="3"*64,
        persistent_budget_receipt_sha256="4"*64,bod_last_modified_at="2027-01-01T23:52:40+00:00",
        bod_acquired_at="2027-01-02T00:30:00+00:00",response_received_at="2027-01-02T01:00:00+00:00",
        selected_account_binding=dict(routing_revision=2,credential_updated_at="2027-01-01T12:00:00+00:00"))

class CompatibilityTests(TestCase):
    def test_same_numeric_id_different_source_is_not_compatible(self):
        rows=fork_lineage()
        core=preflight.compare_lineage("core",rows["core"])
        market=preflight.compare_lineage("market",rows["market"])
        self.assertEqual(core["state"],"diverged")
        self.assertIn("core_101",core["different"])
        self.assertIn("core_105",core["different"])
        self.assertIn("core_113_upstox_live_witness",core["unknown"])
        self.assertIn("market_013",market["same"])
        self.assertIn("market_014",market["different"])
        malformed=[dict(rows["market"][1],sha256="45d397ad33d49ef699d65ac8aba8a3f8b74e708f9a85b2d040a998a0123fe")]
        with self.assertRaisesRegex(ValueError,"migration evidence row"):
            preflight.compare_lineage("market",malformed)
        self.assertIn("market_015_official_fo_eod",market["unknown"])
        # Missing evidence cannot be treated as a matching ancestor chain.
        self.assertEqual(preflight.compare_lineage("market",[rows["market"][0]])["state"],"incomplete")

    def test_old_kind_and_packed_market_never_used_as_fallback(self):
        witness=fork_catalogue()
        artifact=synthetic_artifact()
        artifact.pop("bod_acquired_at");artifact.pop("persistent_budget_receipt_sha256")
        result=preflight.classify(**witness,observed_lineage=fork_lineage(),artifact=artifact,now=NOW)
        self.assertEqual(result["state"],"blocked")
        self.assertEqual(result["legacy_scope"],"spot_and_expired_only")
        self.assertTrue(result["packed_market_present"])
        self.assertEqual(result["allowed_storage"],"separate_active_archive_only")
        for reason in ("core_revision_mismatch","market_revision_mismatch","core_lineage_diverged",
                       "market_lineage_diverged","separate_active_archive_missing","legacy_archive_not_active_namespace"):
            self.assertIn(reason,result["schema_blockers"])
        self.assertIn("bod_acquired_at_missing",result["artifact_blockers"])
        self.assertIn("persistent_budget_receipt_sha256_missing",result["artifact_blockers"])
        self.assertFalse(result["authorizes_mutation"])
        self.assertFalse(result["authorizes_deployment"])
        self.assertFalse(result["artifact_bytes_verified"])

    def test_canonical_range_not_raw_exact_day_and_clocks_never_inferred(self):
        artifact=synthetic_artifact()
        self.assertEqual(preflight.artifact_blockers(artifact,now=NOW),[])
        old=dict(artifact,response_scope="canonical_range",canonical_response_sha256=artifact["raw_response_sha256"])
        old.pop("raw_response_sha256")
        self.assertIn("raw_exact_day_required",preflight.artifact_blockers(old,now=NOW))
        self.assertIn("raw_response_sha256_missing",preflight.artifact_blockers(old,now=NOW))
        later=dict(artifact,bod_acquired_at="2027-01-02T02:00:00+00:00")
        self.assertIn("acquisition_chronology_invalid",preflight.artifact_blockers(later,now=NOW))
        self.assertIn("exact_request_scope_mismatch",preflight.artifact_blockers(dict(artifact,request_url=artifact["request_url"][:-10]),now=NOW))
        # Even matching numeric heads are only labels.
        catalogue=fork_catalogue();catalogue["core"]["revision"]=HEADS["core"];catalogue["market"]["revision"]=HEADS["market"]
        result=preflight.classify(**catalogue,artifact=artifact,now=NOW)
        self.assertEqual(result["state"],"blocked")
        self.assertIn("core_lineage_unverified",result["schema_blockers"])

    def test_catalogue_requires_already_read_only_connection(self):
        conn=Mock();conn.execute.return_value.fetchone.return_value=("off",)
        with self.assertRaisesRegex(ValueError,"read-only"):
            preflight.inspect_catalogue(conn,"core")
        conn.execute.assert_called_once_with("SHOW transaction_read_only")

def fixture_archive_rows(conn,owner):
    """CI-only immutable synthetic owner row witness; no production entry point."""
    if not isinstance(owner,UUID) or conn.execute("SHOW transaction_read_only").fetchone()!=("on",):
        raise ValueError("disposable read-only fixture required")
    rows={}
    for table,digests in (("upstox_minute_batches","digest"),("upstox_active_minute_batches","content_digest,evidence_digest")):
        # Both statements are fixed table/column names above; only the
        # disposable test owner UUID is bound. No broad archive scan.
        values=conn.execute(f"""SELECT account_id::text,instrument,kind,series_key,trade_day::text,{digests},payload
            FROM gb_private.{table} WHERE owner_id=%s
            ORDER BY account_id,instrument,kind,series_key,trade_day""",(owner,)).fetchall()
        assert values
        rows[table]=dict(count=len(values),sha256=preflight.digest(values))
    return rows

def assert_restored_catalogue(source,restored):
    """Called only after populated disposable logical restore."""
    assert source==restored
    manifest={target:preflight.repository_lineage(target) for target in ("core","market")}
    result=preflight.classify(restored["core"],restored["market"],observed_lineage=manifest,
        reference_catalogue=source,artifact=synthetic_artifact(),now=NOW)
    assert result["state"]=="catalogue_metadata_matches_only",result
    assert not result["authorizes_deployment"] and not result["authorizes_mutation"] and not result["artifact_bytes_verified"]
    assert result["legacy_scope"]=="spot_and_expired_only" and not result["packed_market_present"]
    altered=dict(restored["core"],revision="core_113_upstox_live_witness",active=None)
    blocked=preflight.classify(altered,restored["market"],observed_lineage=fork_lineage(),reference_catalogue=source,
        artifact=synthetic_artifact(),now=NOW)
    assert blocked["state"]=="blocked" and "separate_active_archive_missing" in blocked["schema_blockers"]

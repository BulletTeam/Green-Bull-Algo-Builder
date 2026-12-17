"""Fixtures for the expired-option acquisition lane; no broker network or database writes."""
from contextlib import ExitStack
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import private_upstox_auto_options as auto
from gb_backend.brokers.upstox import upstox

OWNER, ACCOUNT = uuid4(), uuid4()
TODAY = date(2026, 12, 16)
DAY = "2026-12-10"
EXPIRY = date(2026, 12, 15)
PIN = (1, datetime(2026, 12, 10, tzinfo=timezone.utc))
KEYS = [f"NSE_FO|{n}|15-12-2026" for n in range(100, 125)]
REVIEW = {"evidence_digest":"a"*64,"spans":[[555,930]],"status":"open","source_review":True}


def contract(n, strike, side="CE"):
    return dict(instrument_key=KEYS[n], expiry=EXPIRY.isoformat(), segment="NSE_FO",
                underlying_key="NSE_INDEX|Nifty 50", instrument_type=side,
                strike_price=strike, lot_size=65, weekly=True,
                trading_symbol="NIFTY "+str(strike)+" "+side)


class OptionAutoTests(TestCase):
    def test_existing_client_accepts_exact_scoped_expiry_transport(self):
        request = Mock(return_value=(200,{"status":"success","data":[EXPIRY.isoformat()]}))
        with patch.object(upstox,"get",side_effect=AssertionError("global client used")):
            self.assertEqual(upstox.get_expiries("NSE_INDEX|Nifty 50",request=request),[EXPIRY])
        request.assert_called_once()
        self.assertIn("NSE_INDEX%7CNifty%2050",request.call_args.args[0])

    def test_legacy_atm_band_and_exact_keys_are_reused(self):
        rows = [contract(i,10000+50*i) for i in range(25)]
        plan = auto.contract_plan(OWNER,"N50",DAY,EXPIRY,rows,
                                  (Decimal(10500),Decimal(10500)),TODAY)
        self.assertEqual({Decimal(i["strike"]) for _,_,i in plan},
                         {Decimal(10000+50*i) for i in range(5,16)})
        self.assertEqual(len(plan),11)
        with self.assertRaises(ValueError):
            auto.contract_plan(OWNER,"N50",DAY,EXPIRY,[rows[0],rows[0]],
                               (Decimal(10500),Decimal(10500)),TODAY)
        with self.assertRaises(ValueError):
            auto.contract_plan(OWNER,"N50",DAY,EXPIRY,
                               [dict(rows[0],underlying_key="NSE_INDEX|Nifty Bank")],
                               (Decimal(10500),Decimal(10500)),TODAY)

    def test_discovery_checks_owner_profile_before_contract_requests(self):
        session = MagicMock()
        discover = auto.Discovery(session,"OWNER")
        discover.query = Mock(return_value=(200,dict(data=dict(user_id="WRONG",is_active=True))))
        with patch.object(upstox,"get_expiries") as expiries:
            with self.assertRaises(ValueError):
                list(discover.plans(OWNER,"N50",DAY,(Decimal(100),Decimal(100)),TODAY))
            expiries.assert_not_called()

    def test_existing_and_partial_archive_skip_candle_fetch_and_resume(self):
        identity = MagicMock()
        plan = [(EXPIRY,k,dict(series_id="series"+str(i))) for i,k in enumerate(KEYS[:4])]
        discovery = Mock()
        discovery.return_value.plans.side_effect=lambda *a: iter(plan)
        fetch = Mock(return_value={"state":"stored"})
        with TemporaryDirectory() as folder, ExitStack() as st:
            state = Path(folder)
            for name,value in (
                ("_role","owner"),("_binding",(ACCOUNT,"OWNER",PIN,"fixture")),
                ("reviewed_groups",[(DAY,"N50",REVIEW,REVIEW)]),
                ("spot_range",(Decimal(10500),Decimal(10500))),
                ("shared_status",{KEYS[0]:"shared_complete",KEYS[1]:"shared_partial"}),
                ("retained_status","missing"),("_review",(REVIEW["evidence_digest"],REVIEW["spans"]))):
                st.enter_context(patch.object(auto,name,return_value=value))
            st.enter_context(patch.object(auto.archive,"selected_account",return_value=PIN))
            kwargs=dict(guard=lambda:None,today=TODAY,limit=1,
                        session_factory=MagicMock(),discovery=discovery,fetch_one=fetch)
            report=auto.run(identity,OWNER,state,**kwargs)
            self.assertEqual((report["attempted"],report["stored"],report["already_stored"],report["skipped"]),(1,1,1,1))
            self.assertEqual(fetch.call_args.kwargs["option"],(EXPIRY,KEYS[2]))
            self.assertTrue(fetch.call_args.kwargs["resume"])
            self.assertFalse(report["coverage_verified"])
            self.assertEqual(auto.read_cursor(state,OWNER,ACCOUNT),(DAY,"N50",EXPIRY.isoformat(),KEYS[2]))
            fetch.reset_mock()
            report=auto.run(identity,OWNER,state,**kwargs)
            fetch.assert_called_once()
            self.assertEqual(fetch.call_args.kwargs["option"],(EXPIRY,KEYS[3]))
            self.assertEqual(report["state"],"sweep_finished")
            self.assertIsNone(auto.read_cursor(state,OWNER,ACCOUNT))

    def test_missing_spot_does_not_call_provider(self):
        identity=MagicMock()
        discovery=Mock()
        fetch=Mock()
        with TemporaryDirectory() as folder, ExitStack() as st:
            for name,value in (("_role","owner"),("_binding",(ACCOUNT,"OWNER",PIN,"fixture")),
                ("reviewed_groups",[(DAY,"N50",REVIEW,REVIEW)]),("spot_range",None)):
                st.enter_context(patch.object(auto,name,return_value=value))
            st.enter_context(patch.object(auto.archive,"selected_account",return_value=PIN))
            r=auto.run(identity,OWNER,Path(folder),guard=lambda:None,today=TODAY,
                session_factory=MagicMock(),discovery=discovery,fetch_one=fetch)
            discovery.return_value.plans.assert_not_called()
            fetch.assert_not_called()
            self.assertEqual((r["missing"],r["attempted"]),(1,0))
            self.assertFalse(r["coverage_verified"])

    def test_personal_legacy_series_same_contract_is_not_downloaded_again(self):
        from gb_backend.database.derivative_plans import epoch_bounds
        from gb_backend.database.reference_plans import digest
        item = auto.option_identity("N50", EXPIRY, KEYS[0], contract(0,10000))
        old = auto.archive.legacy_option_identity(KEYS[0],"N50",EXPIRY.isoformat(),
            10000,"CE",1,65,"NIFTY 10000 CE","b"*64)
        lo,_=epoch_bounds(date.fromisoformat(DAY),date.fromisoformat(DAY))
        fo=dict(REVIEW,spans=[[555,557]])
        batch=auto.archive.minute_batch("N50",DAY,fo["evidence_digest"],fo["spans"],
            [[lo+555*60,10,11,9,10,0,None],[lo+556*60,10,11,9,10,1,None]],
            identity=old,today=TODAY)
        identity=MagicMock()
        c=identity.workspaces.workspace.return_value.__enter__.return_value
        rows=c.execute.return_value.mappings.return_value
        row=dict(digest=digest(batch),payload=batch)
        with patch.object(auto.archive,"selected_account",return_value=PIN):
            rows.all.return_value=[row]
            self.assertEqual(auto.retained_status(identity,OWNER,ACCOUNT,PIN,"N50",DAY,item,fo,TODAY),
                             "already_stored")
            self.assertEqual(c.execute.call_args.args[1]["native"],KEYS[0])
            rows.all.return_value=[row,row]
            self.assertEqual(auto.retained_status(identity,OWNER,ACCOUNT,PIN,"N50",DAY,item,fo,TODAY),
                             "archive_conflict")
            rows.all.return_value=[dict(row,digest="c"*64)]
            self.assertEqual(auto.retained_status(identity,OWNER,ACCOUNT,PIN,"N50",DAY,item,fo,TODAY),
                             "archive_conflict")


class BackfillBoundsTests(TestCase):
    def call(self, **kw):
        identity = MagicMock()
        with patch.object(auto, "_role", return_value="none"):
            return auto.run(identity, OWNER, Path("."), guard=lambda: None, today=TODAY, **kw)

    def test_timer_bounds_stay_strict(self):
        for kw in (dict(lookback=371), dict(limit=9), dict(lookback=800, backfill=False)):
            with self.assertRaises(ValueError):
                self.call(**kw)

    def test_backfill_raises_bounds_but_still_capped(self):
        self.assertEqual(self.call(lookback=800, limit=4000, budget=6900, backfill=True)["state"],
                         "account_unavailable")
        for kw in (dict(lookback=801), dict(limit=4001), dict(budget=7000), dict(budget=0)):
            args = dict(lookback=800, limit=4000, budget=6900, backfill=True)
            args.update(kw)
            with self.assertRaises(ValueError):
                self.call(**args)


class BatchFetchTests(TestCase):
    KEY = KEYS[0]

    def candles(self, *days):
        return [[f"{d}T09:15:00+05:30", 1, 2, 0.5, 1, 10] for d in days]

    def make(self, verified=True):
        discovery = Mock(verified=verified, contracts={("N50", EXPIRY): [contract(0, 10000)]},
                         query=Mock())
        return auto.BatchFetch(Mock(), "OWNER", discovery), discovery

    def test_one_provider_window_serves_many_days_and_identity_is_exact(self):
        batch, _ = self.make()
        rows = self.candles("2026-12-09", "2026-12-10", "2026-12-10")
        with patch.object(upstox, "fetch_option_1m", return_value=(True, rows)) as fetch, \
                patch.object(auto, "option_identity", return_value={"source_key": self.KEY, "metadata": {"weekly": True}}):
            a = batch("t", "OWNER", "N50", date(2026, 12, 9), option=(EXPIRY, self.KEY))
            b = batch("t", "OWNER", "N50", date(2026, 12, 10), option=(EXPIRY, self.KEY))
            c = batch("t", "OWNER", "N50", date(2026, 12, 8), option=(EXPIRY, self.KEY))
        self.assertEqual((len(a[0]), len(b[0]), c[0]), (1, 2, []))
        self.assertEqual(fetch.call_count, 1)
        d0, d1 = fetch.call_args.args[1:3]
        self.assertEqual((EXPIRY - d0).days, auto.WEEKLY_WINDOW)
        self.assertEqual(d1, EXPIRY)
        with patch.object(auto, "option_identity", return_value={"source_key": self.KEY, "metadata": {"weekly": False}}), \
                patch.object(upstox, "fetch_option_1m", return_value=(True, rows)) as monthly:
            other, _ = self.make()
            other("t", "OWNER", "N50", date(2026, 12, 9), option=(EXPIRY, self.KEY))
        self.assertEqual((EXPIRY - monthly.call_args.args[1]).days, auto.MONTHLY_WINDOW)
        with patch.object(auto, "option_identity", return_value={"source_key": self.KEY, "metadata": {"weekly": True}}), \
                patch.object(upstox, "fetch_option_1m") as never:
            with self.assertRaises(ValueError):
                self.make()[0]("t", "OWNER", "N50", date(2026, 11, 1), option=(EXPIRY, self.KEY))
            never.assert_not_called()

    def test_failed_window_is_not_cached_and_other_accounts_or_unverified_are_refused(self):
        batch, _ = self.make()
        with patch.object(upstox, "fetch_option_1m", side_effect=[(False, []), (True, self.candles("2026-12-10"))]) as fetch, \
                patch.object(auto, "option_identity", return_value={"source_key": self.KEY, "metadata": {"weekly": True}}):
            with self.assertRaises(ValueError):
                batch("t", "OWNER", "N50", date(2026, 12, 10), option=(EXPIRY, self.KEY))
            rows, _ = batch("t", "OWNER", "N50", date(2026, 12, 10), option=(EXPIRY, self.KEY))
        self.assertEqual((len(rows), fetch.call_count), (1, 2))
        with self.assertRaises(ValueError):
            batch("t", "OTHER", "N50", date(2026, 12, 10), option=(EXPIRY, self.KEY))
        with self.assertRaises(ValueError):
            batch("t", "OWNER", "N50", date(2026, 12, 10), option=None)
        unverified, _ = self.make(verified=False)
        with self.assertRaises(ValueError):
            unverified("t", "OWNER", "N50", date(2026, 12, 10), option=(EXPIRY, self.KEY))
        with self.assertRaises(ValueError):
            batch("t", "OWNER", "N50", date(2026, 12, 10), option=(EXPIRY, KEYS[1]))

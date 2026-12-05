"""Deterministic reviewed source and gap-classification regressions."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from equity_ingest import SCHEMA
from gap_recovery import connect
from reference_ingest import import_sessions,import_actions,actions_connect
from gb_backend.database import reference_plans as plans,reference_store as store,market_inspector as inspector

URL="https://www.nseindia.com/market-data/holiday-calendar"
ACTION_URL="https://www.nseindia.com/companies-listing/corporate-filings-actions"
DAY="2026-01-05"
NEXT="2026-01-06"
ISIN="INE000A01001"
TODAY=dt.date(2026,12,6)
NOW=dt.datetime(2026,12,6,tzinfo=dt.timezone.utc)


def calendar_csv(rows):
    return ("SEGMENT,DAY,STATUS,START,END,SOURCE\n"+"\n".join(",".join(row) for row in rows)).encode()


class ReferencePlanTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()

    def calendar(self):
        path=self.root/"gaps.db"
        with connect(path) as c:
            import_sessions(c,calendar_csv([
                ("NSE_EQ",DAY,"open","09:15","09:17",URL),
                ("NSE_EQ",DAY,"open","09:18","09:20",URL),
                ("NSE_EQ",NEXT,"closed","","",URL),
            ]))
            # Legacy unreviewed sessions are not allowed to become reviewed rows.
            c.execute("INSERT INTO sessions VALUES('BSE_EQ',?,'09:15:00','15:30:00','unreviewed')",(DAY,))
        return path

    def test_reviewed_calendar_only_and_exact_spans(self):
        path=self.calendar()
        p=plans.calendar_plan(path,DAY,NEXT,today=TODAY)
        self.assertEqual(len(p["observations"]),2)
        self.assertEqual(p["observations"][0]["spans"],[[555,557],[558,560]])
        self.assertEqual(p["observations"][1]["spans"],[])
        self.assertEqual(store._verify_plan(p),plans.report(p))
        self.assertFalse(plans.report(p)["provider_verified"])
        self.assertEqual(len(plans.report(p)["sha256"]),64)

    def test_conflicting_reviewed_calendar_rejected(self):
        p=self.calendar()
        with sqlite3.connect(p) as c:c.execute("UPDATE sessions SET end='09:19:00' WHERE segment='NSE_EQ' AND start='09:15:00'")
        with self.assertRaises(ValueError):plans.calendar_plan(p,DAY,NEXT,today=TODAY)

    def test_session_identity_and_source_validation(self):
        for url in ("http://www.nseindia.com/x","https://nseindia.com.evil.test/a","https://www.nseindia.com/x?token=abc"):
            with self.assertRaises(ValueError):plans.session_row("NSE_EQ",DAY,"closed",url,[])
        with self.assertRaises(ValueError):plans.session_row("NSE_EQ",DAY,"open",URL,[])
        with self.assertRaises(ValueError):plans.session_row("NSE_EQ",DAY,"closed",URL,[("09:15","09:17",URL)])
        with self.assertRaises(ValueError):plans.session_row("NSE_EQ",DAY,"open",URL,[("09:15:30","09:17",URL)])
        with self.assertRaises(ValueError):plans.calendar_plan(self.calendar(),DAY,"2027-01-01",today=TODAY)

    def actions(self):
        path=self.root/"actions.db"
        with actions_connect(path) as c:
            import_actions(c,b"SYMBOL,SERIES,PURPOSE,EX-DATE,RECORD DATE\nFIXTUREA,EQ,Dividend,05-Jan-2026,06-Jan-2026\nFIXTUREA,EQ,Bonus,06-Jan-2026,07-Jan-2026\n",ACTION_URL)
        return path

    def test_actions_keyset_and_original_payload(self):
        path=self.actions()
        a=plans.actions_plan(path,limit=1)
        b=plans.actions_plan(path,a["next"],limit=1)
        self.assertEqual(len(a["observations"]),1)
        self.assertEqual(len(b["observations"]),1)
        self.assertIsNone(b["next"])
        self.assertNotEqual(a["observations"][0]["event_digest"],b["observations"][0]["event_digest"])
        for p in (a,b):
            self.assertEqual(store._verify_plan(p),plans.report(p))
            row=p["observations"][0]
            self.assertEqual(hashlib.sha256(row["raw_payload"].encode()).hexdigest(),row["event_digest"])
            self.assertEqual(row["source_url"],ACTION_URL)

    def test_action_mutation_and_orphan_rejected(self):
        path=self.actions()
        with sqlite3.connect(path) as c:c.execute("UPDATE action_events SET purpose='Changed'")
        with self.assertRaises(ValueError):plans.actions_plan(path)
        with sqlite3.connect(path) as c:c.execute("DELETE FROM action_reports")
        with self.assertRaises(ValueError):plans.actions_plan(path)

    def test_universe_observations_preserve_historical_symbol_and_active(self):
        path=self.root/"equity.db"
        with sqlite3.connect(path) as c:
            c.executescript(SCHEMA)
            c.execute("INSERT INTO universe VALUES(?, 'NEW', 'New name', 'EQ', ?, 0, ?, '{}')",(ISIN,DAY,NEXT))
            c.executemany("INSERT INTO universe_history VALUES(?,?,?,?,?)",[(ISIN,DAY,"OLD","EQ",1),(ISIN,NEXT,"NEW","EQ",0)])
        p=plans.universe_plan(path,limit=1,now=NOW)
        q=plans.universe_plan(path,p["next"],limit=1,now=NOW)
        self.assertEqual(p["observations"][0]["symbol"],"OLD")
        self.assertTrue(p["observations"][0]["active"])
        self.assertFalse(q["observations"][0]["active"])
        self.assertEqual(p["instruments"],q["instruments"])
        self.assertIsNone(p["observations"][0]["listed_on"])
        self.assertIsNone(p["observations"][0]["name"])
        self.assertIsNone(q["next"])
        self.assertEqual(store._verify_plan(p),plans.report(p))
        self.assertEqual(store._verify_plan(q),plans.report(q))
        joined=plans.universe_plan(path,now=NOW)
        self.assertEqual(len(joined["instruments"]),1)
        self.assertEqual(len(joined["observations"]),2)
        self.assertEqual(store._verify_plan(joined),plans.report(joined))

    def test_read_only_source_and_unsafe_paths(self):
        path=self.calendar()
        original=path.read_bytes()
        plans.calendar_plan(path,DAY,NEXT,today=TODAY)
        self.assertEqual(path.read_bytes(),original)
        link=self.root/"alias.db";link.symlink_to(path)
        with self.assertRaises(FileNotFoundError):plans.calendar_plan(link,DAY,NEXT,today=TODAY)
        with self.assertRaises(FileNotFoundError):plans.actions_plan(self.root/"absent.db")


class InspectionMathTests(unittest.TestCase):
    def setUp(self):
        self.open=plans.session_row("NSE_EQ",DAY,"open",URL,[("09:15","09:18",URL),("09:20","09:22",URL)])
        self.closed=plans.session_row("NSE_EQ",NEXT,"closed",URL,[])
        self.calendar={("NSE_EQ",DAY):self.open,("NSE_EQ",NEXT):self.closed}
    def test_unknown_calendar_and_membership_not_missing(self):
        membership=dict(active=True,listed_on=DAY)
        self.assertEqual(inspector.date_state(self.open,membership,False),"missing_candidate")
        self.assertEqual(inspector.date_state(self.open,None,False),"membership_unknown")
        self.assertEqual(inspector.date_state(self.open,None,True),"observed_membership_unknown")
        self.assertEqual(inspector.date_state(self.open,dict(active=False,listed_on=DAY),False),"inactive_snapshot")
        self.assertEqual(inspector.date_state(self.closed,membership,True),"unexpected_observation")
        self.assertEqual(inspector.date_state(inspector.empty_calendar("NSE_EQ",DAY),membership,False),"calendar_unknown")

    def test_split_session_gap_and_outside_observation(self):
        rows=[dict(minute=555,volume=None),dict(minute=557,volume=0),dict(minute=558,volume=100),dict(minute=560,volume=1)]
        r=inspector.index_day("N50",DAY,self.calendar,rows)
        self.assertEqual(r["expected_minutes"],5)
        self.assertEqual(r["covered_minutes"],3)
        self.assertEqual(r["missing_ranges"],[[556,557],[561,562]])
        self.assertEqual(r["unexpected_ranges"],[[558,559]])
        self.assertEqual(r["unknown_volume_minutes"],1)
        self.assertEqual(r["zero_volume_minutes"],1)
        self.assertEqual(r["state"],"gap_or_extra_candidate")

    def test_missing_and_closed_calendars(self):
        r=inspector.index_day("SEN",DAY,self.calendar,[])
        self.assertIsNone(r["expected_minutes"])
        self.assertIsNone(r["missing_ranges"])
        self.assertEqual(r["state"],"calendar_unknown")
        r=inspector.index_day("N50",NEXT,self.calendar,[dict(minute=555,volume=1)])
        self.assertEqual(r["expected_minutes"],0)
        self.assertEqual(r["unexpected_ranges"],[[555,556]])

    def test_scope_validation(self):
        scope=dict(first=DAY,last=NEXT,isins=[ISIN],indices=["N50","BN"])
        self.assertEqual(inspector.validate_scope(scope,TODAY)["indices"],["BN","N50"])
        for change in (dict(first=NEXT,last=DAY),dict(indices=["FAKE"]),dict(isins=[ISIN,ISIN]),
                       dict(isins=[],indices=[]),dict(last=TODAY.isoformat()),dict(last="2026-03-01"),
                       dict(owner_id="secret")):
            with self.assertRaises(ValueError):inspector.validate_scope(dict(scope,**change),TODAY)

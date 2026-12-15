"""Deterministic reviewed source and gap-classification regressions."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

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

    def test_calendar_plan_rejects_noncanonical_version_and_minute_types(self):
        from copy import deepcopy
        plan=plans.calendar_plan(self.calendar(),DAY,NEXT,today=TODAY)
        self.assertEqual(store._verify_plan(plan),plans.report(plan))
        for version in (True,1.0):
            with self.subTest(version=version),self.assertRaises(ValueError):
                store._verify_plan(dict(plan,version=version))
        for minute in (True,555.0,"555"):
            altered=deepcopy(plan)
            altered["observations"][0]["spans"][0][0]=minute
            with self.subTest(minute=minute),self.assertRaisesRegex(ValueError,"calendar row"):
                store._verify_plan(altered)

    def test_official_calendar_subset_and_unknown_days(self):
        path=self.root/"official.db"
        raw=(Path(__file__).parent/"reference_data/nse_reviewed_sessions.csv").read_bytes()
        with connect(path) as c:
            self.assertEqual(import_sessions(c,raw),153)
        rows=plans.calendar_plan(path,"2025-10-21","2026-01-26",today=TODAY)["observations"]
        by={x["trade_day"]:x for x in rows if x["segment"]=="NSE_EQ"}
        self.assertEqual(by["2025-10-21"]["spans"],[[825,885]])
        self.assertTrue(by["2025-10-21"]["source_url"].endswith("CMTR70319.pdf"))
        self.assertEqual(by["2026-01-15"]["status"],"closed")
        self.assertTrue(by["2026-01-15"]["source_url"].endswith("CMTR72260.pdf"))
        self.assertEqual(by["2026-01-26"]["status"],"closed")
        self.assertNotIn("2026-01-16",by)

    def test_official_circular_source_plan(self):
        raw=(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes()
        batches=list(plans.official_calendar_plans(raw,today=TODAY))
        self.assertEqual(len(batches),6)
        rows={(r['segment'],r['trade_day']):r for p in batches for r in p['observations']}
        self.assertEqual(len(rows),151)  # two declared future Christmas rows excluded
        for p in batches:self.assertEqual(store._verify_plan(p),plans.report(p))
        eq=rows['NSE_EQ','2026-01-15'];self.assertEqual(eq['status'],'closed')
        self.assertTrue(eq['source_url'].endswith('CMTR72260.pdf'))
        self.assertEqual(rows['NSE_FNO','2026-01-15']['status'],'closed')
        split=rows['NSE_EQ','2024-03-02'];self.assertEqual(split['spans'],[[555,600],[690,750]])
        self.assertTrue(split['source_url'].endswith('MSD60677.pdf'))
        self.assertEqual(split['source_review']['valid_from'],'2024-03-02')
        self.assertEqual(split['source_review']['valid_through'],'2024-03-02')
        self.assertIsNotNone(dt.datetime.fromisoformat(split['source_review']['fetched_at']).utcoffset())
        self.assertEqual(rows['NSE_EQ','2026-02-01']['spans'],[[555,930]])
        self.assertNotIn(('NSE_EQ','2026-11-08'),rows)  # mixed CAS schedule not flattened
        self.assertEqual(rows['NSE_FNO','2026-11-08']['spans'],[[860,940]])
        self.assertTrue(rows['NSE_FNO','2026-11-08']['source_url'].endswith('FAOP76940.pdf'))
        from gb_backend.market_data.chart_sessions import reviewed_calendar_day
        self.assertEqual(reviewed_calendar_day(rows,'NSE_EQ','2030-01-01')['status'],'unknown')
        self.assertEqual(reviewed_calendar_day(rows,'NSE_EQ','2024-03-02')['source_review'],split['source_review'])

    def test_historical_exchange_circulars(self):
        from gb_backend.market_data.chart_sessions import reviewed_calendar_day
        from gb_backend.market_data.observation_gaps import classify_reviewed_gap
        raw=(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes()
        rows={(r['segment'],r['trade_day']):r
              for p in plans.official_calendar_plans(raw,today=TODAY)
              for r in p['observations']}
        # Annual trading holiday circulars (not settlement holidays);
        # Muhurat normal-market circulars supersede the annual holiday entry.
        expected={
            '2021': ('01-26 03-11 03-29 04-02 04-14 04-21 04-25 05-01 05-13 07-21 08-15 08-19 09-10 10-02 10-15 11-05 11-19 12-25',
                     '11-04', ('CMTR46623','FAOP46625'), ('CMTR50050','FAOP50049')),
            '2022': ('01-26 03-01 03-18 04-10 04-14 04-15 05-01 05-03 07-10 08-09 08-15 08-31 10-02 10-05 10-26 11-08 12-25',
                     '10-24', ('CMTR50560','FAOP50561'), ('CMTR54023','FAOP54024')),
            '2023': ('01-26 02-18 03-07 03-30 04-04 04-07 04-14 04-22 05-01 07-29 08-15 09-19 10-02 10-24 11-14 11-27 12-25',
                     '11-12', ('CMTR54757','FAOP54759'), ('CMTR59124','FAOP59126')),
        }
        prefix='https://nsearchives.nseindia.com/content/circulars/'
        for year,(holidays,muhurat,annual,special) in expected.items():
            closed={year+'-'+d for d in holidays.split()}
            day=year+'-'+muhurat
            for i,segment in enumerate(('NSE_EQ','NSE_FNO')):
                with self.subTest(year=year,segment=segment):
                    actual={d:r for (seg,d),r in rows.items()
                            if seg==segment and d.startswith(year+'-')}
                    self.assertEqual(set(actual),closed|{day})
                    for d in closed:
                        row=actual[d]
                        self.assertEqual((row['status'],row['spans'],row['source_url']),
                                         ('closed',[],prefix+annual[i]+'.pdf'))
                        self.assertEqual((row['source_review']['valid_from'],row['source_review']['valid_through']),
                                         (year+'-01-01',year+'-12-31'))
                    row=actual[day]
                    self.assertEqual((row['status'],row['spans'],row['source_url']),
                                     ('open',[[1095,1155]],prefix+special[i]+'.pdf'))
                    self.assertEqual(row['source_review']['valid_from'],day)
                    self.assertEqual(row['source_review']['valid_through'],day)
                    for row in actual.values():
                        self.assertIsNotNone(dt.datetime.fromisoformat(row['source_review']['fetched_at']).utcoffset())
                    reviewed=reviewed_calendar_day(rows,segment,day)
                    self.assertEqual(classify_reviewed_gap(reviewed,[])['missing_ranges'],[[1095,1155]])
        # No assumed weekdays, mock Saturdays or superseded June dates.
        # The original June amendment circulars could not be retrieved.
        for segment in ('NSE_EQ','NSE_FNO'):
            for day in ('2020-01-26','2020-01-27','2022-09-03','2023-06-28','2023-06-29','2023-11-13'):
                with self.subTest(segment=segment,day=day):
                    unknown=reviewed_calendar_day(rows,segment,day)
                    self.assertEqual(unknown['status'],'unknown')
                    self.assertEqual(classify_reviewed_gap(unknown,[])['kind'],'unknown')

    def test_official_circular_rejects_invalid_provenance(self):
        raw=(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes()
        p=next(p for p in plans.official_calendar_plans(raw,today=TODAY)
               if p['scope']['first'].startswith('2024-'))
        row=p['observations'][0]
        for change in ({'valid_through':'2024-03-01'},{'fetched_at':'2099-01-01T00:00:00+00:00'}, {'fetched_at':'2026-01-01'}):
            invalid=dict(row,source_review=dict(row['source_review'],**change))
            with self.assertRaises(ValueError):store._verify_plan(dict(p,observations=[invalid,*p['observations'][1:]]))
        with self.assertRaises(ValueError):list(plans.official_calendar_plans(calendar_csv([('NSE_EQ',DAY,'closed','','',URL)]),today=TODAY))

    def test_current_index_session_is_explicit_and_does_not_widen_archive_import(self):
        now=dt.datetime.now(plans.IST)
        day=now.date().isoformat()
        fetch=(now-dt.timedelta(days=1)).isoformat()
        header='SEGMENT,DAY,STATUS,START,END,SOURCE,FETCHED_AT,VALID_FROM,VALID_THROUGH\n'
        def row(segment='NSE_EQ',date=day,start='09:15',end='15:30',fetched=fetch):
            return f'{segment},{date},open,{start},{end},{URL},{fetched},{date},{date}\n'
        raw=(header+row()).encode()
        plan=plans.current_nse_index_session_plan(raw,today=now.date())
        preview=store._verify_plan(plan)
        self.assertEqual(preview['observations'],1)
        self.assertEqual(plan['scope'],dict(first=day,last=day,current_session=True))
        self.assertEqual(list(plans.official_calendar_plans(raw,today=now.date())),[])
        for bad in (header+row('NSE_FNO'), header+row(date=(now.date()+dt.timedelta(days=1)).isoformat()),
                    header+row(fetched=(now+dt.timedelta(days=1)).isoformat()),
                    header+row()+row('BSE_EQ'), calendar_csv([('NSE_EQ',day,'open','09:15','15:30',URL)]).decode()):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                plans.current_nse_index_session_plan(bad.encode(),today=now.date())
        for scope in (dict(first=day,last=day),dict(plan['scope'],current_session=1),
                      dict(plan['scope'],last=(now.date()+dt.timedelta(days=1)).isoformat())):
            with self.assertRaises(ValueError):
                store._verify_plan(dict(plan,scope=scope))

        from contextlib import redirect_stdout,redirect_stderr
        from io import StringIO
        from reference_ingest import main
        source=self.root/'reviewed-session.csv'
        source.write_bytes(raw)
        command=['calendar','--file',str(source),'--current-nse-session']
        output=StringIO()
        with redirect_stdout(output), patch('pg_provision.credentials') as credentials:
            self.assertEqual(main(command),0)
            credentials.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())['sha256'],preview['sha256'])
        with redirect_stderr(StringIO()), patch('pg_provision.credentials') as credentials:
            with self.assertRaises(SystemExit):main(command+['--central','--expected-sha256','a'*64])
            credentials.assert_not_called()

    def test_calendar_loader_guard(self):
        from reference_ingest import load_official_calendar
        raw=(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes()
        pool=Mock(service='ingest')
        with patch('gb_backend.database.reference_store.apply_reference') as publish:
            with self.assertRaises(InterruptedError):load_official_calendar(pool,raw,today=TODAY,check=Mock(side_effect=InterruptedError('paused')))
            publish.assert_not_called()
            load_official_calendar(pool,raw,today=TODAY)
            self.assertEqual(publish.call_count,6)
            for call in publish.call_args_list:
                self.assertEqual(call.args[2],plans.report(call.args[1])['sha256'])

    def test_official_calendar_gap_boundaries(self):
        from gb_backend.market_data.chart_sessions import reviewed_calendar_day
        from gb_backend.market_data.observation_gaps import classify_reviewed_gap
        from zoneinfo import ZoneInfo
        raw=(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes()
        rows={(r['segment'],r['trade_day']):r for p in plans.official_calendar_plans(raw,today=TODAY) for r in p['observations']}
        split=reviewed_calendar_day(rows,'NSE_EQ','2024-03-02')
        self.assertEqual(classify_reviewed_gap(split,[])['missing_ranges'],[[555,600],[690,750]])
        self.assertEqual(classify_reviewed_gap(split,[],provider_empty=True)['kind'],'provider_empty')
        self.assertEqual(classify_reviewed_gap(split,[555,690])['missing_ranges'],[[556,600],[691,750]])
        observed=list(range(555,600))+list(range(690,750))
        self.assertEqual(classify_reviewed_gap(split,observed,stale=True)['kind'],'stale')
        self.assertEqual(classify_reviewed_gap(split,observed)['kind'],'observed')
        self.assertEqual(classify_reviewed_gap(split,observed+[689])['extra_ranges'],[[689,690]])
        # IST has no DST; midnight UTC belongs to the same IST day and 18:30 UTC starts the next one.
        for instant in ('2024-03-02T03:45:00+00:00','2024-03-02T06:00:00+00:00'):
            stamp=dt.datetime.fromisoformat(instant).astimezone(ZoneInfo('Asia/Kolkata'))
            self.assertEqual(stamp.date().isoformat(),'2024-03-02')
            self.assertIn(stamp.hour*60+stamp.minute,observed)
        midnight=dt.datetime.fromisoformat('2024-03-01T18:30:00+00:00').astimezone(ZoneInfo('Asia/Kolkata'))
        self.assertEqual((midnight.date().isoformat(),midnight.hour,midnight.minute),('2024-03-02',0,0))
        holiday=reviewed_calendar_day(rows,'NSE_EQ','2026-01-15')
        self.assertEqual(classify_reviewed_gap(holiday,[])['kind'],'closed')
        self.assertEqual(classify_reviewed_gap(reviewed_calendar_day(rows,'NSE_EQ','2030-01-01'),[])['kind'],'unknown')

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

    def test_action_report_cannot_lose_some_or_all_of_its_rows(self):
        from contextlib import closing
        path=self.actions()
        with closing(actions_connect(path)) as c:
            with c:
                c.execute("DELETE FROM action_observations WHERE event=(SELECT min(event) FROM action_observations)")
            with self.assertRaisesRegex(ValueError,"action report row count mismatch"):
                plans.actions_plan(path,limit=1)
            with c:c.execute("DELETE FROM action_observations")
            with self.assertRaisesRegex(ValueError,"action report row count mismatch"):
                plans.actions_plan(path)

    def test_action_payload_never_uses_last_duplicate_key_as_evidence(self):
        raw=('{"SYMBOL":"OTHER","SYMBOL":"FIXTUREA","SERIES":"EQ",'
             '"PURPOSE":"Dividend","EX-DATE":"05-Jan-2026","RECORD DATE":"-"}')
        stamp="2026-01-06T09:30:00+00:00"
        with self.assertRaisesRegex(ValueError,"duplicate action payload key"):
            plans.action_row("a"*64,hashlib.sha256(raw.encode()).hexdigest(),ACTION_URL,
                             stamp,"FIXTUREA","EQ",DAY,None,"Dividend",'["dividend"]',raw,now=NOW)

    def test_action_import_cannot_claim_a_different_page(self):
        plan=plans.actions_plan(self.actions())
        rows=plan["observations"]
        first=[rows[0]["report_digest"],rows[0]["event_digest"]]
        bad=(
            dict(plan,scope=dict(after=None,limit=1)),
            dict(plan,scope=dict(after=first,limit=500)),
            dict(plan,observations=list(reversed(rows))),
            dict(plan,next=first),
        )
        for item in bad:
            with self.subTest(scope=item["scope"],cursor=item["next"]), \
                    self.assertRaisesRegex(ValueError,"action (page|cursor)"):
                store._verify_plan(item)

    def test_action_import_binds_report_to_single_acquisition(self):
        plan=plans.actions_plan(self.actions())
        rows=plan["observations"]
        first=rows[0]["observed_at"]
        second=(dt.datetime.fromisoformat(first)-dt.timedelta(seconds=1)).isoformat()
        bad=dict(plan,observations=[rows[0],dict(rows[1],observed_at=second)])
        with self.assertRaisesRegex(ValueError,"action report acquisition"):
            store._verify_plan(bad)

    def test_action_import_refuses_existing_report_metadata_drift(self):
        from contextlib import nullcontext
        plan=plans.actions_plan(self.actions(),limit=1)
        connection=Mock()
        pool=Mock(service="ingest")
        pool.transaction.return_value=nullcontext(connection)
        def query(c,statement,**params):
            self.assertIs(c,connection)
            result=Mock()
            if "SELECT 1 FROM gb_market.reference_batches" in statement:result.scalar.return_value=None
            if "SELECT EXISTS" in statement:result.scalar_one.return_value=True
            else:result.scalar_one.return_value=1
            return result
        with patch.object(store,"q",side_effect=query) as capture:
            with self.assertRaisesRegex(ValueError,"action report acquisition"):
                store.apply_reference(pool,plan,plans.report(plan)["sha256"])
        calls=[x.args[1] for x in capture.call_args_list]
        self.assertTrue(any("pg_advisory_xact_lock" in sql for sql in calls))
        self.assertFalse(any("INSERT INTO gb_market.action_report_observations" in sql for sql in calls))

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


class UniverseIdentityTests(unittest.TestCase):
    def row(self,isin=ISIN,symbol="OLD",active=1,day=DAY,**metadata):
        return plans.universe_row(isin,symbol,"Fixture company","EQ",None,active,day,now=NOW,**metadata)

    def test_universe_new_listing(self):
        row=self.row()
        self.assertEqual(plans.universe_diff([], [row]),[dict(type="listed",instrument_id=row["instrument_id"])])

    def test_universe_rename_preserves_isin(self):
        old,new=self.row(),self.row(symbol="NEW",day=NEXT)
        self.assertEqual(old["instrument_id"],new["instrument_id"])
        self.assertEqual(plans.universe_diff([old],[new]),[dict(type="symbol_changed",instrument_id=old["instrument_id"],old="OLD",new="NEW")])
        other=self.row(isin="INE000A01002",symbol="OLD",day=NEXT)
        self.assertNotEqual(old["instrument_id"],other["instrument_id"])
        self.assertEqual({e["type"] for e in plans.universe_diff([old],[other])},{"delisted","listed"})

    def test_universe_delisting_after_absence(self):
        row=self.row()
        expected=[dict(type="delisted",instrument_id=row["instrument_id"])]
        self.assertEqual(plans.universe_diff([row],[]),expected)
        self.assertEqual(plans.universe_diff([row],[self.row(active=0,day=NEXT)]),expected)
        self.assertEqual(plans.universe_diff([self.row(active=0)],[]),[])

    def test_universe_relisting_same_id(self):
        old,new=self.row(active=0),self.row(day=NEXT)
        self.assertEqual(old["instrument_id"],new["instrument_id"])
        self.assertEqual(plans.universe_diff([old],[new]),[dict(type="relisted",instrument_id=old["instrument_id"])])
        self.assertEqual([e["type"] for e in plans.universe_diff([old],[self.row(symbol="NEW",day=NEXT)])],["relisted","symbol_changed"])

    def test_universe_metadata_change_and_canonical_values(self):
        old=self.row(paid_up_value="5.00",market_lot="1",face_value="10.0")
        new=self.row(day=NEXT,paid_up_value="5",market_lot=2,face_value="10")
        self.assertEqual((old["paid_up_value"],old["market_lot"],old["face_value"]),("5",1,"10"))
        events=plans.universe_diff([old],[new]);self.assertEqual(len(events),1)
        self.assertEqual(events[0]["type"],"metadata_changed")
        self.assertEqual((events[0]["old"]["market_lot"],events[0]["new"]["market_lot"]),(1,2))
        self.assertNotEqual(old["evidence_digest"],self.row(paid_up_value="6",market_lot=1,face_value="10")["evidence_digest"])
        self.assertEqual(plans.universe_diff([old],[self.row(day=NEXT,paid_up_value=5,market_lot=1,face_value="10")]),[])

    def test_universe_blank_metadata_and_legacy_digest(self):
        row=self.row(paid_up_value=" ",market_lot="",face_value=None)
        self.assertEqual([row[k] for k in ("paid_up_value","market_lot","face_value")],[None,None,None])
        self.assertEqual(row,self.row())
        self.assertEqual(row["evidence_digest"],plans.digest({k:v for k,v in row.items() if k not in ("paid_up_value","market_lot","face_value","evidence_digest")}))
        self.assertEqual(self.row(paid_up_value=0,face_value=0)["face_value"],"0")

    def test_universe_identical_replay_and_order(self):
        rows=[self.row(),self.row(isin="INE000A01002",symbol="SECOND",active=0)]
        self.assertEqual(plans.universe_diff(rows,list(reversed(rows))),[])
        current=[self.row(symbol="NEW"),self.row(isin="INE000A01002",symbol="SECOND")]
        self.assertEqual(plans.universe_diff(rows,current),plans.universe_diff(list(reversed(rows)),list(reversed(current))))
        with self.assertRaises(ValueError):plans.universe_diff(rows,[current[0],current[0]])

    def test_universe_invalid_metadata_rejected(self):
        for field in ("paid_up_value","face_value","market_lot"):
            for value in (-1,"NaN",float("nan"),"Infinity","not numeric",True,"1_000"):
                with self.subTest(field=field,value=value),self.assertRaises(ValueError):self.row(**{field:value})
        for value in (0,"1.5",2147483648):
            with self.subTest(value=value),self.assertRaises(ValueError):self.row(market_lot=value)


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


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.home=Path(self.temp.name)
        self.path=self.home/"gb_equity.db";self.c=sqlite3.connect(self.path)
        self.addCleanup(self.temp.cleanup);self.addCleanup(self.c.close)
        self.c.executescript(SCHEMA)
        self.c.execute("INSERT INTO universe VALUES(?,'FIXTUREA',NULL,'EQ',NULL,1,'2026-01-01','{}')",(ISIN,));self.c.commit()
    def frame(self,days=(DAY,)):
        import pandas as pd
        return pd.DataFrame([dict(Open=100,High=110,Low=90,Close=105,Volume=12,**{"Adj Close":99}) for _ in days],index=pd.to_datetime(list(days)))
    def test_fetch_basis_and_request_window(self):
        from equity_ingest import save_prices
        from gb_backend.database.pg_market import read_plan
        ticker=Mock();ticker.history.return_value=self.frame((DAY,NEXT))
        self.assertEqual(save_prices(self.c,ISIN,ticker,repair_day=DAY,can_continue=lambda:True),1)
        opts=ticker.history.call_args.kwargs;self.assertFalse(opts["auto_adjust"]);self.assertEqual((opts["start"],opts["end"]),(DAY,NEXT))
        row=read_plan(self.path,"daily",[ISIN],DAY,NEXT)["observations"][0]
        self.assertEqual(row["close"],"105.00000000");self.assertEqual(row["source_fields"]["adjusted_close"],"99.00000000")
        self.assertEqual(row["price_basis"],"auto_adjust_false");self.assertEqual(row["request_window"],dict(start=DAY,end=NEXT,interval="1d",auto_adjust=False))
        # Existing scheduler-facing save_prices consumes a still-missing, exactly reviewed candidate.
        repair="2026-01-07";following="2026-01-08";recent="2026-01-30"
        self.c.execute("INSERT INTO universe_history VALUES(?,?,'FIXTUREA','EQ',1)",(ISIN,repair));self.c.commit()
        with connect(self.home/"gb_gaps.db") as g:
            import_sessions(g,calendar_csv([("NSE_EQ",repair,"open","09:15","15:30",URL)]))
            g.execute("INSERT INTO gaps VALUES('yahoo',?,?,1,1,'candidate',1)",(ISIN,repair))
        ticker.history.side_effect=[self.frame((recent,)),self.frame((repair,following))]
        save_prices(self.c,ISIN,ticker,can_continue=lambda:True)
        self.assertEqual(ticker.history.call_args.kwargs["start"],repair)
        self.assertEqual(self.c.execute("SELECT day FROM daily_bars ORDER BY day").fetchall(),[(DAY,),(repair,),(recent,)])
        self.assertEqual(self.c.execute("SELECT status FROM sync_state WHERE dataset=?",("repair:"+repair,)).fetchone(),("ok",))
    def test_central_watermark_ignores_cache_and_publishes_before_cache(self):
        from equity_ingest import save_prices
        from gb_backend.database import pg_market as pg
        pool=Mock();ticker=Mock();ticker.history.return_value=self.frame((DAY,))
        self.c.execute("INSERT INTO daily_bars VALUES(?,?,'yahoo',100,105,95,101,100,99,NULL,NULL,?)",(ISIN,"2026-02-01","2026-02-02T18:00:00+05:30"));self.c.commit()
        def imported(pool,plan,digest):
            self.assertEqual(self.c.execute("SELECT count(*) FROM daily_bars WHERE day=?",(DAY,)).fetchone()[0],0)
            row=plan['observations'][0]
            self.assertEqual(row['close'],"105.00000000")
            self.assertEqual(row['source_fields']['adjusted_close'],"99.00000000")
            self.assertEqual(row['request_window']['period'],'max')
            self.assertEqual(digest,pg.report(plan)['sha256'])
            return dict(state='imported')
        with patch.object(pg,'yahoo_acquisition_state',return_value=dict(last="2026-02-01",full=False,repair=None)), patch.object(pg,'apply_plan',side_effect=imported) as publish, patch.object(pg,'record_yahoo_attempt') as receipt:
            self.assertEqual(save_prices(self.c,ISIN,ticker,pool=pool,can_continue=lambda:True),1)
            self.assertEqual(ticker.history.call_args.kwargs['period'],'max')
            self.assertEqual(receipt.call_args.args[-3:-1],('imported',1))
            publish.assert_called_once()
        self.assertEqual(self.c.execute("SELECT count(*) FROM daily_bars WHERE day=?",(DAY,)).fetchone()[0],1)

    def test_central_failed_or_stopped_fetch_never_publishes(self):
        from equity_ingest import save_prices,EmptyPriceResponse
        from gb_backend.database import pg_market as pg
        pool=Mock();ticker=Mock();ticker.history.return_value=self.frame(())
        with patch.object(pg,'yahoo_acquisition_state',return_value=dict(last=None,full=False,repair=None)), patch.object(pg,'apply_plan') as publish, patch.object(pg,'record_yahoo_attempt') as receipt:
            with self.assertRaises(EmptyPriceResponse):save_prices(self.c,ISIN,ticker,pool=pool,can_continue=lambda:True)
            self.assertEqual(receipt.call_args.args[-3:-1],('source_empty',0))
            ticker.reset_mock()
            with self.assertRaises(InterruptedError):save_prices(self.c,ISIN,ticker,pool=pool,can_continue=lambda:False)
            self.assertEqual(receipt.call_args.args[-3:-1],('paused',0))
            ticker.history.assert_not_called();publish.assert_not_called()
        self.assertEqual(self.c.execute("SELECT count(*) FROM daily_bars").fetchone()[0],0)

    def test_retry_and_guard(self):
        from equity_ingest import save_prices
        from gb_backend.reliability.guardian import ingestion_guard
        ticker=Mock();ticker.history.side_effect=[TimeoutError(),TimeoutError(),self.frame()];sleeps=[]
        self.assertEqual(save_prices(self.c,ISIN,ticker,can_continue=lambda:True,sleep=sleeps.append),1)
        self.assertEqual(sleeps,[1,2]);self.assertEqual(ticker.history.call_count,3)
        self.assertEqual(ingestion_guard(self.home,free=lambda:0),"low_storage")
        (self.home/".central_sync.pause").touch();self.assertEqual(ingestion_guard(self.home),"paused")
        ticker.reset_mock()
        with self.assertRaises(InterruptedError):save_prices(self.c,ISIN,ticker)
        ticker.history.assert_not_called()
        ticker.history.side_effect=None;ticker.history.return_value=self.frame((NEXT,));checks=iter([True,True,False])
        with self.assertRaises(InterruptedError):save_prices(self.c,ISIN,ticker,can_continue=lambda:next(checks))
        self.assertEqual(self.c.execute("SELECT count(*) FROM daily_bars").fetchone()[0],1)
        ticker.history.return_value=self.frame(())
        with self.assertRaises(ValueError):save_prices(self.c,ISIN,ticker,can_continue=lambda:True)
        self.assertEqual(self.c.execute("SELECT count(*) FROM daily_bars").fetchone()[0],1)
    def test_reviewed_gap_types(self):
        from gb_backend.market_data.chart_sessions import reviewed_calendar_day
        from gb_backend.market_data.observation_gaps import classify_reviewed_gap
        row=plans.session_row("NSE_EQ",DAY,"open",URL,[("09:15","09:17",URL),("09:20","09:21",URL)])
        key=("NSE_EQ",DAY);cal=reviewed_calendar_day({key:row},*key)
        self.assertEqual(classify_reviewed_gap(cal,[555])['missing_ranges'],[[556,557],[560,561]])
        self.assertEqual(classify_reviewed_gap(cal,[555])['kind'],'partial')
        self.assertEqual(classify_reviewed_gap(cal,[],provider_empty=True)['kind'],'provider_empty')
        self.assertEqual(classify_reviewed_gap(cal,[555,556,560],stale=True)['kind'],'stale')
        self.assertEqual(classify_reviewed_gap(reviewed_calendar_day({},*key),[])['kind'],'unknown')
        with self.assertRaises(ValueError):reviewed_calendar_day({key:dict(row,spans=[[555,556]])},*key)


# Recorded subset (first 150 data records) of the public archived EQUITY_L.csv:
# https://github.com/pavan130/NSELIST/blob/main/EQUITY_L.csv
# Original Git blob bec5dece20dc9d28ffe71ea05f70466eb182f8b5.
# The subset is a complete *test* universe, not proof of current NSE membership.
UNIVERSE_FIXTURE=Path(__file__).parent/"fixtures/gb_01_01/EQUITY_L.csv"


def fixture_rows():
    import csv
    with UNIVERSE_FIXTURE.open(encoding="utf-8",newline="") as f:
        return list(csv.reader(f))


def fixture_csv(rows):
    import csv
    import io
    out=io.StringIO(newline="")
    csv.writer(out).writerows(rows)
    return out.getvalue().encode("utf-8")


def refresh_fixture(c,payload,day,pool=None,*,length=None):
    from equity_ingest import refresh_universe
    response=Mock(content=payload,headers={"Content-Length":str(len(payload) if length is None else length)})
    with patch("requests.get",return_value=response),patch("equity_ingest.now",return_value=day+"T17:00:00+05:30"):
        return refresh_universe(c,pool=pool)


class UniverseRefreshTests(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(":memory:")
        self.c.executescript(SCHEMA)
        self.addCleanup(self.c.close)
        self.rows=fixture_rows()
        self.raw=UNIVERSE_FIXTURE.read_bytes()
        self.pool=Mock(service="ingest")

    def snapshot(self):
        return tuple(tuple(self.c.execute("SELECT * FROM "+table+" ORDER BY 1,2").fetchall())
                     for table in ("universe","universe_history"))

    def test_recorded_exchange_metadata_and_unknown_values(self):
        self.rows[2][4]=self.rows[2][5]=self.rows[2][7]=""
        with patch.object(store,"publish_universe_snapshot") as publish:
            self.assertEqual(refresh_fixture(self.c,fixture_csv(self.rows),"2025-12-01",self.pool),150)
        sent=publish.call_args.args[1]
        self.assertEqual(sent[0][-1],dict(paid_up_value="5",market_lot=1,face_value="5"))
        self.assertEqual(sent[1][-1],dict(paid_up_value=None,market_lot=None,face_value=None))
        self.assertEqual(publish.call_args.args[3],hashlib.sha256(fixture_csv(self.rows)).hexdigest())

    def test_truncated_or_small_download_preserves_every_row(self):
        with patch.object(store,"publish_universe_snapshot") as publish:
            self.assertEqual(refresh_fixture(self.c,self.raw,"2025-12-01",self.pool),150)
            publish.reset_mock()
            before=self.snapshot()
            invalid=[(self.raw[:-8],None),(fixture_csv(self.rows[:111]),None),
                     (fixture_csv(self.rows[:141]),len(self.raw)),
                     (fixture_csv(self.rows[:-1]+[self.rows[-1][:-1]]),None)]
            for payload,length in invalid:
                with self.subTest(length=len(payload)):
                    with self.assertRaises(ValueError):
                        refresh_fixture(self.c,payload,"2025-12-02",self.pool,length=length)
                    self.assertEqual(self.snapshot(),before)
            publish.assert_not_called()

    def test_failed_download_preserves_every_row(self):
        from equity_ingest import refresh_universe
        import requests
        refresh_fixture(self.c,self.raw,"2025-12-01")
        before=self.snapshot()
        with patch("requests.get",side_effect=requests.ConnectionError("offline")),patch.object(store,"publish_universe_snapshot") as publish:
            with self.assertRaises(requests.ConnectionError):refresh_universe(self.c,pool=self.pool)
        self.assertEqual(self.snapshot(),before)
        publish.assert_not_called()

    def test_failed_central_publication_preserves_cache(self):
        refresh_fixture(self.c,self.raw,"2025-12-01")
        before=self.snapshot()
        with patch.object(store,"publish_universe_snapshot",side_effect=ValueError("conflict")):
            with self.assertRaises(ValueError):
                refresh_fixture(self.c,fixture_csv(self.rows[:-1]),"2025-12-02",self.pool)
        self.assertEqual(self.snapshot(),before)


class SyncOverviewEvidenceTests(unittest.TestCase):
    def test_latest_receipt_only_not_verified_health(self):
        recent=NOW-dt.timedelta(seconds=45)
        rows=[dict(dataset="equity",state="failed",finished_at=recent),
              dict(dataset="equity",state="complete",finished_at=recent-dt.timedelta(days=1)),
              dict(dataset="index",state="complete",finished_at=NOW+dt.timedelta(seconds=1))]
        out=inspector.sync_observation_summary(rows,NOW)
        self.assertEqual(out["items"][0]["last_state"],"failed")
        self.assertEqual(out["items"][0]["age_seconds"],45)
        self.assertEqual(out["items"][1]["freshness"],"unknown")
        self.assertIsNone(out["items"][1]["age_seconds"])
        self.assertFalse(out["complete"])
        self.assertFalse(out["execution_eligible"])
        self.assertEqual(inspector.sync_observation_summary([],NOW)["state"],"unavailable")

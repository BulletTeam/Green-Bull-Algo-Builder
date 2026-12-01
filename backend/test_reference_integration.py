import datetime as dt
import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
import central_sync as sync

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'84g_data_center.py'
if not SOURCE.exists(): SOURCE=ROOT.parent/'builder/src_py/84g_data_center.py'
spec=importlib.util.spec_from_file_location('dc_reference',SOURCE)
dc=importlib.util.module_from_spec(spec); spec.loader.exec_module(dc)

class Tests(unittest.TestCase):
    def test_opt_in_scheduler(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d); day=dt.date(2026,12,1)
            self.assertNotIn('exchange_reports',[j[0] for j in sync.plan(home,{},day)])
            (home/'exchange_sync.enabled').touch()
            job=next(j for j in sync.plan(home,{},day) if j[0]=='exchange_reports')
            self.assertEqual(job[1],['exchange_sync.py','sync','--from','2026-11-01','--to','2026-12-01','--limit','20'])
    def test_dashboard_reference_counts(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            with sqlite3.connect(home/'gb_exchange.db') as c:
                c.executescript("create table eod(x); insert into eod values(1); create table delivery(x); insert into delivery values(1),(2); create table report_jobs(status); insert into report_jobs values('stored');")
            c.close()
            with sqlite3.connect(home/'gb_actions.db') as c:
                c.executescript('create table action_events(x); insert into action_events values(1);')
            c.close()
            r=dc.dc_summary(home)
            self.assertEqual([r['metrics'][k] for k in ('exchange_eod_rows','delivery_rows','corporate_action_events')],[1,2,1])
            self.assertEqual(r['groups']['exchange_jobs'],{'stored':1})

if __name__=='__main__': unittest.main()

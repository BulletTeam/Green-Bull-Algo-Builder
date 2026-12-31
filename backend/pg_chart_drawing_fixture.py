"""Seed only a disposable local PG chart witness with synthetic daily rows."""
from datetime import date,timedelta
import os,sqlite3
from equity_ingest import SCHEMA
from gb_backend.database.pg_market import read_plan,report,apply_plan


def seed_chart_drawing_fixture(pools,root):
    if os.environ.get('GB_PG_DISPOSABLE')!='yes':raise RuntimeError('disposable integration fixture required')
    path=root/'chart-drawing-fixture.db'
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)
        c.execute("INSERT INTO universe VALUES(?,?,NULL,'EQ',NULL,1,'2026-01-01','{}')",('INEDRW010011','DRAWFIXTURE'))
        c.executemany("INSERT INTO daily_bars VALUES(?,?,'yahoo',?,?,?,?,?, ?,0,0,'2026-05-30T18:00:00+05:30')",
                      [('INEDRW010011',(date(2026,1,1)+timedelta(days=i)).isoformat(),100+i/2,110+i/2,90+i/2,105+i/2,1000,105+i/2) for i in range(120)])
    for plan in (read_plan(path,'catalog'),read_plan(path,'daily',['INEDRW010011'],'2026-01-01','2026-06-01')):
        assert apply_plan(pools['ingest'],plan,report(plan)['sha256'])['state']=='imported'

"""Seed only a disposable local PG chart witness with synthetic daily rows."""
from datetime import date,timedelta
import os
from gb_backend.database.pg_market import instrument,daily_observation,report,apply_plan


def seed_chart_drawing_fixture(pools,root):
    if os.environ.get('GB_PG_DISPOSABLE')!='yes':raise RuntimeError('disposable integration fixture required')
    ins=instrument('INEDRW010011','DRAWFIXTURE')
    rows=[daily_observation(ins,(date(2026,1,1)+timedelta(days=i)).isoformat(),100+i/2,110+i/2,90+i/2,105+i/2,1000,
                           '2026-05-30T18:00:00+05:30',105+i/2,0,0,None,None) for i in range(120)]
    plan=dict(version=1,kind='daily',instruments=[ins],start='2026-01-01',end='2026-06-01',observations=rows)
    assert apply_plan(pools['ingest'],plan,report(plan)['sha256'])['state']=='imported'

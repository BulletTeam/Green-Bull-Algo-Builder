"""Separate retained provider acquisition revisions from duplicate exact keys."""
import datetime as dt
import json
import subprocess
import unittest

from gb_backend.database.derivative_reader import retained_revision_evidence, _retained_revision_rows
from gb_backend.web.desk.derivative_archive_view import JS


FIRST,LAST='2026-11-26','2026-11-27'
DATES=[FIRST,LAST]
A=int(dt.datetime(2026,11,26,5,tzinfo=dt.timezone.utc).timestamp())
B=A+60


def raw(n,t,k,u,first,last):
    return dict(trade_day=dt.date.fromisoformat(FIRST),retained_rows=n,timestamp_count=t,
                exact_key_count=k,unknown_acquisition_rows=u,first_acquisition_epoch=first,
                latest_acquisition_epoch=last)


def quality(n):
    return {'days':[{'day':FIRST,'observations':n},{'day':LAST,'observations':0}]}


class DerivativeRetainedRevisionsTests(unittest.TestCase):
    def test_exact_keys_acquisition_revisions_and_empty_date(self):
        r=retained_revision_evidence(DATES,[raw(5,4,5,0,A,B)],quality(4),{'as_of':None})
        a,b=r['days']
        self.assertEqual((a['retained_rows'],a['distinct_timestamps'],a['additional_revision_keys'],a['duplicate_exact_keys']),(5,4,1,0))
        self.assertEqual(a['first_acquired_at'],dt.datetime.fromtimestamp(A,dt.timezone.utc).isoformat())
        self.assertEqual(a['latest_acquired_at'],dt.datetime.fromtimestamp(B,dt.timezone.utc).isoformat())
        self.assertEqual(b['state'],'no_retained_observations')
        self.assertIsNone(b['first_acquired_at'])
        self.assertFalse(r['import_attempt_counts_included'])
        anomaly=retained_revision_evidence(DATES,[raw(6,4,5,0,A,B)],quality(4),{'as_of':None})['days'][0]
        self.assertEqual(anomaly['duplicate_exact_keys'],1)
        self.assertEqual(anomaly['additional_revision_keys'],1)
        self.assertEqual(anomaly['state'],'exact_duplicate_keys_detected')

    def test_unknown_acquisition_and_cutoff(self):
        unknown=retained_revision_evidence(DATES,[raw(4,4,4,4,None,None)],quality(4),{'as_of':None})['days'][0]
        self.assertEqual(unknown['unknown_acquisition_rows'],4)
        self.assertIsNone(unknown['latest_acquired_at'])
        self.assertEqual(unknown['state'],'acquisition_unknown')
        cutoff=dt.datetime.fromtimestamp(A,dt.timezone.utc).isoformat()
        self.assertTrue(retained_revision_evidence(DATES,[raw(1,1,1,0,A,A)],quality(1),{'as_of':cutoff})['cutoff_applied'])
        for row,n in [(raw(1,1,1,0,B,B),1),(raw(2,1,2,1,A,A),1),(raw(4,4,4,0,A,A),3),
                      (raw(4,4,4,4,None,None),4),(raw(4,4,4,4,A,A),4),(raw(4,4,4,0,None,None),4)]:
            with self.assertRaises(ValueError):
                retained_revision_evidence(DATES,[row],quality(n),{'as_of':cutoff})

    def test_query_exact_series_and_same_cutoff(self):
        class C:
            sql=None;params=None
            def execute(self,sql,params):
                self.sql=str(sql);self.params=params;return self
            def mappings(self): return self
            def all(self): return []
        c=C();scope={'first':FIRST,'last':LAST,'as_of':dt.datetime.fromtimestamp(A,dt.timezone.utc).isoformat()}
        self.assertEqual(_retained_revision_rows(c,{'series_id':'fixture','archive':'dhan'},scope),[])
        self.assertIn('series_id=:sid',c.sql)
        self.assertIn('revision_epoch>0 AND revision_epoch<=:cutoff',c.sql)
        self.assertIn('count(DISTINCT (ts,revision_epoch))',c.sql)
        self.assertEqual(c.params['cutoff'],A)
        with self.assertRaises(ValueError):
            _retained_revision_rows(c,{'series_id':'fixture','archive':'upstox_option'},scope)

    def test_actual_export_rows_keep_null_acquisition_separate(self):
        report={'retained_revisions':retained_revision_evidence(DATES,[raw(4,4,4,4,None,None)],quality(4),{'as_of':None})}
        # Use the actual pure browser export projection, not mounted broker/fetch helpers.
        start=JS.index('function derivativeRevisionRows(')
        stop=JS.index('function derivativeSummaryWorkbook(', start)
        code=JS[start:stop]+r"""
const assert=require('node:assert/strict');const rows=derivativeRevisionRows(JSON.parse(process.argv[1]));
assert.equal(rows.length,3);assert.deepEqual(rows[1].slice(1,8),[4,4,0,0,4,null,null]);
assert.equal(rows[1][8],'acquisition_unknown');assert.equal(rows[2][8],'no_retained_observations');
"""
        subprocess.run(['node','-e',code,json.dumps(report)],check=True,timeout=15)

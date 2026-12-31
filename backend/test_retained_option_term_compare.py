"""Exact private saved raw-option term compare on explicit fixture data."""
from copy import deepcopy
from unittest import TestCase
from datetime import date
from decimal import Decimal as D
from gb_backend.ai.option_archive_snapshot import prepare
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.retained_option_term_compare import compare
from test_option_archive_snapshot import OptionArchiveSnapshotTests


class RetainedTermTests(TestCase):
    def setUp(self):
        f=OptionArchiveSnapshotTests();f.setUp();self.base=f.base
        self.bundles=[deepcopy(f.bundle),deepcopy(f.bundle)];self.bundles[1]['expiry']='2025-01-09'
        for i,b in enumerate(self.bundles):
            for j,x in enumerate(b['items']):
                x['contract'].update(expiry=b['expiry'],series_id=str(i*2+j+1)*64,symbol=str(i*2+j+1)*64)
                # Exact shared CE/PE with spot on base+1 only.
                price='1' if j==0 else '.8'
                rows=[(self.base+1,price,price,price,price,10,100)]
                x['sample'].update(rows=rows,expected_minutes=4,missing_minutes=3,source_evidence={str(self.base+1):dict(batch_digest='a'*64,observed_at=None,revision_epoch=0)})
        self.ids=['12345678-1234-4234-8234-123456789001','12345678-1234-4234-8234-123456789002']
        self.reports={rid:self.saved(rid,b) for rid,b in zip(self.ids,self.bundles)}
        self.body=dict(reports=[dict(report_id=rid,evidence_sha256=self.reports[rid]['evidence_sha256']) for rid in self.ids],strike='100',side='CE',rate_pct='5',expiry_cutoff='15:30')
    def saved(self,rid,bundle):
        a=prepare(bundle);raw,h=canonical(a);return dict(report_id=rid,evidence_sha256=h,canonical_json=raw,report=a,private=True)
    def test_exact_pinned_curve_and_sealed_receipt(self):
        r=compare(self.body,self.reports.__getitem__)
        self.assertEqual(r['common_retained_preexpiry_minutes'],1);self.assertEqual(r['close_time'],'2025-01-01T09:17:00+05:30')
        self.assertEqual([x['expiry'] for x in r['rows']],['2025-01-02','2025-01-09'])
        self.assertEqual(r['evidence_sha256'],canonical({k:v for k,v in r.items() if k!='evidence_sha256'})[1])
        for x,ref in zip(r['rows'],self.body['reports']):
            self.assertEqual(x['report_sha256'],ref['evidence_sha256']);self.assertEqual(x['spot_close'],'100')
            self.assertEqual(x['pair_state'],'parity_implied_from_completed_closes')
            self.assertGreater(D(x['parity_implied_forward']),100)
            self.assertGreater(D(x['model_implied_iv_pct']),0)
        self.assertFalse(any(r[k] for k in ('point_in_time_verified','observed_forward_quote','provider_iv','live','execution_eligible')))
        self.assertEqual(r,compare(dict(self.body,reports=list(reversed(self.body['reports']))),self.reports.__getitem__))
    def test_hash_scope_and_ownership_denied(self):
        for bad in (dict(self.body,strike='999'),dict(self.body,side='XX'),dict(self.body,expiry_cutoff='15:00'),
                    dict(self.body,reports=self.body['reports'][:1]),dict(self.body,reports=self.body['reports'][:1]*2),
                    dict(self.body,reports=[dict(self.body['reports'][0],evidence_sha256='f'*64),self.body['reports'][1]])):
            with self.subTest(bad=bad),self.assertRaises(ValueError):compare(bad,self.reports.__getitem__)
        foreign=deepcopy(self.reports);foreign[self.ids[1]]['private']=False
        with self.assertRaises(ValueError):compare(self.body,foreign.__getitem__)
        tampered=deepcopy(self.reports);tampered[self.ids[1]]['report']['series'][0]['points'][0]['close']='999'
        with self.assertRaises(ValueError):compare(self.body,tampered.__getitem__)
    def test_spot_disagreement_and_no_common_minute_fail_closed(self):
        for missing in (False,True):
            b=deepcopy(self.bundles[1])
            if missing:b['spot'].update(rows=[],missing_minutes=4)
            else:b['spot']['rows'][0]=(self.base+1,'101','101','101','101',10)
            reports=dict(self.reports);reports[self.ids[1]]=self.saved(self.ids[1],b)
            refs=[dict(report_id=rid,evidence_sha256=reports[rid]['evidence_sha256']) for rid in self.ids]
            with self.assertRaisesRegex(ValueError,'no exact common' if missing else 'spot closes disagree'):
                compare(dict(self.body,reports=refs),reports.__getitem__)
    def test_missing_opposite_leg_is_unavailable_not_zero(self):
        b=deepcopy(self.bundles[1]);b['items']=b['items'][:1];reports=dict(self.reports);reports[self.ids[1]]=self.saved(self.ids[1],b)
        refs=[dict(report_id=rid,evidence_sha256=reports[rid]['evidence_sha256']) for rid in self.ids]
        r=compare(dict(self.body,reports=refs),reports.__getitem__)
        self.assertIsNone(r['rows'][1]['parity_implied_forward']);self.assertEqual(r['rows'][1]['pair_state'],'exact_retained_pair_unavailable')

    def test_resealed_pair_must_bind_unique_exact_raw_contract_closes(self):
        def reseal(mutator):
            reports=deepcopy(self.reports);entry=reports[self.ids[0]];report=entry['report']
            mutator(report)
            report['source_snapshot_sha256']=canonical(dict(scope=report['source_scope'],spot=report['bars'],
                series=report['series'],pairs=report['pairs']))[1]
            entry['canonical_json'],entry['evidence_sha256']=canonical(report)
            refs=[dict(report_id=rid,evidence_sha256=reports[rid]['evidence_sha256']) for rid in self.ids]
            return dict(self.body,reports=refs),reports
        for mutate in (
                lambda r:r['pairs'][0]['points'][0].update(call_close='20',observed_straddle='20.8',observed_difference='19.2'),
                lambda r:r['pairs'][0]['points'][0].update(observed_difference='20'),
                lambda r:r['series'][0]['points'].append(dict(r['series'][0]['points'][0],close='20')),
                lambda r:r['bars'].append(dict(r['bars'][-1],close='999')),
                lambda r:r['pairs'][0]['points'].append(dict(r['pairs'][0]['points'][0])),
                lambda r:r['series'][1].update(points=[])):
            with self.subTest(mutation=mutate):
                body,reports=reseal(mutate)
                with self.assertRaises(ValueError):compare(body,reports.__getitem__)
        good=compare(dict(self.body,side='PE'),self.reports.__getitem__)
        for row in good['rows']:
            self.assertEqual(row['pair_state'],'parity_implied_from_completed_closes')
            self.assertGreater(D(row['parity_implied_forward']),100)

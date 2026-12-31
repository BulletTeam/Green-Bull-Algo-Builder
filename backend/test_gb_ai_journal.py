import unittest
from datetime import date,timedelta
from gb_ai_journal import snapshot,evaluate


def rows(n,start=date(2025,1,1)):
    return [dict(day=(start+timedelta(days=i)).isoformat(),fetched_at='2025-04-01T00:00:00+00:00',
                 open=str(100+i),high=str(100+i),low=str(100+i),close=str(100+i)) for i in range(n)]


def data(n=50):
    return dict(live=False,execution_eligible=False,source='stored_yahoo_daily',
                instrument={'id':'fixture','isin':'fixture'},bars=rows(n))


class Tests(unittest.TestCase):
    def test_frozen_snapshot(self):
        d=data();p,h=snapshot(d);self.assertEqual(p['rule']['signal'],'long')
        self.assertEqual(len(h),64);self.assertEqual(snapshot(d),(p,h))
        d['bars'][-1]['fetched_at']='2025-04-01T00:01:00+00:00'
        self.assertNotEqual(snapshot(d)[1],h)
        self.assertEqual(p['evidence'][-1]['fetched_at'],'2025-04-01T00:00:00+00:00')

    def test_insufficient_or_unsafe(self):
        for d in (data(49),{**data(),'live':True},{**data(),'instrument':None}):
            with self.assertRaises(ValueError):snapshot(d)

    def test_snapshot_never_copies_account_or_mutable_instrument_extras(self):
        d=data()
        d['instrument'].update(private_account='never persist', credentials={'fixture':'not market evidence'})
        d['bars'][-1]['user_note']='not market evidence'
        p,h=snapshot(d)
        self.assertEqual(p['instrument'],{'id':'fixture','isin':'fixture'})
        self.assertNotIn('user_note',p['evidence'][-1])
        d['instrument']['isin']='later'
        self.assertEqual(p['instrument']['isin'],'fixture')
        self.assertNotEqual(snapshot(d)[1],h)

    def test_rejects_missing_provenance_and_non_research_contract(self):
        d=data()
        d['bars'][-1]['fetched_at']='2025-04-01T00:00:00'
        with self.assertRaises(ValueError):snapshot(d)
        p,_=snapshot(data())
        for change in ({'execution_eligible':True},{'source':'live'},{'rule':{'rule':'unknown','signal':'long'}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                evaluate(dict(p,**change),date(2025,4,1),[])
        with self.assertRaises(ValueError):
            evaluate(p,date(2025,1,1),[])

    def test_pending(self):
        p,_=snapshot(data());r=evaluate(p,date(2025,4,1),rows(5,date(2025,4,2)))
        self.assertEqual(r['status'],'awaiting_observations');self.assertIsNone(r['metrics'])

    def test_long(self):
        p,_=snapshot(data());r=evaluate(p,date(2025,4,1),rows(6,date(2025,4,2)))
        self.assertEqual(r['metrics']['rule_return_pct'],'4.7902')
        self.assertEqual(r['metrics']['excess_return_pp'],'0.0000')
        self.assertTrue(r['metrics']['active_profitable'])

    def test_cash_abstention(self):
        frozen=data()
        for row in frozen['bars']:
            row.update(open='100',high='100',low='100',close='100')
        p,_=snapshot(frozen)
        self.assertEqual(p['rule']['signal'],'cash')
        r=evaluate(p,date(2025,4,1),rows(6,date(2025,4,2)))
        self.assertEqual(r['metrics']['rule_return_pct'],'0.0000');self.assertIsNone(r['metrics']['active_profitable'])

    def test_frozen_rule_must_be_reproducible_from_retained_basis_and_values(self):
        from copy import deepcopy
        from gb_ai_validation import current_rule
        frozen=data()
        for row in frozen['bars']:
            row['price_basis']='unadjusted'
        p,_=snapshot(frozen)
        self.assertEqual(p['rule'],current_rule(p['evidence']))
        self.assertTrue(all(row['price_basis']=='unadjusted' for row in p['evidence']))
        capture=date(2025,4,1); future=rows(6,date(2025,4,2))
        self.assertEqual(evaluate(p,capture,future)['status'],'historical_outcome')
        changes=(
            lambda q:q['rule'].update(signal='cash'),
            lambda q:q['rule'].update(efficiency_ratio14='0.1234'),
            lambda q:q['rule'].update(observation_sha256='0'*64),
            lambda q:q['rule'].update(execution_eligible=True),
            lambda q:q['rule'].update(live=0),
            lambda q:q['evidence'][-1].pop('price_basis'),
            lambda q:q['evidence'][0].update(open='101',high='101',low='101',close='101'),
        )
        for change in changes:
            q=deepcopy(p);change(q)
            for outcomes in ([],future):
                with self.subTest(change=change,outcome_count=len(outcomes)),self.assertRaisesRegex(ValueError,'frozen evidence'):
                    evaluate(q,capture,outcomes)

    def test_no_retroactive_outcome(self):
        p,_=snapshot(data())
        for a in (rows(6,date(2025,4,1)),rows(7,date(2025,4,2))):
            with self.assertRaises(ValueError):evaluate(p,date(2025,4,1),a)


    def test_capture_snapshot_does_not_alias_instrument(self):
        d=data();p,h=snapshot(d)
        d['instrument']['id']='changed'
        self.assertEqual(p['instrument']['id'],'fixture')
        self.assertNotEqual(snapshot(d)[1],h)

    def test_minimal_capture_omits_unrelated_private_context(self):
        d=data()
        reference,digest=snapshot(d)
        d["owner_id"]="synthetic-owner"
        d["chat_history"]=[{"text":"synthetic private context"}]
        d["instrument"]["context"]={"memo":"synthetic private note"}
        d["bars"][-1]["private_note"]="synthetic private note"
        self.assertEqual(snapshot(d),(reference,digest))
        self.assertEqual(set(reference["instrument"]),{"id","isin"})
        self.assertEqual(set(reference["evidence"][-1]),{"day","fetched_at","open","high","low","close"})

    def test_capture_refuses_unavailable_identity_history_or_provenance(self):
        for key,val in (("instrument",{"id":"fixture"}),("instrument",["fixture"]),
                        ("bars",None),("bars",rows(49))):
            with self.subTest(key=key,val=type(val).__name__),self.assertRaises(ValueError):
                snapshot(dict(data(),**{key:val}))
        for value in (None,"2025-04-01","2025-04-01T00:00:00","not-a-timestamp"):
            d=data()
            d["bars"][-1]["fetched_at"]=value
            with self.subTest(value=value),self.assertRaises(ValueError):snapshot(d)

    def test_invalid_prospective_scope_rejected(self):
        p,_=snapshot(data())
        for bad in (dict(p,execution_eligible=True),dict(p,source='other'),
                    dict(p,evidence=[]),dict(p,cost_bps_per_side=10.0),
                    dict(p,rule=dict(p['rule'],as_of='2025-01-01'))):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                evaluate(bad,date(2025,4,1),[])
        with self.assertRaises(ValueError):evaluate(p,date(2025,1,2),[])

    def test_capture_uses_immutable_stored_evidence_not_live_context(self):
        from hashlib import sha256
        import json
        research=data()
        payload,digest=snapshot(research)
        self.assertIs(payload["execution_eligible"],False)
        research["bars"][-1]["close"]="9999"
        research["instrument"]["isin"]="other"
        self.assertEqual(payload["instrument"]["isin"],"fixture")
        self.assertEqual(payload["evidence"][-1]["close"],"149")
        self.assertEqual(digest,sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest())

    def test_prospective_outcome_uses_only_eligible_capture_contract(self):
        capture=date(2025,4,1)
        evidence,_=snapshot(data())
        future=rows(6,date(2025,4,2))
        invalid=(dict(evidence,execution_eligible=True),
                 dict(evidence,horizon_observations=float(evidence["horizon_observations"])),
                 dict(evidence,source="live_feed"),
                 dict(evidence,evidence=rows(50,date(2025,4,2))))
        for n,item in enumerate(invalid):
            with self.subTest(case=n),self.assertRaises(ValueError):
                evaluate(item,capture,future)
        result=evaluate(evidence,capture,future)
        self.assertEqual(result["status"],"historical_outcome")
        self.assertIs(result["execution_eligible"],False)
        self.assertIs(result["point_in_time_verified"],False)


if __name__=='__main__':unittest.main()

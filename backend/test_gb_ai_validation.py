import unittest
from datetime import date, timedelta
from decimal import Decimal as D
from gb_ai_validation import replay, _er14, current_rule


def rows(n, price=lambda i:100+i):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                 open=str(price(i)),high=str(price(i)),low=str(price(i)),close=str(price(i))) for i in range(n)]


class Tests(unittest.TestCase):
    def test_insufficient(self):
        for n in (0,50,80):
            r=replay(rows(n));self.assertEqual(r['status'],'insufficient_history');self.assertIsNone(r['metrics'])

    def test_uptrend(self):
        r=replay(rows(81));self.assertEqual(r['sample_count'],6);self.assertEqual(r['active_count'],6)
        self.assertEqual(r['metrics']['excess_return_pp'],'0.0000')
        self.assertEqual(r['metrics']['active_win_rate_pct'],'100.0000')
        self.assertEqual(r['periods'][0]['signal_day'],rows(81)[49]['day'])
        self.assertEqual(r['periods'][0]['net_return_pct'],'3.1269')
        self.assertFalse(r['point_in_time_verified']);self.assertFalse(r['execution_eligible'])

    def test_cash_and_cost(self):
        r=replay(rows(81,lambda i:100));self.assertEqual(r['active_count'],0)
        self.assertEqual(r['metrics']['strategy_return_pct'],'0.0000')
        self.assertIsNone(r['metrics']['active_win_rate_pct'])
        self.assertEqual(r['periods'][0]['benchmark_return_pct'],'-0.1998')
        self.assertEqual(_er14([D(100)]*15),0)

    def test_future_cannot_change_past_signal(self):
        a=rows(81);b=rows(81,lambda i:100+i if i<50 else 300-i)
        p,q=replay(a)['periods'][0],replay(b)['periods'][0]
        self.assertEqual((p['signal'],p['efficiency_ratio14']),(q['signal'],q['efficiency_ratio14']))
        self.assertNotEqual(p['net_return_pct'],q['net_return_pct'])

    def test_endpoint_drawdown(self):
        r=replay(rows(81,lambda i:100+i if i<51 else 151-(i-50)*3))
        self.assertGreater(D(r['metrics']['endpoint_drawdown_pct']),0)

    def test_replay_cost_sensitivity(self):
        r=replay(rows(81))
        self.assertEqual(r['cost_sensitivity'][1]['rule_return_pct'],r['metrics']['strategy_return_pct'])
        self.assertEqual(r['cost_sensitivity'][1]['benchmark_return_pct'],r['metrics']['benchmark_return_pct'])
        self.assertEqual(replay(rows(80))['cost_sensitivity'],[])

    def test_current_matches_replay(self):
        a=rows(81)
        self.assertIsNone(current_rule(a[:49]))
        c=current_rule(a[:50]);p=replay(a)['periods'][0]
        self.assertEqual((c['signal'],c['as_of'],c['efficiency_ratio14']),
                         (p['signal'],p['signal_day'],p['efficiency_ratio14']))

    def test_signal_receipt_binds_prefix_and_source_revision(self):
        a=rows(81);b=[dict(r) for r in a]
        b[-1]["close"]="100"
        b[-1]["low"]="100"
        first=replay(a);second=replay(b)
        self.assertNotEqual(first["observation_sha256"],second["observation_sha256"])
        self.assertEqual(first["periods"][0]["signal_observation_sha256"],
                         second["periods"][0]["signal_observation_sha256"])
        self.assertEqual(current_rule(a[:50])["observation_sha256"],
                         first["periods"][0]["signal_observation_sha256"])
        a[0]["fetched_at"]="2025-01-01T18:00:00+05:30"
        self.assertNotEqual(replay(a)["periods"][0]["signal_observation_sha256"],
                            first["periods"][0]["signal_observation_sha256"])

    def test_replay_precision_and_malformed_scope(self):
        a=rows(81)
        a[0].update(open="1e-20",high="1e-20",low="1e-20",close="1e-20")
        for data in (a,None,{}):
            with self.assertRaises(ValueError):replay(data)
            with self.assertRaises(ValueError):current_rule(data)

    def test_replay_rejects_noncanonical_or_incomplete_observation(self):
        for changes in (dict(day='20250101'),dict(day=None),dict(open=None)):
            data=rows(81)
            data[0].update(changes)
            with self.assertRaises(ValueError):replay(data)
        data=rows(81);del data[0]['high']
        with self.assertRaises(ValueError):replay(data)

    def test_reject_bad_history(self):
        a=rows(81);a[3]['day']=a[2]['day']
        with self.assertRaises(ValueError):replay(a)
        with self.assertRaises(ValueError):replay(rows(121))


    def test_desk_requires_actual_completed_ist_cutoff(self):
        from gb_backend.web.desk_gb_ai import _blind_day
        self.assertEqual(_blind_day('2025-01-07'),date(2025,1,7))
        for invalid in ('2025-02-30','2025-1-07','2025-01-07T13:00:00Z','2099-01-01',True):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                _blind_day(invalid)

    def test_blind_reveal_does_not_search_without_owned_baseline(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.web.desk_gb_ai import desk_blind_request
        auth=Mock()
        conn=Mock()
        owner,guess=uuid4(),uuid4()
        conn.execute.return_value.scalar_one_or_none.return_value=None
        auth.workspace.return_value=nullcontext((conn,owner))
        with self.assertRaises(Denied) as missing:
            desk_blind_request(auth,'other-fixture','blind-reveal',
                {'receipt_id':str(guess),'through_day':'2025-06-10'})
        self.assertEqual(missing.exception.code,'not_found')
        auth._stored_instrument_research.assert_not_called()
        self.assertEqual(conn.execute.call_args.args[1]['owner'],owner)

    def test_historical_display_never_labels_endpoint_result_as_intraday_risk(self):
        full=rows(81)
        expanded=[{**b,'high':str(D(b['close'])*2),'low':str(D(b['close'])/2)} for b in full]
        a,b=replay(full),replay(expanded)
        self.assertEqual(a['metrics'],b['metrics'])
        for data in (a,b):
            self.assertFalse(data['execution_eligible'])
            self.assertFalse(data['point_in_time_verified'])
            self.assertIn('endpoint',data['limitations'][-1].lower())
            self.assertNotIn('mae_pct',data['metrics'])

if __name__=='__main__':unittest.main()

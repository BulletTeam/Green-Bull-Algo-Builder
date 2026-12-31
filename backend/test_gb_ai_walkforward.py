import unittest
from decimal import Decimal
from datetime import date,timedelta
from gb_ai_walkforward import walkforward, MIN_HISTORY, MAX_HISTORY


def rows(n, price=lambda i:100+i):
    return [dict(day=(date(2020,1,1)+timedelta(days=i)).isoformat(),
                 open=str(price(i)),high=str(price(i)),low=str(price(i)),close=str(price(i))) for i in range(n)]


class Tests(unittest.TestCase):
    def test_minimum(self):
        self.assertEqual(MIN_HISTORY,146)
        self.assertIsNone(walkforward(rows(145))['metrics'])
        self.assertEqual(len(walkforward(rows(146))['folds']),1)

    def test_uptrend(self):
        r=walkforward(rows(206))
        self.assertEqual(len(r['folds']),3)
        self.assertEqual(r['metrics']['tested_periods'],18)
        self.assertEqual(r['metrics']['active_win_rate_pct'],'100.0000')
        self.assertEqual(r['metrics']['excess_return_pp'],'0.0000')
        self.assertTrue(all(f['threshold']=='0.50' for f in r['folds']))
        self.assertFalse(r['execution_eligible'])
        self.assertFalse(r['point_in_time_verified'])

    def test_flat(self):
        r=walkforward(rows(146,lambda i:100))
        self.assertEqual(r['metrics']['net_return_pct'],'0.0000')
        self.assertIsNone(r['metrics']['active_win_rate_pct'])
        self.assertEqual(r['metrics']['active_periods'],0)

    def test_no_test_leakage(self):
        a=walkforward(rows(146))['folds'][0]
        b=walkforward(rows(146,lambda i:100+i if i<115 else 400-i))['folds'][0]
        self.assertEqual(a['threshold'],b['threshold'])
        self.assertEqual(a['train_return_pct'],b['train_return_pct'])
        self.assertNotEqual(a['test_return_pct'],b['test_return_pct'])
        self.assertLess(a['train_end'],a['test_signal_start'])

    def test_folds_nonoverlap(self):
        f=walkforward(rows(206))['folds']
        self.assertTrue(all(a['test_end']==b['test_entry_start'] for a,b in zip(f,f[1:])))
        self.assertTrue(all(a['test_end']<b['test_end'] for a,b in zip(f,f[1:])))

    def test_fold_comparison(self):
        for price, expected in [(lambda i: 100+i, 'tied'), (lambda i: 100, 'ahead'),
                                (lambda i: 100 if i <= 115 else 130, 'behind')]:
            with self.subTest(expected=expected):
                replay = walkforward(rows(146, price))
                fold, = replay['folds']
                self.assertEqual(fold['benchmark_comparison'], expected)
                counts = replay['metrics']['fold_counts']
                self.assertEqual(sum(counts.values()), 1)
                self.assertEqual(counts[expected], 1)
                excess = Decimal(fold['excess_return_pp'])
                self.assertEqual((excess > 0) - (excess < 0),
                                 {'ahead': 1, 'tied': 0, 'behind': -1}[expected])

    def test_fold_source_receipts_and_embargo(self):
        a=rows(206);b=[dict(r) for r in a]
        b[120]["fetched_at"]="2025-01-01T18:00:00+05:30"
        x,y=walkforward(a),walkforward(b)
        first,changed=x["folds"][0],y["folds"][0]
        self.assertEqual(first["train_observation_sha256"],changed["train_observation_sha256"])
        self.assertNotEqual(first["test_observation_sha256"],changed["test_observation_sha256"])
        self.assertLessEqual(first["train_end"],first["embargo_entry_day"])
        self.assertEqual(first["embargo_exit_day"],first["test_entry_start"])
        self.assertNotEqual(x["observation_sha256"],y["observation_sha256"])
        self.assertEqual(x["metrics"]["available_periods"],31)
        self.assertEqual(x["metrics"]["untested_periods"],13)

    def test_exact_fold_input_windows_exclude_earlier_unused_rows(self):
        from gb_ai_validation import history_digest
        a=rows(206);folds=walkforward(a)['folds']
        self.assertEqual(folds[0]['train_input_first_day'],a[0]['day'])
        self.assertEqual(folds[1]['train_input_first_day'],a[30]['day'])
        for fold in folds:
            first=next(i for i,r in enumerate(a) if r['day']==fold['train_input_first_day'])
            last=next(i for i,r in enumerate(a) if r['day']==fold['train_input_last_day'])
            self.assertEqual(fold['train_input_sha256'],history_digest(a[first:last+1]))
            self.assertLess(fold['train_input_last_day'],fold['test_entry_start'])
            self.assertEqual(fold['test_input_last_day'],fold['test_end'])
        changed=[dict(r) for r in a]
        changed[0]['fetched_at']='2020-01-01T18:00:00+05:30'
        other=walkforward(changed)['folds']
        self.assertNotEqual(folds[0]['train_input_sha256'],other[0]['train_input_sha256'])
        self.assertEqual(folds[1]['train_input_sha256'],other[1]['train_input_sha256'])
        self.assertEqual(folds[1]['threshold'],other[1]['threshold'])

    def test_replay_and_walkforward_receipts_ignore_unrelated_caller_arithmetic(self):
        from decimal import Inexact,ROUND_UP,ROUND_DOWN,localcontext
        from gb_ai_validation import current_rule,replay
        sample=rows(206,lambda i:100+i+(i%3))
        short=sample[:120]
        expected=(current_rule(short),replay(short),walkforward(sample))
        self.assertEqual(expected[1]['status'],'historical_replay')
        self.assertEqual(expected[2]['status'],'walkforward_replay')
        self.assertGreater(expected[2]['metrics']['tested_periods'],0)
        for rounding in (ROUND_UP,ROUND_DOWN):
            with self.subTest(rounding=rounding),localcontext() as caller:
                caller.prec=9;caller.rounding=rounding;caller.Emax=4;caller.traps[Inexact]=True
                self.assertEqual((current_rule(short),replay(short),walkforward(sample)),expected)
                self.assertEqual((caller.prec,caller.rounding,caller.Emax,caller.traps[Inexact]),(9,rounding,4,True))

    def test_invalid_numeric_history_and_container(self):
        for invalid in (None,{},[dict(rows(1)[0],open="1e-21",high="1e-21",low="1e-21",close="1e-21")]):
            with self.assertRaises(ValueError):walkforward(invalid)

    def test_bad_history(self):
        a=rows(146);a[120]['day']=a[119]['day']
        with self.assertRaises(ValueError):walkforward(a)
        with self.assertRaises(ValueError):walkforward(rows(MAX_HISTORY+1))


    def test_bootstrap_receives_only_exact_out_of_sample_pairs(self):
        from unittest.mock import patch
        from gb_backend.ai.gb_ai_walkforward import COST
        with patch('gb_backend.ai.gb_ai_walkforward.simulate',return_value={'state':'captured'}) as capture:
            out=walkforward(rows(146))
        capture.assert_called_once()
        (pairs,),kwargs=capture.call_args
        self.assertFalse(kwargs)
        self.assertEqual(len(pairs),out['metrics']['tested_periods'])
        self.assertEqual(len(pairs),6)
        self.assertEqual(out['folds'][0]['test_entry_start'],rows(146)[115]['day'])
        for i,(rule,benchmark) in enumerate(pairs):
            left=Decimal(215+5*i)
            expected=(left+5)*(1-COST)/(left*(1+COST))
            self.assertEqual(rule,benchmark)
            self.assertAlmostEqual(benchmark,expected,places=26)

    def test_blind_owner_audit_never_queries_market_or_other_history(self):
        from unittest.mock import Mock
        from desk_auth import Denied
        from gb_backend.web.desk_gb_ai import desk_blind_request
        auth=Mock()
        auth.me.return_value={'role':'researcher'}
        with self.assertRaises(Denied) as exc:
            desk_blind_request(auth,'research-fixture','blind-audit',{'before':None})
        self.assertEqual(exc.exception.code,'forbidden')
        auth.workspace.assert_not_called()
        auth._stored_instrument_research.assert_not_called()

if __name__=='__main__':unittest.main()

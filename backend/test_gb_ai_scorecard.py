import unittest
from gb_ai_scorecard import summarize_outcomes, LIMIT


def outcome(a,b,c,win):
    return dict(status='historical_outcome',execution_eligible=False,point_in_time_verified=False,
                metrics=dict(rule_return_pct=a,benchmark_return_pct=b,excess_return_pp=c,active_profitable=win))


def pending():
    return dict(status='awaiting_observations',execution_eligible=False,point_in_time_verified=False,metrics=None)


class Tests(unittest.TestCase):
    def test_empty(self):
        r=summarize_outcomes([]);self.assertEqual(r['counts']['saved'],0);self.assertIsNone(r['active_profit_rate_pct'])
        self.assertIsNone(r['mean_rule_return_pct'])

    def test_pending_only(self):
        r=summarize_outcomes([pending()]);self.assertEqual(r['counts']['pending'],1);self.assertIsNone(r['mean_excess_return_pp'])

    def test_mixed(self):
        r=summarize_outcomes([outcome('4','4','0',True),outcome('-2','-2','0',False),outcome('0','-3','3',None),pending()])
        self.assertEqual(r['counts'],dict(saved=4,pending=1,completed=3,active=2,cash=1,profitable_active=1,nonprofitable_active=1))
        self.assertEqual(r['active_profit_rate_pct'],'50.0000')
        self.assertEqual(r['mean_rule_return_pct'],'0.6667')
        self.assertEqual(r['mean_excess_return_pp'],'1.0000')

    def test_cash_is_not_prediction(self):
        r=summarize_outcomes([outcome('0','-5','5',None)])
        self.assertIsNone(r['active_profit_rate_pct']);self.assertEqual(r['mean_excess_return_pp'],'5.0000')

    def test_inconsistent_return_or_win_is_not_counted(self):
        for bad in (outcome("5","5","10",True),outcome("5","5","0",False),
                    outcome("-1","-1","0",True),outcome("5","2","3",True),
                    outcome("-101","-101","0",False),outcome("1e30","1e30","0",True),
                    dict(pending(),live=True),{"status":"historical_outcome","metrics":None,
                        "execution_eligible":False,"point_in_time_verified":False}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):summarize_outcomes([bad])

    def test_rounded_zero_active_outcome_not_treated_as_cash(self):
        r=summarize_outcomes([outcome("0.0000","0.0000","0.0000",True),
                              outcome("0.0000","0.0000","0.0000",False)])
        self.assertEqual(r["counts"]["active"],2)
        self.assertEqual(r["active_profit_rate_pct"],"50.0000")
        self.assertFalse(r["independent_sample_verified"])
        self.assertFalse(r["live"])

    def test_reject_invalid(self):
        for o in ({**pending(),'execution_eligible':True},outcome('NaN','0','0',True),outcome('1','0','1',None),outcome('0','0','0',1)):
            with self.assertRaises(ValueError):summarize_outcomes([o])
        with self.assertRaises(ValueError):summarize_outcomes([pending()]*(LIMIT+1))

if __name__=='__main__':unittest.main()

from datetime import date,timedelta
from unittest import TestCase
from gb_backend.ai.advanced_scan import validate,evaluate

def rows(closes):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
        fetched_at="2025-03-01T18:00:00+05:30",open=str(v),high=str(v),low=str(v),close=str(v),
        volume=None) for i,v in enumerate(closes)]

def cond(field,op,number,offset=0):
    return dict(left=dict(field=field,offset=offset),op=op,right=dict(number=number))

class AdvancedScanTests(TestCase):
    def test_nested_groups_and_unknown(self):
        r=rows([100,105,110])
        unknown=cond("rsi14","gt","65")
        yes=cond("close","gt","100")
        no=cond("close","lt","100")
        for group,children,expected in [
            ("all",[yes,unknown],"unknown"),("any",[yes,unknown],"match"),
            ("all",[no,unknown],"no_match"),("any",[no,unknown],"unknown")]:
            tree=validate(dict(group=group,children=children))
            result=evaluate(r,tree)
            self.assertEqual(result["state"],expected)
            self.assertEqual(len(result["conditions"]),2)
            self.assertIsNone(result["conditions"][1]["matched"])
        tree=validate(dict(group="all",children=[yes,dict(group="any",children=[no,yes])]))
        self.assertEqual(evaluate(r,tree)["state"],"match")
    def test_cross_and_offset(self):
        r=rows([95,100,105])
        self.assertEqual(evaluate(r,validate(cond("close","cross_above","100")))["state"],"match")
        self.assertEqual(evaluate(r,validate(cond("close","cross_above","100",1)))["state"],"no_match")
        self.assertEqual(evaluate(r,validate(cond("close","gt","0",10)))["state"],"unknown")
        self.assertEqual(evaluate([],validate(cond("close","gt","0")))["state"],"unknown")
        self.assertEqual(evaluate(r,validate(cond("volume","gt","0")))["state"],"unknown")
    def test_reuse_shared_indicator_math(self):
        r=rows(range(100,160))
        self.assertEqual(evaluate(r,validate(cond("sma20","eq","149.5")))["state"],"match")
        self.assertEqual(evaluate(r,validate(cond("rsi14","gt","65")))["state"],"match")
        self.assertEqual(evaluate(r,validate(cond("bollinger20_upper","gt","149.5")))["state"],"match")
    def test_invalid_rules_rejected(self):
        for invalid in (cond("close","exec","100"),cond("unknown","gt","1"),
                        cond("close","gt","NaN"),cond("close","gt","1",11),
                        dict(group="all",children=[]),dict(group="any",children=[cond("close","gt","0")]*13)):
            with self.assertRaises(ValueError):validate(invalid)

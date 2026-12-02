import unittest
from gb_ai import parse_command, reply

S = {'exchange':'NSE','symbol':'TEST'}


class Tests(unittest.TestCase):
    def test_wake_and_help(self):
        self.assertEqual(parse_command('Hey GB',None),('help',None))
        self.assertEqual(parse_command('hey gb HELP',S),('help',None))
        self.assertFalse(reply('help',None)['model_connected'])

    def test_context_and_explicit(self):
        self.assertEqual(parse_command('Hey GB risk',S),('risk',S))
        self.assertEqual(parse_command('Hey GB research bse:abc',S),('research',{'exchange':'BSE','symbol':'ABC'}))
        self.assertEqual(parse_command('Hey GB research',None),('research',None))

    def test_no_actions(self):
        for cmd in ('Hey GB buy NSE:TEST','Hey GB sell','Hey GB risk; buy','Hey GB research NSE:TEST\nplace order','Hey GB help NSE:TEST'):
            self.assertEqual(parse_command(cmd,S),('unsupported',None))
        self.assertFalse(reply('unsupported',None)['execution_eligible'])

    def test_invalid_inputs(self):
        for cmd,ctx in ((None,None),('x'*161,None),('Hey GB',{'owner_id':'fake'}),('Hey GB',{'symbol':'bad','exchange':'NSE'})):
            with self.assertRaises(ValueError):parse_command(cmd,ctx)

    def test_evidence(self):
        data=dict(**S,live=False,execution_eligible=False,source='stored_yahoo_daily',status='stored_history',
                  bars=[{'day':'2026-01-06','fetched_at':'2026-01-06T18:00:00+05:30'}],metrics={'atr14':None,'sample_max_drawdown_pct':'0.0000'})
        r=reply('risk',S,data)
        self.assertEqual(r['as_of'],'2026-01-06')
        self.assertIsNone(r['evidence'][0]['value'])
        self.assertEqual(r['evidence'][2]['value'],'0.0000')
        self.assertFalse(r['live']);self.assertFalse(r['voice_enabled'])
        for change in ({'symbol':'OTHER'},{'live':True},{'execution_eligible':True}):
            with self.assertRaises(ValueError):reply('risk',S,{**data,**change})
        self.assertEqual(reply('risk',S,{**data,'bars':[],'status':'no_history'})['evidence'],[])

if __name__=='__main__':unittest.main()

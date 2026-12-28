"""Single-leg modeled target events through actual Paper engine ticks."""
import copy
import unittest
from unittest.mock import patch

from builder.tests.test_premium_contract_scope import fixture, settings, gb


class PaperPartialEventsTests(unittest.TestCase):
    def setup_fixture(self, close_same_tick=False):
        D = fixture()
        D._strict_paper = True
        raw = settings()
        raw['general'].update(chart='spot', lots=4)
        raw['cases'][0].update(time_stop=0,
            tg={'on':True,'unit':'pts','t1':{'val':2,'qty':50},
                't2':{'on':True,'val':4,'qty':25},
                'a1':{'mode':'none'},'a2':{'mode':'none'}})
        if close_same_tick:
            raw['cases'][0]['tp'] = {'mode':'pts','val':6}
        day = gb.day_int('2026-12-07')
        for key, ct in list(D.opt.items()):
            if key[1]=='CE':
                t, o, h, l, c = ct
                h = h.copy()
                hit = (t//1440==day) & (t%1440==561)
                h[hit] = o[hit]+8
                D.opt[key] = t,o,h,l,c
        with patch.object(gb,'BASE_TF',1):
            st = gb.norm_settings(raw)
        return D, day, {'settings':st,'closed':[],'events':[],'mode':'replay'}

    def tick(self, D, day, session, minute):
        return gb.paper_tick(session,D,day*1440+minute)[0]

    def assert_partials(self, session):
        p = [e for e in session['events'] if e['k']=='PARTIAL']
        self.assertEqual(len(p),2)
        for event, tag, lots in zip(p,('T1','T2'),(2,1)):
            self.assertIn(tag,event['msg'])
            self.assertIn(f'{lots} lot',event['msg'])
            self.assertIn('09:21',event['msg'])

    def test_two_targets_one_completed_bar_emit_two_events_and_recovery_does_not_duplicate(self):
        D,day,sess=self.setup_fixture()
        self.assertTrue(self.tick(D,day,sess,561)['open'])
        trade=self.tick(D,day,sess,562)
        self.assertTrue(trade['open'])
        self.assertEqual([(x['why'],x['q']) for x in trade['legs']],[('T1',2),('T2',1),('OPEN',1)])
        self.assertEqual([e['k'] for e in sess['events']],['ENTRY','PARTIAL','PARTIAL'])
        self.assert_partials(sess)
        recovered=copy.deepcopy(sess)
        # Exact recovery projection used by start_replay_supervisor and recover_bound_paper_run.
        recovered['_prev']={gb._tkey(t):(bool(t['open']),gb.paper_progress_count(t)) for t in recovered['today']}
        self.tick(D,day,recovered,563)
        self.assertEqual(recovered['events'],sess['events'])
        self.tick(D,day,recovered,570)
        self.assertEqual([e['k'] for e in recovered['events']],['ENTRY','PARTIAL','PARTIAL','EXIT'])

    def test_two_targets_and_runner_exit_in_same_completed_bar(self):
        D,day,sess=self.setup_fixture(close_same_tick=True)
        self.tick(D,day,sess,561)
        trade=self.tick(D,day,sess,562)
        self.assertFalse(trade['open'])
        self.assertEqual([(x['why'],x['q']) for x in trade['legs']],[('T1',2),('T2',1),('Target',1)])
        self.assertEqual([e['k'] for e in sess['events']],['ENTRY','PARTIAL','PARTIAL','EXIT'])
        self.assert_partials(sess)

    def test_separately_observed_targets_are_not_repeated(self):
        D,day,sess=self.setup_fixture()
        for key,ct in list(D.opt.items()):
            if key[1]=='CE':
                t,o,h,l,c=ct
                h=h.copy()
                first=(t//1440==day)&(t%1440==561)
                second=(t//1440==day)&(t%1440==562)
                h[first]=o[first]+3
                h[second]=o[second]+6
                D.opt[key]=t,o,h,l,c
        self.tick(D,day,sess,561)
        self.tick(D,day,sess,562)
        self.assertEqual([e['k'] for e in sess['events']],['ENTRY','PARTIAL'])
        self.assertIn('T1',sess['events'][-1]['msg'])
        self.tick(D,day,sess,563)
        self.assertEqual([e['k'] for e in sess['events']],['ENTRY','PARTIAL','PARTIAL'])
        self.assertIn('T2',sess['events'][-1]['msg'])
        self.tick(D,day,sess,564)
        self.assertEqual(len(sess['events']),3)

    def test_first_observation_can_already_include_targets_and_exit(self):
        D,day,sess=self.setup_fixture(close_same_tick=True)
        self.tick(D,day,sess,562)
        self.assertEqual([e['k'] for e in sess['events']],['ENTRY','PARTIAL','PARTIAL','EXIT'])
        self.assert_partials(sess)
        self.tick(D,day,sess,563)
        self.assertEqual(len(sess['events']),4)


if __name__=='__main__':
    unittest.main()

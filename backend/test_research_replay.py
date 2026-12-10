"""Regression of the historical clock, independent of current feeds or orders."""
import hashlib
import json
import unittest
from dataclasses import FrozenInstanceError

from gb_backend.ai.research_replay import Observation, ReplayClock, reopen_checkpoint


def at(minute):
    return f'2026-12-01T09:{minute:02d}:00+05:30'


def observation(minute, *, acquired=None, effective=None, verified=True, value=100):
    payload=json.dumps({'close':value},sort_keys=True).encode()
    return Observation(at(minute),at(acquired) if acquired is not None else None,
                       at(effective) if effective is not None else None,payload,
                       hashlib.sha256(payload).hexdigest(),
                       'calendar-v1' if verified else '', 'coverage-v1' if verified else '',verified)


class ResearchReplayTests(unittest.TestCase):
    def setUp(self):
        self.early=observation(15,acquired=15,effective=15)
        self.late=observation(16,acquired=19,effective=18,value=110)
        self.unknown=observation(17,verified=False,value=200)
        self.clock=ReplayClock((('price',(self.early,self.late)),('facts',(self.unknown,)),('empty',())),at(15))

    def test_linked_panels_no_lookahead_and_explicit_states(self):
        start=self.clock.frame()
        self.assertIs(start['price']['observation'],self.early)
        self.assertTrue(start['price']['point_in_time_verified'])
        self.assertEqual(start['facts']['status'],'missing')
        self.assertEqual(start['empty']['status'],'missing')
        middle=self.clock.seek(at(18)).frame(max_age_seconds=30)
        self.assertIs(middle['price']['observation'],self.early)
        self.assertEqual(middle['price']['status'],'stale')
        self.assertFalse(middle['price']['point_in_time_verified'])
        self.assertEqual(middle['facts']['status'],'unverified')
        self.assertFalse(middle['facts']['point_in_time_verified'])
        end=self.clock.seek(at(19)).frame()
        self.assertIs(end['price']['observation'],self.late)
        self.assertTrue(end['price']['point_in_time_verified'])
        self.assertTrue(all(x['mode']=='historical_replay' and x['as_of']==end['price']['as_of'] for x in end.values()))

    def test_pause_step_seek_pin_are_immutable(self):
        running=self.clock.pause(False)
        self.assertTrue(self.clock.paused)
        self.assertFalse(running.paused)
        pinned=running.pin().step().pin().pin()
        self.assertEqual(len(pinned.pins),2)
        self.assertEqual(self.clock.pins,())
        self.assertEqual(pinned.step(-1).cursor,self.clock.cursor)
        self.assertEqual(self.clock.step(-1),self.clock)
        last=pinned.seek(at(59))
        self.assertEqual(last.step(),last)
        with self.assertRaises(ValueError):self.clock.seek(at(14))
        with self.assertRaises(ValueError):self.clock.step(2)
        with self.assertRaises(FrozenInstanceError):self.clock.cursor=at(18)

    def test_checkpoint_captures_inputs_and_exact_payload(self):
        clock=self.clock.step().pin()
        inputs={'selection':['NSE:TEST'],'assumptions':{'iv':20}}
        layout={'panels':['price','facts']}
        tools={'price':'v1','facts':'v2'}
        body,digest=clock.checkpoint(inputs=inputs,layout=layout,tool_revisions=tools)
        self.assertEqual((body,digest),clock.checkpoint(inputs=inputs,layout=layout,tool_revisions=tools))
        inputs['assumptions']['iv']=99
        layout['panels'].clear();tools['price']='v9'
        restored,metadata=reopen_checkpoint(body,digest)
        self.assertEqual(restored,clock)
        self.assertEqual(restored.frame(),clock.frame())
        self.assertEqual(metadata['inputs']['assumptions']['iv'],20)
        self.assertEqual(metadata['layout']['panels'],['price','facts'])
        self.assertEqual(metadata['tool_revisions']['price'],'v1')
        with self.assertRaises(ValueError):reopen_checkpoint(body+b' ',digest)
        modified=json.loads(body);modified['panels'][0][1][0]['payload']='00'
        corrupt=json.dumps(modified).encode()
        with self.assertRaises(ValueError):reopen_checkpoint(corrupt,hashlib.sha256(corrupt).hexdigest())

    def test_verified_requires_chronology_and_evidence(self):
        with self.assertRaises(ValueError):observation(15,acquired=None,effective=15)
        with self.assertRaises(ValueError):Observation(at(15),at(15),at(15),b'x','0'*64,'c','v',True)
        with self.assertRaises(ValueError):ReplayClock((('price',(self.late,self.early)),),at(15))
        with self.assertRaises(ValueError):ReplayClock((('price',(self.early,)),('price',(self.early,))),at(15))


if __name__=='__main__':unittest.main()

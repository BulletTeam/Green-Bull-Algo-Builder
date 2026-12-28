"""Exercise real local alert dispatch using a non-network transport fixture."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from builder.tests import test_paper_partial_events as fixture_module

gb = fixture_module.gb


class PaperTargetAlertIdentity(unittest.TestCase):
    def test_distinct_target_alerts_and_replay_dedup_are_owner_scoped(self):
        D, day, initial = fixture_module.PaperPartialEventsTests().setup_fixture()
        initial.update(mode='live', id='run-1', _uid='fixture-owner')
        delivered=[]
        def transport(profile,text):
            delivered.append(text)
            return 200, ''
        class ImmediateThread:
            def __init__(self,target,daemon): self.target=target
            def start(self): self.target()
        store=SimpleNamespace(get_profile_secret=lambda uid:{'alerts':{
            'events':{'entry_exit':True,'partial':True},'quiet':{},
            'telegram':{'on':True,'token':'fixture','chat_id':'fixture'}}})
        with patch.object(gb,'STORE',store), patch.object(gb,'_RECENT',{}), \
             patch.object(gb,'log_event',lambda *a:None), \
             patch.object(gb,'tg_send',lambda *a:None), \
             patch.object(gb,'_send_tg',transport), \
             patch.object(gb.threading,'Thread',ImmediateThread):
            gb.paper_tick(initial,D,day*1440+561)
            before=copy.deepcopy(initial)
            gb.paper_tick(initial,D,day*1440+562)
            target=[s for s in delivered if 'PARTIAL' in s]
            self.assertEqual(len(target),2)
            self.assertIn('T1',target[0]); self.assertIn('T2',target[1])
            # Re-evaluate an identical older snapshot within the dedupe window.
            gb.paper_tick(copy.deepcopy(before),D,day*1440+562)
            self.assertEqual(len([s for s in delivered if 'PARTIAL' in s]),2)
            # Different owner or run must not borrow the first owner's dedupe.
            other=copy.deepcopy(before);other['_uid']='another-owner'
            gb.paper_tick(other,D,day*1440+562)
            other=copy.deepcopy(before);other['id']='run-2'
            gb.paper_tick(other,D,day*1440+562)
            self.assertEqual(len([s for s in delivered if 'PARTIAL' in s]),6)
            # Generic existing title dedupe policy is unchanged.
            self.assertTrue(gb.send_alert('fixture-owner','PARTIAL','generic','one'))
            self.assertFalse(gb.send_alert('fixture-owner','PARTIAL','generic','two'))
            # Owner-bound workers never use the legacy alert transport.
            bound=copy.deepcopy(before);bound['_checkpoint_store']=object()
            prior=len(delivered)
            gb.paper_tick(bound,D,day*1440+562)
            self.assertEqual(len(delivered),prior)


if __name__=='__main__':
    unittest.main()

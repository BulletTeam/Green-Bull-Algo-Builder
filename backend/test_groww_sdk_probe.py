import multiprocessing as mp
import time
import unittest
from groww_sdk_probe import run_probe

INSTR=[dict(exchange='NSE',segment='CASH',exchange_token='2885')]


def good(pipe,*args):
    pipe.send(('verified',0))
    pipe.send(('observed',2))
    time.sleep(30)


def failed(pipe,*args):
    pipe.send(('failed',0))


def wrong_order(pipe,*args):
    pipe.send(('observed',1))


class Tests(unittest.TestCase):
    def test_bounded_cleanup(self):
        before={p.pid for p in mp.active_children()}
        start=time.monotonic()
        result=run_probe('fake','FIXTURE',INSTR,5,child=good)
        self.assertTrue(result['probe_passed'])
        self.assertEqual(result['observations'],2)
        self.assertFalse(result['execution_eligible'])
        self.assertLess(time.monotonic()-start,9)
        self.assertEqual({p.pid for p in mp.active_children()},before)

    def test_transport_failure(self):
        r=run_probe('fake','FIXTURE',INSTR,5,child=failed)
        self.assertEqual(r['status'],'transport_failed')
        self.assertFalse(r['probe_passed'])

    def test_no_unverified_observations(self):
        r=run_probe('fake','FIXTURE',INSTR,5,child=wrong_order)
        self.assertEqual(r['status'],'invalid_child_message')
        self.assertEqual(r['observations'],0)

    def test_invalid_input(self):
        for args in [('','FIXTURE',INSTR,5),('fake','?',INSTR,5),('fake','FIXTURE',[],5),('fake','FIXTURE',INSTR,1)]:
            with self.assertRaises(ValueError):run_probe(*args)


    def test_invalid_subscription_and_token_never_spawn(self):
        from unittest.mock import patch
        with patch("groww_sdk_probe.mp.get_context") as spawn:
            for token,instruments in (("bad\nheader",INSTR),("fake",INSTR*2),
                ("fake",[dict(exchange="NSE",segment="FNO",exchange_token="bad")])):
                with self.assertRaises(ValueError):run_probe(token,"FIXTURE",instruments,5)
            spawn.assert_not_called()

if __name__=='__main__':unittest.main()

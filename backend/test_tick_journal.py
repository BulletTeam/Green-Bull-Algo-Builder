import sqlite3
import tempfile
import unittest
from pathlib import Path
from tick_journal import TickJournal


def tick(**extra):
    return dict(segment='nse_cm',token='11536',ltp='123.45',received_at='2026-12-02T09:15:00+05:30',
                exchange_time_raw='123',freshness='unverified_exchange_timestamp',execution_eligible=False,**extra)


class Tests(unittest.TestCase):
    def test_batch_replay_and_restart_read(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db'
            with TickJournal(p) as j:
                j.lifecycle(1,'attempt_started');j.lifecycle(1,'authenticated')
                j.ticks([tick(),tick(last_trade_qty=5)])
                j.lifecycle(1,'attempt_ended');j.lifecycle(1,'probe_finished')
                self.assertEqual([r['seq'] for r in j.read_after(2,2)],[3,4])
                self.assertFalse(j.read_after(2,2)[0]['payload']['continuity_verified'])
            with sqlite3.connect(p) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM events').fetchone()[0],6)
            self.assertEqual(p.stat().st_mode&0o777,0o600)
            with self.assertRaises(FileExistsError):TickJournal(p)
    def test_reject_batch_atomically(self):
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/'ticks.db') as j:
            j.lifecycle(1,'attempt_started');j.lifecycle(1,'authenticated')
            for invalid in (tick(password='no'),{**tick(),'ltp':'NaN'},{**tick(),'execution_eligible':True},
                            {**tick(),'received_at':'2026-12-02'},tick(bids=[{'secret':'no'}])):
                with self.assertRaises(ValueError):j.ticks([tick(),invalid])
            self.assertEqual(len(j.read_after()),2)
    def test_disconnect_and_reconnect(self):
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/'ticks.db') as j:
            with self.assertRaises(ValueError):j.ticks([tick()])
            j.lifecycle(1,'attempt_started');j.lifecycle(1,'attempt_ended')
            with self.assertRaises(ValueError):j.ticks([tick()])
            j.lifecycle(2,'attempt_started');j.lifecycle(2,'authenticated');j.ticks([tick()])
            self.assertEqual(j.read_after()[-1]['attempt'],2)
            with self.assertRaises(ValueError):j.lifecycle(2,'authenticated')
    def test_capacity_no_partial_write(self):
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/'ticks.db',3) as j:
            j.lifecycle(1,'attempt_started');j.lifecycle(1,'authenticated')
            with self.assertRaisesRegex(ValueError,'capacity'):j.ticks([tick(),tick()])
            self.assertEqual(len(j.read_after()),2)
            j.ticks([tick()])
            self.assertEqual(len(j.read_after()),3)
    def test_private_directory_and_cursor(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'public';p.mkdir();p.chmod(0o755)
            with self.assertRaises(PermissionError):TickJournal(p/'ticks.db')
            with TickJournal(Path(d)/'ticks.db') as j:
                for seq,limit in ((-1,1),(0,0),(0,1001),(True,1)):
                    with self.assertRaises(ValueError):j.read_after(seq,limit)

    def test_wrong_exchange_index_is_not_captured(self):
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/"ticks.db") as j:
            j.lifecycle(1,"attempt_started");j.lifecycle(1,"authenticated")
            with self.assertRaisesRegex(ValueError,"index_identity"):
                j.ticks([tick(index="SENSEX")])
            self.assertEqual(len(j.read_after()),2)
            j.ticks([tick(index="Nifty 50")])
            self.assertEqual(j.read_after(2)[0]["payload"]["index"],"Nifty 50")

    def test_corrupt_persisted_events_are_rejected_not_replayed(self):
        import json
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/"ticks.db") as j:
            j.lifecycle(1,"attempt_started");j.lifecycle(1,"authenticated")
            j.ticks([tick()])
            valid=j.read_after(2)[0]["payload"]
            for changes in (dict(execution_eligible=True),dict(secret="private"),
                            dict(continuity_verified=True),dict(index="SENSEX")):
                with j.db:
                    j.db.execute("UPDATE events SET payload=? WHERE seq=3",(json.dumps(dict(valid,**changes)),))
                with self.subTest(changes=changes),self.assertRaises(ValueError):j.read_after(2)
            with j.db:
                j.db.execute("UPDATE events SET payload=? WHERE seq=3",(json.dumps(valid),))
                j.db.execute("DELETE FROM events WHERE seq=2")
            with self.assertRaisesRegex(ValueError,"event_identity"):j.read_after()

if __name__=='__main__':unittest.main()

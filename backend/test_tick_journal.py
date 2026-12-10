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

    def test_late_or_future_receipt_cannot_partially_write_batch(self):
        from datetime import datetime,timedelta,timezone
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/"ticks.db") as j:
            j.lifecycle(1,"attempt_started");j.lifecycle(1,"authenticated")
            accepted=tick()
            j.ticks([accepted])
            later={**tick(),"received_at":"2026-12-02T03:46:00+00:00"}
            earlier={**tick(),"received_at":"2026-12-02T03:44:59+00:00"}
            future={**tick(),"received_at":(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()}
            for invalid in (earlier,future):
                with self.assertRaisesRegex(ValueError,"invalid_receipt_time"):
                    j.ticks([later,invalid])
                self.assertEqual(len(j.read_after()),3)
            same_instant={**accepted,"received_at":"2026-12-02T03:45:00+00:00"}
            j.ticks([same_instant,later])
            self.assertEqual([r["payload"]["received_at"] for r in j.read_after(3)],
                             [same_instant["received_at"],later["received_at"]])
            self.assertFalse(j.read_after(4)[0]["payload"]["execution_eligible"])

    def test_empty_batch_cannot_count_as_an_observation(self):
        with tempfile.TemporaryDirectory() as d, TickJournal(Path(d)/"ticks.db") as j:
            j.lifecycle(1,"attempt_started");j.lifecycle(1,"authenticated")
            with self.assertRaisesRegex(ValueError,"invalid_tick_batch"):j.ticks([])
            self.assertEqual(len(j.read_after()),2)


    def test_mixed_exchange_index_batch_rejected_atomically(self):
        with tempfile.TemporaryDirectory() as directory, TickJournal(Path(directory)/'ticks.db') as journal:
            journal.lifecycle(1,'attempt_started')
            journal.lifecycle(1,'authenticated')
            nse=tick(index='Nifty 50')
            mislabeled=tick(index='SENSEX')
            with self.assertRaisesRegex(ValueError,'index_identity'):
                journal.ticks([nse,mislabeled])
            self.assertEqual([row['kind'] for row in journal.read_after()],['attempt_started','authenticated'])
            bse={**mislabeled,'segment':'bse_cm'}
            journal.ticks([nse,bse])
            self.assertEqual([(row['payload']['segment'],row['payload']['index']) for row in journal.read_after(2)],
                             [('nse_cm','Nifty 50'),('bse_cm','SENSEX')])

if __name__=='__main__':unittest.main()

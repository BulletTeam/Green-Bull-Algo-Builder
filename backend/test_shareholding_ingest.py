import gzip
import json
import unittest
import shareholding_ingest as m

XML = b'<xbrl xmlns="http://www.xbrl.org/2003/instance"><context id="a"><entity/></context><Holding contextRef="a">12</Holding></xbrl>'

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=m.connect(':memory:')
        self.row={'symbol':'ABC','isin':'INE000A01001','date':'30-Sep-2026','broadcastDate':'20-Oct-2026 12:30:00','pr_and_prgrp':'60','public_val':'40','xbrl':'https://nsearchives.nseindia.com/corporate/xbrl/a.xml'}
    def tearDown(self): self.c.close()
    def save(self): return m.save_index(self.c,'INE000A01001','ABC',[self.row],'2026-12-01T12:00:00+05:30')
    def test_version_and_duplicate(self):
        self.save(); self.save()
        self.row['broadcastDate']='21-Oct-2026'; self.save()
        self.assertEqual(self.c.execute('select count(*) from shp_filings').fetchone()[0],2)
    def test_dates(self):
        self.save()
        self.assertEqual(self.c.execute('select period,published_day,promoter,public from shp_filings').fetchone(),('2026-09-30','2026-10-20',60,40))
    def test_missing_date_and_pct(self):
        self.row.pop('broadcastDate'); self.row['pr_and_prgrp']='-'; self.save()
        self.assertEqual(self.c.execute('select published_day,promoter from shp_filings').fetchone(),(None,None))
    def test_wrong_identity(self):
        self.row['isin']='I2'
        with self.assertRaises(ValueError): self.save()
    def test_bad_filing_chronology_rejects_whole_batch(self):
        for date in ('2026-09-29','2026-12-02','2026-10-20 invalid'):
            with self.subTest(date=date),self.assertRaises(ValueError):
                m.save_index(self.c,'INE000A01001','ABC',[self.row,dict(self.row,broadcastDate=date)],
                             '2026-12-01T00:01:00+05:30')
            self.assertEqual(self.c.execute('select count(*) from shp_filings').fetchone(),(0,))
    def test_exact_local_acquisition_day_and_round_trip(self):
        row=dict(self.row,date='2026-11-30',broadcastDate='2026-12-01')
        self.assertEqual(m.save_index(self.c,'INE000A01001','ABC',[row],
                                      '2026-11-30T19:00:00+00:00'),1)
        self.assertEqual(self.c.execute('select published_day from shp_filings').fetchone(),('2026-12-01',))
        with self.assertRaisesRegex(ValueError,'timezone'):
            m.save_index(self.c,'INE000A01001','ABC',[row],'2026-12-01')
    def test_parse(self):
        out=json.loads(gzip.decompress(m.parse_xml(XML)))
        self.assertEqual(out['facts'][0]['value'],'12')
        self.assertIn('a',out['contexts'])
    def test_unsafe(self):
        self.assertFalse(m.safe_url('https://nsearchives.nseindia.com.evil.com/a.xml'))
        with self.assertRaises(ValueError): m.parse_xml(b'<!DOCTYPE xbrl><xbrl/>')
    def test_ambiguous_context_is_rejected(self):
        duplicate=XML.replace(b'<Holding',b'<context id="a"><entity/></context><Holding')
        with self.assertRaisesRegex(ValueError,'context'):
            m.parse_xml(duplicate)
    def test_archive_url_controls_are_not_accepted(self):
        self.assertFalse(m.safe_url('https://nsearchives.nseindia.com/corporate/a.xml\n'))
        self.assertFalse(m.safe_url('https://nsearchives.nseindia.com/corporate/a.xml?'))
    def test_store_and_skip(self):
        self.save(); m.run_xml(self.c,lambda _:XML,delay=0)
        m.run_xml(self.c,lambda _:self.fail('duplicate fetch'),delay=0)
        status,raw=self.c.execute('select status,xml_gzip from shp_filings').fetchone()
        self.assertEqual((status,gzip.decompress(raw)),('stored',XML))
    def test_retry(self):
        self.save(); m.run_xml(self.c,lambda _:b'bad',delay=0)
        self.assertEqual(self.c.execute('select status,attempts from shp_filings').fetchone(),('error',1))
    def test_space(self):
        self.save(); m.run_xml(self.c,lambda _:self.fail('download'),space=lambda:False,delay=0)
        self.assertEqual(self.c.execute('select status from shp_filings').fetchone()[0],'pending')
    def test_concurrent_terminal_row_not_overwritten_or_marked_retry(self):
        self.save()
        def fetch(_):
            with self.c:
                self.c.execute("UPDATE shp_filings SET status='stored',attempts=1,xml_gzip=?",(gzip.compress(XML),))
            return b'invalid'
        m.run_xml(self.c,fetch,delay=0)
        self.assertEqual(self.c.execute('select status,attempts from shp_filings').fetchone(),('stored',1))
    def test_interruption_does_not_count_as_failed_fetch(self):
        self.save()
        def fetch(_): raise InterruptedError('paused')
        with self.assertRaisesRegex(InterruptedError,'paused'):
            m.run_xml(self.c,fetch,delay=0)
        self.assertEqual(self.c.execute('select status,attempts from shp_filings').fetchone(),('pending',0))

    def test_storage_loss_after_download_preserves_pending_filing(self):
        from unittest.mock import Mock

        self.save()
        room=Mock(side_effect=[True,False])
        fetch=Mock(return_value=XML)
        m.run_xml(self.c,fetch,space=room,delay=0)
        self.assertEqual(room.call_count,2)
        fetch.assert_called_once_with(self.row['xbrl'])
        state=self.c.execute('select status,attempts,xml_gzip,facts_gzip from shp_filings').fetchone()
        self.assertEqual(state,('pending',0,None,None))
        # The same filing remains retryable once storage becomes available.
        m.run_xml(self.c,fetch,space=lambda:True,delay=0)
        status,attempts,raw=self.c.execute('select status,attempts,xml_gzip from shp_filings').fetchone()
        self.assertEqual((status,attempts,gzip.decompress(raw)),('stored',1,XML))

if __name__=='__main__': unittest.main()

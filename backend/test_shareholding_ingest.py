import gzip
import json
import unittest
import shareholding_ingest as m

XML = b'<xbrl xmlns="http://www.xbrl.org/2003/instance"><context id="a"><entity/></context><Holding contextRef="a">12</Holding></xbrl>'

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=m.connect(':memory:')
        self.row={'symbol':'ABC','isin':'I1','date':'30-Sep-2026','broadcastDate':'20-Oct-2026 12:30:00','pr_and_prgrp':'60','public_val':'40','xbrl':'https://nsearchives.nseindia.com/corporate/xbrl/a.xml'}
    def tearDown(self): self.c.close()
    def save(self): return m.save_index(self.c,'I1','ABC',[self.row],'2026-12-01')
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
    def test_parse(self):
        out=json.loads(gzip.decompress(m.parse_xml(XML)))
        self.assertEqual(out['facts'][0]['value'],'12')
        self.assertIn('a',out['contexts'])
    def test_unsafe(self):
        self.assertFalse(m.safe_url('https://nsearchives.nseindia.com.evil.com/a.xml'))
        with self.assertRaises(ValueError): m.parse_xml(b'<!DOCTYPE xbrl><xbrl/>')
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

if __name__=='__main__': unittest.main()

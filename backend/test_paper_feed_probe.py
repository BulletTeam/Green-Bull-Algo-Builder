import unittest
from datetime import datetime, timedelta
from paper_feed_probe import sample_groww, selected_source


class Tests(unittest.TestCase):
    def test_selection(self):
        self.assertEqual(selected_source({'data_mode':'own','data_account_id':'a'},'a'),'a')
        for route in (None,{'data_mode':'central_groww','data_account_id':'a'},{'data_mode':'own','data_account_id':'b'}):
            with self.assertRaises(ValueError):selected_source(route,'a')

    def test_explicit_backup_is_not_automatic_fallback(self):
        route={"data_mode":"own","data_account_id":"a","backup_account_id":"b"}
        self.assertEqual(selected_source(route,"b","backup"),"b")
        for role,account in (("primary","b"),("backup","a"),("automatic","b")):
            with self.assertRaises(ValueError):selected_source(route,account,role)

    def probe(self, missing=None, common=True):
        start = datetime(2026,12,3,9,15)
        end = start+timedelta(minutes=1)
        minute = (start-datetime(1970,1,1))//timedelta(minutes=1)
        calls=[]
        def read(ex,seg,symbol):
            calls.append((ex,seg,symbol))
            return {'rows':[(minute,100,100,100,100,1)],'missing_minutes':int(symbol==missing)}
        def resolve(*args,**kwargs):
            return {'spot_groww_symbol':'spot','expiry':'2026-12-10','options':[
                {'option_type':'CE','strike':'99','groww_symbol':'call'},
                {'option_type':'PE','strike':'99' if common else '101','groww_symbol':'put'}]}
        result=sample_groww({},exchange='NSE',spot_symbol='X',spot_token='1',now=start,min_dte=0,
                            read=read,resolve=resolve,bounds=lambda _: (start,end))
        return result,calls

    def test_complete_sample_not_activation(self):
        r,calls=self.probe()
        self.assertEqual(len(calls),3)
        self.assertTrue(r['spot_ready'] and r['option_ready'])
        self.assertFalse(r['paper_ready'] or r['execution_eligible'] or r['live_orders_enabled'])

    def test_missing_spot_stops(self):
        r,calls=self.probe('spot')
        self.assertEqual(len(calls),1)
        self.assertFalse(r['spot_ready'])

    def test_missing_option(self):
        r,calls=self.probe('put')
        self.assertFalse(r['option_ready'])

    def test_no_matching_strike(self):
        r,calls=self.probe(common=False)
        self.assertEqual(len(calls),1)
        self.assertFalse(r['option_ready'])

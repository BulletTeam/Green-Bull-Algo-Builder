import struct
import unittest
from kotak_scrip_packets import decode_scrips,parse_subscriptions


def mini(exchange=1,token=11536,raw=123456,qty=50):
    p=bytearray(54)
    struct.pack_into('<HHbBBBBI',p,0,54,7208,exchange,1,0,7,0,token)
    struct.pack_into('<qIq',p,13,1796200000,raw,qty)
    return bytes(p)


def depth_packet():
    p=bytearray(176)
    struct.pack_into('<HHbBBBBI',p,0,len(p),7208,2,8,0,8,0,49081)
    struct.pack_into('<qqq',p,29,10000,1796200000,1796200001)
    struct.pack_into('<IIIII',p,53,10000,9900,11000,9500,10500)
    struct.pack_into('<q',p,73,25)
    struct.pack_into('<II',p,89,1,1)
    struct.pack_into('<I',p,103,1234)
    struct.pack_into('<qii',p,144,100,10499,2)
    struct.pack_into('<qii',p,160,200,10501,3)
    return bytes(p)


class Tests(unittest.TestCase):
    def test_exact_identity_and_batch(self):
        wanted=parse_subscriptions(['nse_cm:11536','nse_fo:11536'])
        rows=decode_scrips(mini()+mini(2)+mini(token=7),{'nse_cm':100,'nse_fo':1000},wanted,'now')
        self.assertEqual([(r['segment'],r['ltp']) for r in rows],[('nse_cm','1234.56'),('nse_fo','123.456')])
        self.assertTrue(all(not r['execution_eligible'] and not r['continuity_verified'] for r in rows))
        self.assertEqual(rows[0]['exchange_time_raw'],'1796200000')
    def test_depth_volume_and_oi(self):
        rows=decode_scrips(depth_packet(),{'nse_fo':100},parse_subscriptions(['nse_fo:49081']),'now',depth=True)
        r=rows[0]
        self.assertEqual((r['ltp'],r['volume_today'],r['open_interest']),('105',10000,1234))
        self.assertEqual(r['bids'],[{'price':'104.99','quantity':100,'orders':2}])
        self.assertEqual(r['asks'][0]['price'],'105.01')
    def test_malformed_frame_no_partial_return(self):
        wanted=parse_subscriptions(['nse_cm:11536'])
        for frame in (mini()[:-1],mini()+b'abc',mini(raw=0),mini(qty=-1)):
            with self.assertRaises(ValueError):decode_scrips(frame,{'nse_cm':100},wanted,'now')
        with self.assertRaises(ValueError):decode_scrips(mini(),{},wanted,'now')
    def test_depth_incomplete_and_unexpected_level(self):
        p=bytearray(depth_packet());struct.pack_into('<I',p,89,2)
        wanted=parse_subscriptions(['nse_fo:49081'])
        with self.assertRaises(ValueError):decode_scrips(bytes(p),{'nse_fo':100},wanted,'now',depth=True)
        with self.assertRaises(ValueError):decode_scrips(depth_packet(),{'nse_fo':100},wanted,'now')
    def test_subscription_validation(self):
        for items in ([],['nse_cm:1']*2,['nse_cm:0'],['nse_fo:4294967296'],['other:123'],['nse_cm:1,2'],['nse_cm:01']):
            with self.assertRaises(ValueError):parse_subscriptions(items)

    def test_decoder_rejects_invalid_subscription_scope_before_parsing(self):
        scales={"nse_cm":100}
        for requested in (None,[],set(),{("nse_cm",True)},{("other",11536)},
                          {("nse_cm",0)},{("nse_cm",2**32)},{("nse_cm","11536")},
                          {("nse_cm",i) for i in range(1,102)}):
            with self.subTest(requested=requested),self.assertRaisesRegex(ValueError,"subscription_scope"):
                decode_scrips(mini(),scales,requested,"now")
        with self.assertRaisesRegex(ValueError,"subscription_scope"):
            decode_scrips(mini(),scales,parse_subscriptions(["nse_cm:11536"]),"now",depth=1)
        self.assertEqual(len(decode_scrips(mini(),scales,parse_subscriptions(["nse_cm:11536"]),"now")),1)

if __name__=='__main__':unittest.main()

"""Exercise the actual spot, option and futures legacy archive projections."""
import datetime as dt
from unittest import TestCase
from unittest.mock import Mock, patch
import downloader
import options
import futures
from gb_backend.brokers.upstox.archive_candles import wall_minute

DAY=dt.date(2025,10,21)
STAMP="2025-10-21T09:15:00+05:30"
MINUTE=wall_minute(STAMP)
ROW=[STAMP,"100.05","102.15","99.05","101.10","9007199254740993",None]
BANDS={MINUTE//1440:(24000,26000)}


def option(**changes):
    return dict({"instrument_key":"NSE_FO|101|21-10-2025","expiry":DAY.isoformat(),
                 "strike_price":25000,"instrument_type":"CE","weekly":True,
                 "lot_size":65,"trading_symbol":"NIFTY 25000 CE"},**changes)


class LegacyArchiveProjectionTests(TestCase):
    def test_option_and_futures_preserve_exact_bigint_and_missing_oi(self):
        self.assertEqual(options.keep_rows([ROW],25000,BANDS,first=DAY,last=DAY),
                         [(MINUTE,10005,10215,9905,10110,9007199254740993,None)])
        self.assertEqual(futures.keep_rows([ROW],first=DAY,last=DAY),
                         [(MINUTE,9007199254740993,None)])
        self.assertEqual(options.keep_rows([ROW],27000,BANDS),[])
        self.assertEqual(futures.keep_rows([[*ROW[:5],None,0]]),[(MINUTE,None,0)])
        with self.assertRaises(ValueError):options.keep_rows([[*ROW[:4],"101.101",0,0]],25000,BANDS)

    def test_spot_real_storage_refuses_unrepresentable_counts(self):
        with self.assertRaisesRegex(ValueError,"precision"):downloader.to_rows([ROW])
        rows=downloader.to_rows([[*ROW[:5],None,0]],first=DAY,last=DAY)
        self.assertEqual(rows,[(MINUTE,100.05,102.15,99.05,101.1,None)])
        self.assertEqual(downloader.minute_of("2025-10-21T03:45:00Z"),MINUTE)

    def test_catalog_scope_is_exact_and_ambiguous_futures_are_rejected(self):
        self.assertEqual(options.validated_contracts("N50",DAY,[option()]),[option()])
        for contracts in ([option(expiry="2025-10-22")],[option(weekly=1)],
                          [option(instrument_key="BSE_FO|1")],[option(),option()]):
            with self.subTest(contracts=contracts),self.assertRaises(ValueError):
                options.validated_contracts("N50",DAY,contracts)
        future=dict(instrument_key="NSE_FO|101|21-10-2025",expiry=DAY.isoformat(),instrument_type="FUT")
        self.assertEqual(futures.exact_future_key("N50",DAY,[future]),future["instrument_key"])
        for rows in ([],[future,future],[dict(future,expiry="2025-10-22")],
                     [dict(future,instrument_type="CE")],[dict(future,instrument_key="BSE_FO|101")]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                futures.exact_future_key("N50",DAY,rows)

    def test_future_expiry_and_missing_spot_do_not_certify_completion(self):
        conn=Mock()
        with patch.object(options.upstox,"get_contracts",return_value=(200,[option()])) as catalog,patch.object(options.store,"opt_contract") as write:
            _,count,incomplete=options.do_expiry("N50",DAY,{},conn,DAY-dt.timedelta(days=1))
            self.assertEqual((count,incomplete),(0,1))
            catalog.assert_not_called()
            _,count,incomplete=options.do_expiry("N50",DAY,{},conn,DAY)
            self.assertEqual((count,incomplete),(0,1))
            write.assert_not_called()

    def test_selected_empty_sample_remains_incomplete(self):
        conn=Mock()
        with patch.object(options.upstox,"get_contracts",return_value=(200,[option()])),patch.object(
            options.upstox,"fetch_option_1m",return_value=(True,[])),patch.object(
            options.store,"opt_contract",return_value=1),patch.object(options.store,"opt_is_done",return_value=False),patch.object(
            options.store,"opt_save") as save:
            _,count,incomplete=options.do_expiry("N50",DAY,BANDS,conn,DAY)
            self.assertEqual((count,incomplete),(0,1))
            save.assert_called_once_with(conn,1,[],False)

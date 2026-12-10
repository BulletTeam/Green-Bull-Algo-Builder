import json
import struct
import unittest
from unittest.mock import Mock
from kotak_index_stream import decode,dividers,feed_url,run_connection
from kotak_readonly import NeoError

def packet(name="Nifty 50",ex=1,raw=2500000):
    p=bytearray(87)
    struct.pack_into("<HHbBBBB",p,0,87,7207,ex,0,0,1,0)
    struct.pack_into("<I",p,9,123)
    struct.pack_into("<iQ",p,29,raw,1796200000)
    p[66:66+len(name)]=name.encode()
    return bytes(p)

class Tests(unittest.TestCase):
    def test_decode_batch_scaling_and_identity(self):
        rows=decode(packet()+packet("SENSEX",5,8000000),{"nse_cm":100,"bse_cm":100},"now")
        self.assertEqual([r["value"] for r in rows],["25000","80000"])
        self.assertTrue(all(not r["execution_eligible"] for r in rows))
        self.assertEqual(decode(packet("WRONG"),{"nse_cm":100},"now"),[])
    def test_truncation_invalid_price_and_missing_scale(self):
        for p,scale in ((packet()[:-1],{"nse_cm":100}),(b"\0"*9,{}),(packet(raw=0),{"nse_cm":100}),(packet(),{})):
            with self.assertRaises(NeoError):decode(p,scale,"now")
    def test_host_and_auth(self):
        self.assertEqual(feed_url("https://sfeed.kotaksecurities.com/apifeed"),"wss://sfeed.kotaksecurities.com/apifeed")
        for value in ("wss://evil.example/apifeed","wss://sfeed.kotaksecurities.com/apifeed?x=1","ws://sfeed.kotaksecurities.com/apifeed"):
            with self.assertRaises(NeoError):feed_url(value)
        with self.assertRaises(NeoError):dividers({"message_code":1117,"format":"native_fallback"})
    def test_subscribe_only_after_auth(self):
        ws=Mock();clock=iter([0,0,0,0,0,0,10])
        ws.recv.side_effect=[json.dumps({"message_code":1119}),json.dumps({"message_code":1117,"format":"native_batch","exchanges":{"nse_cm":{"divider":100}}}),packet()]
        ticks=[]
        self.assertEqual(run_connection(ws,"TEST","fixture-sid",10,ticks.append,lambda:next(clock)),1)
        self.assertEqual(ws.send.call_count,2)
        self.assertEqual(json.loads(ws.send.call_args_list[1].args[0])["event"],"subscribeIndices")
        self.assertNotIn("fixture-sid",str(ticks))
    def test_scrip_subscription_and_exact_token(self):
        from kotak_scrip_packets import parse_subscriptions
        from test_kotak_scrip_packets import mini
        ws=Mock();clock=iter([0,0,0,0,0,0,10])
        ws.recv.side_effect=[json.dumps({"message_code":1119}),json.dumps({"message_code":1117,"format":"native_batch","exchanges":{"nse_fo":{"divider":100}}}),mini(2)+mini(1)]
        ticks=[]
        self.assertEqual(run_connection(ws,"TEST","fixture-sid",10,ticks.append,lambda:next(clock),scrips=parse_subscriptions(["nse_fo:11536"])),1)
        self.assertEqual(json.loads(ws.send.call_args_list[1].args[0]),{"event":"subscribeScripsLite","inputtoken":"nse_fo|11536","ack_symbol":True})
        self.assertEqual(ticks[0]["segment"],"nse_fo")
        self.assertFalse(ticks[0]["execution_eligible"])
    def test_connection_journal_batch_and_auth_boundary(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tick_journal import TickJournal
        ws=Mock();clock=iter([0,0,0,0,0,0,10])
        ws.recv.side_effect=[json.dumps({"message_code":1119}),json.dumps({"message_code":1117,"format":"native_batch","exchanges":{"nse_cm":{"divider":100}}}),packet()+packet()]
        with TemporaryDirectory() as directory, TickJournal(Path(directory)/"ticks.db") as journal:
            journal.lifecycle(1,"attempt_started")
            ticks=[]
            self.assertEqual(run_connection(ws,"TEST","fixture-sid",10,ticks.append,lambda:next(clock),
                on_authenticated=lambda:journal.lifecycle(1,"authenticated"),record_batch=journal.ticks),2)
            journal.lifecycle(1,"attempt_ended")
            journal.lifecycle(1,"probe_finished")
            records=journal.read_after()
            self.assertEqual([r["kind"] for r in records],["attempt_started","authenticated","tick","tick","attempt_ended","probe_finished"])
            self.assertNotIn("fixture-sid",str(records))
            self.assertTrue(all(not r["payload"]["execution_eligible"] for r in records))
    def test_ram_publish_before_journal_and_console(self):
        from live_tick_cache import LiveTickCache
        ws=Mock();clock=iter([0,0,0,0,0,0,10])
        ws.recv.side_effect=[json.dumps({"message_code":1119}),json.dumps({"message_code":1117,"format":"native_batch","exchanges":{"nse_cm":{"divider":100}}}),packet()]
        cache=LiveTickCache()
        events=[]
        generations=[]
        def start():
            generations.append(cache.start())
        def publish(rows,received):
            cache.publish(generations[-1],rows,received)
            events.append("ram")
        self.assertEqual(run_connection(ws,"TEST","fixture-sid",10,lambda row:events.append("emit"),lambda:next(clock),
            on_authenticated=start,publish_batch=publish,record_batch=lambda rows:events.append("journal")),1)
        self.assertEqual(events,["ram","journal","emit"])
        self.assertEqual(cache.metrics()["ticks"],1)
        cache.disconnect(generations[-1])
        self.assertEqual(cache.metrics()["cached_instruments"],0)
    def test_async_journal_probe_order(self):
        from async_tick_writer import AsyncTickWriter
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import sqlite3
        ws=Mock();clock=iter([0,0,0,0,0,0,10])
        ws.recv.side_effect=[json.dumps({"message_code":1119}),json.dumps({"message_code":1117,"format":"native_batch","exchanges":{"nse_cm":{"divider":100}}}),packet()]
        with TemporaryDirectory() as directory:
            path=Path(directory)/"ticks.db";writer=AsyncTickWriter(path)
            try:
                writer.lifecycle(1,"attempt_started")
                self.assertEqual(run_connection(ws,"TEST","fixture-sid",10,lambda row:None,lambda:next(clock),
                    on_authenticated=lambda:writer.lifecycle(1,"authenticated"),
                    record_batch=writer.ticks,check_writer=writer.check),1)
                writer.lifecycle(1,"attempt_ended");writer.finish(1)
                self.assertTrue(writer.metrics()["complete"])
                with sqlite3.connect(path) as db:
                    self.assertEqual([row[0] for row in db.execute("SELECT kind FROM events ORDER BY seq")],
                        ["attempt_started","authenticated","tick","attempt_ended","probe_finished"])
            finally:writer.close()
    def test_dedicated_runner_callbacks_and_close(self):
        from kotak_index_stream import dedicated_kotak_runner
        from unittest.mock import patch
        ws=Mock();ctx=Mock();ctx.connected.return_value=7
        def receive(*args,**kwargs):
            kwargs["on_authenticated"]()
            kwargs["publish_batch"]([{"execution_eligible":False}],123)
            kwargs["check_writer"]()
        with patch("kotak_index_stream.run_connection",side_effect=receive) as receive_mock:
            runner=dedicated_kotak_runner(lambda:(ws,"TEST","fixture-sid"))
            runner(ctx)
            self.assertEqual(receive_mock.call_count,1)
        ctx.publish.assert_called_once_with(7,[{"execution_eligible":False}],123)
        ctx.disconnected.assert_called_once_with(7)
        ws.close.assert_called_once_with(timeout=1)


    def test_invalid_divider_and_zero_token(self):
        for scale in (True,-1,100000001,"100"):
            with self.assertRaises(NeoError):decode(packet(),{"nse_cm":scale},"now")
        p=bytearray(packet());struct.pack_into("<I",p,9,0)
        with self.assertRaisesRegex(NeoError,"invalid_index_token"):decode(bytes(p),{"nse_cm":100},"now")

    def test_duplicate_auth_cannot_publish_after_generation_change(self):
        ws=Mock()
        auth=json.dumps({"message_code":1117,"format":"native_batch","exchanges":{"nse_cm":{"divider":100}}})
        ws.recv.side_effect=[auth,auth]
        emit=Mock()
        with self.assertRaisesRegex(NeoError,"unexpected_feed_reauthentication"):
            run_connection(ws,"TEST","fixture-sid",10,emit,lambda:0)
        emit.assert_not_called()

    def test_index_identity_and_scale_are_exact_within_batch(self):
        def token(p,value):
            b=bytearray(p)
            struct.pack_into("<I",b,9,value)
            return bytes(b)
        scale={"nse_cm":100}
        self.assertEqual(len(decode(packet()+packet(),scale,"now")),2)
        for frame in (token(packet(),0),packet()+token(packet(),124),
                      packet()+packet("Nifty Bank")):
            with self.subTest(frame=frame),self.assertRaises(NeoError):
                decode(frame,scale,"now")
        for value in (True,0,-1,100.0,100000001):
            with self.subTest(scale=value),self.assertRaisesRegex(NeoError,"missing_feed_divider"):
                decode(packet(),{"nse_cm":value},"now")

"""Offline exact active derivative BOD and minute-series regressions."""
import gzip
import json
from datetime import date, datetime, timezone, timedelta
from email.utils import format_datetime
from unittest import TestCase
from unittest.mock import Mock

from gb_backend.database import private_upstox_active as active
from gb_backend.database.derivative_plans import IST, epoch_bounds
import private_upstox_active_intake as cli

DAY="2025-10-10"
D=date.fromisoformat(DAY)
TODAY=date(2025,10,11)
EXPIRY=datetime(2025,10,30,15,30,tzinfo=IST)
NOW=datetime(2025,10,10,9,0,tzinfo=IST)
KEY="NSE_FO|47983"
T=epoch_bounds(D,D)[0]+555*60
WITNESS="2"*64


def row(right="CE", **changes):
    return dict(segment="NSE_FO",exchange="NSE",expiry=int(EXPIRY.timestamp()*1000),
        instrument_type=right,instrument_key=KEY,exchange_token="47983",lot_size=30,
        strike_price=43000 if right!="FUT" else 0.0,underlying_key="NSE_INDEX|Nifty Bank",
        underlying_type="INDEX",trading_symbol="BANKNIFTY ACTIVE FIXTURE",weekly=False,**{})|changes


def capture(rows,modified=NOW-timedelta(minutes=30)):
    fetch=Mock(return_value=(gzip.compress(json.dumps(rows).encode()),format_datetime(modified)))
    proof=active.capture_contract(fetch,"BN",KEY,NOW)
    fetch.assert_called_once_with(active.BOD_URL)
    return proof


def candle(volume=100):
    return [datetime.fromtimestamp(T,timezone.utc).isoformat(),10,12,8,10,volume,3]


class ActiveTests(TestCase):
    def test_option_and_future_exact_identity(self):
        option=capture([row()])
        future=capture([row("FUT")])
        self.assertEqual((option["identity_kind"],option["option_type"],option["strike"]),
                         ("active_option","CE","43000.00000000"))
        self.assertEqual((future["identity_kind"],future["expiry"],future["lot_size"]),
                         ("active_future","2025-10-30",30))
        self.assertEqual(option["metadata"]["bod_day"],DAY)
        self.assertEqual((len(option["metadata"]["bod_sha256"]), option["interval_minutes"]),(64,1))

    def test_wrong_underlying_reused_key_and_stale_bod_rejected(self):
        for rows in ([row(underlying_key="NSE_INDEX|Nifty 50")],[row(),row()]):
            with self.assertRaises(ValueError):
                capture(rows)
        with self.assertRaisesRegex(ValueError,"stale"):
            capture([row()],NOW-timedelta(days=1))
        with self.assertRaisesRegex(ValueError,"mismatch"):
            active.verify_active(dict(capture([row()]),lot_size=35))

    def test_full_slot_volume_dated_provenance_and_not_same_day(self):
        proof=capture([row("FUT")])
        result=cli.batch(proof,DAY,(WITNESS,[[555,556]]),[candle(0)],today=TODAY)
        self.assertEqual(result["rows"][0][-2:], [0,3])
        self.assertEqual(result["identity"]["metadata"]["bod_day"],DAY)
        for raw in ([],[candle(None)],[candle(),candle()]):
            with self.assertRaises(ValueError):
                cli.batch(proof,DAY,(WITNESS,[[555,556]]),raw,today=TODAY)
        with self.assertRaisesRegex(ValueError,"completed"):
            cli.batch(proof,DAY,(WITNESS,[[555,556]]),[candle()],today=D)

    def test_bse_same_day_full_capture_and_envelope_cannot_move_owners(self):
        from contextlib import nullcontext
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from uuid import uuid4
        from credential_vault import read_private,unseal

        owner=uuid4()
        key="BSE_FO|47983"
        auth=Mock(broker_key=b"p"*32)
        c=Mock()
        c.execute.return_value.scalar_one_or_none.return_value="owner"
        auth.identity.transaction.return_value=nullcontext(c)
        r=row("PE",segment="BSE_FO",exchange="BSE",instrument_key=key,
              underlying_key="BSE_INDEX|SENSEX",instrument_type="PE")
        raw=gzip.compress(json.dumps([r]).encode())
        fetch=Mock(return_value=(raw,format_datetime(NOW-timedelta(minutes=30))))
        with TemporaryDirectory() as dir:
            p=Path(dir)/"bod.sealed"
            result=cli.capture(auth,owner,"SEN",key,p,fetch=fetch,now=NOW)
            fetch.assert_called_once_with(active.BSE_BOD_URL)
            self.assertEqual(result["bod_day"],DAY)
            retained=unseal(auth.broker_key,cli._scope(owner),read_private(p))
            self.assertEqual((retained["segment"],retained["option_type"]),("BSE_FNO","PE"))
            self.assertEqual(retained["metadata"]["bod_source_url"],active.BSE_BOD_URL)
            self.assertEqual(cli.batch(retained,DAY,(WITNESS,[[555,556]]),[candle()],today=TODAY)["kind"],"active_option")
            with self.assertRaisesRegex(ValueError,"Vault authentication"):
                unseal(auth.broker_key,cli._scope(uuid4()),read_private(p))
            f=Mock()
            for bad_day,today in ((DAY,D),("2025-10-09",TODAY)):
                if bad_day==DAY:
                    with self.assertRaisesRegex(ValueError,"completed"):
                        cli.ingest(auth,owner,p,bad_day,fetch=f,today=today)
                else:
                    self.assertEqual(cli.ingest(auth,owner,p,bad_day,fetch=f,today=today)["state"],
                        "active_contract_evidence_unavailable")
            f.assert_not_called()
            with self.assertRaises(FileExistsError):
                cli.capture(auth,owner,"SEN",key,p,fetch=fetch,now=NOW)

    def test_named_draft_schema_supports_both_active_kinds(self):
        from io import StringIO
        from alembic import command
        from pg_migrate import config_for
        emitted=StringIO()
        command.upgrade(config_for("core",output=emitted),"core_100:core_101",sql=True)
        self.assertIn("CONSTRAINT upx_batch_kind CHECK(kind IN ('spot','expired_option','expired_future','active_option','active_future'))"," ".join(emitted.getvalue().split()))

    def test_bulk_capture_fetches_once_per_exchange_and_deduplicates(self):
        second="NSE_FO|47984"
        bse_key="BSE_FO|47983"
        tables={
            active.BOD_URL: [row(),row("FUT",instrument_key=second,exchange_token="47984")],
            active.BSE_BOD_URL: [row(segment="BSE_FO",exchange="BSE",instrument_key=bse_key,
               underlying_key="BSE_INDEX|SENSEX")],
        }
        modified=format_datetime(NOW-timedelta(minutes=30))
        transport=Mock(side_effect=lambda url:(gzip.compress(json.dumps(tables[url]).encode()),modified))
        proposed=[("BN",KEY),("SEN",bse_key),("BN",second),("BN",KEY)]
        proofs=active.capture_contracts(transport,proposed,NOW)
        self.assertEqual(len(proofs),3)
        self.assertEqual({call.args[0] for call in transport.call_args_list},set(tables))
        self.assertEqual(transport.call_count,2)
        day,again=active.verify_manifest(dict(version=1,proofs=proofs))
        self.assertEqual((day,again),(DAY,proofs))
        with self.assertRaisesRegex(ValueError,"duplicate"):
            active.verify_manifest(dict(version=1,proofs=proofs+proofs[:1]))
        transport.reset_mock()
        with self.assertRaisesRegex(ValueError,"conflicting"):
            active.capture_contracts(transport,[("BN",KEY),("N50",KEY)],NOW)
        transport.assert_not_called()

    def test_bulk_manifest_is_owner_bound_and_candle_requests_stop_on_rotation(self):
        from contextlib import nullcontext
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from uuid import uuid4
        from unittest.mock import patch

        owner=uuid4()
        account=uuid4()
        auth=Mock(broker_key=b"p"*32)
        c=Mock()
        c.execute.return_value.scalar_one_or_none.return_value="owner"
        auth.identity.transaction.return_value=nullcontext(c)
        selected=(account,"UCC",(2,NOW),"FIXTURE")
        rows=[row(),row("FUT",instrument_key="NSE_FO|47984",exchange_token="47984"),
                     row("PE",instrument_key="NSE_FO|47985",exchange_token="47985")]
        transport=Mock(return_value=(gzip.compress(json.dumps(rows).encode()),format_datetime(NOW-timedelta(minutes=30))))
        approved=[("BN",r["instrument_key"]) for r in rows]
        fetch=Mock()
        with TemporaryDirectory() as d:
            file=Path(d)/"bod.sealed"
            self.assertEqual(cli.capture_batch(auth,owner,approved,file,fetch=transport,now=NOW)["contracts"],3)
            with (patch.object(cli,"_binding",return_value=selected),
                  patch.object(cli,"_ingest_proof",side_effect=[{"state":"stored"},{"state":"account_changed"}]) as call):
                bad=cli.ingest_batch(auth,owner,file,"2025-10-09",fetch=fetch,today=TODAY)
                self.assertEqual(bad["state"],"active_contract_evidence_unavailable")
                call.assert_not_called()
                result=cli.ingest_batch(auth,owner,file,DAY,fetch=fetch,today=TODAY)
                self.assertEqual((result["state"],result["requested"],result["attempted"],result["stored"]),
                                 ("partial_or_unavailable",3,2,1))
                self.assertEqual(call.call_args.kwargs["pinned"],(selected[0],selected[2]))
                self.assertFalse(result["coverage_verified"])

    def test_nonstandard_reviewed_windows_never_reach_broker(self):
        from unittest.mock import patch
        proof=capture([row()])
        auth=Mock()
        fetch=Mock()
        with patch.object(cli,"_review",return_value=(WITNESS,[[555,720],[830,930]])):
            result=cli._ingest_proof(auth,Mock(),proof,DAY,D,fetch,TODAY)
        self.assertEqual(result["state"],"calendar_unavailable")
        fetch.assert_not_called()

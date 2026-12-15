from datetime import date
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch
import subprocess
import sys
from uuid import UUID
from pathlib import Path
from tempfile import TemporaryDirectory

from rehearse_private_upstox_dump import LAYOUT, parse, disk_keys, staged, rehearsal, rollback_only

M="upstox_equity_daily"
KEY="00000000-0000-0000-0000-000000000001"
def fixture(table=M):
    cols=", ".join(LAYOUT[table])
    return [
        f"COPY gb_private.{table} ({cols}) FROM stdin;\n".encode(),
        f"{KEY}\t{KEY}\tINE848E01016\t2026-12-14\t1\t2\t1\t2\t100\t2026-12-14\t{'a'*64}\t2026-12-15 12:00:00+00\n".encode(),
        b"\\.\n",
    ]
class ReplayParserTest(TestCase):
    def test_exact_headers_and_types(self):
        (table,row),=parse(fixture(), {M})
        self.assertEqual((table,row["owner_id"],row["trade_day"],row["close"],row["volume"]),
                         (M,UUID(KEY),date(2026,12,14),Decimal(2),100))
    def test_duplicate_foreign_and_truncated_rejected(self):
        valid=fixture()
        for lines in (valid+valid,valid[:-1],fixture("upstox_minute_batches"),
                      [valid[0],valid[1],valid[1],valid[2]]):
            with self.assertRaises(ValueError):
                list(parse(lines,{M}))
    def test_bad_size_and_bad_escape(self):
        valid=fixture()
        for row in (valid[1].replace(b"INE",b"\\qINE"), b"x"*524289+b"\n"):
            with self.assertRaises(ValueError):
                list(parse([valid[0],row,valid[2]],{M}))

    def test_disk_backed_exact_duplicates_and_explicit_row_limit(self):
        valid=fixture()
        twice=[valid[0],valid[1],valid[1],valid[2]]
        with TemporaryDirectory() as path:
            with disk_keys(Path(path)) as remember:
                stream=parse(twice,{M},remember=remember)
                self.assertEqual(next(stream)[0],M)
                with self.assertRaisesRegex(ValueError,"duplicate"):
                    next(stream)
            self.assertEqual(list(Path(path).iterdir()),[])
        larger=[valid[0],valid[1],valid[1].replace(b"2026-12-14",b"2026-12-13",1),valid[2]]
        with self.assertRaisesRegex(ValueError,"count"):
            list(parse(larger,{M},max_rows=1))
        self.assertEqual(len(list(parse(larger,{M},max_rows=2))),2)

    def test_over_old_row_ceiling_without_materializing_rows(self):
        starting, body, ending=fixture()
        count=100_001
        def lines():
            yield starting
            for i in range(count):
                marker=f"IN{i:09d}0".encode()
                yield body.replace(b"INE848E01016",marker)
            yield ending
        with TemporaryDirectory() as path:
            with disk_keys(Path(path)) as remember:
                self.assertEqual(sum(1 for _ in parse(lines(),{M},remember=remember,max_rows=count)),count)

    def test_pg_restore_data_pass_explicit_stdout_and_pg18_guards(self):
        real_popen=subprocess.Popen
        calls=[]
        def launch(argv, **options):
            calls.append(argv[:])
            if "--list" in argv:
                payload=b"7000; 0 1000 TABLE DATA gb_private upstox_equity_daily owner\n"
            else:
                payload=(b"\\restrict randomGuard123\n"+b"".join(fixture())
                         +b"\\unrestrict randomGuard123\n")
            return real_popen([sys.executable,"-c","import sys; sys.stdout.buffer.write("+repr(payload)+")"],**options)
        with TemporaryDirectory() as path:
            dump=Path(path)/"fixture.dump"
            dump.touch(mode=0o600)
            dump.write_bytes(b"PGDMP")
            with patch("rehearse_private_upstox_dump.subprocess.Popen",side_effect=launch):
                with staged(dump) as rows:
                    self.assertEqual([t for t,_ in rows],[M])
        self.assertEqual(calls[0][:-1],["pg_restore","--list"])
        self.assertEqual(calls[1][:-1],
                         ["pg_restore","--data-only","--no-owner","--no-privileges","--file=-"])

    def test_chunk_is_materialized_before_scope_and_does_not_overclaim_snapshot(self):
        locked=False
        calls=[]
        def rows():
            for i in range(5):
                self.assertFalse(locked, "archive pipe was read under an open transaction")
                yield ("fixture",i)
        def batch(identity,chunk,owner,account,port,pin):
            nonlocal locked
            locked=True
            try:
                calls.append((list(chunk),pin))
                return {"rows_checked":len(chunk),"identical":len(chunk)},"same-pin"
            finally:
                locked=False
        report=rehearsal(None,rows(),None,None,55443,chunk_rows=2,batch=batch)
        self.assertEqual([len(row[0]) for row in calls],[2,2,1])
        self.assertEqual([row[1] for row in calls],[None,"same-pin","same-pin"])
        self.assertEqual(report["rolled_back_chunks"],3)
        self.assertEqual(report["counts"]["rows_checked"],5)
        self.assertTrue(report["archive_parse_complete"])
        self.assertFalse(report["single_database_snapshot"])
        self.assertFalse(report["coverage_verified"])

    def test_pin_change_and_decoder_failure_do_not_return_success(self):
        chunks=iter(("first-pin","changed-pin"))
        def changed(_identity,items,_owner,_account,_port,_pin):
            return {"rows_checked":len(items)},next(chunks)
        with self.assertRaisesRegex(ValueError,"receipt"):
            rehearsal(None,[("fixture",1),("fixture",2)],None,None,55443,chunk_rows=1,batch=changed)
        def rows():
            yield ("fixture",1)
            raise ValueError("decoder failed")
        with self.assertRaisesRegex(ValueError,"decoder failed"):
            rehearsal(None,rows(),None,None,55443,chunk_rows=1,
                      batch=lambda *args:({"rows_checked":1},"first-pin"))

    def test_transaction_cleanup_rolls_back_success_and_failure(self):
        for fail in (False,True):
            conn=Mock()
            if fail:
                with self.assertRaises(ValueError), rollback_only(conn):
                    raise ValueError("fixture write failure")
            else:
                with rollback_only(conn):
                    pass
            conn.begin.return_value.rollback.assert_called_once_with()
            conn.begin.return_value.commit.assert_not_called()

from datetime import date
from decimal import Decimal
from unittest import TestCase
from uuid import UUID
from pathlib import Path
from tempfile import TemporaryDirectory

from rehearse_private_upstox_dump import LAYOUT, parse, disk_keys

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

"""Reference CLI guards: no implicit event scope, source path or write authority."""
from contextlib import redirect_stderr
from io import StringIO
from types import SimpleNamespace
import unittest

import reference_ingest as cli


class EventCommandTests(unittest.TestCase):
    def test_bad_cli_arguments_rejected_before_io(self):
        for argv in (
            ['events'],
            ['events','--isin','INE000A01001'],
            ['events','--central'],
            ['events','--central','--isin','bad'],
            ['events','--central','--isin','INE000A01001','--isin','INE000A01001'],
            ['events','--central','--isin','INE000A01001','--source','https://www.nseindia.com/'],
            ['events','--central','--isin','INE000A01001','--bundled-calendar'],
            ['calendar','--isin','INE000A01001'],
        ):
            with self.subTest(argv=argv),redirect_stderr(StringIO()),self.assertRaises(SystemExit) as err:
                cli.main(argv)
            self.assertEqual(err.exception.code,2)

    def test_role_scope_and_pause_guard_before_db(self):
        class NoTransaction:
            service='ingest'
            def transaction(self):
                raise AssertionError('database contacted before guard')
        pool=NoTransaction()
        for isins in ([],['bad'],['INE000A01001']*2, ['INE%09d'%i for i in range(26)]):
            with self.subTest(isins=isins),self.assertRaises(ValueError):
                cli.load_equity_events(pool,'missing.db',isins)
        with self.assertRaisesRegex(ValueError,'ingest service'):
            cli.load_equity_events(SimpleNamespace(service='reader'),'missing.db',['INE000A01001'])
        def stop():
            raise InterruptedError('paused')
        with self.assertRaisesRegex(InterruptedError,'paused'):
            cli.load_equity_events(pool,'missing.db',['INE000A01001'],check=stop)


if __name__=='__main__':
    unittest.main()

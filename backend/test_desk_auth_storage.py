from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from gb_backend.security.desk_auth import DeskAuth

class IdentityStorageTests(TestCase):
    def test_reject_hardlinked_database(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'identity.db'
            DeskAuth(path)
            (Path(d)/'alias.db').hardlink_to(path)
            with self.assertRaises(PermissionError):DeskAuth(path)

    def test_recheck_permissions_after_initialization(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'identity.db'
            auth=DeskAuth(path)
            path.chmod(0o644)
            with self.assertRaises(PermissionError), patch('sqlite3.connect') as connect:
                with auth.tx():pass
            connect.assert_not_called()

    def test_reject_unsafe_sidecars_without_opening_sqlite(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'identity.db'
            auth=DeskAuth(path)
            sidecar=Path(str(path)+'-wal')
            target=Path(d)/'unrelated';target.write_text('fixture')
            sidecar.symlink_to(target)
            with self.assertRaises(PermissionError), patch('sqlite3.connect') as connect:
                with auth.tx():pass
            connect.assert_not_called()
            self.assertEqual(target.read_text(),'fixture')

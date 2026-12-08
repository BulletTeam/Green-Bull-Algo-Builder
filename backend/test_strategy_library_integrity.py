"""Immutable revision integrity checks for shared, exported and runnable settings."""
import unittest
from copy import deepcopy
from uuid import uuid4
from desk_auth import Denied
from gb_backend.strategy import pg_strategy_library as library


class StrategyLibraryIntegrityTests(unittest.TestCase):
    def setUp(self):
        settings=dict(general=dict(tf=1,lots=2),ind={},cases=[dict(trigger="time")])
        _,_,digest=library._validate("Saved","N50",settings)
        self.row=dict(name="Saved",instrument="N50",settings=settings,revision_hash=digest)

    def test_canonical_hash_independent_of_key_order(self):
        self.assertIs(library.verify_saved_revision(self.row),self.row)
        reversed_settings=dict(reversed(list(self.row["settings"].items())))
        library.verify_saved_revision(dict(self.row,settings=reversed_settings))
        changed=deepcopy(self.row)
        changed["settings"]["general"]["lots"]=3
        with self.assertRaises(Denied):
            library.verify_saved_revision(changed)
        with self.assertRaises(Denied):
            library.verify_saved_revision(dict(self.row,revision_hash="a"*64))

    def test_invalid_revision_never_contacts_database(self):
        owner,sid=uuid4(),str(uuid4())
        for value in (None,1,"A"*64,"x"*64,"a"*63):
            self.assertFalse(library.revision_hash_valid(value))
            self.assertIsNone(library.own_selected(object(),owner,sid,sid,value))
            with self.assertRaises(Denied):
                library.lock_active_revision(object(),owner,sid,value)
        self.assertTrue(library.revision_hash_valid(self.row["revision_hash"]))

    def test_credentials_in_retained_settings_are_rejected(self):
        bad=deepcopy(self.row)
        bad["settings"]["general"]["access_token"]="fixture-not-a-credential"
        with self.assertRaises(Denied):
            library.verify_saved_revision(bad)


if __name__=="__main__":unittest.main()

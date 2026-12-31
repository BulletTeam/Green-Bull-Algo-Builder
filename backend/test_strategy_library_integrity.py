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

    def test_invalid_formula_cannot_be_saved_and_valid_raw_hash_is_stable(self):
        settings=deepcopy(self.row["settings"])
        settings["cases"][0]["entry"]=[dict(l="close",op="above",r="number",num=0,left_formula="close - open")]
        name,raw,digest=library._validate("Saved","N50",settings)
        self.assertIn("close - open",raw)
        self.assertEqual(library.verify_saved_revision(dict(self.row,settings=settings,revision_hash=digest))["revision_hash"],digest)
        settings["cases"][0]["entry"][0]["left_formula"]="close.attr"
        with self.assertRaisesRegex(Denied,"invalid_strategy_formula"):
            library._validate("Saved","N50",settings)

    def test_credentials_in_retained_settings_are_rejected(self):
        bad=deepcopy(self.row)
        bad["settings"]["general"]["access_token"]="fixture-not-a-credential"
        with self.assertRaises(Denied):
            library.verify_saved_revision(bad)


    def test_paper_selection_pins_owner_identity_and_revision(self):
        from unittest.mock import patch
        from gb_backend.strategy.pg_paper_start import selected_template
        owner,sid=uuid4(),str(uuid4())
        digest=self.row["revision_hash"]
        selected={k:v for k,v in self.row.items() if k!="revision_hash"}
        selected["strategy_id"]=sid
        with patch("gb_backend.strategy.pg_paper_start.own_selected",return_value=selected) as read:
            for args in ((str(owner),sid,sid,digest),(owner,str(uuid4()),sid,digest),
                         (owner,sid,sid,"A"*64),(owner,"invalid","invalid",digest)):
                with self.assertRaises(Denied):selected_template(object(),*args)
            read.assert_not_called()
            connection=object()
            result=selected_template(connection,owner,sid,sid,digest)
            read.assert_called_once_with(connection,owner,sid,sid,digest)
            result["settings"]["general"]["lots"]=99
            self.assertEqual(selected["settings"]["general"]["lots"],2)
            read.return_value=dict(selected,strategy_id=str(uuid4()))
            with self.assertRaises(Denied):selected_template(connection,owner,sid,sid,digest)
            read.return_value=dict(selected,revision_hash="b"*64)
            with self.assertRaises(Denied):selected_template(connection,owner,sid,sid,digest)
            changed=deepcopy(selected);changed["settings"]["general"]["lots"]=3
            read.return_value=changed
            with self.assertRaises(Denied):selected_template(connection,owner,sid,sid,digest)

    def test_owner_scan_selection_returns_an_independent_revision_snapshot(self):
        from unittest.mock import patch

        owner,sid=uuid4(),str(uuid4())
        record=dict(self.row,strategy_id=sid)
        original=deepcopy(record['settings'])
        with patch.object(library,'_q') as query:
            query.return_value.mappings.return_value.first.return_value=record
            selected=library.own_selected(object(),owner,sid,sid,record['revision_hash'])
            self.assertEqual(selected['settings'],original)
            selected['settings']['general']['lots']=9
            selected['settings']['cases'].append({'fixture':True})
            self.assertEqual(record['settings'],original)
            next_selected=library.own_selected(object(),owner,sid,sid,record['revision_hash'])
            self.assertEqual(next_selected['settings'],original)

if __name__=="__main__":unittest.main()

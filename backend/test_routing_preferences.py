import unittest
from uuid import uuid4
from routing_preferences import parse, public, resolve_probe_route


class Tests(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = map(str, (uuid4(), uuid4(), uuid4()))
        self.body = dict(data_mode='own', data_account_id=self.a, backup_account_id=self.b,
                         execution_account_id=self.c, revision=0)

    def test_independent_accounts(self):
        row = parse(self.body)
        self.assertEqual(str(row['execution_account_id']), self.c)
        self.assertEqual(public(row)['data_account_id'], self.a)
        self.assertFalse(public(row)['routing_active'])
        self.assertEqual(public(parse({**self.body, 'data_account_id':self.c}))['execution_account_id'],self.c)

    def test_central_saved_not_enabled(self):
        row = public(parse({**self.body, 'data_mode':'central_groww','data_account_id':None}))
        self.assertEqual(row['central_provider'],'groww')
        self.assertFalse(row['central_feed_enabled'])
        self.assertFalse(row['live_orders_enabled'])

    def test_duplicate_and_missing(self):
        for changes in ({'backup_account_id':self.a},{'data_account_id':None},
                        {'data_mode':'central_groww'},{'execution_account_id':None}):
            with self.assertRaises(ValueError):parse({**self.body,**changes})

    def test_untrusted_values(self):
        for changes in ({'owner_id':self.a},{'revision':True},{'revision':-1},
                        {'data_mode':'anything'},{'execution_account_id':'not uuid'},
                        {'live_orders_enabled':True}):
            with self.assertRaises(ValueError):parse({**self.body,**changes})

    def test_default_and_same_execution_allowed(self):
        self.assertEqual(public(None)['revision'],0)
        self.assertIsNone(public(None)['execution_account_id'])
        self.assertEqual(public(parse({**self.body,'execution_account_id':self.a}))['execution_account_id'],self.a)

    def test_temporary_override_keeps_saved_route(self):
        saved=parse({**self.body,"revision":1})
        override={"data_account_id":self.b,"backup_account_id":self.a,"execution_account_id":self.c}
        actual=resolve_probe_route(saved,1,override)
        self.assertEqual(public(actual)["data_account_id"],self.b)
        self.assertEqual(public(saved)["data_account_id"],self.a)
        self.assertEqual(public(actual)["execution_account_id"],self.c)
        for invalid in ({**override,"owner_id":self.a},{**override,"backup_account_id":self.b},
                        {**override,"execution_account_id":None}):
            with self.assertRaises(ValueError):resolve_probe_route(saved,1,invalid)
        with self.assertRaisesRegex(ValueError,"stale_or_missing"):resolve_probe_route(saved,2,override)


    def test_route_override_is_complete_and_does_not_mutate_saved_selection(self):
        saved=parse(dict(self.body,revision=3))
        no_backup=dict(data_account_id=self.b,backup_account_id=None,execution_account_id=self.a)
        chosen=resolve_probe_route(saved,3,no_backup)
        self.assertIsNone(chosen["backup_account_id"])
        self.assertEqual(str(chosen["execution_account_id"]),self.a)
        self.assertEqual(str(saved["execution_account_id"]),self.c)
        for field in no_backup:
            incomplete={k:v for k,v in no_backup.items() if k!=field}
            with self.assertRaises(ValueError):resolve_probe_route(saved,3,incomplete)
        with self.assertRaises(ValueError):resolve_probe_route(None,3,no_backup)
        self.assertFalse(public(chosen)["routing_active"])
        self.assertFalse(public(chosen)["live_orders_enabled"])

    def test_central_route_never_implicitly_selects_a_personal_data_account(self):
        central=parse(dict(self.body,data_mode="central_groww",data_account_id=None,revision=5))
        result=public(resolve_probe_route(central,5))
        self.assertIsNone(result["data_account_id"])
        self.assertEqual(result["backup_account_id"],self.b)
        self.assertEqual(result["execution_account_id"],self.c)
        self.assertFalse(result["central_feed_enabled"])
        self.assertFalse(result["live_orders_enabled"])

    def test_explicit_account_route_never_substitutes_provider(self):
        from uuid import UUID
        from gb_backend.brokers.common.broker_router import resolve_account_route
        owner=uuid4()
        saved=parse(dict(self.body,revision=2))
        rows=[dict(owner_id=owner,account_id=UUID(key),provider=provider)
              for key,provider in ((self.a,"groww"),(self.b,"upstox"),(self.c,"kotak"))]
        primary=resolve_account_route(owner,saved,2,rows)
        backup=resolve_account_route(owner,saved,2,rows,source_role="backup")
        self.assertEqual(primary["selected_data_account_id"],self.a)
        self.assertEqual(backup["selected_data_account_id"],self.b)
        self.assertEqual(backup["execution_account_id"],self.c)
        self.assertEqual(backup["providers"]["execution_account_id"],"kotak")
        self.assertFalse(backup["execution_eligible"])
        self.assertFalse(backup["routing_active"])
        for invalid in (rows[1:],rows+[rows[0]], [dict(rows[0],owner_id=uuid4()),*rows[1:]]):
            with self.assertRaises(ValueError):resolve_account_route(owner,saved,2,invalid)
        with self.assertRaises(ValueError):resolve_account_route(owner,saved,3,rows)
        no_backup=resolve_probe_route(saved,2,dict(data_account_id=self.a,backup_account_id=None,execution_account_id=self.c))
        with self.assertRaisesRegex(ValueError,"selected_source_unavailable"):
            resolve_account_route(owner,no_backup,2,rows,source_role="backup")

if __name__ == '__main__':unittest.main()

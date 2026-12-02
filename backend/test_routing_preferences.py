import unittest
from uuid import uuid4
from routing_preferences import parse, public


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

if __name__ == '__main__':unittest.main()

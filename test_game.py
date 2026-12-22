import random
import unittest
from game import connect, play, report, GOODS, START


class GameTest(unittest.TestCase):
    def setUp(self):
        self.db = connect(':memory:')
        self.addCleanup(self.db.close)

    def act(self, action, **args):
        return play(self.db, dict(action=action, **args))

    def state(self, **args):
        return report(self.db, args)

    def test_report_transaction_lifetime(self):
        self.state()
        self.state()
        self.assertFalse(self.db.in_transaction)
        self.act('sell', item=0)
        self.db.execute('BEGIN')
        self.db.execute('DELETE FROM log')
        self.assertEqual(self.state()['totals']['n'], 0)
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(self.state()['totals']['n'], 1)

    def test_buy_sell_and_reset(self):
        self.act('buy', item=0, qty=5)
        self.act('sell', item=0)
        s = self.state()['stores'][0]
        self.assertEqual((s['stock'][0], s['cash'], s['weights'][0]), (9,2925,2))
        self.act('reset')
        self.assertEqual(self.state()['stores'][0]['weights'], [1]*6)
        self.assertEqual(self.state()['totals']['n'], 2)

    def test_failures(self):
        with self.assertRaises(ValueError):
            self.act('buy', item=1, qty=999)
        for _ in range(5):
            self.act('sell', item=1)
        with self.assertRaises(ValueError):
            self.act('sell', item=1)
        self.assertEqual(self.state()['totals']['n'],5)

    def test_rule(self):
        self.act('rule', auto=True, low=4, batch=999)
        self.act('sell', item=0)
        self.assertEqual(self.state()['rows'][0]['kind'], 'Нет средств')
        self.act('rule', auto=True, low=4, batch=5)
        self.act('sell', item=0)
        r = self.state(q='хлеб', kind='Автозаказ')['rows']
        self.assertEqual((len(r), r[0]['stock'], r[0]['delta']), (1,8,-125))

    def test_network(self):
        random.seed(17)
        self.act('rule', auto=True, low=2, batch=6)
        self.act('expand')
        self.act('days', days=7)
        self.act('expand')
        self.act('rule', store=1, auto=True, low=2, batch=6)
        self.act('days', days=30)
        self.act('withdraw', store=1, qty=100)
        self.assertEqual(self.state()['wallet'],100)
        transfers = 0
        for idx in range(2):
            data = self.state(store=idx)
            s, a = data['stores'][idx], data['totals']
            self.assertGreater(a['n'], 1000)
            self.assertEqual(len(data['rows']),25)
            self.assertEqual(s['cash'], (0 if idx else START)+a['net'])
            self.assertEqual(a['net'], a['revenue']-a['costs']-a['taken']+a['transfers'])
            transfers += a['transfers']
            for i, (name, *_) in enumerate(GOODS):
                qty = self.db.execute('SELECT sum(qty) FROM log WHERE store=? AND item=?',
                                      (idx,name)).fetchone()[0]
                self.assertEqual(s['stock'][i], qty+(0 if idx else 5))
        self.assertEqual(transfers,0)

    def test_return_cash(self):
        self.act('withdraw', qty=3000)
        with self.assertRaises(ValueError):
            self.act('deposit', qty=3001)
        self.act('deposit', qty=2750)
        data = self.state()
        self.assertEqual(data['wallet'], 250)
        self.assertEqual(data['stores'][0]['cash'], 2750)
        a = data['totals']
        self.assertEqual((a['deposited'], a['taken'], a['net']), (2750,3000,-250))
        self.assertEqual((a['revenue'], a['costs']), (0,0))
        self.act('undo')
        self.assertEqual(self.state()['wallet'], 3000)

    def test_undo_batch_and_expansion(self):
        self.act('rule', auto=True, low=2, batch=5)
        self.act('expand')
        self.act('days', days=10)
        before = self.state()
        self.act('expand')
        self.act('undo', store=1)
        self.assertEqual(self.state()['stores'], before['stores'])
        self.act('days', days=30)
        with self.assertRaises(ValueError):
            self.act('undo', revision=before['revision'])
        self.act('undo')
        after = self.state()
        for key in ('stores','totals','rows','day','wallet','level'):
            self.assertEqual(before[key], after[key])
        with self.assertRaises(ValueError):
            self.act('undo')

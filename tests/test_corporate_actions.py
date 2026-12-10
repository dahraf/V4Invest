import sqlite3
import unittest
from v4invest.corporate_actions import actions, adjusted_history, import_actions, initialize_actions
from v4invest.prices import import_prices, initialize_prices

URL = 'https://example.org/synthetic-actions'
T = '2026-02-01T16:00:00+03:30'


def day(d, close):
    return {'instrument_id': '1', 'trade_date': d, 'currency': 'IRR', 'adjustment': 'unadjusted', 'close': close}


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_prices(self.db)
        initialize_actions(self.db)
        import_prices(self.db, 'px', URL, T, [day('2026-01-03', '1000'), day('2026-01-04', '1000'),
                                              day('2026-01-10', '900'), day('2026-01-11', '600')])

    def tearDown(self):
        self.db.close()

    def add(self, rows, time=T, source='ca'):
        return import_actions(self.db, source, URL, time, rows)

    def adjusted(self, **kw):
        return adjusted_history(self.db, 'px', 'ca', '1', **kw)

    def test_dividend_and_bonus_back_adjust(self):
        self.add([{'instrument_id': '1', 'ex_date': '2026-01-10', 'kind': 'cash_dividend', 'dps': '100', 'currency': 'IRR'},
                  {'instrument_id': '1', 'ex_date': '2026-01-11', 'kind': 'bonus_issue', 'ratio': '0.5'}])
        result = self.adjusted()
        self.assertEqual(result['status'], 'ok')
        closes = {r['trade_date']: r['adjusted_close'] for r in result['rows']}
        # before both events: 1000 * (1000-100)/1000 * 1/1.5 = 600
        self.assertEqual(closes, {'2026-01-03': '600', '2026-01-04': '600', '2026-01-10': '600', '2026-01-11': '600'})
        price_only = {r['trade_date']: r['adjusted_close'] for r in self.adjusted(include_dividends=False)['rows']}
        self.assertEqual(price_only['2026-01-04'], '666.6667')

    def test_rights_issue_uses_theoretical_ex_rights_price(self):
        self.add([{'instrument_id': '1', 'ex_date': '2026-01-10', 'kind': 'rights_issue', 'ratio': '1',
                   'subscription_price': '1000', 'currency': 'IRR'}])
        rows = self.adjusted()['rows']
        # TERP = (1000 + 1*1000) / 2 = 1000 → factor 1 when price equals subscription price
        self.assertEqual(rows[0]['factor'], '1')

    def test_unresolved_event_blocks_silent_adjustment(self):
        self.add([{'instrument_id': '1', 'ex_date': '2026-01-01', 'kind': 'cash_dividend', 'dps': '50', 'currency': 'IRR'}])
        result = self.adjusted()
        self.assertEqual(result['status'], 'unresolved')
        self.assertEqual(result['problems'][0]['problem'], 'no close before ex_date')
        self.add([{'instrument_id': '1', 'ex_date': '2026-01-10', 'kind': 'cash_dividend', 'dps': '5000', 'currency': 'IRR'}],
                 source='ca2')
        bad = adjusted_history(self.db, 'px', 'ca2', '1')
        self.assertEqual(bad['status'], 'unresolved')
        self.assertEqual([r['trade_date'] for r in bad['rows']], ['2026-01-10', '2026-01-11'])

    def test_conflicting_versions_flagged(self):
        self.add([{'instrument_id': '1', 'ex_date': '2026-01-10', 'kind': 'bonus_issue', 'ratio': '0.5'}])
        import_actions(self.db, 'ca', URL + '?b', T, [{'instrument_id': '1', 'ex_date': '2026-01-10',
                                                       'kind': 'bonus_issue', 'ratio': '1'}])
        self.assertTrue(all(a['conflict'] for a in actions(self.db, 'ca', '1')))
        self.assertEqual(self.adjusted()['status'], 'unresolved')

    def test_validation(self):
        for bad in ({'kind': 'merger'}, {'kind': 'cash_dividend', 'dps': '10'},
                    {'kind': 'cash_dividend', 'dps': 10.5, 'currency': 'IRR'},
                    {'kind': 'bonus_issue', 'ratio': '0'}, {'kind': 'bonus_issue'},
                    {'kind': 'split', 'ratio': '2', 'dps': '1'}, {'kind': 'split', 'ratio': '2', 'ex_date': '1404/10/20'}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.add([{'instrument_id': '1', 'ex_date': '2026-01-10', **bad}])

    def test_split(self):
        self.add([{'instrument_id': '1', 'ex_date': '2026-01-11', 'kind': 'split', 'ratio': '2'}])
        rows = {r['trade_date']: r['adjusted_close'] for r in self.adjusted()['rows']}
        self.assertEqual((rows['2026-01-10'], rows['2026-01-11']), ('450', '600'))


if __name__ == '__main__':
    unittest.main()

import sqlite3
import unittest
from v4invest.prices import initialize_prices, import_prices, price_history, freshness

URL = 'https://example.org/synthetic-prices'
T1 = '2026-01-04T16:00:00+03:30'
T2 = '2026-01-05T16:00:00+03:30'
DAY = {'instrument_id': '00123', 'trade_date': '2026-01-04', 'currency': 'IRR',
       'adjustment': 'unadjusted', 'open': '10000', 'high': '10500', 'low': '9800',
       'close': '10200', 'last': 10250, 'volume': '1500000', 'trade_count': 320,
       'value': '15300000000'}


class PriceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_prices(self.db)

    def tearDown(self):
        self.db.close()

    def ingest(self, rows, time=T1):
        return import_prices(self.db, 'synthetic', URL, time, rows)

    def history(self, **kw):
        return price_history(self.db, 'synthetic', '00123', **kw)

    def test_exact_decimals_and_provenance(self):
        self.ingest([{**DAY, 'close': '10200.50', 'high': '10500.0'}])
        row = self.history()[0]
        self.assertEqual((row['close'], row['high'], row['last']), ('10200.5', '10500', '10250'))
        self.assertEqual(row['currency'], 'IRR')
        self.assertEqual(row['source_url'], URL)
        self.assertEqual(row['observed_at'], '2026-01-04T12:30:00+00:00')
        self.assertFalse(row['conflict'] or row['revised'])

    def test_missing_is_not_zero(self):
        self.ingest([{**DAY, 'open': None, 'volume': None}])
        row = self.history()[0]
        self.assertIsNone(row['open'])
        self.assertIsNone(row['volume'])
        with self.assertRaises(ValueError):
            self.ingest([{**DAY, 'open': '0'}])
        with self.assertRaises(ValueError):
            self.ingest([{**DAY, 'close': None}])

    def test_rejects_inexact_or_invalid_values(self):
        for bad in ({'close': 10200.5}, {'close': '-1'}, {'close': 'NaN'}, {'close': True},
                    {'volume': '1.5'}, {'currency': None}, {'currency': 'IRT'},
                    {'adjustment': 'both'}, {'trade_date': '1404/10/14'}, {'trade_date': '2026-01-06'},
                    {'low': '10600'}, {'close': '11000'}, {'surprise': 1}, {'instrument_id': ' 00123'}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.ingest([{**DAY, **bad}])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0], 0)

    def test_batch_is_atomic_and_rejects_internal_conflicts(self):
        with self.assertRaises(ValueError):
            self.ingest([DAY, {**DAY, 'close': '10300'}])
        with self.assertRaises(ValueError):
            self.ingest([DAY, {**DAY, 'trade_date': 'bad'}])
        self.assertEqual(self.history(), [])

    def test_repeat_is_idempotent(self):
        first = self.ingest([DAY])
        self.assertEqual(self.ingest([DAY]), first)
        self.assertEqual(len(self.history()), 1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM price_observations').fetchone()[0], 1)

    def test_revision_history_and_as_of(self):
        self.ingest([DAY])
        self.ingest([{**DAY, 'close': '10300'}], T2)
        self.assertEqual(self.history()[0]['close'], '10300')
        self.assertTrue(self.history()[0]['revised'])
        before = self.history(as_of=T1)[0]
        self.assertEqual(before['close'], '10200')
        self.assertFalse(before['revised'])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM price_observations').fetchone()[0], 2)

    def test_same_time_conflict_is_visible(self):
        self.ingest([DAY])
        import_prices(self.db, 'synthetic', URL + '?b', T1, [{**DAY, 'close': '10300'}])
        rows = self.history()
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r['conflict'] for r in rows))
        self.assertEqual(freshness(self.db, 'synthetic', '00123', now=T1, max_age_days=3)['state'], 'conflict')

    def test_adjusted_series_are_separate_and_ranges(self):
        self.ingest([DAY, {**DAY, 'adjustment': 'adjusted', 'close': '5100', 'open': '5000',
                           'high': '5250', 'low': '4900', 'last': '5125'},
                     {**DAY, 'trade_date': '2026-01-03', 'close': '9900', 'last': '9900'}])
        self.assertEqual([r['trade_date'] for r in self.history()], ['2026-01-03', '2026-01-04'])
        self.assertEqual(self.history(adjustment='adjusted')[0]['close'], '5100')
        self.assertEqual(len(self.history(start='2026-01-04', end='2026-01-04')), 1)

    def test_freshness_states(self):
        args = dict(max_age_days=3)
        self.assertEqual(freshness(self.db, 'synthetic', '00123', now=T1, **args)['state'], 'unknown')
        self.ingest([DAY])
        self.assertEqual(freshness(self.db, 'synthetic', '00123', now=T2, **args)['state'], 'fresh')
        stale = freshness(self.db, 'synthetic', '00123', now='2026-01-20T10:00:00+03:30', **args)
        self.assertEqual((stale['state'], stale['age_days']), ('stale', 16))
        early = freshness(self.db, 'synthetic', '00123', now='2026-01-04T10:00:00+03:30', **args)
        self.assertEqual(early['state'], 'unknown')

    def test_requires_timezone_and_https(self):
        with self.assertRaises(ValueError):
            import_prices(self.db, 'synthetic', URL, '2026-01-04T16:00:00', [DAY])
        with self.assertRaises(ValueError):
            import_prices(self.db, 'synthetic', 'http://example.org/x', T1, [DAY])


if __name__ == '__main__':
    unittest.main()

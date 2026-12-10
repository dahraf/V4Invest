import sqlite3
import unittest
from datetime import date
from v4invest.market_calendar import (gregorian_to_jalali, import_closures, initialize_calendar,
                                      is_trading_day, jalali_to_gregorian, parse_day, trading_days_after)
from v4invest.prices import freshness, import_prices, initialize_prices

URL = 'https://example.org/synthetic-calendar'
T = '2026-01-01T09:00:00+03:30'


class JalaliTests(unittest.TestCase):
    def test_known_dates(self):
        self.assertEqual(jalali_to_gregorian(1404, 1, 1), date(2025, 3, 21))
        self.assertEqual(jalali_to_gregorian(1405, 1, 1), date(2026, 3, 21))
        self.assertEqual(gregorian_to_jalali(date(2026, 12, 10)), (1405, 9, 19))
        self.assertEqual(gregorian_to_jalali(date(2025, 3, 20)), (1403, 12, 30))

    def test_leap_years_and_invalid_days(self):
        self.assertEqual(jalali_to_gregorian(1403, 12, 30), date(2025, 3, 20))
        for bad in ((1404, 12, 30), (1404, 7, 31), (1404, 13, 1), (1404, 0, 1)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                jalali_to_gregorian(*bad)

    def test_round_trip_over_decades(self):
        day = date(1990, 1, 1)
        while day < date(2040, 1, 1):
            self.assertEqual(jalali_to_gregorian(*gregorian_to_jalali(day)), day)
            day = date.fromordinal(day.toordinal() + 7)

    def test_parse_day_accepts_persian_digits(self):
        self.assertEqual(parse_day('۱۴۰۴/۰۱/۰۱'), date(2025, 3, 21))
        self.assertEqual(parse_day('2025-03-21'), date(2025, 3, 21))
        with self.assertRaises(ValueError):
            parse_day('1404/1')


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_calendar(self.db)

    def tearDown(self):
        self.db.close()

    def cover(self, closures, start='2026-01-03', end='2026-01-14'):
        return import_closures(self.db, 'tehran', URL, T, start, end, closures)

    def test_weekend_known_without_import_and_unknown_weekday(self):
        self.assertFalse(is_trading_day(self.db, 'tehran', date(2026, 1, 1)))   # Thursday
        self.assertFalse(is_trading_day(self.db, 'tehran', date(2026, 1, 2)))   # Friday
        self.assertIsNone(is_trading_day(self.db, 'tehran', date(2026, 1, 3)))  # Saturday, no coverage

    def test_imported_closures_and_coverage(self):
        self.cover([{'day': '2026-01-05', 'kind': 'holiday', 'reason': 'synthetic holiday'},
                    {'day': '1404/10/17', 'kind': 'closure', 'reason': 'synthetic halt'}])
        self.assertTrue(is_trading_day(self.db, 'tehran', date(2026, 1, 3)))
        self.assertFalse(is_trading_day(self.db, 'tehran', date(2026, 1, 5)))
        self.assertFalse(is_trading_day(self.db, 'tehran', date(2026, 1, 7)))
        # Sat 3 → Wed 14: trading days after the 3rd are 4, 6, 10, 11, 12, 13, 14
        self.assertEqual(trading_days_after(self.db, 'tehran', date(2026, 1, 3), date(2026, 1, 14)), 7)
        self.assertIsNone(trading_days_after(self.db, 'tehran', date(2026, 1, 3), date(2026, 1, 17)))

    def test_rejects_bad_imports(self):
        for closures in ([{'day': '2026-02-01', 'kind': 'holiday', 'reason': 'x'}],
                         [{'day': '2026-01-05', 'kind': 'party', 'reason': 'x'}],
                         [{'day': '2026-01-05', 'kind': 'holiday', 'reason': ' '}],
                         [{'day': '2026-01-05', 'kind': 'holiday', 'reason': 'x', 'extra': 1}]):
            with self.subTest(closures=closures), self.assertRaises(ValueError):
                self.cover(closures)
        with self.assertRaises(ValueError):
            self.cover([], start='2026-01-14', end='2026-01-03')
        with self.assertRaises(ValueError):
            import_closures(self.db, 'nyse', URL, T, '2026-01-03', '2026-01-14', [])
        self.assertIsNone(is_trading_day(self.db, 'tehran', date(2026, 1, 3)))

    def test_freshness_counts_trading_days_when_covered(self):
        initialize_prices(self.db)
        import_prices(self.db, 'synthetic', URL, '2026-01-07T16:00:00+03:30',
                      [{'instrument_id': '1', 'trade_date': '2026-01-07', 'currency': 'IRR',
                        'adjustment': 'unadjusted', 'close': '100'}])
        self.cover([{'day': '2026-01-10', 'kind': 'holiday', 'reason': 'synthetic'}])
        now = '2026-01-11T10:00:00+03:30'  # Thu, Fri, Sat-holiday pass: 1 trading day (Sun 11th)
        result = freshness(self.db, 'synthetic', '1', now=now, max_age_days=1, market='tehran')
        self.assertEqual((result['state'], result['age_days'], result['basis']), ('fresh', 1, 'trading_days'))
        plain = freshness(self.db, 'synthetic', '1', now=now, max_age_days=1)
        self.assertEqual((plain['state'], plain['age_days'], plain['basis']), ('stale', 4, 'calendar_days'))
        uncovered = freshness(self.db, 'synthetic', '1', now='2026-01-20T10:00:00+03:30',
                              max_age_days=1, market='tehran')
        self.assertEqual(uncovered['basis'], 'calendar_days')


if __name__ == '__main__':
    unittest.main()

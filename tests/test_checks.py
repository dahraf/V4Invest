import unittest
from datetime import date, timedelta
from decimal import Decimal

from v4invest import checks
from v4invest.prices import YEAR_SESSIONS, year_range


def history(days, close=100, last=date(2026, 12, 30)):
    return [{'trade_date': (last - timedelta(days=n)).isoformat(), 'close': str(close)} for n in reversed(range(days))]


class YearRangeTest(unittest.TestCase):
    def test_needs_most_of_a_year(self):
        self.assertIsNone(year_range([]))
        self.assertIsNone(year_range(history(300)))
        self.assertIsNone(year_range(history(400)[::5]))  # reaches back, but too few sessions
        rows = history(400)[::2]
        self.assertGreaterEqual(len(rows), YEAR_SESSIONS)
        rows[-5].update(high='140', low='90')
        self.assertEqual(year_range(rows), (Decimal(90), Decimal(140)))

    def test_older_than_a_year_does_not_count(self):
        rows = history(400)
        rows[0]['close'] = '900'
        self.assertEqual(year_range(rows), (Decimal(100), Decimal(100)))


class ChecksTest(unittest.TestCase):
    ROW = {'price': '3470', 'pe': 16.7, 'eps': 207.8, 'low_1y': '900', 'high_1y': '3470', 'composite': 48}

    def test_consistent_row(self):
        self.assertEqual(checks.row_errors(self.ROW), [])
        self.assertEqual(checks.row_errors({'price': '10', 'pe': None, 'eps': -4.0}), [])
        self.assertEqual(checks.row_errors({'price': '1500', 'pe': 60000.0, 'eps': 0.03}), [])  # rounding of a tiny EPS

    def test_contradictions(self):
        for change in ({'eps': 247.2}, {'eps': None}, {'high_1y': '3418'}, {'composite': 101}):
            self.assertEqual(len(checks.row_errors({**self.ROW, **change})), 1, change)

    def test_expired_option_and_jump(self):
        self.assertEqual(len(checks.dossier_errors({'options': [{'l18': 'a', 'day_remain': 0}, {'l18': 'b', 'day_remain': 3}]})), 1)
        chart = [{'d': '1', 'c': '100'}, {'d': '2', 'c': '105'}, {'d': '3', 'c': '20'}]
        self.assertEqual(checks.jumps(chart), ['2 to 3: x0.19'])


if __name__ == '__main__':
    unittest.main()

import math
import sqlite3
import unittest
from datetime import date, timedelta
from v4invest.catalog import import_catalog
from v4invest.dossier import build, initialize_all
from v4invest.flows import import_flows
from v4invest.fundamentals import import_facts
from v4invest.market import overview
from v4invest.prices import import_prices
from v4invest.quotes import import_quotes, initialize_quotes
from v4invest.scoring import score

URL = 'https://example.org/synthetic-universe'
OBS = '2026-12-01T18:00:00+03:30'
AS_OF = '2026-12-02T08:00:00+03:30'


def trading_days(n, end=date(2026, 12, 1)):
    days, day = [], end
    while len(days) < n:
        if day.weekday() not in (3, 4):  # Thursday, Friday closed
            days.append(day)
        day -= timedelta(days=1)
    return list(reversed(days))


def series(instrument, drift, noise, value, n=250):
    rows = []
    for i, day in enumerate(trading_days(n)):
        close = round(10000 * math.exp(drift * i + noise * math.sin(i * 1.7)))
        rows.append({'instrument_id': instrument, 'trade_date': day.isoformat(), 'currency': 'IRR',
                     'adjustment': 'unadjusted', 'close': str(close), 'value': str(value)})
    return rows


def facts(instrument, eps, net, equity, revenue, ocf, published='2026-05-01T10:00:00+03:30'):
    base = {'instrument_id': instrument, 'period_end': '2026-03-20', 'period_months': 12,
            'scope': 'consolidated', 'audited': True, 'published_at': published, 'currency': 'IRR'}
    rows = [dict(base, metric='eps', value=str(eps), unit='IRR'),
            dict(base, metric='net_income', value=str(net), unit='IRR_million'),
            dict(base, metric='total_equity', value=str(equity), unit='IRR_million'),
            dict(base, metric='revenue', value=str(revenue), unit='IRR_million'),
            dict(base, metric='operating_cash_flow', value=str(ocf), unit='IRR_million'),
            dict(base, metric='shares_outstanding', value='1000000', unit='shares', currency=None)]
    return rows


def flows(instrument, buy_count, sell_count, buy_value, sell_value):
    return [{'instrument_id': instrument, 'trade_date': d.isoformat(), 'currency': 'IRR',
             'individual_buy_value': str(buy_value), 'individual_sell_value': str(sell_value),
             'individual_buy_count': buy_count, 'individual_sell_count': sell_count}
            for d in trading_days(20)]


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_all(self.db)
        import_catalog(self.db, 'px', URL, OBS, [
            {'instrument_id': 'up', 'symbol': 'رشدی', 'name': 'شرکت نمونه رشد'},
            {'instrument_id': 'down', 'symbol': 'افتی', 'name': 'شرکت نمونه افت'},
            {'instrument_id': 'thin', 'symbol': 'کمی', 'name': 'شرکت نمونه کم‌داده'}])
        prices = series('up', 0.003, 0.01, 5e10) + series('down', -0.003, 0.05, 3e9) + series('thin', 0, 0, 1e8, n=10)
        for i, drift in enumerate((0.001, -0.001, 0.0005, 0.0)):
            prices += series(f'mid{i}', drift, 0.02 + i / 100, 1e10)
        import_prices(self.db, 'px', URL, OBS, prices)
        import_facts(self.db, 'codal', URL, OBS,
                     facts('up', 4000, 4000, 15000, 20000, 5000) + facts('down', -500, -500, 30000, 20000, -100)
                     + [r for i in range(4) for r in facts(f'mid{i}', 800 + 200 * i, 800, 20000, 20000, 900)])
        import_flows(self.db, 'tsetmc', URL, OBS, flows('up', 100, 300, 3e10, 2e10) + flows('down', 300, 100, 1e9, 2e9)
                     + [r for i in range(4) for r in flows(f'mid{i}', 200, 200, 5e9, 5e9)])

    def tearDown(self):
        self.db.close()

    def test_strong_and_weak_instruments(self):
        up = score(self.db, 'px', 'up', as_of=AS_OF)
        down = score(self.db, 'px', 'down', as_of=AS_OF)
        self.assertEqual(up['stance'], 'buy_candidate', up)
        self.assertEqual(down['stance'], 'sell_candidate', down)
        self.assertGreater(up['composite'], down['composite'])
        self.assertIn('loss-making on trailing earnings', down['reasons'])
        self.assertTrue(up['metrics']['return_60d']['method'].startswith('percentile among'))
        self.assertIn('not investment advice', up['disclaimer'])

    def test_a_capital_increase_neither_fakes_a_loss_nor_a_low_pe(self):
        # Earned 800 million rial; the trailing EPS went negative only because the share count changed.
        rows = facts('mid0', -400, 800, 20000, 20000, 900, published='2026-06-01T10:00:00+03:30')
        import_facts(self.db, 'codal', URL, OBS, rows)
        initialize_quotes(self.db)
        import_quotes(self.db, 'px', URL, OBS, [{'instrument_id': 'mid0', 'trade_date': '2026-12-01',
                                                 'shares': '2000000', 'reported_eps': '800'}])
        self.assertNotIn('loss-making on trailing earnings', score(self.db, 'px', 'mid0', as_of=AS_OF)['reasons'])
        row = next(r for r in overview(self.db, 'px', as_of=AS_OF)['rows'] if r['instrument_id'] == 'mid0')
        self.assertAlmostEqual(row['pe'], float(row['price']) * 2000000 / 800e6, places=1)

    def test_insufficient_data_gives_no_stance(self):
        thin = score(self.db, 'px', 'thin', as_of=AS_OF)
        self.assertEqual(thin['stance'], 'insufficient_data')
        self.assertEqual(thin['dimensions']['momentum']['coverage'], 0)  # only the 5-day stand-in

    def test_point_in_time_hides_unpublished_facts(self):
        import_prices(self.db, 'px', URL, OBS, series('late', 0.001, 0.01, 1e10))
        import_facts(self.db, 'codal', URL, '2026-12-10T12:00:00+03:30',
                     facts('late', 900, 900, 20000, 20000, 900, published='2026-12-05T10:00:00+03:30'))
        early = score(self.db, 'px', 'late', as_of=AS_OF)
        self.assertIsNone(early['dimensions']['valuation']['score'])
        self.assertNotIn('earnings_yield', early['metrics'])
        later = score(self.db, 'px', 'late', as_of='2026-12-06T10:00:00+03:30')
        self.assertIn('earnings_yield', later['metrics'])

    def test_recorded_runs_are_versioned(self):
        score(self.db, 'px', 'up', as_of=AS_OF, record=True)
        score(self.db, 'px', 'up', as_of=AS_OF, record=True)
        self.assertEqual(self.db.execute('SELECT COUNT(*), MIN(model_version) FROM score_runs').fetchone(),
                         (1, 'v4score-0.3'))

    def test_profiles_and_unknown_instrument(self):
        for profile in ('value', 'momentum'):
            self.assertEqual(score(self.db, 'px', 'up', profile=profile, as_of=AS_OF)['stance'], 'buy_candidate')
        with self.assertRaises(ValueError):
            score(self.db, 'px', 'nope', as_of=AS_OF)
        with self.assertRaises(ValueError):
            score(self.db, 'px', 'up', profile='yolo', as_of=AS_OF)

    def test_dossier_collects_everything_and_lists_gaps(self):
        result = build(self.db, 'رشدی', price_source='px', as_of=AS_OF)
        self.assertTrue(result['found'])
        self.assertEqual(result['instrument_id'], 'up')
        self.assertEqual(result['score']['stance'], 'buy_candidate')
        self.assertEqual(result['fundamentals']['eps']['value'], '4000')
        self.assertIsNotNone(result['flows'])
        self.assertIn('corporate-action source', result['missing'])
        self.assertIn('dps', ' '.join(result['missing']))
        self.assertLess(result['completeness'], 1)
        self.assertFalse(build(self.db, 'zzzz', price_source='px')['found'])


if __name__ == '__main__':
    unittest.main()

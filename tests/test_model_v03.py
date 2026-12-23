"""Closed-day detection, corporate actions, share-only scoring and the track record."""
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from tests.test_scoring import AS_OF, OBS, URL, series
from v4invest import brsapi, track
from v4invest.brsapi_history import _write, candidates
from v4invest.catalog import fund_kind, import_catalog
from v4invest.dossier import initialize_all
from v4invest.fundamentals import import_facts
from v4invest.prices import action_factor, best_history, import_prices
from v4invest.scoring import score_all


def row(code, pc, py, tvol=100, tno=5, **more):
    return {'id': str(code), 'l18': f'نماد{code}', 'l30': f'شرکت {code}', 'isin': f'IRO1T{code:03d}0001', 'cs': 'گروه', 'pf': pc,
            'pmax': pc, 'pmin': pc, 'pl': pc, 'pc': pc, 'py': py, 'tvol': tvol, 'tval': pc * tvol, 'tno': tno, **more}


def day(store, when, rows):
    stamp = datetime(when.year, when.month, when.day, 14, tzinfo=timezone.utc).isoformat()
    _write(store / f'{when.isoformat()}.json.gz', {'trade_date': when.isoformat(), 'observed_at': stamp, 'payload': rows})


class ClosedDayTests(unittest.TestCase):
    def test_repeated_day_is_not_a_trading_day(self):
        first = [row(i, 1000 + i, 1000, tvol=i) for i in range(1, 11)]
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            day(store, date(2026, 12, 21), first)
            day(store, date(2026, 12, 22), [*first[:9], row(10, 1005, 1010, tvol=77)])  # one symbol was revised
            day(store, date(2026, 12, 26), [row(i, 1010 + i, 1000 + i, tvol=i + 50) for i in range(1, 11)])
            self.assertEqual([d['trade_date'] for _, d in brsapi.stored_days(store)], ['2026-12-21', '2026-12-26'])
        self.assertTrue(brsapi.repeats(first, [row(1, 5, 5, tno=0)]))  # nobody traded


class CorporateActionTests(unittest.TestCase):
    def test_action_factor(self):
        self.assertAlmostEqual(action_factor(500, 1000), 0.5)
        self.assertIsNone(action_factor(999, 1000))   # a revised close, not an action
        self.assertIsNone(action_factor(1, 1000))     # placeholder price of a secondary board
        self.assertIsNone(action_factor(None, 1000))

    def test_history_is_continuous_over_a_capital_increase(self):
        db = sqlite3.connect(':memory:')
        initialize_all(db)
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            day(store, date(2026, 12, 19), [row(1, 1000, 990)])
            day(store, date(2026, 12, 20), [row(1, 510, 500, tvol=300)])
            brsapi.build(store, db)
        iid = db.execute('SELECT DISTINCT instrument_id FROM price_observations').fetchone()[0]
        history = best_history(db, brsapi.SOURCE_ID, iid)
        rows = history if isinstance(history, list) else history[0]
        closes = [float(r['close']) for r in sorted(rows, key=lambda r: r['trade_date'])]
        self.assertAlmostEqual(closes[-1] / closes[0], 1.02, places=2)


class PriorityTests(unittest.TestCase):
    def test_fund_kinds(self):
        self.assertEqual(fund_kind('صندوق س. اهرمی مفید'), 'leveraged')
        self.assertEqual(fund_kind('صندوق طلای عیار مفید'), 'commodity')

    def test_shares_by_market_value_come_first(self):
        rows = [row(1, 10, 10, mv=5), row(2, 10, 10, mv=50),
                {**row(3, 10, 10, tvol=10**9), 'isin': 'IRT1FUND0001', 'l30': 'صندوق طلای نمونه'}]
        self.assertEqual([r['id'] for r in candidates(rows)][:2], ['2', '1'])


class ShareOnlyScoringTests(unittest.TestCase):
    def setUp(self):
        self.db = db = sqlite3.connect(':memory:')
        initialize_all(db)
        names = [(f's{i}', 'IRO1TEST%04d' % i, 'فلزات اساسی') for i in range(9)] + [('hold', 'IRO1HOLD0001', 'سرمایه‌گذاری‌ها'), ('fund', 'IRT1FUND0001', None)]
        import_catalog(db, 'px', URL, OBS, [{'instrument_id': i, 'symbol': i, 'name': i, 'isin': isin, **({'sector': s} if s else {}),
                                             'instrument_type': 'fund' if i == 'fund' else 'stock'} for i, isin, s in names])
        import_prices(db, 'px', URL, OBS, [r for n, (i, _, _) in enumerate(names) for r in series(i, 0.0005 * n, 0.01, 10**10)])
        import_facts(db, 'px', URL, OBS, [{'instrument_id': i, 'metric': 'eps', 'value': str(500 + 100 * n), 'unit': 'IRR', 'currency': 'IRR', 'period_end': '2026-03-20',
                                           'period_months': 12, 'scope': 'consolidated', 'audited': True, 'published_at': '2026-05-01T10:00:00+03:30'}
                                          for n, (i, _, _) in enumerate(names)])
        self.scores = score_all(db, 'px', as_of=AS_OF)

    def test_fund_is_not_rated(self):
        self.assertEqual(self.scores['fund']['stance'], 'not_rated')
        self.assertIsNone(self.scores['fund']['composite'])

    def test_holding_company_has_no_earnings_valuation(self):
        self.assertIsNone(self.scores['hold']['dimensions']['valuation']['score'])
        self.assertTrue(any('investment company' in r for r in self.scores['hold']['reasons']))
        self.assertIsNotNone(self.scores['s0']['dimensions']['valuation']['score'])

    def test_preliminary_never_gets_a_direction(self):
        for s in self.scores.values():
            if s.get('preliminary'):
                self.assertNotIn(s['stance'], ('buy_candidate', 'sell_candidate'))


class TrackTests(unittest.TestCase):
    def test_records_once_and_measures_excess_return(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, start = Path(tmp), date(2026, 12, 5)
            for n in range(7):  # share 1 gains 1% a session, share 2 stands still
                close = round(100000 * 1.01 ** n)
                before = round(100000 * 1.01 ** (n - 1)) if n else close
                day(store, start + timedelta(days=n), [row(1, close, before, tvol=100 + n), row(2, 5000, 5000, tvol=200 + n)])
            _write(store / 'scores' / f'{start.isoformat()}.json.gz', {
                'trade_date': start.isoformat(), 'recorded_at': 'x', 'model_version': 'v', 'profile': 'balanced',
                'rows': [{'id': 'tse:1', 'composite': 80, 'stance': 'buy_candidate', 'preliminary': False},
                         {'id': 'tse:2', 'composite': 20, 'stance': 'sell_candidate', 'preliminary': False}]})
            result = track.evaluate(store)
            five = result['horizons'][0]
            self.assertEqual((result['recorded_days'], five['sessions'], five['days']), (1, 5, 1))
            self.assertAlmostEqual(five['groups']['buy_candidate']['excess'], (1.01 ** 5 - 1) / 2, places=3)
            self.assertEqual(five['groups']['sell_candidate']['beat'], 0)
            self.assertEqual(result['horizons'][1]['days'], 0)  # 20 sessions have not passed

            db = sqlite3.connect(':memory:')
            initialize_all(db)
            brsapi.build(store, db)
            newest = store / 'scores' / f'{(start + timedelta(days=6)).isoformat()}.json.gz'
            first = track.record(store, db)
            if first is not None:  # frozen: a second run leaves it alone
                self.assertEqual(first, newest)
                self.assertIsNone(track.record(store, db))


if __name__ == '__main__':
    unittest.main()

import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from v4invest import brsapi, brsapi_history as hist
from v4invest.flows import flow_history, flow_summary
from v4invest.market_calendar import gregorian_to_jalali
from v4invest.prices import best_history
from v4invest.quotes import latest_holders, latest_quote
from v4invest.scoring import score

NOW = datetime(2026, 12, 9, 10, 30, tzinfo=timezone.utc)


def jd(day: date) -> str:
    y, m, d = gregorian_to_jalali(day)
    return f'{y}-{m:02d}-{d:02d}'


def snap(code, symbol, pc, py, tval):
    return {'id': code, 'l18': symbol, 'l30': f'شرکت {symbol}', 'isin': 'IRO1TEST0001', 'cs': 'گروه',
            'pf': pc, 'pmax': pc, 'pmin': pc, 'pl': pc, 'pc': pc, 'py': py, 'tvol': 100, 'tval': tval, 'tno': 5,
            'Buy_I_Volume': 60, 'Buy_N_Volume': 40, 'Sell_I_Volume': 70, 'Sell_N_Volume': 30,
            'Buy_CountI': 6, 'Buy_CountN': 1, 'Sell_CountI': 9, 'Sell_CountN': 1}


def trading_days(n, end):
    days, d = [], end
    while len(days) < n:
        if d.weekday() not in (3, 4):
            days.append(d)
        d -= timedelta(days=1)
    return list(reversed(days))


DAYS = trading_days(130, date(2026, 12, 8))


def fake_service(service, symbol, key):
    if service == 'candles':
        return {'l18': symbol, 'type': '3', 'candle_daily_adjusted': [
            {'date': jd(d), 'open': 1000 + i, 'high': 1010 + i, 'low': 990 + i, 'close': 1000 + i, 'volume': 500}
            for i, d in reversed(list(enumerate(DAYS)))]}
    if service == 'flows':
        return [{'date': jd(d), 'Buy_CountI': 10, 'Buy_CountN': 1, 'Sell_CountI': 8, 'Sell_CountN': 1,
                 'Buy_I_Volume': 300, 'Buy_N_Volume': 200, 'Sell_I_Volume': 250, 'Sell_N_Volume': 250,
                 'Buy_I_Value': 300000, 'Buy_N_Value': 200000, 'Sell_I_Value': 250000, 'Sell_N_Value': 250000}
                for d in DAYS]
    if service == 'symbol':
        return {'l18': symbol, 'l30': f'شرکت {symbol}', 'l30_en': 'Test Co', 'isin': 'IRO1TEST0001',
                'm_board': 'بازار اول', 'cs': 'گروه', 'cs_sub': 'زیرگروه', 'date_update': jd(DAYS[-1]),
                'eps': 150, 'pe': 7.1, 'g_pe': 9.5, 'ps': 1.2, 'z': 1000000, 'mv': 1100000000,
                'pmin_1y': 900, 'pmax_1y': 1200, 'tvol_avg_1m': 450}
    return [{'id': 1, 'name': 'سهامدار نمونه', 'volume': 300000, 'percent': 30.5, 'change': 0}]


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name)
        brsapi.write_day(self.store, [snap('111', 'الف', 1120, 1118, 9), snap('222', 'ب', 2000, 2000, 50)],
                         '2026-12-08T10:00:00+00:00')
        brsapi.write_day(self.store, [snap('111', 'الف', 1130, 1120, 9), snap('222', 'ب', 1000, 1990, 50)],
                         NOW.isoformat())

    def tearDown(self):
        self.tmp.cleanup()

    def test_stale_adjustment_detects_capital_increase(self):
        days = sorted(self.store.glob('*.json.gz'))
        prev, last = (brsapi._rows(brsapi._read(p)['payload']) for p in days)
        self.assertEqual(hist.stale_adjustment(prev, last), {'222'})

    def test_plan_puts_most_traded_first_and_respects_budget(self):
        tasks = hist.plan(self.store, 5, NOW)
        self.assertEqual(tasks, [('222', 'ب', 'history'), ('222', 'ب', 'info')])
        self.assertEqual(len(hist.plan(self.store, 100, NOW)), 4)

    def test_refresh_load_and_score(self):
        with mock.patch.object(hist, '_get', side_effect=fake_service):
            result = hist.refresh(self.store, 'k', 100, now=NOW, sleep=lambda s: None)
        self.assertEqual((result['history'], result['info'], result['requests']), (2, 2, 8))
        saved = json.dumps(brsapi._read(self.store / 'history' / '111.json.gz'))
        self.assertNotIn('"k"', saved)
        db = sqlite3.connect(':memory:')
        brsapi.build(self.store, db)
        hist.build(self.store, db)
        rows = best_history(db, 'brsapi', 'tse:111')
        self.assertEqual(rows[0]['adjustment'], 'adjusted')
        self.assertEqual(rows[-1]['adjustment'], 'unadjusted')  # today's snapshot continues the series
        self.assertEqual(len(rows), 131)
        summary = flow_summary(flow_history(db, 'tse:111'))
        self.assertEqual(summary['basis'], 'value')
        quote = latest_quote(db, 'tse:111')
        self.assertEqual(quote['group_pe'], '9.5')  # filled from the profile
        self.assertEqual(latest_holders(db, 'tse:111')['holders'][0]['percent'], '30.5')
        scored = score(db, 'brsapi', 'tse:111', as_of='2026-12-09T12:00:00+00:00')
        self.assertIsNotNone(scored['metrics']['return_120d']['value'])
        self.assertTrue(any(n.startswith('source-adjusted prices') for n in scored['reasons']))

    def test_daily_limit_per_service_is_kept_across_runs(self):
        left = {'candles': 1, 'flows': 1, 'symbol': 0, 'holders': 5}
        self.assertEqual(hist.plan(self.store, 100, NOW, left), [('222', 'ب', 'history')])
        with mock.patch.object(hist, 'DAILY_LIMIT', 1), mock.patch.object(hist, '_get', side_effect=fake_service):
            first = hist.refresh(self.store, 'k', 100, now=NOW, sleep=lambda s: None)
            second = hist.refresh(self.store, 'k', 100, now=NOW, sleep=lambda s: None)
        self.assertEqual((first['history'], first['info'], first['requests']), (1, 1, 4))
        self.assertEqual(second['requests'], 0)  # today's quota is already spent
        self.assertEqual(hist.remaining(self.store, NOW, 1), {s: 0 for s in hist.SERVICES})
        tomorrow = NOW + hist.timedelta(days=1)
        self.assertEqual(hist.remaining(self.store, tomorrow, 1), {s: 1 for s in hist.SERVICES})

    def test_failed_request_stops_the_run(self):
        def failing(service, symbol, key):
            raise hist.Stop(f'{service} {symbol}: HTTP 429')
        with mock.patch.object(hist, '_get', side_effect=failing):
            result = hist.refresh(self.store, 'k', 100, now=NOW, sleep=lambda s: None)
        self.assertEqual(result['requests'], 0)
        self.assertIn('429', result['stopped'])
        self.assertEqual(hist.remaining(self.store, NOW, 20)['candles'], 19)  # the failed request counted
        self.assertFalse((self.store / 'history').exists())


if __name__ == '__main__':
    unittest.main()

import gzip
import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from v4invest import brsapi
from v4invest.flows import flow_history, flow_summary
from v4invest.market import coverage, overview
from v4invest.market_calendar import gregorian_to_jalali
from v4invest.prices import price_history
from v4invest.quotes import latest_quote

OBSERVED = '2026-12-09T10:00:00+00:00'  # Wednesday 13:30 Tehran
DAY = date(2026, 12, 9)


def ltd(day: date) -> str:
    y, m, d = gregorian_to_jalali(day)
    return f'{y}-{m}-{d}'


def row(symbol='نمونه۱', **extra):
    base = {'l18': symbol, 'l30': f'شرکت {symbol}', 'm': 'بورس تهران', 'cs': 'گروه نمونه', 'ltd': ltd(DAY),
            'pf': 1000, 'pmax': 1100, 'pmin': 950, 'pl': 1050, 'pc': 1040, 'py': 1000, 'tvol': 5000, 'tval': 5200000,
            'tno': 40, 'mv': 1040000000, 'z': 1000000, 'eps': 120, 'pe': 8.67, 'ff': 25,
            'tmin': 950, 'tmax': 1050, 'bvol': 100,
            'Buy_I_Volume': 3000, 'Buy_N_Volume': 2000, 'Sell_I_Volume': 4000, 'Sell_N_Volume': 1000,
            'Buy_CountI': 30, 'Buy_CountN': 2, 'Sell_CountI': 50, 'Sell_CountN': 1}
    base.update(extra)
    return base


class NormalizeTest(unittest.TestCase):
    def test_rows_split_into_contracts(self):
        out = brsapi.normalize([row()], OBSERVED)
        self.assertEqual(len(out['catalog']), 1)
        price = out['prices'][0]
        self.assertEqual(price['trade_date'], '2026-12-09')
        self.assertEqual((price['open'], price['high'], price['low'], price['close'], price['last']),
                         ('1000', '1100', '950', '1040', '1050'))
        self.assertEqual(price['instrument_id'], 'brs:نمونه۱')
        self.assertEqual(out['flows'][0]['individual_buy_volume'], '3000')
        self.assertEqual(out['quotes'][0]['reported_pe'], '8.67')

    def test_wrapped_response_and_string_numbers(self):
        out = brsapi.normalize({'data': [row(pc='1,040', tvol='5000')]}, OBSERVED)
        self.assertEqual(out['prices'][0]['close'], '1040')

    def test_close_outside_range_keeps_close_drops_range(self):
        out = brsapi.normalize([row(pc=1200)], OBSERVED)
        self.assertEqual(out['prices'][0]['close'], '1200')
        self.assertIsNone(out['prices'][0]['high'])
        self.assertEqual(out['skipped']['range_dropped'], 1)

    def test_missing_close_future_date_and_bad_flows_are_left_out(self):
        out = brsapi.normalize([row('الف', pc=0), row('ب', ltd=ltd(date(2026, 12, 12))),
                                row('ج', Sell_I_Volume=1)], OBSERVED)
        self.assertEqual(out['skipped']['no_close'], 1)
        self.assertEqual(out['skipped']['future_date'], 1)
        self.assertEqual(out['skipped']['flows_unbalanced'], 1)
        self.assertEqual([p['instrument_id'] for p in out['prices']], ['brs:ج'])

    def test_zero_is_missing_not_zero(self):
        out = brsapi.normalize([row(pf=0, mv=0)], OBSERVED)
        self.assertIsNone(out['prices'][0]['open'])
        self.assertIsNone(out['quotes'][0]['market_value'])

    def test_unexpected_shape_is_rejected(self):
        for payload in ([], {'a': [], 'b': []}, 'x'):
            with self.assertRaises(ValueError):
                brsapi.normalize(payload, OBSERVED)


class SnapshotWithoutDateTest(unittest.TestCase):
    """The live response has no `ltd`: the store assigns the market day."""

    def live(self, symbol='نمونه۱', code='111', **extra):
        r = row(symbol, id=code, isin='IRO1NMNH0001', zd1=5, qd1=100, pd1=1040, **extra)
        del r['ltd']
        return r

    def test_code_isin_and_assigned_day(self):
        out = brsapi.normalize([self.live()], OBSERVED, DAY)
        self.assertEqual(out['catalog'][0]['instrument_id'], 'tse:111')
        self.assertEqual(out['catalog'][0]['isin'], 'IRO1NMNH0001')
        self.assertEqual(out['prices'][0]['trade_date'], '2026-12-09')
        self.assertEqual(brsapi.normalize([self.live()], OBSERVED)['skipped']['no_trade_date'], 1)

    def test_untraded_symbol_gets_no_price_row(self):
        out = brsapi.normalize([self.live(tno=0, tvol=0)], OBSERVED, DAY)
        self.assertEqual(out['prices'], [])
        self.assertEqual(out['skipped']['not_traded'], 1)

    def test_intraday_snapshot_is_not_stored(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(brsapi.write_day(Path(tmp), [self.live()], '2026-12-09T08:00:00+00:00'))  # 11:30
            self.assertIsNotNone(brsapi.write_day(Path(tmp), [self.live()], '2026-12-09T09:20:00+00:00'))  # 12:50

    def test_weekend_and_unchanged_snapshot_store_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            friday = '2026-12-11T10:00:00+00:00'
            self.assertIsNone(brsapi.write_day(store, [self.live()], friday))
            path = brsapi.write_day(store, [self.live()], OBSERVED)
            saved = json.loads(gzip.open(path, 'rt', encoding='utf-8').read())
            self.assertEqual(saved['trade_date'], '2026-12-09')
            self.assertNotIn('zd1', saved['payload'][0])
            saturday = '2026-12-12T10:00:00+00:00'
            self.assertIsNone(brsapi.write_day(store, [self.live()], saturday))  # holiday: same numbers
            self.assertIsNotNone(brsapi.write_day(store, [self.live(tno=41, tvol=5100)], saturday))
            db = sqlite3.connect(':memory:')
            self.assertEqual(brsapi.build(store, db)['days'], 2)
            self.assertEqual([r['trade_date'] for r in price_history(db, 'brsapi', 'tse:111')],
                             ['2026-12-09', '2026-12-12'])


    def test_recorded_day(self):
        cases = {'2026-12-09T09:20:00+00:00': '2026-12-09',  # Wednesday 12:50: today
                 '2026-12-09T05:00:00+00:00': None,  # Wednesday 08:30: session about to start
                 '2026-12-09T02:00:00+00:00': '2026-12-08',  # Wednesday 05:30: Tuesday's close
                 '2026-12-12T02:00:00+00:00': '2026-12-09',  # Saturday 05:30: Wednesday's close
                 '2026-12-11T10:00:00+00:00': '2026-12-09'}  # Friday: Wednesday's close
        for observed, expected in cases.items():
            day = brsapi.recorded_day(observed)
            self.assertEqual(day.isoformat() if day else None, expected, observed)

    def test_morning_run_stores_the_last_session(self):
        many = [self.live(f'نماد{i}', code=str(1000 + i)) for i in range(brsapi.MIN_TRADED)]
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            saturday_morning = '2026-12-12T02:00:00+00:00'
            reset = [dict(r, tno=0, tvol=0) for r in many]
            self.assertIsNone(brsapi.write_day(store, reset, saturday_morning))  # already reset
            path = brsapi.write_day(store, many, saturday_morning)
            self.assertEqual(path.name, '2026-12-09.json.gz')
            self.assertIsNone(brsapi.write_day(store, many, '2026-12-12T09:20:00+00:00'))  # unchanged: holiday


class StoreTest(unittest.TestCase):
    def test_store_skips_days_without_trades_and_rebuilds(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / 'brsapi'
            old = [row(ltd=ltd(date(2026, 12, 8)))]
            self.assertIsNone(brsapi.write_day(store, old, OBSERVED))
            first = brsapi.write_day(store, [row(), row('دوم', pc=2000, pf=2000, pl=2000, pmax=2000, pmin=2000)],
                                     '2026-12-08T10:00:00+00:00')
            self.assertIsNone(first)  # observed on the 8th but trades dated the 9th are in the future
            path = brsapi.write_day(store, [row(), row('دوم', pc=2000, pf=2000, pl=2000, pmax=2000, pmin=2000)], OBSERVED)
            self.assertEqual(path.name, '2026-12-09.json.gz')
            with gzip.open(path, 'rt', encoding='utf-8') as handle:
                saved = json.load(handle)
            self.assertNotIn('key', json.dumps(saved))
            brsapi.write_day(store, [row(ltd=ltd(date(2026, 12, 10)), pc=1100, pl=1100, py=1040)], '2026-12-10T10:00:00+00:00')
            db = sqlite3.connect(':memory:')
            totals = brsapi.build(store, db)
            self.assertEqual(totals['days'], 2)
            history = price_history(db, 'brsapi', 'brs:نمونه۱')
            self.assertEqual([r['close'] for r in history], ['1040', '1100'])
            self.assertEqual(coverage(db, 'brsapi')['trading_days'], 2)
            self.assertEqual(latest_quote(db, 'brs:نمونه۱')['trade_date'], '2026-12-10')
            summary = flow_summary(flow_history(db, 'brs:نمونه۱'))
            self.assertEqual(summary['basis'], 'volume')
            self.assertIsNone(summary['individual_net_inflow'])
            self.assertEqual(summary['individual_net_volume'], '-2000')
            market = overview(db, 'brsapi', as_of='2026-12-10T12:00:00+00:00')
            self.assertEqual(market['rows'][0]['symbol'], 'دوم')  # largest market cap first
            top = next(r for r in market['rows'] if r['symbol'] == 'نمونه۱')
            self.assertEqual(top['market_cap'], str(1100 * 1000000))
            self.assertAlmostEqual(top['change_1d'], 1100 / 1040 - 1, places=4)


class InstrumentTypeTest(unittest.TestCase):
    def test_kind_from_isin(self):
        from v4invest.catalog import instrument_kind
        self.assertEqual([instrument_kind(i) for i in ('IRO1MSMI0001', 'IRT1AYAR0001', 'IRR1FOLD0101',
                                                       'IRE9P0D01301', 'IRB3TB290001', 'XX', None)],
                         ['stock', 'fund', 'rights', 'certificate', 'bond', None, None])

    def test_movers_are_shares_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / 'brsapi'
            brsapi.write_day(store, [row('سهم', isin='IRO1SAHM0001'),
                                     row('سهمح', isin='IRR1SAHM0101', pc=1500, pl=1500, pmax=1500, py=1000),
                                     row('صندوق', isin='IRT1SNDQ0001', tval=9999999999)], OBSERVED)
            db = sqlite3.connect(':memory:')
            brsapi.build(store, db)
            market = overview(db, 'brsapi', as_of='2026-12-09T12:00:00+00:00')
            kinds = {r['symbol']: r['instrument_type'] for r in market['rows']}
            self.assertEqual(kinds, {'سهم': 'stock', 'سهمح': 'rights', 'صندوق': 'fund'})
            self.assertEqual([r['symbol'] for r in market['gainers']], ['سهم'])
            self.assertEqual([r['symbol'] for r in market['most_traded']], ['سهم'])
            self.assertEqual(market['summary']['advancers'], 1)


class FetchTest(unittest.TestCase):
    def test_collection_refused_without_admission_or_key(self):
        with self.assertRaises(ValueError):
            brsapi.fetch('')


if __name__ == '__main__':
    unittest.main()

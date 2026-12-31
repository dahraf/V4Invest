import json
import math
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from v4invest import bonds, freemarket, gold, market_wide, nav, options
from v4invest import brsapi_market as bm

EVENING = datetime(2026, 12, 12, 13, 50, tzinfo=timezone.utc)  # 17:20 Tehran


def fund(symbol, size, price=1000, isin='IRTKTEST0001'):
    return {'l18': symbol, 'l30': 'صندوق س. کالای ' + symbol, 'isin': isin, 'pl': price, 'pc': price, 'mv': size}


class BondTest(unittest.TestCase):
    def test_maturity_is_the_last_six_digits_of_the_name(self):
        self.assertEqual(bonds.maturity('اسناد خزانه-م4بودجه05-080509'), date(2029, 7, 30))
        self.assertEqual(bonds.maturity('مرابحه کرمان14081022'), bonds.maturity('مرابحه کرمان081022'))
        for name in ('صکوک مرابحه 3ماهه23%', 'اوراق 991399', 'اوراق 081399'):
            self.assertIsNone(bonds.maturity(name))

    def test_bill_yield(self):
        self.assertAlmostEqual(bonds.bill_yield(500_000, 365), 1.0)
        self.assertAlmostEqual(bonds.bill_yield(500_000, 730), math.sqrt(2) - 1)
        self.assertIsNone(bonds.bill_yield(990_000, 5))
        self.assertIsNone(bonds.bill_yield(0, 365))

    def test_table_folds_boards_and_leaves_coupon_yields_out(self):
        rows = [{'l18': f'اخزا{i}', 'l30': f'اسناد خزانه-م{i}-0710{i:02d}', 'isin': f'IRB3TR0000{i}1', 'pc': 500000 + i, 'tval': 1} for i in range(1, 4)]
        rows.append({'l18': 'اخزا14', 'l30': rows[0]['l30'], 'isin': 'IRB3TR000014', 'pc': 1, 'tval': 9})
        rows.append({'l18': 'اراد9', 'l30': 'مرابحه عام دولت9-ش.خ080419', 'isin': 'IRB4O0000014', 'pc': 700000, 'tval': 5})
        table = bonds.table(rows, date(2026, 12, 21))
        self.assertEqual([b['symbol'] for b in table['rows']], ['اخزا1', 'اخزا2', 'اخزا3', 'اراد9'])
        self.assertEqual(table['rows'][0]['value'], 10)  # both boards
        self.assertIsNone(table['rows'][3]['ytm'])
        self.assertGreater(table['risk_free'], 0.4)


class OptionTest(unittest.TestCase):
    def test_implied_volatility_inverts_the_price(self):
        for kind in ('call', 'put'):
            price = options.value(kind, 1000, 1100, 0.25, 0.3, 0.6)
            self.assertAlmostEqual(options.implied_volatility(kind, price, 1000, 1100, 0.25, 0.3), 0.6, places=6)
        call, put = (options.value(k, 1000, 1100, 0.25, 0.3, 0.6) for k in ('call', 'put'))
        self.assertAlmostEqual(call - put, 1000 - 1100 * math.exp(-0.3 * 0.25))  # put-call parity
        self.assertIsNone(options.implied_volatility('call', 1, 1000, 500, 0.25, 0.3))  # below the floor

    def test_contract_and_chain(self):
        row = {'base_l18': 'اهرم', 'l18': 'ضهرم1', 'type': 'call', 'price_strike': 1100, 'base_pl': 1000, 'day_remain': 30,
               'date_end': '1405-10-30', 'pl': 50, 'tval': 5000, 'interest_open': 7}
        chain = options.chains([row, {**row, 'l18': 'طهرم1', 'type': 'put', 'tval': 0}], 0.4)[0]
        strike = chain['expiries'][0]['strikes'][0]
        self.assertEqual((chain['expiries'][0]['date'], strike['call']['even'], round(strike['call']['need'], 4)), ('2027-01-20', 1150, 0.15))
        self.assertIsNotNone(strike['call']['iv'])
        self.assertEqual((strike['put']['p'], strike['put']['iv'], strike['put']['even']), (None, None, None))  # not traded
        self.assertIsNone(options.contract({**row, 'price_strike': 400, 'pl': 700}, 0.4)['iv'])  # too deep to mean anything
        self.assertEqual(options.chains([{**row, 'day_remain': 0}], 0.4), [])  # its last session is over


class GoldTest(unittest.TestCase):
    ROW = {'contract_code': 'GoldBar', 'date_update': '1405-09-30', 'pl': 31_000_000, 'plp': -1, 'tval': 5}

    def test_bubble_against_the_world_price(self):
        free = {'usd': [['2026-12-20', 2_900_000.0]], 'xau': [['2026-12-21', gold.OUNCE * 100]]}
        bar = gold.center([('2026-12-21', [self.ROW])], free)['exchange'][0]
        self.assertEqual(bar['price'], 310_000_000)
        self.assertAlmostEqual(bar['fair'], 100 * 0.995 * 2_900_000)
        self.assertAlmostEqual(bar['bubble'], 310_000_000 / (99.5 * 2_900_000) - 1)
        self.assertAlmostEqual(bar['implied_usd'], 310_000_000 / 99.5)

    def test_no_comparison_without_a_recent_dollar(self):
        for usd in ([], [['2026-12-01', 2_900_000.0]], [['2026-12-22', 2_900_000.0]]):
            bar = gold.center([('d', [self.ROW])], {'usd': usd, 'xau': [['2026-12-21', 3600.0]]})['exchange'][0]
            self.assertIsNone(bar['bubble'])


class NavTest(unittest.TestCase):
    def test_largest_first_then_the_longest_unread(self):
        funds = {f's{i:02d}': {'size': 100 - i} for i in range(20)}
        known = {'s15': [{'day': '2026-12-10', 'read': '2026-12-10T14:00:00+00:00'}], 's00': [{'day': '2026-12-12', 'read': '2026-12-12T13:00:00+00:00'}]}
        got = nav.order(funds, known, '2026-12-12', 18)
        self.assertEqual(got[:9], [f's{i:02d}' for i in range(1, 10)])  # s00 was read today
        self.assertNotIn('s15', got[:10])  # not among the largest, so it waits for its turn
        self.assertEqual(len(got), 18)

    def test_reading_and_bubble(self):
        row = nav.reading({'date': '1405-09-30', 'time': '17:58:03', 'psubtran': 652169, 'predtran': 649209}, 652807.0, EVENING)
        known = {}
        nav.add(known, 'عیار', row, EVENING)
        nav.add(known, 'عیار', row, EVENING)
        self.assertEqual(len(known['عیار']), 1)
        self.assertAlmostEqual(nav.bubbles(known)['عیار']['bubble'], 652807 / 649209 - 1)
        self.assertIsNone(nav.reading({'date': '1405-09-30', 'predtran': 0}, 1.0, EVENING))
        nav.add(known, 'هیچ', None, EVENING)
        self.assertNotIn('هیچ', nav.bubbles(known))

    def test_collect_reads_navs_in_the_evening_and_skips_a_fund_without_one(self):
        def fake(url, params, key):
            if url == bm.NAV_URL:
                if params['l18'] == 'بد':
                    raise bm.Stop('Tsetmc/Nav.php: HTTP 400')
                return {'date': '1405-09-21', 'time': '17:58:03', 'psubtran': 1010, 'predtran': 1000}
            return [fund('عیار', 9), fund('بد', 8), fund('طلا', 7), fund('طلا2', 6)] if url.endswith('Fund.php') else []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bm, '_get', side_effect=fake):
            store = Path(tmp)
            noon = bm.collect(store, 'k', now=EVENING.replace(hour=10, minute=30), sleep=lambda s: None, codal_pages=0)
            done = bm.collect(store, 'k', now=EVENING, sleep=lambda s: None, codal_pages=0)
            again = bm.collect(store, 'k', now=EVENING, sleep=lambda s: None, codal_pages=0)
            self.assertNotIn('navs', noon)
            self.assertEqual((done['navs'], again['navs'], done['stopped']), (2, 0, None))
            self.assertEqual(sorted(nav.bubbles(nav.load(store))), ['طلا', 'عیار'])


class FreeMarketTest(unittest.TestCase):
    def test_history_grows_and_a_failure_keeps_it(self):
        first = {'result': [{'price': 10, 'time': '2026-12-10T00:00:00.000Z'}, {'price': 'x', 'time': '2026-12-11T00:00:00Z'}]}
        second = {'result': [{'price': 12, 'time': '2026-12-12T21:00:00Z'}]}  # past midnight in Tehran
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            for payload in (first, second):
                with mock.patch.object(freemarket, '_get', return_value=payload):
                    freemarket.collect(store, now=EVENING, sleep=lambda s: None)
            with mock.patch.object(freemarket, '_get', side_effect=TimeoutError):
                self.assertIn('usd', freemarket.collect(store, now=EVENING, sleep=lambda s: None)['stopped'])
            self.assertEqual(freemarket.load(store)['usd'], [['2026-12-10', 10.0], ['2026-12-13', 12.0]])


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / 'brsapi'
        day = self.store / 'market' / '2026-12-21'
        snaps = {'ime_certificate': [{**GoldTest.ROW, 'commodity': 'شمش طلا'}, {'contract_code': 'PistaCL', 'commodity': 'پسته', 'pl': 3}],
                 'stock_futures': [{'l18': 'جهرم0510', 'l30': 'آتی اهرم-1405/10/30', 'pl': 5, 'tval': 2}],
                 'warehouse': [{'l18': 'زعف0610پ20', 'l30': 'زعفران0610نگین', 'pc': 9, 'tval': 4}, {'l18': 'x', 'l30': 'y', 'tval': 0}]}
        for name, rows in snaps.items():
            bm._write(day / f'{name}.json.gz', {'observed_at': EVENING.isoformat(), 'payload': rows})
        bm._write(self.store / 'info' / '1.json.gz', {'symbol': {'l18': 'دسبحان', 'assembly': [
            {'title': 'آگهی دعوت به مجمع عمومی فوق العاده دوره 12 ماهه', 'content': 'زمان برگزاری: 1405/10/05 ساعت 12:30.'},
            {'title': 'آگهی دعوت به مجمع', 'content': 'زمان برگزاری: 1404/10/05 ساعت 12:30.'}]}})
        bm._write(self.store / 'codal' / 'announcements.json.gz', {'announcements': [
            {'l18': 'الماس', 'title': 'آگهی دعوت به مجمع صندوق سرمایه گذاری در تاریخ 1405/10/12', 'date_send': '1405-10-01'}]})

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_view_is_written_even_with_most_sources_missing(self):
        out = market_wide.files(self.store, date(2026, 12, 23))
        json.dumps(out, allow_nan=False)
        self.assertEqual([(m['symbol'], m['d'], m['time']) for m in out['calendar.json']['rows']],
                         [('دسبحان', '2026-12-26', '12:30'), ('الماس', '2027-01-02', None)])
        self.assertEqual(out['futures.json']['rows'][0]['due'], '2027-01-20')
        found = {x['t']: x['u'] for x in out['more.json']}
        self.assertEqual(found['شمش طلا'], '#/markets/gold/GoldBar')
        self.assertIn('زعف0610پ20', found)
        self.assertNotIn('x', found)
        self.assertEqual(len(market_wide.overview(self.store)['warehouse']['rows']), 1)

    def test_empty_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = market_wide.files(Path(tmp) / 'brsapi', date(2026, 12, 23))
        self.assertEqual((out['bonds.json']['rows'], out['options.json']['rows'], out['more.json']), ([], [], []))


if __name__ == '__main__':
    unittest.main()

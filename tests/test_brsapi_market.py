import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from v4invest import brsapi_market as bm
from v4invest import market_wide
from v4invest.catalog import secondary_listings

NOW = datetime(2026, 12, 12, 13, 50, tzinfo=timezone.utc)  # 17:20 Tehran


def codal_page(page):
    base = 100 - (page - 1) * 2
    return {'successful': True, 'account': {'usage_today': 3}, 'data': [
        {'tracing_no': base - i, 'l18': 'فملی', 'l30': 'ملی صنایع مس ایران', 'title': f'اطلاعیه {base - i}',
         'date_send': '1405-09-21', 'time_send': f'1{i}:00:00'} for i in range(2)]}


def fake(url, params, key):
    if 'Codal' in url:
        return codal_page(params['page'])
    if url.endswith('Index.php'):
        return [{'name': 'شاخص کل', 'index': 1}] if params['type'] == 3 else {'index': 9921116.24, 'state': 'بسته'}
    if url.endswith('Commodity.php'):
        return {'metal_precious': [{'symbol': 'XAUUSD', 'name': 'انس طلا', 'price': 3725.9}], 'energy': []}
    if url.endswith('Physical.php'):
        return [{'l30': 'ورق گرم', 'producer': 'ملی صنایع مس ایران', 'tval': 5, 'pc': 10}]
    if 'Tsetmc/Option' in url:
        return [{'base_l18': 'فملی', 'l18': 'ضملی1', 'type': 'call', 'tval': 7, 'interest_open': 3,
                 'zd1': 1, 'qd1': 2, 'pd1': 3, 'po1': 4}]
    return {'successful': 'True', 'data': [{'l18': 'عیار', 'tval': 1, 'call_qd1': 9, 'call_contract_code': 'X',
                                            'call_tval': 2, 'contract_category_sub': 'KA'}]}


class MarketTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_collect_stores_snapshots_without_order_books_and_pages_codal(self):
        with mock.patch.object(bm, '_get', side_effect=fake):
            first = bm.collect(self.store, 'k', now=NOW, sleep=lambda s: None, codal_pages=3)
        self.assertEqual(len(first['snapshots']), len(bm.SNAPSHOTS))
        self.assertEqual((first['codal_pages'], first['codal_added']), (3, 6))
        _, _, option = bm.latest(self.store, 'option')
        self.assertNotIn('pd1', option[0])
        self.assertEqual(option[0]['tval'], 7)
        _, _, fund = bm.latest(self.store, 'ime_fund')
        self.assertNotIn('call_qd1', fund['data'][0])
        self.assertNotIn('account', bm.codal(self.store)[0])
        with mock.patch.object(bm, '_get', side_effect=fake):
            second = bm.collect(self.store, 'k', now=NOW, sleep=lambda s: None, codal_pages=3)
        self.assertEqual((second['codal_pages'], second['codal_added']), (1, 0))  # stops at known items
        self.assertEqual(len(bm.codal(self.store)), 6)

    def test_daily_limit_and_stop(self):
        with mock.patch.object(bm, 'DEFAULT_LIMIT', 0), mock.patch.dict(bm.LIMITS, {'codal': 0}), \
                mock.patch.object(bm, '_get', side_effect=fake):
            done = bm.collect(self.store, 'k', now=NOW, sleep=lambda s: None)
        self.assertEqual(sorted(done['snapshots']), ['commodity', 'index_ifb', 'index_selected', 'index_tse'])

        def failing(url, params, key):
            raise bm.Stop('x: HTTP 402')
        with mock.patch.object(bm, '_get', side_effect=failing):
            done = bm.collect(Path(self.tmp.name) / 'b', 'k', now=NOW, sleep=lambda s: None)
        self.assertEqual(done['requests'], 1)
        self.assertIn('402', done['stopped'])

    def test_snapshots_once_per_phase_and_never_before_the_close(self):
        morning = datetime(2026, 12, 12, 5, 0, tzinfo=timezone.utc)     # 08:30 Tehran
        close = datetime(2026, 12, 12, 10, 30, tzinfo=timezone.utc)     # 14:00 Tehran
        evening = datetime(2026, 12, 12, 13, 50, tzinfo=timezone.utc)   # 17:20 Tehran
        friday = datetime(2026, 12, 11, 13, 50, tzinfo=timezone.utc)
        runs = []
        with mock.patch.object(bm, '_get', side_effect=fake):
            for moment in (morning, friday, close, close, evening, evening):
                runs.append(len(bm.collect(self.store, 'k', now=moment, sleep=lambda s: None, codal_pages=0)['snapshots']))
        n = len(bm.SNAPSHOTS)
        self.assertEqual(runs, [0, 0, n, 0, n, 0])

    def test_views(self):
        with mock.patch.object(bm, '_get', side_effect=fake):
            bm.collect(self.store, 'k', now=NOW, sleep=lambda s: None, codal_pages=2)
        view = market_wide.overview(self.store)
        self.assertEqual(view['indices']['tse']['index'], 9921116.24)
        self.assertEqual(view['commodity']['groups'][0]['items'][0]['symbol'], 'XAUUSD')
        self.assertEqual(view['option']['rows'][0]['base'], 'فملی')
        self.assertEqual(view['codal']['count'], 4)
        extra = market_wide.Extras(self.store).for_instrument('فملی', 'ملی‌ صنایع‌ مس‌ ایران')
        self.assertEqual((len(extra['codal']), len(extra['options']), len(extra['ime_physical'])), (4, 1, 1))

    def test_codal_keeps_about_six_months(self):
        rows, added = bm.merge_codal([{'tracing_no': 1, 'date_send': '1405-01-10'}],
                                     [{'tracing_no': 2, 'date_send': '1405-09-21'}])
        self.assertEqual((added, [r['tracing_no'] for r in rows]), (1, [2]))


class BoardsTest(unittest.TestCase):
    def test_secondary_boards_fold_into_main(self):
        records = [{'instrument_id': 'a', 'isin': 'IRO1MSMI0001'}, {'instrument_id': 'b', 'isin': 'IRO1MSMI0002'},
                   {'instrument_id': 'c', 'isin': 'IRO1MSMI0003'}, {'instrument_id': 'd', 'isin': 'IRO1FOLD0003'},
                   {'instrument_id': 'e', 'isin': 'IRT1ABCD0002'},
                   {'instrument_id': 'f', 'isin': 'IRT1SEPR0001', 'symbol': 'سپر'},
                   {'instrument_id': 'g', 'isin': 'IRT1SEPR0004', 'symbol': 'سپر4'},
                   {'instrument_id': 'h', 'isin': 'IRO1KAPA0011', 'symbol': 'چکاپا'},
                   {'instrument_id': 'i', 'isin': 'IRO1KAPA0013', 'symbol': 'چکاپا3'},
                   {'instrument_id': 'j', 'isin': 'IRE9P0D02101', 'symbol': 'کم ر 2'},
                   {'instrument_id': 'k', 'isin': 'IRE9P0D01101', 'symbol': 'کم ر'}]
        self.assertEqual(secondary_listings(records), {'b': 'a', 'c': 'a', 'g': 'f', 'i': 'h'})


if __name__ == '__main__':
    unittest.main()

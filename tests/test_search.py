import sqlite3
import unittest
from v4invest.catalog import import_catalog, initialize_catalog
from v4invest.search import search

URL = 'https://example.org/synthetic-catalog'
T = '2026-01-01T12:00:00+03:30'
# Synthetic catalog: identifiers and names are illustrative, no market data.
ROWS = [
    {'instrument_id': 's1', 'symbol': 'فولاد', 'name': 'فولاد نمونه اصفهان', 'aliases': ['فولاد مبارکه نمونه'],
     'isin': 'IRO1FOLD0001', 'sector': 'فلزات اساسی', 'instrument_type': 'stock', 'market': 'bourse'},
    {'instrument_id': 's2', 'symbol': 'فولای', 'name': 'فولاد آلیاژی نمونه', 'sector': 'فلزات اساسی',
     'instrument_type': 'stock', 'market': 'bourse'},
    {'instrument_id': 's3', 'symbol': 'وبملت', 'name': 'بانک نمونه ملت', 'aliases': ['بانک ملت نمونه'],
     'sector': 'بانک‌ها', 'instrument_type': 'stock', 'market': 'bourse'},
    {'instrument_id': 's4', 'symbol': 'شپنا', 'name': 'پالایش نفت نمونه', 'sector': 'فرآورده‌های نفتی',
     'instrument_type': 'stock', 'market': 'bourse'},
    {'instrument_id': 's5', 'symbol': 'فملی', 'name': 'ملی صنایع مس نمونه', 'sector': 'فلزات اساسی',
     'instrument_type': 'stock', 'market': 'bourse', 'name_en': 'Sample Copper'},
    {'instrument_id': 's6', 'symbol': 'کاریس', 'name': 'صندوق درآمد ثابت نمونه', 'instrument_type': 'fund',
     'market': 'fara'},
    {'instrument_id': 's7', 'symbol': 'فولادح', 'name': 'حق تقدم فولاد نمونه', 'instrument_type': 'rights',
     'market': 'bourse'},
]
# (query, expected first result symbol): the relevance evaluation set.
EVAL = [
    ('فولاد', 'فولاد'), ('فولاد ', 'فولاد'), ('IRO1FOLD0001', 'فولاد'), ('iro1fold0001', 'فولاد'),
    ('وبملت', 'وبملت'), ('بانک ملت', 'وبملت'), ('بانك ملت', 'وبملت'), ('ملت', 'وبملت'),
    ('شپنا', 'شپنا'), ('پالایش نفت', 'شپنا'), ('فملي', 'فملی'), ('sample copper', 'فملی'),
    ('t,ghn', 'فولاد'), (',flgj', 'وبملت'), ('akmh', 'شپنا'), ('وبمات', 'وبملت'), ('شپتا', 'شپنا'),
    ('کاریس', 'کاریس'), ('درآمد ثابت', 'کاریس'), ('فولادح', 'فولادح'), ('مس', 'فملی'),
]


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        initialize_catalog(self.db)
        import_catalog(self.db, 'synthetic', URL, T, ROWS)

    def tearDown(self):
        self.db.close()

    def test_relevance_evaluation_set(self):
        reciprocal, misses = [], []
        for query, expected in EVAL:
            symbols = [g['symbol'] for g in search(self.db, query)]
            rank = symbols.index(expected) + 1 if expected in symbols else None
            reciprocal.append(1 / rank if rank else 0)
            if rank != 1:
                misses.append((query, symbols[:3]))
        mrr = sum(reciprocal) / len(EVAL)
        self.assertEqual(misses, [])
        self.assertEqual(mrr, 1.0)

    def test_exact_symbol_beats_prefix_and_explains(self):
        results = search(self.db, 'فولاد')
        self.assertEqual([r['symbol'] for r in results[:2]], ['فولاد', 'فولادح'])
        self.assertEqual(results[0]['match'], 'exact symbol')
        self.assertEqual(results[0]['records'][0]['source_url'], URL)

    def test_filters(self):
        self.assertEqual([r['symbol'] for r in search(self.db, 'نمونه', instrument_type='fund')], ['کاریس'])
        sector = {r['symbol'] for r in search(self.db, 'نمونه', sector='فلزات اساسی', limit=20)}
        self.assertEqual(sector, {'فولاد', 'فولای', 'فملی'})

    def test_isin_groups_sources_and_flags_identity_conflict(self):
        import_catalog(self.db, 'other', URL + '?2', T, [{'instrument_id': '999', 'symbol': 'فولاد',
                                                          'name': 'نام دیگر', 'isin': 'IRO1FOLD0001'}])
        top = search(self.db, 'فولاد')[0]
        self.assertEqual({r['source_id'] for r in top['records']}, {'synthetic', 'other'})
        self.assertTrue(top['identity_conflict'])

    def test_no_match_and_empty(self):
        self.assertEqual(search(self.db, 'zzzzqqq'), [])
        with self.assertRaises(ValueError):
            search(self.db, '  ')


if __name__ == '__main__':
    unittest.main()

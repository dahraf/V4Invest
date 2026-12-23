import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from v4invest import demo_data
from v4invest.static_site import export


class StaticSiteTests(unittest.TestCase):
    def test_export_contains_pages_data_and_csp(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(':memory:')
            demo_data.build(db, date(2026, 12, 9))
            out = Path(tmp) / 'dist'
            count = export(db, out, price_source='demo', action_source=None, demo=True)
            self.assertEqual(count, len(demo_data.COMPANIES))
            html = (out / 'index.html').read_text(encoding='utf-8')
            self.assertIn('content="static"', html)
            self.assertIn("script-src 'self'", html)
            self.assertNotIn('href="/', html)
            index = json.loads((out / 'data' / 'search.json').read_text(encoding='utf-8'))
            self.assertEqual(len(index), len(demo_data.COMPANIES))
            dossier = json.loads((out / 'data' / 'dossier' / f"{index[0]['file']}.json").read_text(encoding='utf-8'))
            self.assertEqual(dossier['identity']['symbol'], index[0]['symbol'])
            self.assertEqual(dossier['score']['profile'], 'balanced')
            market = json.loads((out / 'data' / 'market-balanced.json').read_text(encoding='utf-8'))
            row = next(r for r in market['rows'] if r['symbol'] == index[0]['symbol'])
            self.assertEqual(row['composite'], dossier['score']['composite'])
            self.assertTrue(json.loads((out / 'data' / 'meta.json').read_text(encoding='utf-8'))['demo'])


if __name__ == '__main__':
    unittest.main()

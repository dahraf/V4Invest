import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from v4invest import demo_data
from v4invest.web import make_handler


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        path = Path(cls.tmp.name) / 'demo.sqlite3'
        with sqlite3.connect(path) as db:
            demo_data.build(db, date(2026, 12, 9))
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(path, 'demo', None, demo=True))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def get(self, path):
        with urlopen(self.base + path) as response:
            return response.status, dict(response.headers), response.read()

    def test_page_and_security_headers(self):
        status, headers, body = self.get('/')
        self.assertEqual(status, 200)
        self.assertIn("script-src 'self'", headers['Content-Security-Policy'])
        self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn('dir="rtl"', body.decode('utf-8'))

    def test_search_and_dossier(self):
        _, _, body = self.get('/api/search?q=' + quote('بانک'))
        self.assertEqual(json.loads(body)[0]['symbol'], 'بانکا')
        _, _, body = self.get('/api/dossier?q=' + quote('آهن‌نما') + '&profile=value')
        result = json.loads(body)
        self.assertEqual(result['score']['profile'], 'value')
        self.assertGreater(len(result['chart']), 100)
        self.assertTrue(self.get('/api/meta')[2].decode().find('"demo": true') >= 0)

    def test_rejects_bad_input_and_is_read_only(self):
        for path in ('/api/search?q=', '/api/search?q=' + 'x' * 81, '/api/dossier?q=a&profile=yolo', '/nope', '/../x'):
            with self.subTest(path=path), self.assertRaises(HTTPError) as caught:
                self.get(path)
            self.assertIn(caught.exception.code, (400, 404))
        _, _, body = self.get('/api/dossier?q=zzzz')
        self.assertFalse(json.loads(body)['found'])


if __name__ == '__main__':
    unittest.main()

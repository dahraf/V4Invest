"""The history collector and its import, against a local stand-in for TSETMC with invented figures."""
import gzip
import json
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from v4invest import history as past

sys.path.insert(0, str(Path(__file__).parent.parent / 'tools' / 'codal'))
import history

ITEMS = [{'id': 'tse:99999', 'symbol': 'شاخص', 'index': True}, {'id': 'tse:11111', 'symbol': 'نمونه'}, {'id': 'tse:22222', 'symbol': 'بی‌سابقه'}]


class HistoryTests(unittest.TestCase):
    def setUp(self):
        test = self
        self.refusals, self.uploads, self.renamed, self.asked = 0, [], False, []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                test.asked.append(self.path)
                if test.refusals:
                    test.refusals -= 1
                    body = b'<html>wait</html>'
                else:
                    for address, inside, fields in [*history.SERVICES.values(), *history.INDEX.values()]:
                        if self.path.startswith(address.split('{}')[0]):
                            days = [] if '22222' in self.path else [20261230, 20150105, 20261229]
                            rows = [{('new' if test.renamed else '') + f: d if i == 0 else 100.0 + i for i, f in enumerate(fields)} for d in days]
                            body = json.dumps({inside: rows}).encode()
                self.send_response(200)
                self.send_header('Content-Encoding', 'gzip')
                self.end_headers()
                self.wfile.write(gzip.compress(body))

            def do_POST(self):
                test.uploads.append(self.rfile.read(int(self.headers['Content-Length'])))
                self.send_response(202)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.base = Path(folder.name), f'http://127.0.0.1:{server.server_port}'
        (self.folder / 'code.txt').write_text('TESTCODE')

    def job(self, items=ITEMS):
        job = history.History(history.Exchange(self.base, gap=0), history.kit.Sync(self.base, self.folder / 'code.txt'), self.folder / 'data', items,
                              cooldown=.01, retry=.01)
        job.part_gap = 0
        return job

    def store(self):
        for n, body in enumerate(self.uploads):
            (self.folder / f'{n}.zip').write_bytes(body)
            seen = past.import_zip(self.folder / f'{n}.zip', self.folder / 'store')
        return seen

    def test_reads_waits_out_a_refusal_sends_and_imports(self):
        self.refusals = 2
        job = self.job()
        job.run()
        self.assertEqual((job.state['phase'], job.state['done'], job.state['left'], job.state['unsent'], len(self.uploads)), ('done', 3, 0, 0, 1))
        self.assertEqual(self.store(), {'instruments': 2, 'days': 6, 'refused': 1})  # the share without a past is left out
        kept = json.loads(gzip.decompress((self.folder / 'store' / '11111.json.gz').read_bytes()))
        self.assertEqual([r[0] for r in kept['prices']], [20150105, 20261229, 20261230])
        self.assertEqual([r[0] for r in kept['flows']], [20261229, 20261230])  # flows since 2016 only
        self.asked.clear()
        self.job().run()
        self.assertEqual(self.asked, [])  # nothing is read twice

    def test_large_results_go_in_parts(self):
        with patch.object(history.kit, 'PART_BYTES', 1):
            self.job().run()
        self.assertEqual(len(self.uploads), 3)
        self.store()
        self.assertEqual(len(list((self.folder / 'store').iterdir())), 2)

    def test_changed_answers_end_the_run_early(self):
        self.renamed = True
        job = self.job([{'id': f'tse:{n}', 'symbol': str(n)} for n in range(10000, 10040)])
        job.run()
        self.assertEqual((job.state['phase'], job.state['done']), ('done', 0))
        self.assertLess(len(self.asked), 10)

    def test_the_import_refuses_what_is_not_a_history(self):
        good = {'id': 'tse:11111', 'symbol': 'x', 'fetched_at': '2026-12-31T00:00:00+00:00', 'index': [[20261230, 1, 1, 1]]}
        bad = [{**good, 'id': 'tse:22222'}, {**good, 'index': [[20261330, 1, 1, 1]]}, {**good, 'index': [[20261230, '<b>', 1, 1]]}, {**good, 'index': []}]
        for record, used in [(good, 1), *((b, 0) for b in bad)]:
            with zipfile.ZipFile(self.folder / 'x.zip', 'w') as bundle:
                bundle.writestr('hist-tse-11111.json.gz', gzip.compress(json.dumps(record).encode()))
                bundle.writestr('../evil.json.gz', b'x')
            self.assertEqual(past.import_zip(self.folder / 'x.zip', self.folder / 's')['instruments'], used, record)


if __name__ == '__main__':
    unittest.main()

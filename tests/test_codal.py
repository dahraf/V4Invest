"""Codal collector and its figures, against an invented company served by a local stand-in for Codal."""
import gzip
import importlib.util
import json
import sqlite3
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from v4invest import codal_facts
from v4invest.fundamentals import initialize_fundamentals, trailing_twelve_months

spec = importlib.util.spec_from_file_location('collector', Path(__file__).parent.parent / 'tools' / 'codal' / 'collector.py')
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)

NOW, BEFORE, YEAR = '۱۴۰۵/۰۶/۳۱', '۱۴۰۴/۰۶/۳۱', '۱۴۰۴/۱۲/۲۹'
OWN = 'اطلاعات و صورت‌های مالی میاندوره‌ای دوره ۶ ماهه منتهی به ۱۴۰۵/۰۶/۳۱ (حسابرسی نشده)'
SHEETS = {
    1: ('صورت سود و زیان', [NOW, BEFORE, YEAR], [('درآمدهای عملیاتی', '۵۰۰', '۴۰۰', '۹۰۰'), ('سود (زیان) خالص', '(۲۰)', '۵۰', '۱۰۰'),
                                                 ('سود (زیان) پایه هر سهم', '(۲)', '۵', '۱۰')]),
    0: ('صورت وضعیت مالی', [NOW, YEAR], [('جمع دارایی‌ها', '1,000', '900'), ('جمع بدهی‌ها', '600', '500'), ('جمع حقوق مالکانه', '400', '400')]),
    9: ('صورت جریان های نقدی', [NOW, BEFORE, YEAR], [('جریان خالص ورود (خروج) نقد حاصل از فعالیت‌های عملیاتی', '30', '20', '80')]),
}


def letter_page(shown, sheets=SHEETS):
    _, columns, rows = sheets[shown]
    cells = [{'cellGroupName': 'Header', 'rowSequence': 1, 'columnSequence': i + 1, 'colSpan': 1, 'value': c} for i, c in enumerate(['شرح', *columns])]
    cells += [{'cellGroupName': 'Body', 'rowSequence': n + 2, 'columnSequence': i + 1, 'colSpan': 1, 'value': c}
              for n, row in enumerate(rows) for i, c in enumerate(row)]
    ds = {'title_Fa': 'صورت‌های مالی', 'period': 6, 'periodEndToDate': '1405/06/31', 'yearEndToDate': '1405/12/29', 'isAudited': False,
          'sheets': [{'tables': [{'description': 'کلیه مبالغ به میلیون ریال است', 'cells': cells}]}]}
    mark = 'selected="selected" '
    options = ''.join(f'<option {mark if k == shown else ""}value="{k}">{v[0]}</option>' for k, v in sheets.items())
    return f'<select name="ctl00$ddlTable">{options}</select><script>var datasource = {json.dumps(ds, ensure_ascii=False)};</script>'


def letter(title, serial, symbol='نمونه'):
    return {'TracingNo': 1, 'Symbol': symbol, 'CompanyName': 'x', 'Title': title, 'PublishDateTime': '۱۴۰۵/۰۷/۳۰ ۱۴:۳۷:۱۳', 'HasHtml': True,
            'IsEstimate': False, 'Url': f'/Reports/Decision.aspx?LetterSerial={serial}'}


class CodalTests(unittest.TestCase):
    def setUp(self):
        test = self
        self.jobs, self.answers = {}, {}
        self.requests, self.captcha, self.uploads, self.online = [], 0, [], True

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url, q = urlparse(self.path), parse_qs(urlparse(self.path).query)
                test.requests.append(self.path)
                if url.path.startswith('/codal/live/'):
                    body = test.jobs.pop(url.path.rsplit('/', 1)[1], '')
                elif url.path == '/codal/work':
                    body = 'not ready'
                elif url.path == '/q':
                    page = q['PageNumber'][0] if q['Symbol'][0] == 'نمونه' else '9'
                    subsidiary = letter(OWN + ' (شرکت زیرمجموعه)', 'sub')
                    body = json.dumps({'Letters': {'1': [subsidiary] * 20, '2': [subsidiary, letter(OWN, 'own')]}.get(page, [])})
                elif test.captcha:
                    test.captcha -= 1
                    body = 'لطفا کد امنیتی را وارد کنید'
                else:
                    body = letter_page(int(q.get('sheetId', ['1'])[0]))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body.encode())

            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                good = self.headers['X-Code'] == 'TESTCODE'
                if good and self.path.startswith('/codal/live/'):
                    test.answers[self.path.rsplit('/', 1)[1]] = json.loads(gzip.decompress(body))
                elif good and test.online:
                    test.uploads.append(body)
                self.send_response(401 if not good else 202 if test.online else 502)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def job(self, code='TESTCODE'):
        (self.folder / 'code.txt').write_text(code)
        base = f'http://127.0.0.1:{self.server.server_port}'
        items = [{'id': 'tse:11111', 'symbol': 'نمونه'}, {'id': 'tse:22222', 'symbol': 'بی‌گزارش'}]
        return collector.Job(collector.Codal(base + '/q', base, gap=0), collector.Sync(base, self.folder / 'code.txt'), self.folder / 'data', items,
                             cooldown=.01, retry=.01)

    def test_collects_own_statements_waits_out_a_captcha_and_resumes(self):
        self.captcha = 2
        job = self.job()
        job.run(all_of_it=True)
        self.assertEqual((job.state['phase'], job.state['done'], job.state['found'], job.state['failed']), ('done', 2, 1, 0))
        self.assertFalse([r for r in self.requests if 'LetterSerial=sub' in r])
        self.requests.clear()
        again = self.job()
        again.run()
        self.assertEqual((again.state['total'], self.requests), (0, ['/codal/work']))

    def test_the_log_tells_what_codal_answered(self):
        self.captcha = 1
        self.job().run(all_of_it=True)
        with zipfile.ZipFile(self.folder / 'codal-data.zip') as bundle:
            log = json.loads(bundle.read('log.txt'))
        self.assertEqual([x[-1] for x in log if x[-1] != 'ok'], ['refused: لطفا کد امنیتی را وارد کنید'])
        self.assertEqual({x[1] for x in log}, {'search', 'sheet'})
        self.assertEqual(codal_facts.read_zip(self.folder / 'codal-data.zip')['seen']['companies'], 2)

    def test_the_live_test_fetches_codal_pages_only_and_ends_a_batch_at_a_refusal(self):
        job = self.job()
        site = job.codal.site
        self.jobs['1'] = json.dumps({'gap': 0, 'urls': ['file:///etc/passwd', 'http://127.0.0.1:1/other', site + '/Reports/a', site + '/Reports/b']})
        self.jobs['2'] = json.dumps({'gap': 0, 'urls': [site + '/Reports/c', site + '/Reports/d']})
        worker = threading.Thread(target=job.live, kwargs={'poll': .01})
        worker.start()
        while '1' not in self.answers:
            time.sleep(.01)
        self.captcha = 1
        while '2' not in self.answers:
            time.sleep(.01)
        job.stop()
        worker.join()
        self.assertEqual(self.answers['0'], [])
        self.assertEqual(sorted((a['url'], a['status']) for a in self.answers['1']), [(site + '/Reports/a', 200), (site + '/Reports/b', 200)])
        self.assertEqual(job.state['phase'], 'idle')
        self.assertFalse(job.codal.allowed('https://www.codal.ir.example/x'))

    def test_a_short_run_stops_at_the_captcha_and_the_next_one_goes_on(self):
        self.captcha = 1
        job = self.job()
        job.run()
        self.assertEqual((job.state['phase'], job.state['reason'], job.state['done']), ('done', 'busy', 0))
        job.run()
        self.assertEqual((job.state['left'], len(self.uploads)), (0, 2))  # the first carries only the log

    def test_unsent_letters_wait_for_a_connection_and_the_right_code(self):
        self.online = False
        job = self.job()
        job.run()
        self.assertEqual((job.state['unsent'], self.uploads), (2, []))
        self.online = True
        wrong = self.job('WRONGCODE')
        wrong.finish()
        self.assertEqual((wrong.state['unsent'], wrong.state['code']), (2, False))
        right = self.job()
        right.finish()
        right.finish()
        self.assertEqual((right.state['unsent'], right.state['sent'], len(self.uploads)), (0, True, 1))

    def test_facts_carry_periods_units_and_publication(self):
        self.job().run()
        found = codal_facts.read_zip(self.folder / 'codal-data.zip')
        facts = found['facts']
        self.assertEqual(found['seen'], {'companies': 2, 'with_statements': 1, 'used': 1})
        net = {(f['period_end'], f['period_months']): f['value'] for f in facts if f['metric'] == 'net_income'}
        self.assertEqual(net, {('2026-09-22', 6): '-20000000', ('2025-09-22', 6): '50000000', ('2026-03-20', 12): '100000000'})
        self.assertEqual({f['published_at'] for f in facts}, {'2026-10-22T11:07:00+00:00'})
        self.assertEqual(codal_facts.save(self.folder / 's', found), codal_facts.save(self.folder / 's', found))
        db = sqlite3.connect(':memory:')
        initialize_fundamentals(db)
        codal_facts.load(db, self.folder / 's')
        self.assertEqual(trailing_twelve_months(db, 'tse:11111', 'net_income')['value'], '30000000')
        self.assertEqual(trailing_twelve_months(db, 'tse:11111', 'eps')['value'], '3')

    def test_columns_go_by_order_not_by_their_mistyped_dates(self):
        columns = ['1405/06/31 | حسابرسی نشده', 'تجدید ارائه شده 1403/09/30', 'تجدید ارائه شده 1404/10/01 | حسابرسی شده', 'درصد تغییر']
        self.assertEqual(codal_facts._columns_roles(columns, 9), {'current': 0, 'previous': 1, 'last_year': 2})
        self.assertEqual(codal_facts._columns_roles(columns, 12), {'current': 0, 'last_year': 2})
        self.assertEqual(codal_facts._ends('1405/06/31', 9), {'current': '1405/06/31', 'previous': '1404/06/31', 'last_year': '1404/09/30'})
        self.assertEqual(codal_facts._ends('1405/06/31', 3)['last_year'], '1405/03/31')
        self.assertEqual(codal_facts._ends('1405/06/31', 6)['last_year'], '1404/12/29')
        self.assertEqual(codal_facts._ends('1405/09/30', 12)['last_year'], '1404/09/30')

    def test_a_subsidiary_is_never_taken_for_the_company(self):
        for name in (' (شرکت زیرمجموعه)', ' (شرکت زیرمجموعه)(اصلاحیه)', ' (شرکت شرکت حمل و نقل ( سهامی خاص ))'):
            self.assertIsNone(collector.page.period(letter(OWN + name, 'sub')))
        self.job().run()
        again = self.job()
        self.assertEqual(again.due(again.bundled), [])
        with patch.object(collector.page, 'period', return_value=None):  # what is on the device is a subsidiary's
            self.assertEqual([x['id'] for x in again.due(again.bundled)], ['tse:11111'])
        path = self.folder / 'codal-data.zip'
        self.assertEqual(set(codal_facts.read_zip(path)['letters']), {'tse:11111', 'tse:22222'})
        store = self.folder / 's'
        codal_facts.save(store, codal_facts.read_zip(path))
        with patch.object(codal_facts, 'period', return_value=None):  # the stored letter was a subsidiary's
            codal_facts.save(store, codal_facts.read_zip(path))
        self.assertEqual((codal_facts._stored(store)['facts'], set(codal_facts._stored(store)['letters'])), ([], {'tse:22222'}))

    def test_work_lists_unread_companies_and_newer_letters(self):
        self.job().run()
        store, today = self.folder / 's', date(2026, 12, 23)
        codal_facts.save(store, codal_facts.read_zip(self.folder / 'codal-data.zip'))
        rows = [{'instrument_type': kind, 'instrument_id': f'tse:{n}', 'symbol': s, 'sector': 'بانکها', 'market_cap': str(n)}
                for kind, n, s in (('stock', 11111, 'نمونه'), ('stock', 22222, 'بی‌گزارش'), ('stock', 33333, 'تازه'), ('fund', 44444, 'صندوق'))]

        def feed(title, number):
            return {'tracing_no': number, 'l18': 'نمونه', 'title': title, 'date_publish': '1405-10-01', 'time_publish': '10:00:00',
                    'link': 'https://codal.ir/Reports/Decision.aspx?LetterSerial=new&rt=0&let=6&ct=0&ft=-1'}
        same, audited = feed(OWN, 1), feed(OWN.replace('نشده', 'شده'), 2)
        self.assertEqual([w['id'] for w in codal_facts.work(store, [same], rows, today)], ['tse:33333'])
        due = codal_facts.work(store, [same, audited], rows, today)
        self.assertEqual([(w['id'], (w.get('letter') or {}).get('TracingNo')) for w in due], [('tse:33333', None), ('tse:11111', 2)])
        self.assertTrue(due[1]['letter']['Url'].startswith('/Reports/Decision.aspx?LetterSerial=new'))

    def test_a_balance_sheet_that_does_not_balance_is_not_used(self):
        odd = {**SHEETS, 0: (*SHEETS[0][:2], [('جمع دارایی‌ها', '1000', '1'), ('جمع بدهی‌ها', '1', '1'), ('جمع حقوق مالکانه', '400', '1')])}
        sheets = {k: collector.page.datasource(letter_page(n, odd)) for k, n in (('income', 1), ('balance', 0))}
        self.assertEqual(codal_facts.statement_facts('tse:11111', {'letter': letter(OWN, 'own'), 'sheets': sheets}), [])


if __name__ == '__main__':
    unittest.main()

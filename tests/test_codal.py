"""Codal collector and its figures, against an invented company served by a local stand-in for Codal."""
import importlib.util
import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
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
        self.requests, self.captcha = [], 0

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url, q = urlparse(self.path), parse_qs(urlparse(self.path).query)
                test.requests.append(self.path)
                if url.path == '/q':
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

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def job(self):
        base = f'http://127.0.0.1:{self.server.server_port}'
        items = [{'id': 'tse:11111', 'symbol': 'نمونه'}, {'id': 'tse:22222', 'symbol': 'بی‌گزارش'}]
        return collector.Job(collector.Codal(base + '/q', base, gap=0), items, self.folder / 'data', cooldown=.01, retry=.01)

    def test_collects_own_statements_waits_out_a_captcha_and_resumes(self):
        self.captcha = 2
        job = self.job()
        job.run()
        self.assertEqual((job.state['phase'], job.state['done'], job.state['found'], job.state['failed']), ('done', 2, 1, 0))
        self.assertFalse([r for r in self.requests if 'LetterSerial=sub' in r])
        before = len(self.requests)
        again = self.job()
        again.run()
        self.assertEqual((again.state['done'], len(self.requests)), (2, before))

    def test_facts_carry_periods_units_and_publication(self):
        self.job().run()
        facts, seen = codal_facts.read_zip(self.folder / 'codal-data.zip')
        self.assertEqual(seen, {'companies': 2, 'with_statements': 1, 'used': 1})
        net = {(f['period_end'], f['period_months']): f['value'] for f in facts if f['metric'] == 'net_income'}
        self.assertEqual(net, {('2026-09-22', 6): '-20000000', ('2025-09-22', 6): '50000000', ('2026-03-20', 12): '100000000'})
        self.assertEqual({f['published_at'] for f in facts}, {'2026-10-22T11:07:00+00:00'})
        self.assertEqual(codal_facts.save(self.folder / 's', facts), codal_facts.save(self.folder / 's', facts))
        db = sqlite3.connect(':memory:')
        initialize_fundamentals(db)
        codal_facts.load(db, self.folder / 's')
        self.assertEqual(trailing_twelve_months(db, 'tse:11111', 'net_income')['value'], '30000000')
        self.assertEqual(trailing_twelve_months(db, 'tse:11111', 'eps')['value'], '3')

    def test_a_balance_sheet_that_does_not_balance_is_not_used(self):
        odd = {**SHEETS, 0: (*SHEETS[0][:2], [('جمع دارایی‌ها', '1000', '1'), ('جمع بدهی‌ها', '1', '1'), ('جمع حقوق مالکانه', '400', '1')])}
        sheets = {k: collector.page.datasource(letter_page(n, odd)) for k, n in (('income', 1), ('balance', 0))}
        self.assertEqual(codal_facts.statement_facts('tse:11111', {'letter': letter(OWN, 'own'), 'sheets': sheets}), [])


if __name__ == '__main__':
    unittest.main()

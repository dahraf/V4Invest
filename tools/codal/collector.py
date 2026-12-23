"""Collects companies' financial statements from Codal, on a computer with an Iranian connection.

Codal answers only Iranian addresses, so this runs on the owner's computer, not on a cloud runner. It reads
public letters one at a time, slowly, and keeps what it has: close it and start it again whenever you like.
It sends nothing anywhere; the result is one file, codal-data.zip. When Codal asks for a security code it
waits, it never tries to answer it.

    python collector.py            # opens a progress page in the browser
    python collector.py --plain    # progress in the terminal only
"""
import argparse
import gzip
import json
import random
import re
import sys
import threading
import time
import webbrowser
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
try:
    import codal_page as page
except ImportError:  # run from the repository instead of the kit
    sys.path.insert(0, str(HERE.parent.parent))
    from v4invest import codal_page as page

SEARCH, SITE = 'https://search.codal.ir/api/search/v2/q', 'https://www.codal.ir'
STATEMENTS = 6  # Codal's letter type of financial statements
GAP = 4.0  # seconds between requests
COOLDOWN = 15 * 60  # after a security code or HTTP 429
RETRY = 30  # while Codal does not answer
KINDS = ('income', 'balance', 'cashflow')
FILTERS = {'Audited': 'true', 'NotAudited': 'true', 'Consolidatable': 'true', 'NotConsolidatable': 'true', 'Childs': 'true',
           'Mains': 'true', 'Publisher': 'false', 'CompanyState': -1, 'Category': -1, 'CompanyType': -1, 'LetterType': STATEMENTS,
           'Length': -1}


class Busy(Exception):
    """Codal wants fewer requests: wait."""


class Unreachable(Exception):
    """No answer: a VPN is on, or the connection is not Iranian."""


class Codal:
    def __init__(self, search=SEARCH, site=SITE, gap=GAP):
        self.search_url, self.site, self.gap, self.last = search, site, gap, 0.0
        self.opener = build_opener(ProxyHandler({}))  # a system proxy is usually a foreign VPN

    def _get(self, url: str) -> str:
        time.sleep(max(0.0, self.last + self.gap * random.uniform(.9, 1.3) - time.monotonic()))
        request = Request(url, headers={'User-Agent': 'V4Invest-codal/1 (research; read-only)', 'Accept-Language': 'fa-IR',
                                        'Accept': 'application/json, text/html, */*', 'Referer': 'https://www.codal.ir/'})
        try:
            with self.opener.open(request, timeout=45) as response:
                return response.read(20_000_000).decode('utf-8', 'replace')
        except HTTPError as exc:
            if exc.code == 429:
                raise Busy from None
            if exc.code == 403 or exc.code >= 500:
                raise Unreachable(f'HTTP {exc.code}') from None
            raise ValueError(f'HTTP {exc.code}') from None
        except (URLError, OSError) as exc:
            raise Unreachable(type(getattr(exc, 'reason', exc)).__name__) from None
        finally:
            self.last = time.monotonic()

    def letters(self, symbol: str, number: int = 1, months: int = -1) -> list[dict]:
        text = self._get(f"{self.search_url}?{urlencode({**FILTERS, 'Length': months, 'PageNumber': number, 'Symbol': symbol})}")
        try:
            return json.loads(text).get('Letters') or []
        except (ValueError, AttributeError):
            raise Busy from None  # a page instead of data is the security check

    def sheet(self, letter: dict, sheet: int | None = None) -> str:
        url = letter['Url'] if letter['Url'].startswith('/') else '/' + letter['Url']
        html = self._get(self.site + url + ('' if sheet is None else f'&sheetId={sheet}'))
        if 'datasource' not in html and ('کد امنیتی' in html or 'captcha' in html.lower()):
            raise Busy
        return html


def period(letter: dict) -> dict | None:
    """What the title says: period end, months, audited, consolidated. None for a subsidiary's report."""
    title = page.tidy(letter.get('Title'))
    end = re.search(r'منتهی به\s*(\d{4}/\d{2}/\d{2})', title)
    if not end or re.search(r'\(\s*شرکت[^)]*\)\s*$', title):
        return None
    months = re.search(r'(\d+)\s*ماهه', title)
    return {'end': end[1], 'months': int(months[1]) if months else 12, 'audited': 'حسابرسی شده' in title,
            'consolidated': 'تلفیقی' in title}


def pick(letters: list[dict], symbol: str) -> list[dict]:
    """The company's own readable statements, best first: newest period, the company alone before the
    consolidated one, audited, newest publication."""
    own = []
    for letter in letters:
        about = period(letter)
        if about and page.key(letter.get('Symbol')) == page.key(symbol) and letter.get('HasHtml') and not letter.get('IsEstimate') \
                and str(letter.get('Url') or '').lstrip('/').startswith('Reports/Decision.aspx'):
            own.append((about['end'], about['months'], not about['consolidated'], about['audited'],
                        page.tidy(letter.get('PublishDateTime')), letter))
    return [x[-1] for x in sorted(own, key=lambda x: x[:-1], reverse=True)]


def read(codal: Codal, letter: dict, kinds=KINDS) -> dict | None:
    html = codal.sheet(letter)
    options, shown = page.sheets(html), page.selected_sheet(html)
    sheets = {}
    for kind in kinds:
        number = page.pick_sheet(options, kind)
        if number is None:
            continue
        ds = page.datasource(html if number == shown else codal.sheet(letter, number))
        if ds:
            sheets[kind] = page.slim(ds)
    if not sheets or any('زیرمجموعه' in page.tidy(ds.get('title_Fa')) for ds in sheets.values()):
        return None
    return {'letter': {k: letter.get(k) for k in ('TracingNo', 'Symbol', 'CompanyName', 'Title', 'SentDateTime', 'PublishDateTime', 'Url')},
            'sheets': sheets}


def company(codal: Codal, item: dict) -> dict:
    """The newest statements of one company; a bank's last full year too, which its interim reports leave empty."""
    record = {'id': item['id'], 'symbol': item['symbol'], 'statements': []}
    for number in range(1, 5):  # the parent's list is often full of its subsidiaries' reports
        letters = codal.letters(item['symbol'], number)
        for letter in pick(letters, item['symbol'])[:3]:
            found = read(codal, letter)
            if found:
                record['statements'].append(found)
                break
        if record['statements'] or len(letters) < 20:
            break
    if item.get('annual') and record['statements'] and period(record['statements'][0]['letter'])['months'] != 12:
        for letter in pick(codal.letters(item['symbol'], months=12), item['symbol'])[:2]:
            found = read(codal, letter, ('income', 'cashflow'))
            if found:
                record['statements'].append(found)
                break
    return record


class Job:
    def __init__(self, codal: Codal, items: list[dict], out: Path, cooldown=COOLDOWN, retry=RETRY):
        self.codal, self.items, self.out, self.cooldown, self.retry = codal, items, out, cooldown, retry
        self.state = {'phase': 'start', 'total': len(items), 'done': 0, 'found': 0, 'now': '', 'until': 0, 'failed': 0}
        out.mkdir(parents=True, exist_ok=True)

    def path(self, item: dict) -> Path:
        return self.out / f"{re.sub(r'[^0-9a-zA-Z]', '-', item['id'])}.json.gz"

    def pause(self, phase: str, seconds: float) -> None:
        self.state.update(phase=phase, until=time.time() + seconds)
        time.sleep(seconds)

    def run(self) -> None:
        for item in self.items:
            if self.path(item).exists():
                self._count(json.loads(gzip.decompress(self.path(item).read_bytes())))
        busy = 0
        for item in self.items:
            errors = 0
            while not self.path(item).exists():
                if self.state['phase'] == 'busy':
                    self.state['phase'] = 'work'
                self.state['now'] = item['symbol']
                try:
                    record, busy = company(self.codal, item), 0
                except Busy:
                    busy += 1
                    self.pause('busy', min(self.cooldown * busy, self.cooldown * 4))
                    continue
                except Unreachable as exc:
                    self.state['reason'] = str(exc)
                    errors += str(exc).startswith('HTTP 5')
                    if errors > 5:  # this company's page is broken on Codal; the next run tries it again
                        self.state['failed'] += 1
                        break
                    self.pause('away', self.retry)
                    continue
                except Exception as exc:  # one odd page must not stop the rest
                    self.state['failed'] += 1
                    print(f"{item['id']}: {type(exc).__name__}", file=sys.stderr)
                    break
                self.state['phase'] = 'work'
                record['fetched_at'] = datetime.now(timezone.utc).isoformat()
                part = self.path(item).with_suffix('.part')
                part.write_bytes(gzip.compress(json.dumps(record, ensure_ascii=False, separators=(',', ':')).encode()))
                part.replace(self.path(item))
                self._count(record)
                if self.state['done'] % 25 == 0:
                    self.pack()
        self.pack()
        self.state.update(phase='done', now='')

    def _count(self, record: dict) -> None:
        self.state['done'] += 1
        self.state['found'] += bool(record['statements'])

    def pack(self) -> None:
        target = self.out.parent / 'codal-data.zip'
        part = target.with_suffix('.part')
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_STORED) as bundle:
            for file in sorted(self.out.glob('*.json.gz')):
                bundle.write(file, file.name)
        try:
            part.replace(target)
        except OSError:  # open in another program: the next pack replaces it
            pass


def serve(job: Job) -> str:
    html = (HERE / 'progress.html').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body, kind = (json.dumps({**job.state, 'folder': str(job.out.parent)}).encode(), 'application/json') \
                if self.path == '/state' else (html, 'text/html; charset=utf-8')
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{server.server_port}/'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--plain', action='store_true', help='no browser page')
    parser.add_argument('--symbols', type=Path, default=HERE / 'symbols.json')
    parser.add_argument('--out', type=Path, default=HERE / 'data')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--search', default=SEARCH, help=argparse.SUPPRESS)  # the tests' stand-in for Codal
    parser.add_argument('--site', default=SITE, help=argparse.SUPPRESS)
    parser.add_argument('--gap', type=float, default=GAP, help=argparse.SUPPRESS)
    args = parser.parse_args()
    items = json.loads(args.symbols.read_text(encoding='utf-8'))
    job = Job(Codal(args.search, args.site, args.gap), items[:args.limit] if args.limit else items, args.out)
    worker = threading.Thread(target=job.run, daemon=True)
    worker.start()
    if not args.plain:
        address = serve(job)
        print('Progress page:', address)
        webbrowser.open(address)
    print('Keep this window open. Close it to stop; start again to continue.')
    while worker.is_alive():
        worker.join(5)
        print(f"\r{job.state['done']}/{job.state['total']}  {job.state['phase']}      ", end='', flush=True)
    print('\nFinished: codal-data.zip')
    if not args.plain:
        time.sleep(3600)  # keep the page alive


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass

"""Collects companies' financial statements from Codal, on a device with an Iranian connection.

Codal answers only Iranian addresses, so this runs on the owner's computer or phone, not on a cloud runner.
It asks the site which companies need a newer statement, reads those public letters one at a time, and sends
them back. One run lasts a few minutes: what is left waits for the next. When Codal asks for a security code
it waits; it never answers it.

    python collector.py            # opens the page with the start button
    python collector.py --plain    # one run in the terminal, nothing sent
"""
import argparse
import gzip
import io
import json
import random
import re
import sys
import threading
import time
import webbrowser
import zipfile
from collections import deque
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
GAP = 2.0  # seconds from one request to the next: Codal shuts out an address that asks in bursts
SYNC = 'https://invest-sync.v4hub.store'
RUN_MINUTES, SEND_MINUTES = 8, 30
COOLDOWN = 2 * 60  # after a security code or HTTP 429: 2 minutes, then 8, then every 10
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
        self.log = deque(maxlen=20_000)  # [time, what, milliseconds, bytes, outcome] of each request, to tune the pace
        self.opener = build_opener(ProxyHandler({}))  # a system proxy is usually a foreign VPN

    def _get(self, url: str) -> str:
        time.sleep(max(0.0, self.last + self.gap * random.uniform(.9, 1.3) - time.monotonic()))
        self.last = started = time.monotonic()
        what, size, outcome = 'search' if url.startswith(self.search_url) else 'sheet', 0, 'ok'
        request = Request(url, headers={'User-Agent': 'V4Invest-codal/1 (research; read-only)', 'Accept-Language': 'fa-IR',
                                        'Accept': 'application/json, text/html, */*', 'Referer': 'https://www.codal.ir/'})
        try:
            with self.opener.open(request, timeout=45) as response:
                body = response.read(20_000_000)
                size = len(body)
                return body.decode('utf-8', 'replace')
        except HTTPError as exc:
            outcome = f'HTTP {exc.code}'
            if exc.code == 429:
                raise Busy from None
            if exc.code == 403 or exc.code >= 500:
                raise Unreachable(f'HTTP {exc.code}') from None
            raise ValueError(f'HTTP {exc.code}') from None
        except (URLError, OSError) as exc:
            outcome = type(getattr(exc, 'reason', exc)).__name__
            raise Unreachable(outcome) from None
        finally:
            self.log.append([datetime.now(timezone.utc).isoformat(timespec='seconds'), what, round((time.monotonic() - started) * 1000), size, outcome])

    def refused(self, body: str) -> Busy:
        """Notes what Codal showed instead of the data."""
        words = re.sub(r'<(script|style)\b.*?</\1>|<[^>]*>', ' ', body, flags=re.S | re.I)
        self.log[-1][-1] = 'refused: ' + ' '.join(words.split())[:300]
        return Busy()

    def letters(self, symbol: str, number: int = 1, months: int = -1) -> list[dict]:
        text = self._get(f"{self.search_url}?{urlencode({**FILTERS, 'Length': months, 'PageNumber': number, 'Symbol': symbol})}")
        try:
            return json.loads(text).get('Letters') or []
        except (ValueError, AttributeError):
            raise self.refused(text) from None  # a page instead of data is the security check

    def sheet(self, letter: dict, sheet: int | None = None) -> str:
        url = letter['Url'] if letter['Url'].startswith('/') else '/' + letter['Url']
        html = self._get(self.site + url + ('' if sheet is None else f'&sheetId={sheet}'))
        if 'datasource' not in html and ('کد امنیتی' in html or 'captcha' in html.lower()):
            raise self.refused(html)
        return html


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
    if item.get('letter'):
        record['tried'] = item['letter'].get('TracingNo')
        # the site already knows the newest letter: no search needed
        found = read(codal, item['letter'])
        if found:
            record['statements'].append(found)
    for number in range(1, 5) if not record['statements'] else ():  # the parent's list is often full of its subsidiaries' reports
        letters = codal.letters(item['symbol'], number)
        for letter in page.pick(letters, item['symbol'])[:3]:
            found = read(codal, letter)
            if found:
                record['statements'].append(found)
                break
        if record['statements'] or len(letters) < 20:
            break
    if item.get('annual') and record['statements'] and page.period(record['statements'][0]['letter'])['months'] != 12:
        for letter in page.pick(codal.letters(item['symbol'], months=12), item['symbol'])[:2]:
            found = read(codal, letter, ('income', 'cashflow'))
            if found:
                record['statements'].append(found)
                break
    return record


class Sync:
    """The site's side: which companies are due, and where finished ones go."""

    def __init__(self, base: str, code_file: Path):
        self.base, self.code_file = base, code_file
        self.openers = [build_opener(ProxyHandler({})), build_opener()]  # direct, then the system's proxy

    @property
    def code(self) -> str:
        return self.code_file.read_text(encoding='utf-8').strip() if self.code_file.exists() else ''

    def _ask(self, path: str, body: bytes | None = None) -> bytes:
        problem = None
        for opener in self.openers:
            try:
                request = Request(self.base + path, data=body, headers={'User-Agent': 'V4Invest-codal/2', 'X-Code': self.code,
                                                                        'Content-Type': 'application/zip'})
                with opener.open(request, timeout=60) as response:
                    return response.read(5_000_000)
            except HTTPError as exc:
                raise PermissionError if exc.code == 401 else Unreachable(f'HTTP {exc.code}') from None
            except (URLError, OSError) as exc:
                problem = type(getattr(exc, 'reason', exc)).__name__
        raise Unreachable(problem)

    def work(self) -> list[dict]:
        rows = json.loads(self._ask('/codal/work'))
        return [r for r in rows if re.fullmatch(r'tse:\d{1,25}', str(r.get('id'))) and r.get('symbol')]

    def send(self, bundle: bytes) -> None:
        self._ask('/codal/upload', bundle)


class Job:
    def __init__(self, codal: Codal, sync: Sync | None, out: Path, bundled: list[dict], cooldown=COOLDOWN, retry=RETRY,
                 minutes=RUN_MINUTES, send_every=SEND_MINUTES):
        self.codal, self.sync, self.out, self.bundled = codal, sync, out, bundled
        self.cooldown, self.retry, self.minutes, self.send_every = cooldown, retry, minutes, send_every
        self.state = {'phase': 'idle', 'total': 0, 'done': 0, 'found': 0, 'now': '', 'until': 0, 'failed': 0, 'left': None, 'unsent': 0,
                      'sent': False, 'code': bool(sync and sync.code), 'reason': ''}
        self.stopping, self.thread = threading.Event(), None
        out.mkdir(parents=True, exist_ok=True)
        self.state['unsent'] = len(self.unsent())

    # ---- files: one per company, and the list of those already sent
    def path(self, item: dict) -> Path:
        return self.out / f"{re.sub(r'[^0-9a-zA-Z]', '-', item['id'])}.json.gz"

    def stored(self, item: dict) -> dict | None:
        try:
            return json.loads(gzip.decompress(self.path(item).read_bytes()))
        except (OSError, EOFError, ValueError):
            return None

    def sent(self) -> dict:
        try:
            return json.loads((self.out / 'sent.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}

    def unsent(self) -> list[Path]:
        sent = self.sent()
        return [f for f in sorted(self.out.glob('*.json.gz')) if sent.get(f.name) != f.stat().st_mtime_ns]

    def due(self, items: list[dict]) -> list[dict]:
        """Companies whose newest statement is not on this device yet."""
        waiting = []
        for item in items:
            record = self.stored(item)
            read_numbers = {str((record or {}).get('tried'))} | {str(s['letter'].get('TracingNo')) for s in (record or {}).get('statements') or []}
            letters = [s['letter'] for s in (record or {}).get('statements') or []]
            if letters and not any(map(page.period, letters)):
                record = None  # an earlier version took a subsidiary's report for the company's
            if record is None or item.get('letter') and str(item['letter'].get('TracingNo')) not in read_numbers:
                waiting.append(item)
        return waiting

    # ---- control
    def start(self, all_of_it: bool = False) -> None:
        if self.thread is None or not self.thread.is_alive():
            self.stopping.clear()
            self.state.update(phase='start', done=0, found=0, failed=0, sent=False, reason='')
            self.thread = threading.Thread(target=self._guard, args=(all_of_it,), daemon=True)
            self.thread.start()

    def stop(self) -> None:
        self.stopping.set()

    def _guard(self, all_of_it: bool) -> None:
        try:
            self.run(all_of_it)
        except Exception as exc:
            print(type(exc).__name__, exc, file=sys.stderr)
            self.state.update(phase='failed', reason=type(exc).__name__)

    def pause(self, phase: str, seconds: float) -> None:
        self.state.update(phase=phase, until=time.time() + seconds)
        self.stopping.wait(seconds)

    def run(self, all_of_it: bool = False) -> None:
        items = self.bundled
        if self.sync:
            try:
                items = self.sync.work()
            except (Unreachable, PermissionError, ValueError):
                pass  # the list that came with the program is older but usable
        waiting = self.due(items)
        self.state.update(total=len(waiting), left=len(waiting), phase='connect')
        ends = None if all_of_it else time.monotonic() + self.minutes * 60
        last_sent, busy = time.monotonic(), 0
        for item in waiting:
            errors = 0
            while not self.stopping.is_set() and not (ends and time.monotonic() > ends):
                self.state['now'] = item['symbol']
                try:
                    record, busy = company(self.codal, item), 0
                except Busy:
                    busy += 1
                    if not all_of_it:  # the next run goes on from here
                        self.state['reason'] = 'busy'
                        ends = 0.1
                        break
                    self.pause('busy', self.cooldown * (1, 4, 5)[min(busy, 3) - 1])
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
                record['fetched_at'] = datetime.now(timezone.utc).isoformat()
                part = self.path(item).with_suffix('.part')
                part.write_bytes(gzip.compress(json.dumps(record, ensure_ascii=False, separators=(',', ':')).encode()))
                part.replace(self.path(item))
                self.state.update(phase='work', done=self.state['done'] + 1, found=self.state['found'] + bool(record['statements']),
                                  left=self.state['left'] - 1, unsent=self.state['unsent'] + 1, reason='')
                break
            if self.stopping.is_set() or ends and time.monotonic() > ends:
                break
            if time.monotonic() - last_sent > self.send_every * 60:
                self.send()
                last_sent = time.monotonic()
        self.state['now'] = ''
        self.finish()

    def finish(self) -> None:
        self.send()
        self.state['phase'] = 'done'

    def send(self) -> None:
        """What the site has not seen yet, in one zip, also kept as codal-data.zip. A failure keeps it for next time."""
        files = self.unsent()
        self.state['unsent'] = len(files)
        if not files and all(x[-1] == 'ok' for x in self.codal.log):
            return  # with nothing read but trouble noted, the log alone goes
        marks = {f.name: f.stat().st_mtime_ns for f in files}
        memory = io.BytesIO()
        with zipfile.ZipFile(memory, 'w', zipfile.ZIP_STORED) as bundle:
            for file in files:
                bundle.write(file, file.name)
            bundle.writestr('log.txt', json.dumps(list(self.codal.log), ensure_ascii=False))
        try:
            (self.out.parent / 'codal-data.zip').write_bytes(memory.getvalue())
        except OSError:
            pass
        if not self.sync or not self.sync.code:
            return
        self.state['phase'] = 'sending'
        try:
            self.sync.send(memory.getvalue())
        except PermissionError:
            self.state.update(code=False, reason='code')
            return
        except Unreachable as exc:
            self.state['reason'] = f'send {exc}'
            return
        (self.out / 'sent.json').write_text(json.dumps({**self.sent(), **marks}), encoding='utf-8')
        self.state.update(unsent=len(self.unsent()), sent=True)


def serve(job: Job) -> str:
    html = (HERE / 'progress.html').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def _answer(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _state(self) -> None:
            self._answer(200, json.dumps({**job.state, 'minutes': job.minutes, 'folder': str(job.out.parent)}).encode(), 'application/json')

        def do_GET(self):
            if self.path == '/state':
                self._state()
            else:
                self._answer(200, html, 'text/html; charset=utf-8')

        def do_POST(self):
            if self.headers.get('X-V4') != '1':  # another web page cannot set this header
                self._answer(403, b'', 'text/plain')
                return
            body = self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 200)).decode('utf-8', 'replace').strip()
            running = job.thread is not None and job.thread.is_alive()
            if self.path == '/start':
                job.start(body == 'all')
            elif self.path == '/stop':
                job.stop()
            elif self.path == '/code' and job.sync and re.fullmatch(r'[A-Za-z0-9-]{8,64}', body):
                job.sync.code_file.write_text(body, encoding='utf-8')
                job.state['code'] = True
            if self.path in ('/code', '/send') and not running:
                job.stopping.clear()
                job.state['reason'] = ''
                job.thread = threading.Thread(target=job.finish, daemon=True)
                if job.unsent():
                    job.thread.start()
            self._state()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{server.server_port}/'


def bundled(path: Path = HERE / 'symbols.json') -> list[dict]:
    return json.loads(path.read_text(encoding='utf-8'))


def android(folder: str) -> str:
    """Called by the Android app: starts the page and gives its address."""
    home = Path(folder)
    return serve(Job(Codal(), Sync(SYNC, home / 'code.txt'), home / 'data', bundled()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--plain', action='store_true', help='no page; read everything that is due, send nothing')
    parser.add_argument('--symbols', type=Path, default=HERE / 'symbols.json')
    parser.add_argument('--out', type=Path, default=HERE / 'data')
    parser.add_argument('--search', default=SEARCH, help=argparse.SUPPRESS)  # the tests' stand-in for Codal
    parser.add_argument('--site', default=SITE, help=argparse.SUPPRESS)
    parser.add_argument('--gap', type=float, default=GAP, help=argparse.SUPPRESS)
    args = parser.parse_args()
    sync = None if args.plain else Sync(SYNC, HERE / 'code.txt')
    job = Job(Codal(args.search, args.site, args.gap), sync, args.out, bundled(args.symbols))
    if args.plain:
        job.run(all_of_it=True)
        print(f"{job.state['done']} read, {job.state['found']} with statements: codal-data.zip")
        return
    address = serve(job)
    print('Page:', address)
    print('Keep this window open while it works.')
    webbrowser.open(address)
    threading.Event().wait()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass

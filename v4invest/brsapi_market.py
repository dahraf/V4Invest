"""BrsApi market-wide services, one snapshot a day each, plus the Codal announcement feed.

Each service answers for the whole market in one request, so a day costs about a dozen requests:

- `index`: TSE (type 1) and IFB (type 2) headline indices and the selected TSE indices (type 3);
- `option`: every equity option on TSETMC (calls and puts, strike, expiry, open interest);
- `ime_futures`, `ime_option`, `ime_certificate`, `ime_fund`, `ime_physical`: Iran Mercantile
  Exchange futures, options, deposit certificates (gold, silver, rebar...), commodity funds and
  the physical market's trades of the day (producer, product, price, volume);
- `commodity`: world prices of precious and base metals and energy (USD);
- `bond`, `stock_futures`, `warehouse`, `housing`: debt securities (treasury bills, sukuk),
  futures on shares, warehouse certificates (saffron and others) and housing-loan rights, from the all-symbols service;
- fund NAVs, one request a fund (nav.py), in the evening run;
- `codal`: the newest Codal announcements, 20 a page; a run reads pages until it reaches an
  announcement already stored.

Order books are dropped before storing. Requests count against the same per-service daily
ledger as the per-symbol history (brsapi_history.usage.json); a run stops at the first failure.

Files on the data branch: brsapi/market/<YYYY-MM-DD>/<name>.json.gz (Tehran date; a later run on
the same day replaces the file) and brsapi/codal/announcements.json.gz (announcements of about the last six months).

    BRSAPI_KEY=... python -m v4invest.brsapi_market collect --store store/brsapi
"""
import argparse
import gzip
import json
import os
import re
import time
from datetime import datetime, time as dtime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from . import nav
from .brsapi import SETTLED_AFTER, SOURCE_ID, WEEKLY_CLOSED, _read
from .brsapi_history import SPACING_SECONDS, _ledger, _save_ledger
from .prices import MARKET_TZ
from .sources import MAX_BYTES, NoRedirect, require_admitted

BASE = 'https://Api.BrsApi.ir/'
CODAL_URL = 'https://api.brsapi.ir/Codal/v2/Announcement.php'
# name -> (ledger service, url, params)
SNAPSHOTS = {
    'index_tse': ('index', BASE + 'Tsetmc/Index.php', {'type': 1}),
    'index_ifb': ('index', BASE + 'Tsetmc/Index.php', {'type': 2}),
    'index_selected': ('index', BASE + 'Tsetmc/Index.php', {'type': 3}),
    'commodity': ('commodity', BASE + 'Market/Commodity.php', {}),
    'ime_certificate': ('ime_certificate', BASE + 'IME/Certificate.php', {}),
    'ime_fund': ('ime_fund', BASE + 'IME/Fund.php', {}),
    'ime_futures': ('ime_futures', BASE + 'IME/Futures.php', {}),
    'ime_physical': ('ime_physical', BASE + 'IME/Physical.php', {}),
    'ime_option': ('ime_option', BASE + 'IME/Option.php', {}),
    'option': ('option', BASE + 'Tsetmc/Option.php', {}),
    'bond': ('all_symbols', BASE + 'Tsetmc/AllSymbols.php', {'type': 4}),
    'stock_futures': ('all_symbols', BASE + 'Tsetmc/AllSymbols.php', {'type': 3}),
    'warehouse': ('all_symbols', BASE + 'Tsetmc/AllSymbols.php', {'type': 2}),
    'housing': ('all_symbols', BASE + 'Tsetmc/AllSymbols.php', {'type': 5}),
}
NAV_URL = BASE + 'Tsetmc/Nav.php'
NAV_MISSES = 3  # funds in a row without a NAV before the run gives up
# Free plan, per day (panel 2026-12-12); keep the same margin as the per-symbol services.
LIMITS = {'index': 95, 'commodity': 1400, 'codal': int(os.environ.get('BRSAPI_DAILY_LIMIT') or 18)}
DEFAULT_LIMIT = int(os.environ.get('BRSAPI_DAILY_LIMIT') or 18)
_BOOK = re.compile(r'^(?:call_|put_)?(?:[zqp][do]\d|qd\d|pd\d|po\d|qo\d|zd\d|zo\d)$')


class Stop(Exception):
    """A request failed; end the run without further requests."""


def _strip(value):
    """Drop order-book fields (best bids and offers) and the account echo."""
    if isinstance(value, list):
        return [_strip(v) for v in value]
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if not _BOOK.match(k) and k not in ('account', 'request')}
    return value


def _get(url: str, params: dict, key: str):
    request = Request(f'{url}?{urlencode({"key": key, **params})}',
                      headers={'Accept': 'application/json', 'User-Agent': 'V4Invest/0.1 (research; read-only)'})
    label = url.rsplit('/', 2)[-2] + '/' + url.rsplit('/', 1)[-1]
    try:
        with build_opener(NoRedirect()).open(request, timeout=90) as response:
            body = response.read(MAX_BYTES + 1)
    except HTTPError as exc:  # never echo the URL: it carries the key
        raise Stop(f'{label}: HTTP {exc.code}') from None
    except URLError as exc:
        raise Stop(f'{label}: unreachable ({type(exc.reason).__name__})') from None
    if len(body) > MAX_BYTES:
        raise Stop(f'{label}: response too large')
    try:
        payload = json.loads(body.decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise Stop(f'{label}: not JSON ({len(body)} bytes)') from None
    if isinstance(payload, dict) and (str(payload.get('successful')).lower() == 'false' or payload.get('status') == 'error'):
        raise Stop(f"{label}: {str(payload.get('message_error') or payload.get('status'))[:120]}")
    return payload


def items(payload) -> list:
    """The list inside a response: a bare list, or the `data` list of an envelope."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get('data'), list):
        return payload['data']
    return []


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with gzip.open(tmp, 'wt', encoding='utf-8', compresslevel=9) as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, separators=(',', ':')))
    tmp.replace(path)


def merge_codal(old: list[dict], new: list[dict]) -> tuple[list[dict], int]:
    """Announcements by tracing number, newest first, about 180 days deep; returns (all, added)."""
    seen = {str(a.get('tracing_no')): a for a in old if a.get('tracing_no') is not None}
    added = 0
    for a in new:
        no = a.get('tracing_no') if isinstance(a, dict) else None
        if no is not None and str(no) not in seen:
            seen[str(no)] = a
            added += 1
    rows = sorted(seen.values(), key=lambda a: (str(a.get('date_send') or ''), str(a.get('time_send') or ''),
                                                 str(a.get('tracing_no'))), reverse=True)
    cut = _jalali_cutoff(rows)
    return [a for a in rows if not cut or str(a.get('date_send') or '') >= cut], added


def _jalali_cutoff(rows: list[dict]) -> str | None:
    """Codal dates are Jalali text (1405-09-21); keep about 180 days behind the newest one."""
    if not rows or not re.match(r'^\d{4}-\d{2}-\d{2}$', str(rows[0].get('date_send') or '')):
        return None
    y, m, d = (int(x) for x in str(rows[0]['date_send']).split('-'))
    m -= 6
    if m < 1:
        m, y = m + 12, y - 1
    return f'{y:04d}-{m:02d}-{d:02d}'


def phase(moment: datetime) -> int:
    """0 before the stock market's close settles, 1 after it, 2 after the commodity exchange
    closes (17:00 Tehran); no snapshots on Thursday and Friday."""
    local = moment.astimezone(MARKET_TZ)
    if local.weekday() in WEEKLY_CLOSED or local.time() < SETTLED_AFTER:
        return 0
    return 2 if local.time() >= dtime(17, 0) else 1


def collect(store: Path, key: str, *, now: datetime | None = None, sleep=time.sleep,
            codal_pages: int = 3) -> dict:
    """Runs every half hour on trading days. Snapshots are taken once after the stock market's
    close and once after the commodity exchange's close; each run reads the newest Codal pages
    until it reaches a known announcement."""
    require_admitted(SOURCE_ID)
    if not key or not key.strip():
        raise ValueError('BRSAPI_KEY is not set')
    key = key.strip()
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(MARKET_TZ).date().isoformat()
    used = _ledger(store, now)
    done = {'snapshots': [], 'codal_pages': 0, 'codal_added': 0, 'requests': 0, 'stopped': None}

    def spend(service: str) -> bool:
        if used.get(service, 0) >= LIMITS.get(service, DEFAULT_LIMIT):
            return False
        if done['requests']:
            sleep(SPACING_SECONDS)
        used[service] = used.get(service, 0) + 1  # a failed request still counts
        _save_ledger(store, now, used)
        done['requests'] += 1
        return True

    try:
        current = phase(now)
        for name, (service, url, params) in SNAPSHOTS.items():
            target = store / 'market' / day / f'{name}.json.gz'
            if not current or (target.exists() and phase(datetime.fromisoformat(_read(target)['observed_at'])) >= current):
                continue  # before the close, or already taken in this phase
            if not spend(service):
                continue
            payload = _strip(_get(url, params, key))
            _write(target,
                   {'source_id': SOURCE_ID, 'service': name, 'observed_at': now.isoformat(), 'payload': payload})
            done['snapshots'].append(name)
        path = store / 'codal' / 'announcements.json.gz'
        known = _read(path)['announcements'] if path.exists() else []
        known_ids = {str(a.get('tracing_no')) for a in known}
        for page in range(1, codal_pages + 1):  # half-hourly runs share the daily Codal quota
            if not spend('codal'):
                break
            batch = items(_get(CODAL_URL, {'page': page}, key))
            known, added = merge_codal(known, batch)
            done['codal_pages'] += 1
            done['codal_added'] += added
            if not batch or any(str(a.get('tracing_no')) in known_ids for a in batch):
                break  # reached what we already have
        _write(path, {'source_id': SOURCE_ID, 'updated_at': now.isoformat(), 'announcements': known})
        if current == 2:  # last: a refused NAV must not cost the announcements
            done['navs'] = _collect_navs(store, key, now, spend)
    except Stop as exc:
        done['stopped'] = str(exc)
    return done


def _collect_navs(store: Path, key: str, now: datetime, spend) -> int:
    known, funds = nav.load(store), nav.quotes(store, items((latest(store, 'ime_fund') or (0, 0, []))[2]))
    read = misses = 0
    today = now.astimezone(timezone.utc).date().isoformat()
    for symbol in nav.order(funds, known, today, DEFAULT_LIMIT):
        if misses >= NAV_MISSES or not spend('nav'):
            break
        try:
            row = nav.reading(_get(NAV_URL, {'l18': funds[symbol]['symbol']}, key), funds[symbol]['price'], now)
        except Stop as exc:
            if 'HTTP 400' not in str(exc) and 'HTTP 404' not in str(exc):  # quota or outage, not this fund
                _write(store / nav.PATH, {'source_id': SOURCE_ID, 'funds': known})
                raise
            row = None
        nav.add(known, symbol, row, now)
        read, misses = read + bool(row), 0 if row else misses + 1
    if read:
        _write(store / nav.PATH, {'source_id': SOURCE_ID, 'funds': known})
    return read


def latest(store: Path, name: str):
    """The newest stored snapshot of a service, as (day, observed_at, payload), or None."""
    days = sorted((store / 'market').glob(f'*/{name}.json.gz'))
    if not days:
        return None
    record = _read(days[-1])
    return days[-1].parent.name, record['observed_at'], record['payload']


def series(store: Path, name: str) -> list[tuple[str, object]]:
    """Every stored day of a service, oldest first, as (day, payload)."""
    return [(p.parent.name, _read(p)['payload']) for p in sorted((store / 'market').glob(f'*/{name}.json.gz'))]


def codal(store: Path) -> list[dict]:
    path = store / 'codal' / 'announcements.json.gz'
    return _read(path)['announcements'] if path.exists() else []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('collect')
    run.add_argument('--store', type=Path, required=True)
    args = parser.parse_args()
    result = collect(args.store, os.environ.get('BRSAPI_KEY', ''))
    print(f'market collect: {result}')


if __name__ == '__main__':
    main()

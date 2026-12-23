"""BrsApi per-symbol history and profile, filled a little every trading day.

The daily all-symbols snapshot (brsapi.py) only gives today. This module adds, per instrument:

- `candles`: adjusted daily OHLCV (Candlestick.php type 3), for trend and risk scores;
- `flows`: daily individual/institutional history with rial values (History.php type 1);
- `symbol`: profile with exchange EPS, P/E, group P/E, P/S, board, sub-industry, English name,
  52-week range and monthly average volume (Symbol.php);
- `holders`: shareholders over 1% (Shareholder.php).

Each run spends a request budget on what the scores need: shares first (main board, largest market
value first), then funds that are not fixed-income. Secondary boards, rights, bonds, certificates
and fixed-income funds never use the quota. Instruments with no history or profile come first, then
adjusted histories fetched before a capital increase or dividend, then profiles older than 30 days
and histories older than 120 days. (A stale history is not urgent: prices.best_history rescales it
with the exchange's own previous close.) A run stops at the first failed request, so a
quota or outage never turns into a burst of bad requests (which BrsApi penalizes).

Files, one per instrument code on the data branch: brsapi/history/<code>.json.gz and
brsapi/info/<code>.json.gz.

    BRSAPI_KEY=... python -m v4invest.brsapi_history refresh --store store/brsapi --budget 400
"""
import argparse
import gzip
import json
import os
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .brsapi import SOURCE_ID, _count, _num, _price, _read, _rows, _text, instrument_id, stored_days, trade_date
from .catalog import fund_kind, import_catalog, instrument_kind, secondary_listings
from .flows import import_flows
from .prices import MARKET_TZ, action_factor, import_prices
from .quotes import import_holders, import_quotes, initialize_holders
from .sources import MAX_BYTES, NoRedirect, require_admitted

BASE = 'https://Api.BrsApi.ir/Tsetmc/'
SERVICES = {  # name -> (path, fixed params)
    'candles': ('Candlestick.php', {'type': 3}),
    'flows': ('History.php', {'type': 1}),
    'symbol': ('Symbol.php', {}),
    'holders': ('Shareholder.php', {}),
}
GROUPS = {'history': ('candles', 'flows'), 'info': ('symbol', 'holders')}
PROFILE_SOURCE = 'brsapi_symbol'  # catalog/quotes from the profile service, merged by ISIN
KEEP_ROWS = 750  # about three trading years per series, kept in the store
# Loaded into the site database: what scoring needs (200-day average, 240-day drawdown) and the
# 120-day chart for prices; 20 days for flow scores (with room for gaps).
LOAD_PRICE_ROWS, LOAD_FLOW_ROWS = 260, 60
INFO_MAX_AGE = timedelta(days=30)
HISTORY_MAX_AGE = timedelta(days=120)
# Free plan: each service (Candlestick, History, Symbol, Shareholder) allows 20 requests a day,
# counted per account. Keep a margin for manual checks; the ledger survives across runs.
DAILY_LIMIT = int(os.environ.get('BRSAPI_DAILY_LIMIT') or 18)
LEDGER = 'usage.json'
SPACING_SECONDS = 1.2  # BrsApi: at least 300 ms between requests, 300 requests per 5 minutes


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, 'wt', encoding='utf-8', compresslevel=9) as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, separators=(',', ':')))


def _code(row: dict) -> str | None:
    iid = instrument_id(row, _text(row.get('l18')) or '')
    return iid[4:] if iid.startswith('tse:') else None


def _age(store: Path, group: str, code: str, now: datetime) -> timedelta | None:
    path = store / group / f'{code}.json.gz'
    if not path.exists():
        return None
    return now - datetime.fromisoformat(_read(path)['fetched_at'])


# --- planning -------------------------------------------------------------------------------

def stale_adjustment(previous: list[dict], latest: list[dict]) -> set[str]:
    """Codes whose reported yesterday price is below the previous stored close: the exchange
    adjusted the price (capital increase, dividend, split), so stored adjusted history is stale.
    Only meaningful when `previous` is the trading day right before `latest`."""
    closes = {_code(r): _num(r.get('pc')) for r in previous}
    stale = set()
    for row in latest:
        code, yesterday = _code(row), _num(row.get('py'))
        before = closes.get(code)
        if code and yesterday and before and action_factor(yesterday, before):
            stale.add(code)
    # When most prices moved, a session between the two days is missing: that says nothing.
    return set() if len(latest) >= 20 and len(stale) > len(latest) / 4 else stale


def candidates(latest: list[dict]) -> list[dict]:
    """The instruments worth the daily quota, in order: shares by market value, then funds whose
    price moves (not fixed-income) by traded value; main boards only."""
    rows = [r for r in latest if _code(r) and _text(r.get('l18'))]
    folded = secondary_listings([{'instrument_id': _code(r), 'symbol': _text(r['l18']), 'isin': _text(r.get('isin'))}
                                 for r in rows])
    ranked = []
    for row in rows:
        kind = instrument_kind(_text(row.get('isin'))) or 'stock'
        if _code(row) in folded:
            continue
        if kind == 'stock':
            ranked.append((0, -(_num(row.get('mv')) or 0), -(_num(row.get('tval')) or 0), row))
        elif kind == 'fund' and fund_kind(_text(row.get('l30'))) != 'fixed_income':
            ranked.append((1, -(_num(row.get('tval')) or 0), 0, row))
    ranked.sort(key=lambda item: item[:3])
    return [item[3] for item in ranked]


def _ledger(store: Path, now: datetime) -> dict:
    """Requests already spent today (Tehran date) per service."""
    path = store / LEDGER
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    day = now.astimezone(MARKET_TZ).date().isoformat()
    return {s: int(n) for s, n in data.get(day, {}).items()} if isinstance(data, dict) else {}


def _save_ledger(store: Path, now: datetime, used: dict) -> None:
    day = now.astimezone(MARKET_TZ).date().isoformat()
    store.mkdir(parents=True, exist_ok=True)
    (store / LEDGER).write_text(json.dumps({day: used}, sort_keys=True) + '\n', encoding='utf-8')


def remaining(store: Path, now: datetime, limit: int | None = None) -> dict:
    limit = DAILY_LIMIT if limit is None else limit
    used = _ledger(store, now)
    return {s: max(0, limit - used.get(s, 0)) for s in SERVICES}


def plan(store: Path, budget: int, now: datetime, left: dict | None = None) -> list[tuple[str, str, str]]:
    """(code, symbol, group) tasks in priority order, within the request budget and what each
    service has left of its daily limit."""
    days = stored_days(store)
    if not days:
        return []
    latest = _rows(days[-1][1]['payload'])
    stale_since: dict[str, datetime] = {}  # code -> when we last saw its price adjusted
    for (_, before), (_, after) in zip(days, days[1:]):
        for code in stale_adjustment(_rows(before['payload']), _rows(after['payload'])):
            stale_since[code] = datetime.fromisoformat(after['observed_at'])
    tiers: list[list[tuple[str, str, str]]] = [[], [], [], [], []]
    for row in candidates(latest):
        code, symbol = _code(row), _text(row.get('l18'))
        first = 0 if (instrument_kind(_text(row.get('isin'))) or 'stock') == 'stock' else 2
        history_age, info_age = _age(store, 'history', code, now), _age(store, 'info', code, now)
        if history_age is None:
            tiers[first].append((code, symbol, 'history'))
        elif code in stale_since and now - history_age < stale_since[code]:
            tiers[1].append((code, symbol, 'history'))
        elif history_age > HISTORY_MAX_AGE:
            tiers[4].append((code, symbol, 'history'))
        if info_age is None:
            tiers[first].append((code, symbol, 'info'))
        elif info_age > INFO_MAX_AGE:
            tiers[3].append((code, symbol, 'info'))
    left = dict(remaining(store, now) if left is None else left)
    tasks, cost = [], 0
    for task in (t for tier in tiers for t in tier):
        services = GROUPS[task[2]]
        if cost + len(services) > budget:
            break
        if any(left.get(s, 0) < 1 for s in services):
            continue  # this group's quota is spent today; the other group may still fit
        tasks.append(task)
        cost += len(services)
        for s in services:
            left[s] -= 1
    return tasks


# --- fetching -------------------------------------------------------------------------------

class Stop(Exception):
    """A request failed; end the run without further requests."""


def _get(service: str, symbol: str, key: str):
    path, fixed = SERVICES[service]
    query = urlencode({'key': key, **fixed, 'l18': symbol})
    request = Request(f'{BASE}{path}?{query}',
                      headers={'Accept': 'application/json', 'User-Agent': 'V4Invest/0.1 (research; read-only)'})
    try:
        with build_opener(NoRedirect()).open(request, timeout=60) as response:
            body = response.read(MAX_BYTES + 1)
    except HTTPError as exc:  # never echo the URL: it carries the key
        raise Stop(f'{service} {symbol}: HTTP {exc.code}') from None
    except URLError as exc:
        raise Stop(f'{service} {symbol}: unreachable ({type(exc.reason).__name__})') from None
    if len(body) > MAX_BYTES:
        raise Stop(f'{service} {symbol}: response too large')
    try:
        payload = json.loads(body.decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise Stop(f'{service} {symbol}: not JSON ({len(body)} bytes)') from None
    if isinstance(payload, dict) and (payload.get('successful') is False or payload.get('status') == 'error'):
        raise Stop(f"{service} {symbol}: {str(payload.get('message_error') or payload.get('message'))[:120]}")
    return payload


def _trim(rows, field='date'):
    if not isinstance(rows, list):
        return rows
    dated = [r for r in rows if isinstance(r, dict) and trade_date(r.get(field))]
    dated.sort(key=lambda r: trade_date(r[field]))
    return dated[-KEEP_ROWS:]


def refresh(store: Path, key: str, budget: int, *, now: datetime | None = None, sleep=time.sleep) -> dict:
    require_admitted(SOURCE_ID)
    if not key or not key.strip():
        raise ValueError('BRSAPI_KEY is not set')
    now = now or datetime.now(timezone.utc)
    tasks = plan(store, budget, now)
    used = _ledger(store, now)
    done = {'history': 0, 'info': 0, 'requests': 0, 'stopped': None, 'planned': len(tasks)}
    for code, symbol, group in tasks:
        record = {'code': code, 'symbol': symbol}
        try:
            for service in GROUPS[group]:
                if done['requests']:
                    sleep(SPACING_SECONDS)
                used[service] = used.get(service, 0) + 1  # a failed request still counts
                _save_ledger(store, now, used)
                payload = _get(service, symbol, key.strip())
                done['requests'] += 1
                if service == 'candles':
                    payload = _trim(payload.get('candle_daily_adjusted') if isinstance(payload, dict) else None)
                elif service == 'flows':
                    payload = _trim(payload)
                record[service] = payload
        except Stop as exc:
            done['stopped'] = str(exc)
            break
        record['fetched_at'] = datetime.now(timezone.utc).isoformat() if now is None else now.isoformat()
        _write(store / group / f'{code}.json.gz', record)
        done[group] += 1
    return done


# --- loading into the database --------------------------------------------------------------

def _market_day(stamp: str) -> date:
    return datetime.fromisoformat(stamp).astimezone(MARKET_TZ).date()


def _candle_rows(iid: str, candles, until: date) -> list[dict]:
    rows = []
    for c in candles or []:
        day = trade_date(c.get('date')) if isinstance(c, dict) else None
        close = _price(c.get('close')) if day else None
        if not day or day > until or close is None:
            continue
        row = {'instrument_id': iid, 'trade_date': day.isoformat(), 'currency': 'IRR', 'adjustment': 'adjusted',
               'open': _price(c.get('open')), 'high': _price(c.get('high')), 'low': _price(c.get('low')),
               'close': close, 'volume': _count(c.get('volume'))}
        low, high = row['low'], row['high']
        if low and high and (Decimal(low) > Decimal(high) or not all(
                Decimal(low) <= Decimal(row[f]) <= Decimal(high) for f in ('open', 'close') if row[f])):
            row['low'] = row['high'] = None
        rows.append(row)
    return rows


def _flow_rows(iid: str, flows, until: date) -> list[dict]:
    rows = []
    for f in flows or []:
        day = trade_date(f.get('date')) if isinstance(f, dict) else None
        if not day or day > until:
            continue
        row = {'instrument_id': iid, 'trade_date': day.isoformat(), 'currency': 'IRR'}
        for who, tag in (('individual', 'I'), ('institutional', 'N')):
            for side, word in (('buy', 'Buy'), ('sell', 'Sell')):
                row[f'{who}_{side}_volume'] = _count(f.get(f'{word}_{tag}_Volume'))
                row[f'{who}_{side}_value'] = _price(f.get(f'{word}_{tag}_Value'))
                row[f'{who}_{side}_count'] = _count(f.get(f'{word}_Count{tag}'))
        volumes = [row[f'{w}_{s}_volume'] for w in ('individual', 'institutional') for s in ('buy', 'sell')]
        if any(v is None for v in volumes):
            continue
        if int(volumes[0]) + int(volumes[2]) != int(volumes[1]) + int(volumes[3]) or int(volumes[0]) + int(volumes[2]) == 0:
            continue
        rows.append(row)
    return rows


def _decimal_text(value) -> str | None:
    number = _num(value)
    return None if number is None else format(number.normalize(), 'f')


def load_history(db: sqlite3.Connection, record: dict) -> int:
    iid, stamp = f"tse:{record['code']}", record['fetched_at']
    until = _market_day(stamp)
    prices = _candle_rows(iid, record.get('candles'), until)[-LOAD_PRICE_ROWS:]
    if prices:
        import_prices(db, SOURCE_ID, BASE + SERVICES['candles'][0], stamp, prices)
    flows = _flow_rows(iid, record.get('flows'), until)[-LOAD_FLOW_ROWS:]
    if flows:
        import_flows(db, SOURCE_ID, BASE + SERVICES['flows'][0], stamp, flows)
    return len(prices)


def load_info(db: sqlite3.Connection, record: dict) -> None:
    initialize_holders(db)
    iid, stamp, info = f"tse:{record['code']}", record['fetched_at'], record.get('symbol')
    if isinstance(info, dict) and _text(info.get('l18')) and _text(info.get('l30')):
        entry = {'instrument_id': iid, 'symbol': _text(info['l18']), 'name': _text(info['l30']), 'aliases': []}
        for field, key in (('isin', 'isin'), ('market', 'm_board'), ('sector', 'cs'), ('industry', 'cs_sub'),
                           ('name_en', 'l30_en')):
            if _text(info.get(key)):
                entry[field] = _text(info[key])
        import_catalog(db, PROFILE_SOURCE, BASE + SERVICES['symbol'][0], stamp, [entry])
        day = trade_date(info.get('date_update')) or _market_day(stamp)
        quote = {'instrument_id': iid, 'trade_date': min(day, _market_day(stamp)).isoformat(),
                 'market_value': _price(info.get('mv')), 'shares': _count(info.get('z')),
                 'reported_eps': _decimal_text(info.get('eps')), 'reported_pe': _decimal_text(info.get('pe')),
                 'free_float_pct': _decimal_text(info.get('ff')), 'group_pe': _decimal_text(info.get('g_pe')),
                 'price_to_sales': _decimal_text(info.get('ps')), 'high_1y': _price(info.get('pmax_1y')),
                 'low_1y': _price(info.get('pmin_1y')), 'avg_volume_1m': _count(info.get('tvol_avg_1m'))}
        import_quotes(db, PROFILE_SOURCE, BASE + SERVICES['symbol'][0], stamp, [quote])
    holders = record.get('holders')
    if isinstance(holders, list) and holders:
        try:
            import_holders(db, PROFILE_SOURCE, BASE + SERVICES['holders'][0], stamp, iid, holders)
        except ValueError:
            pass  # malformed holder list: keep the rest of the profile


def build(store: Path, db: sqlite3.Connection) -> dict:
    totals = {'history': 0, 'info': 0}
    for path in sorted((store / 'history').glob('*.json.gz')):
        load_history(db, _read(path))
        totals['history'] += 1
    for path in sorted((store / 'info').glob('*.json.gz')):
        load_info(db, _read(path))
        totals['info'] += 1
    return totals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('refresh')
    run.add_argument('--store', type=Path, required=True)
    run.add_argument('--budget', type=int, default=int(os.environ.get('BRSAPI_HISTORY_BUDGET') or 400))
    args = parser.parse_args()
    result = refresh(args.store, os.environ.get('BRSAPI_KEY', ''), max(0, args.budget))
    have = {g: len(list((args.store / g).glob('*.json.gz'))) for g in GROUPS}
    left = remaining(args.store, datetime.now(timezone.utc))
    print(f"history refresh: {result}; left today={left}; instruments with history={have['history']} profile={have['info']}")


if __name__ == '__main__':
    main()

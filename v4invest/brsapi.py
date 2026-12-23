"""BrsApi.ir adapter: one all-symbols snapshot of the Tehran markets per trading day.

BrsApi states that it serves TSETMC data for every Bourse and Farabourse symbol and needs a free
key. The snapshot has the TSETMC instrument code (`id`), ISIN, today's prices, volume, value, trade
count, individual/institutional volumes and counts, market value, shares, reported EPS/P/E and the
order book, but no trade date and no history. History therefore grows one trading day per collection.

Trade date: the response carries none, so a snapshot counts as the observation's market day only if
it was taken Saturday to Wednesday (Tehran) and differs from the last stored day; an unchanged
snapshot means the market did not trade (holiday). A row's own `ltd`, if a future response has it,
wins.

    BRSAPI_KEY=... python -m v4invest.brsapi collect --out store/brsapi   # writes YYYY-MM-DD.json.gz
    python -m v4invest.brsapi build --store store/brsapi --db data/live.sqlite3

The daily file holds the raw response without the five order-book levels (not used, two thirds of the
size), plus the observation time and the trade date assigned, so the database can always be rebuilt.
The key is never part of it.
"""
import argparse
import gzip
import json
import os
import sqlite3
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .catalog import import_catalog, instrument_kind
from .dossier import initialize_all
from .flows import import_flows
from .market_calendar import jalali_to_gregorian
from .prices import MARKET_TZ, import_prices
from .quotes import import_quotes, initialize_quotes
from .sources import MAX_BYTES, NoRedirect, require_admitted

SOURCE_ID = 'brsapi'
ENDPOINT = 'https://Api.BrsApi.ir/Tsetmc/AllSymbols.php'  # base moved from BrsApi.ir/Api on 1405/02/05
EVIDENCE_URL = ENDPOINT  # the key is a credential and never stored
_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')


# --- parsing --------------------------------------------------------------------------------

def _rows(payload) -> list[dict]:
    """The symbol list, whether the response is a bare list or wraps it in an object."""
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        lists = [v for v in payload.values() if isinstance(v, list)]
        if len(lists) != 1:
            raise ValueError('Unexpected BrsApi response shape')
        rows = lists[0]
    else:
        raise ValueError('Unexpected BrsApi response shape')
    rows = [r for r in rows if isinstance(r, dict)]
    if not rows:
        raise ValueError('Empty BrsApi response')
    return rows


def _num(value) -> Decimal | None:
    """Exact decimal from int, numeric string or float text; None for missing or non-numeric."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip().translate(_DIGITS).replace(',', ''))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = ' '.join(value.split())
    return text or None


def _price(value) -> str | None:
    number = _num(value)
    return format(number.normalize(), 'f') if number is not None and number > 0 else None


def _count(value) -> str | None:
    number = _num(value)
    if number is None or number < 0 or number != number.to_integral_value():
        return None
    return str(int(number))


def trade_date(value) -> date | None:
    """BrsApi `ltd` is a Jalali date such as 1402-9-28 (or with slashes)."""
    text = _text(value)
    if not text:
        return None
    parts = text.translate(_DIGITS).replace('/', '-').split('-')
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return jalali_to_gregorian(*map(int, parts))
    except ValueError:
        return None


def instrument_id(row: dict, symbol: str) -> str:
    """TSETMC instrument code when given (stable across renames), else the symbol."""
    code = _text(row.get('id')) if isinstance(row.get('id'), str) else (
        str(row['id']) if isinstance(row.get('id'), int) and not isinstance(row.get('id'), bool) else None)
    return f'tse:{code}' if code and code.isdigit() else f'brs:{symbol}'


DEPTH = {f'{k}{n}' for k in ('zd', 'qd', 'pd', 'zo', 'qo', 'po') for n in range(1, 6)}
WEEKLY_CLOSED = (3, 4)  # Thursday, Friday
# Continuous trading ends 12:30 Tehran; closing prices settle shortly after. Snapshots taken earlier
# are intraday and never stored as the day's record.
SETTLED_AFTER = time(12, 45)
# Until the next session opens the snapshot still shows the last session's settled close, so an
# early-morning run (or one on Thursday or Friday) records that day. TSETMC prepares the new day
# from the pre-opening at 08:30, so morning snapshots count only before 07:30.
REOPENS_BEFORE = time(7, 30)
MIN_TRADED = 100  # a morning snapshot with fewer traded symbols was already reset: not stored


def recorded_day(observed_at: str) -> date | None:
    """The market day whose settled close a snapshot taken now shows, or None during a session."""
    local = datetime.fromisoformat(observed_at).astimezone(MARKET_TZ)
    day = local.date()
    if day.weekday() not in WEEKLY_CLOSED:
        if local.time() >= SETTLED_AFTER:
            return day
        if local.time() >= REOPENS_BEFORE:
            return None  # the session is about to start or running: intraday numbers
    day -= timedelta(days=1)
    while day.weekday() in WEEKLY_CLOSED:
        day -= timedelta(days=1)
    return day


def repeats(earlier, payload) -> bool:
    """True when a snapshot shows the earlier day's trading again (a closed market). The feed keeps
    the last session's numbers but may add or reset some symbols overnight, so an exact comparison
    is not enough: on real trading days under 3% of traded symbols match, on a closed day over 90%."""
    before = {str(r.get('l18')): (str(r.get('tno')), str(r.get('tvol')), str(r.get('pc'))) for r in _rows(earlier)}
    traded = [r for r in _rows(payload) if (_num(r.get('tno')) or 0) > 0]
    same = sum(1 for r in traded if before.get(str(r.get('l18'))) == (str(r.get('tno')), str(r.get('tvol')), str(r.get('pc'))))
    return not traded or same * 2 > len(traded)


def stored_days(store: Path) -> list[tuple[Path, dict]]:
    """Stored trading days, oldest first, without days that only repeat the one before."""
    out: list[tuple[Path, dict]] = []
    for path in sorted(store.glob('*.json.gz')):
        day = _read(path)
        if not out or not repeats(out[-1][1]['payload'], day['payload']):
            out.append((path, day))
    return out


def normalize(payload, observed_at: str, day: date | None = None) -> dict:
    """Split one snapshot into contract rows. `day` is the trade date for rows without `ltd`.
    Rows that fail a check are left out and counted."""
    market_day = datetime.fromisoformat(observed_at).astimezone(MARKET_TZ).date()
    out = {'catalog': [], 'prices': [], 'flows': [], 'quotes': [],
           'skipped': {'no_symbol': 0, 'duplicate_symbol': 0, 'no_trade_date': 0, 'future_date': 0,
                       'no_close': 0, 'not_traded': 0, 'range_dropped': 0, 'flows_unbalanced': 0}}
    seen = set()
    for row in _rows(payload):
        symbol, name = _text(row.get('l18')), _text(row.get('l30'))
        if not symbol or not name:
            out['skipped']['no_symbol'] += 1
            continue
        if symbol in seen:
            out['skipped']['duplicate_symbol'] += 1
            continue
        seen.add(symbol)
        iid = instrument_id(row, symbol)
        entry = {'instrument_id': iid, 'symbol': symbol, 'name': name, 'aliases': []}
        isin = _text(row.get('isin'))
        if isin and len(isin) == 12 and isin.isalnum():
            entry['isin'] = isin.upper()
            kind = instrument_kind(entry['isin'])
            if kind:
                entry['instrument_type'] = kind
        if _text(row.get('m')):
            entry['market'] = _text(row.get('m'))
        if _text(row.get('cs')):
            entry['sector'] = _text(row.get('cs'))
        out['catalog'].append(entry)
        row_day = trade_date(row.get('ltd')) if row.get('ltd') else day
        if row_day is None:
            out['skipped']['no_trade_date'] += 1
            continue
        if row_day > market_day:
            out['skipped']['future_date'] += 1
            continue
        stamp = row_day.isoformat()
        price = {'instrument_id': iid, 'trade_date': stamp, 'currency': 'IRR', 'adjustment': 'unadjusted',
                 'open': _price(row.get('pf')), 'high': _price(row.get('pmax')), 'low': _price(row.get('pmin')),
                 'close': _price(row.get('pc')), 'last': _price(row.get('pl')),
                 'volume': _count(row.get('tvol')), 'trade_count': _count(row.get('tno')),
                 'value': _price(row.get('tval'))}
        if price['close'] is None:
            out['skipped']['no_close'] += 1
            continue
        if price['trade_count'] == '0' or price['volume'] == '0':
            out['skipped']['not_traded'] += 1  # listed but no trade that day: no price row for it
            continue
        low, high = price['low'], price['high']
        if low and high:
            inside = all(Decimal(low) <= Decimal(price[f]) <= Decimal(high)
                         for f in ('open', 'close', 'last') if price[f] is not None)
            if Decimal(low) > Decimal(high) or not inside:
                # The closing price can sit outside the day's trades (thin trading); keep the close
                # and drop the range rather than invent one.
                price['low'] = price['high'] = None
                out['skipped']['range_dropped'] += 1
        out['prices'].append(price)
        flow = {'instrument_id': iid, 'trade_date': stamp, 'currency': 'IRR',
                'individual_buy_volume': _count(row.get('Buy_I_Volume')),
                'individual_sell_volume': _count(row.get('Sell_I_Volume')),
                'institutional_buy_volume': _count(row.get('Buy_N_Volume')),
                'institutional_sell_volume': _count(row.get('Sell_N_Volume')),
                'individual_buy_count': _count(row.get('Buy_CountI')),
                'individual_sell_count': _count(row.get('Sell_CountI')),
                'institutional_buy_count': _count(row.get('Buy_CountN')),
                'institutional_sell_count': _count(row.get('Sell_CountN'))}
        volumes = [flow[k] for k in flow if k.endswith('_volume')]
        if all(v is not None for v in volumes):
            buy = int(flow['individual_buy_volume']) + int(flow['institutional_buy_volume'])
            sell = int(flow['individual_sell_volume']) + int(flow['institutional_sell_volume'])
            if buy == sell and buy > 0:
                out['flows'].append(flow)
            elif buy != sell:
                out['skipped']['flows_unbalanced'] += 1
        quote = {'instrument_id': iid, 'trade_date': stamp,
                 'market_value': _price(row.get('mv')), 'shares': _count(row.get('z')),
                 'reported_eps': None if _num(row.get('eps')) is None else format(_num(row.get('eps')).normalize(), 'f'),
                 'reported_pe': None if _num(row.get('pe')) is None else format(_num(row.get('pe')).normalize(), 'f'),
                 'free_float_pct': None if _num(row.get('ff')) is None else format(_num(row.get('ff')).normalize(), 'f'),
                 'yesterday_close': _price(row.get('py')), 'limit_low': _price(row.get('tmin')),
                 'limit_high': _price(row.get('tmax')), 'base_volume': _count(row.get('bvol'))}
        out['quotes'].append(quote)
    return out


def load(db: sqlite3.Connection, payload, observed_at: str, day: date | None = None) -> dict:
    """Import one snapshot; returns counts."""
    initialize_all(db)
    initialize_quotes(db)
    data = normalize(payload, observed_at, day)
    if data['catalog']:
        import_catalog(db, SOURCE_ID, EVIDENCE_URL, observed_at, data['catalog'])
    for rows, importer in ((data['prices'], import_prices), (data['flows'], import_flows),
                           (data['quotes'], import_quotes)):
        if rows:
            importer(db, SOURCE_ID, EVIDENCE_URL, observed_at, rows)
    return {k: len(v) for k, v in data.items() if isinstance(v, list)} | {'skipped': data['skipped']}


# --- daily store ----------------------------------------------------------------------------

def _read(path: Path) -> dict:
    with gzip.open(path, 'rt', encoding='utf-8') as handle:
        return json.load(handle)


def trading_day_of(store: Path, payload, observed_at: str) -> date | None:
    """The market day this snapshot records, or None when it shows no new trading."""
    local = datetime.fromisoformat(observed_at).astimezone(MARKET_TZ)
    dated = {trade_date(r.get('ltd')) for r in _rows(payload) if r.get('ltd')}
    if dated and local.time() >= SETTLED_AFTER and local.date() in dated:
        return local.date()  # the rows' own trade date settles it
    market_day = recorded_day(observed_at)
    if market_day is None:
        return None  # during a session: intraday numbers, not the day's record
    if dated:
        return market_day if market_day in dated else None
    if market_day != local.date() and sum(1 for r in _rows(payload) if (_num(r.get('tno')) or 0) > 0) < MIN_TRADED:
        return None  # a later-day snapshot already reset for the next session
    earlier = sorted(p for p in store.glob('*.json.gz') if p.name < f'{market_day.isoformat()}.json.gz')
    if earlier and repeats(_read(earlier[-1])['payload'], payload):
        return None  # same numbers as the last stored day: no trading today (holiday)
    return market_day


def write_day(store: Path, payload, observed_at: str) -> Path | None:
    """Keep the snapshot if it records trading on the observation's market day."""
    day = trading_day_of(store, payload, observed_at)
    if day is None:
        return None
    store.mkdir(parents=True, exist_ok=True)
    path = store / f'{day.isoformat()}.json.gz'
    slim = [{k: v for k, v in r.items() if k not in DEPTH} if isinstance(r, dict) else r for r in
            (payload if isinstance(payload, list) else _rows(payload))]
    body = json.dumps({'source_id': SOURCE_ID, 'source_url': EVIDENCE_URL, 'observed_at': observed_at,
                       'trade_date': day.isoformat(), 'depth_removed': True, 'payload': slim},
                      ensure_ascii=False, separators=(',', ':'))
    with gzip.open(path, 'wt', encoding='utf-8', compresslevel=9) as handle:
        handle.write(body)
    return path


def build(store: Path, db: sqlite3.Connection) -> dict:
    totals = {'days': 0, 'prices': 0}
    for _, day in stored_days(store):
        assigned = date.fromisoformat(day['trade_date']) if day.get('trade_date') else None
        counts = load(db, day['payload'], day['observed_at'], assigned)
        totals['days'] += 1
        totals['prices'] += counts['prices']
    return totals


def fetch(key: str) -> object:
    require_admitted(SOURCE_ID)
    if not key or not key.strip():
        raise ValueError('BRSAPI_KEY is not set')
    request = Request(f'{ENDPOINT}?{urlencode({"key": key.strip()})}',
                      headers={'Accept': 'application/json', 'User-Agent': 'V4Invest/0.1 (research; read-only)'})
    try:
        with build_opener(NoRedirect()).open(request, timeout=60) as response:
            body = response.read(MAX_BYTES + 1)
    except HTTPError as exc:  # never echo the URL: it carries the key
        raise RuntimeError(f'BrsApi answered HTTP {exc.code}') from None
    except URLError as exc:
        raise RuntimeError(f'BrsApi unreachable: {type(exc.reason).__name__}') from None
    if len(body) > MAX_BYTES:
        raise ValueError('Response exceeds size limit')
    try:
        payload = json.loads(body.decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise ValueError(f'BrsApi did not return JSON ({len(body)} bytes)') from None
    _rows(payload)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    collect = sub.add_parser('collect', help='fetch today and store it if the market traded')
    collect.add_argument('--out', type=Path, required=True)
    make = sub.add_parser('build', help='rebuild a database from the daily store')
    make.add_argument('--store', type=Path, required=True)
    make.add_argument('--db', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'collect':
        observed = datetime.now(timezone.utc).isoformat()
        day = recorded_day(observed)
        if day is None:
            print('a session is running or about to (07:30-12:45 Tehran); no request made')
            return
        if (args.out / f'{day.isoformat()}.json.gz').exists():
            print(f'{day.isoformat()} already stored; no request made')
            return
        payload = fetch(os.environ.get('BRSAPI_KEY', ''))
        data = normalize(payload, observed, trading_day_of(args.out, payload, observed))
        print(f"symbols={len(data['catalog'])} priced={len(data['prices'])} flows={len(data['flows'])} "
              f"skipped={data['skipped']}")
        path = write_day(args.out, payload, observed)
        print(f'stored {path}' if path else f'no new trading for {day.isoformat()}; nothing stored')
    else:
        args.db.parent.mkdir(parents=True, exist_ok=True)
        if args.db.exists():
            args.db.unlink()
        with sqlite3.connect(args.db) as db:
            totals = build(args.store, db)
            from .brsapi_history import build as build_history
            extra = build_history(args.store, db)
        print(f"built {args.db} from {totals['days']} day(s), {totals['prices']} price rows; "
              f"history for {extra['history']} instrument(s), profiles for {extra['info']}")
        if not totals['days']:
            sys.exit(3)


if __name__ == '__main__':
    main()

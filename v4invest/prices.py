"""Offline daily price contract; imports normalized, authorized observations only."""
import argparse
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from .catalog import utc_stamp
from .store import initialize, migrate, save_snapshot

# Tehran has used a fixed UTC+03:30 offset since daylight saving ended in 2022.
MARKET_TZ = timezone(timedelta(hours=3, minutes=30))
CURRENCIES = {'IRR'}
ADJUSTMENTS = {'unadjusted', 'adjusted'}
PRICE_FIELDS = ('open', 'high', 'low', 'close', 'last')
COUNT_FIELDS = ('volume', 'trade_count')
YEAR_SESSIONS = 100  # fewest sessions behind a one-year high and low: the market itself can close for weeks (spring 2026)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS price_observations (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    adjustment TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    record_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, trade_date, adjustment, observed_at, record_json)
);
CREATE INDEX IF NOT EXISTS price_time_idx
    ON price_observations(source_id, instrument_id, adjustment, trade_date, observed_at DESC);
'''


def initialize_prices(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'prices', [SCHEMA])


def _decimal(value, field: str, *, integer: bool = False) -> str | None:
    """Exact non-negative decimal as a canonical string; None means missing, never zero."""
    if value is None:
        return None
    if isinstance(value, bool) or isinstance(value, float) or not isinstance(value, (int, str)):
        raise ValueError(f'{field} must be an integer or decimal string, not {type(value).__name__}')
    try:
        number = Decimal(value.strip() if isinstance(value, str) else value)
    except InvalidOperation as exc:
        raise ValueError(f'{field} is not a decimal') from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f'{field} must be finite and non-negative')
    if integer and number != number.to_integral_value():
        raise ValueError(f'{field} must be a whole number')
    text = format(number.normalize(), 'f')
    return text


def _record(row: dict, observed_at: str) -> dict:
    if not isinstance(row, dict):
        raise ValueError('Price row must be an object')
    unknown = set(row) - {'instrument_id', 'trade_date', 'currency', 'adjustment', 'value',
                          *PRICE_FIELDS, *COUNT_FIELDS}
    if unknown:
        raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
    instrument = row.get('instrument_id')
    if not isinstance(instrument, str) or not instrument.strip() or instrument != instrument.strip():
        raise ValueError('Instrument ID must be a trimmed nonempty string')
    try:
        trade_date = date.fromisoformat(row.get('trade_date'))
    except (TypeError, ValueError) as exc:
        raise ValueError('trade_date must be YYYY-MM-DD (Gregorian market date)') from exc
    observed_market_date = datetime.fromisoformat(observed_at).astimezone(MARKET_TZ).date()
    if trade_date > observed_market_date:
        raise ValueError('trade_date is after the observation time')
    if row.get('currency') not in CURRENCIES:
        raise ValueError('currency must be stated explicitly (IRR)')
    if row.get('adjustment') not in ADJUSTMENTS:
        raise ValueError('adjustment must be "unadjusted" or "adjusted"')
    record = {'instrument_id': instrument, 'trade_date': trade_date.isoformat(),
              'currency': row['currency'], 'adjustment': row['adjustment']}
    for field in PRICE_FIELDS:
        record[field] = _decimal(row.get(field), field)
    for field in COUNT_FIELDS:
        record[field] = _decimal(row.get(field), field, integer=True)
    record['value'] = _decimal(row.get('value'), 'value')
    if record['close'] is None:
        raise ValueError('close is required; omit the row if the day is unknown')
    if any(record[field] == '0' for field in PRICE_FIELDS):
        raise ValueError('Zero price is invalid; use null for a missing price')
    low, high = record['low'], record['high']
    if low is not None and high is not None:
        if Decimal(low) > Decimal(high):
            raise ValueError('low exceeds high')
        for field in ('open', 'close', 'last'):
            if record[field] is not None and not Decimal(low) <= Decimal(record[field]) <= Decimal(high):
                raise ValueError(f'{field} is outside the low-high range')
    return record


def import_prices(db: sqlite3.Connection, source_id: str, source_url: str,
                  observed_at: str, rows: list[dict]) -> int:
    """Validate the entire batch, then keep raw evidence and normalized versions."""
    if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
        raise ValueError('Source ID is required')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Nonempty price array required')
    records = [_record(row, stamp) for row in rows]
    encoded = [json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(',', ':')) for row in records]
    seen = {}
    for record, content in zip(records, encoded):
        key = (record['instrument_id'], record['trade_date'], record['adjustment'])
        if seen.setdefault(key, content) != content:
            raise ValueError(f'Conflicting rows in one batch for {key}')
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.executemany('''INSERT INTO price_observations
            (source_id,instrument_id,trade_date,adjustment,observed_at,snapshot_id,record_json)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(source_id,instrument_id,trade_date,adjustment,observed_at,record_json) DO NOTHING''',
            [(source_id, r['instrument_id'], r['trade_date'], r['adjustment'], stamp, snapshot, content)
             for r, content in zip(records, encoded)])
    return snapshot


def price_history(db: sqlite3.Connection, source_id: str, instrument_id: str, *,
                  adjustment: str = 'unadjusted', start: str | None = None,
                  end: str | None = None, as_of: str | None = None) -> list[dict]:
    """Latest known version of each trading day as of a time, with revision and conflict flags."""
    if adjustment not in ADJUSTMENTS:
        raise ValueError('Unknown adjustment')
    bounds = [date.fromisoformat(x).isoformat() if x else None for x in (start, end)]
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''WITH visible AS (
        SELECT p.* FROM price_observations p
        WHERE p.source_id=? AND p.instrument_id=? AND p.adjustment=?
          AND (? IS NULL OR p.trade_date >= ?) AND (? IS NULL OR p.trade_date <= ?)
          AND (? IS NULL OR p.observed_at <= ?)
    ), versions AS (
        SELECT trade_date, COUNT(DISTINCT record_json) AS distinct_versions
        FROM visible GROUP BY trade_date
    ), ranked AS (
        SELECT v.*, x.distinct_versions,
          DENSE_RANK() OVER (PARTITION BY v.trade_date ORDER BY v.observed_at DESC) AS version_rank
        FROM visible v JOIN versions x ON x.trade_date=v.trade_date
    ), latest AS (
        SELECT *, COUNT(*) OVER (PARTITION BY trade_date) AS same_time
        FROM ranked WHERE version_rank=1
    ) SELECT l.trade_date,l.observed_at,l.record_json,l.same_time,l.distinct_versions,
             s.source_url,l.snapshot_id
      FROM latest l JOIN snapshots s ON s.id=l.snapshot_id
      ORDER BY l.trade_date, l.record_json''',
        (source_id, instrument_id, adjustment, bounds[0], bounds[0], bounds[1], bounds[1], stamp, stamp))
    return [{**json.loads(record), 'source_id': source_id, 'source_url': url, 'observed_at': observed,
             'snapshot_id': snapshot, 'conflict': same_time > 1, 'revised': versions > 1}
            for _, observed, record, same_time, versions, url, snapshot in rows]


# A dividend, rights issue or split lowers the exchange's previous close below our last close. Under
# 1% it is indistinguishable from a close revised after our snapshot (gold funds trade past 14:00).
ACTION_DROP = 0.01
_SCALED = ('open', 'high', 'low', 'close', 'last')


def sessions_between(first: str, second: str) -> int:
    """Saturday-to-Wednesday days strictly between two dates (missed sessions, holidays included)."""
    day, end = date.fromisoformat(first) + timedelta(days=1), date.fromisoformat(second)
    count = 0
    while day < end:
        count += day.weekday() not in (3, 4)
        day += timedelta(days=1)
    return count


def action_factor(yesterday, close, gap: int = 0) -> float | None:
    """The exchange's adjustment (below 1) implied by its previous close and our last close, or None.
    After `gap` missed sessions the previous close is a later day's, so only a drop beyond what the
    price limits allow counts."""
    if not yesterday or not close or float(close) <= 1 or float(yesterday) <= 1:
        return None  # untraded secondary boards show a price of 1
    factor = float(yesterday) / float(close)
    return factor if factor < (1 - ACTION_DROP) * 0.94 ** min(gap, 12) else None


def _exchange_factors(db: sqlite3.Connection, source_id: str, instrument_id: str, raw: list[dict],
                      as_of: str | None) -> dict[str, Decimal]:
    """trade_date -> factor for all earlier prices, on days the exchange's own previous close
    is below our last close: a capital increase, dividend or split took effect that day."""
    if len(raw) < 2 or db.execute("SELECT 1 FROM sqlite_master WHERE name='market_quotes'").fetchone() is None:
        return {}
    stamp = utc_stamp(as_of) if as_of is not None else None
    before = {day: json.loads(record).get('yesterday_close') for day, record in db.execute(
        """SELECT trade_date, record_json FROM market_quotes WHERE instrument_id=? AND source_id=?
           AND trade_date>=? AND (? IS NULL OR observed_at<=?) ORDER BY observed_at""",
        (instrument_id, source_id, raw[0]['trade_date'], stamp, stamp))}
    out = {}
    for prev, row in zip(raw, raw[1:]):
        gap = sessions_between(prev['trade_date'], row['trade_date'])
        if action_factor(before.get(row['trade_date']), prev['close'], gap):
            out[row['trade_date']] = Decimal(before[row['trade_date']]) / Decimal(prev['close'])
    return out


def best_history(db: sqlite3.Connection, source_id: str, instrument_id: str, *,
                 as_of: str | None = None) -> list[dict]:
    """Adjusted history before our own daily records begin, then our daily records, rescaled where
    the exchange adjusted the price so that the series has no artificial jump.

    Our records carry the official closing price; a source's adjusted candles close at the last
    trade, which can differ by a few percent, so on days we hold both our record wins. When the
    exchange's previous close is below our last close, every earlier price is scaled by the
    ratio; candles fetched after that day already include it and are left alone. Rows keep their
    `adjustment` field and gain `scaled` when a factor was applied."""
    adjusted = price_history(db, source_id, instrument_id, adjustment='adjusted', as_of=as_of)
    raw = price_history(db, source_id, instrument_id, as_of=as_of)
    if not raw:
        return adjusted
    first = raw[0]['trade_date']
    rows = [r for r in adjusted if r['trade_date'] < first] + raw
    factors = _exchange_factors(db, source_id, instrument_id, raw, as_of)
    if not factors:
        return rows
    out = []
    for r in rows:
        factor = Decimal(1)
        for day, f in factors.items():
            known = r['adjustment'] == 'adjusted' and _local_day(r['observed_at']) >= day
            if r['trade_date'] < day and not known:
                factor *= f
        if factor != 1:
            r = {**r, 'scaled': True, **{k: format((Decimal(r[k]) * factor).quantize(Decimal('0.01')).normalize(), 'f')
                                         for k in _SCALED if r.get(k) is not None}}
        out.append(r)
    return out


def year_range(history: list[dict]) -> tuple[Decimal, Decimal] | None:
    """Lowest and highest price of the last 365 days of `best_history` rows, or None when they do not cover the year.

    The feed's own 52-week figures are not used: they are fetched on rotating days, so today's price
    can be outside them, and they ignore capital increases and unit splits."""
    if not history:
        return None
    start = date.fromisoformat(history[-1]['trade_date']) - timedelta(days=365)
    rows = [r for r in history if r['trade_date'] >= start.isoformat()]
    if history[0]['trade_date'] > (start + timedelta(days=10)).isoformat() or len(rows) < YEAR_SESSIONS:
        return None
    return (min(min(Decimal(r['close']), Decimal(r.get('low') or r['close'])) for r in rows),
            max(max(Decimal(r['close']), Decimal(r.get('high') or r['close'])) for r in rows))


def _local_day(stamp: str) -> str:
    return datetime.fromisoformat(stamp).astimezone(MARKET_TZ).date().isoformat()


def freshness(db: sqlite3.Connection, source_id: str, instrument_id: str, *, now: str,
              max_age_days: int, adjustment: str = 'unadjusted', market: str | None = None) -> dict:
    """Age in trading days when a market calendar covers the gap, otherwise in calendar days.

    The result's basis says which was used; calendar-day age can read holidays as stale.
    """
    if max_age_days < 0:
        raise ValueError('max_age_days must be non-negative')
    stamp = utc_stamp(now)
    history = price_history(db, source_id, instrument_id, adjustment=adjustment, as_of=stamp)
    if not history:
        return {'state': 'unknown', 'last_trade_date': None, 'age_days': None, 'basis': None}
    last = history[-1]
    today = datetime.fromisoformat(stamp).astimezone(MARKET_TZ).date()
    last_day = date.fromisoformat(last['trade_date'])
    age, basis = None, 'calendar_days'
    if market is not None:
        from .market_calendar import initialize_calendar, trading_days_after
        initialize_calendar(db)
        age = trading_days_after(db, market, last_day, today)
        basis = 'trading_days' if age is not None else 'calendar_days'
    if age is None:
        age = (today - last_day).days
    state = 'conflict' if last['conflict'] else ('fresh' if age <= max_age_days else 'stale')
    return {'state': state, 'last_trade_date': last['trade_date'], 'age_days': age, 'basis': basis}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('data/research.sqlite3'))
    sub = parser.add_subparsers(dest='command', required=True)
    ingest = sub.add_parser('import-json')
    ingest.add_argument('file', type=Path)
    ingest.add_argument('--source', required=True)
    ingest.add_argument('--url', required=True)
    ingest.add_argument('--observed-at', required=True)
    history = sub.add_parser('history')
    history.add_argument('instrument_id')
    history.add_argument('--source', required=True)
    history.add_argument('--adjustment', default='unadjusted', choices=sorted(ADJUSTMENTS))
    history.add_argument('--start')
    history.add_argument('--end')
    history.add_argument('--as-of')
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(args.db) as db:
            initialize_prices(db)
            if args.command == 'import-json':
                snapshot = import_prices(db, args.source, args.url, args.observed_at,
                                         json.loads(args.file.read_text(encoding='utf-8')))
                print('Snapshot:', snapshot)
            else:
                print(json.dumps(price_history(db, args.source, args.instrument_id,
                                               adjustment=args.adjustment, start=args.start,
                                               end=args.end, as_of=args.as_of),
                                 ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'Price operation failed: {exc}\n')


if __name__ == '__main__':
    main()

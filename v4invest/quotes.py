"""Market-reported daily figures per instrument: market value, shares, reported EPS and P/E,
free float and price limits, as the exchange feed states them on a trading day.

These are not audited financial facts (see fundamentals.py); they carry the feed's own meaning and
are used only where no audited fact exists, with the basis stated.
"""
import json
import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from .catalog import utc_stamp
from .store import initialize, migrate, save_snapshot

FIELDS = ('market_value', 'shares', 'reported_eps', 'reported_pe', 'free_float_pct',
          'yesterday_close', 'limit_low', 'limit_high', 'base_volume',
          'group_pe', 'price_to_sales', 'high_1y', 'low_1y', 'avg_volume_1m')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS market_quotes (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    record_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, trade_date, observed_at, record_json)
);
CREATE INDEX IF NOT EXISTS market_quotes_time_idx
    ON market_quotes(instrument_id, trade_date DESC, observed_at DESC)
'''


def initialize_quotes(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'quotes', [SCHEMA])


def _number(value, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool) or isinstance(value, float) or not isinstance(value, (int, str)):
        raise ValueError(f'{field} must be an integer or decimal string')
    try:
        number = Decimal(value.strip() if isinstance(value, str) else value)
    except InvalidOperation as exc:
        raise ValueError(f'{field} is not a decimal') from exc
    if not number.is_finite():
        raise ValueError(f'{field} must be finite')
    return format(number.normalize(), 'f')


def _record(row: dict) -> dict:
    if not isinstance(row, dict) or set(row) - {'instrument_id', 'trade_date', *FIELDS}:
        raise ValueError('Unknown quote fields')
    instrument = row.get('instrument_id')
    if not isinstance(instrument, str) or not instrument.strip() or instrument != instrument.strip():
        raise ValueError('Instrument ID must be a trimmed nonempty string')
    try:
        trade_date = date.fromisoformat(row.get('trade_date'))
    except (TypeError, ValueError) as exc:
        raise ValueError('trade_date must be YYYY-MM-DD') from exc
    record = {'instrument_id': instrument, 'trade_date': trade_date.isoformat()}
    for field in FIELDS:
        record[field] = _number(row.get(field), field)
    for field in ('market_value', 'shares', 'yesterday_close', 'limit_low', 'limit_high', 'base_volume',
                  'high_1y', 'low_1y'):
        if record[field] is not None and Decimal(record[field]) <= 0:
            record[field] = None  # the feed reports 0 for unknown; missing is never zero
    return record


def import_quotes(db: sqlite3.Connection, source_id: str, source_url: str, observed_at: str,
                  rows: list[dict]) -> int:
    if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
        raise ValueError('Source ID is required')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Nonempty quote array required')
    records = [_record(r) for r in rows]
    encoded = [json.dumps(r, sort_keys=True, separators=(',', ':')) for r in records]
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.executemany('''INSERT INTO market_quotes(source_id,instrument_id,trade_date,observed_at,snapshot_id,record_json)
            VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING''',
                       [(source_id, r['instrument_id'], r['trade_date'], stamp, snapshot, c)
                        for r, c in zip(records, encoded)])
    return snapshot


def latest_quote(db: sqlite3.Connection, instrument_id: str, *, as_of: str | None = None) -> dict | None:
    """Most recent figures, any source: the newest trading day's record, with fields it lacks filled
    from older records of the last 45 days (for example the profile service's group P/E)."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_quotes'").fetchone() is None:
        return None
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''SELECT record_json, source_id, observed_at FROM market_quotes
        WHERE instrument_id=? AND (? IS NULL OR observed_at<=?)
        ORDER BY trade_date DESC, observed_at DESC LIMIT 40''', (instrument_id, stamp, stamp)).fetchall()
    if not rows:
        return None
    merged = {**json.loads(rows[0][0]), 'source_id': rows[0][1], 'observed_at': rows[0][2]}
    newest = date.fromisoformat(merged['trade_date'])
    for record, _, _ in rows[1:]:
        older = json.loads(record)
        if (newest - date.fromisoformat(older['trade_date'])).days > 45:
            break
        for field in FIELDS:
            if merged.get(field) is None and older.get(field) is not None:
                merged[field] = older[field]
    return merged


# --- major shareholders -----------------------------------------------------------------------

HOLDERS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS major_holders (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    holders_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, observed_at)
)
'''


def initialize_holders(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'holders', [HOLDERS_SCHEMA])


def import_holders(db: sqlite3.Connection, source_id: str, source_url: str, observed_at: str,
                   instrument_id: str, rows: list[dict]) -> int:
    """Holders over 1% as the exchange lists them: name, shares, percent, last change."""
    stamp = utc_stamp(observed_at)
    holders = []
    rows = [{k: (str(v) if isinstance(v, float) else v) for k, v in r.items()} if isinstance(r, dict) else r
            for r in rows]
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str) or not row['name'].strip():
            raise ValueError('Holder needs a name')
        holders.append({'name': ' '.join(row['name'].split()), 'shares': _number(row.get('volume'), 'volume'),
                        'percent': _number(row.get('percent'), 'percent'), 'change': _number(row.get('change'), 'change')})
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.execute('''INSERT INTO major_holders(source_id,instrument_id,observed_at,snapshot_id,holders_json)
            VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING''',
                   (source_id, instrument_id, stamp, snapshot, json.dumps(holders, ensure_ascii=False)))
    return snapshot


def latest_holders(db: sqlite3.Connection, instrument_id: str, *, as_of: str | None = None) -> dict | None:
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='major_holders'").fetchone() is None:
        return None
    stamp = utc_stamp(as_of) if as_of is not None else None
    row = db.execute('''SELECT holders_json, source_id, observed_at FROM major_holders
        WHERE instrument_id=? AND (? IS NULL OR observed_at<=?) ORDER BY observed_at DESC LIMIT 1''',
                     (instrument_id, stamp, stamp)).fetchone()
    return None if row is None else {'holders': json.loads(row[0]), 'source_id': row[1], 'observed_at': row[2]}

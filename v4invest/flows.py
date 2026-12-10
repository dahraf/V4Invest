"""Daily client-type flows (individual vs institutional, حقیقی/حقوقی) with provenance.

Derived measures: individual net inflow (rial) and buyer power, i.e. average individual buy
ticket divided by average individual sell ticket (سرانه خرید به فروش حقیقی).
"""
import json
import sqlite3
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

from .catalog import utc_stamp
from .prices import _decimal
from .store import initialize, migrate, save_snapshot

SIDES = [f'{who}_{side}_{what}' for who in ('individual', 'institutional')
         for side in ('buy', 'sell') for what in ('volume', 'value', 'count')]

SCHEMA = '''
CREATE TABLE IF NOT EXISTS client_flows (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    record_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, trade_date, observed_at, record_json)
)
'''

INDEX = 'CREATE INDEX IF NOT EXISTS client_flows_instrument_idx ON client_flows(instrument_id, trade_date, observed_at)'


def initialize_flows(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'flows', [SCHEMA, INDEX])


def _record(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ValueError('Flow row must be an object')
    if set(row) - {'instrument_id', 'trade_date', 'currency', *SIDES}:
        raise ValueError('Unknown flow fields')
    instrument = row.get('instrument_id')
    if not isinstance(instrument, str) or not instrument.strip() or instrument != instrument.strip():
        raise ValueError('Instrument ID must be a trimmed nonempty string')
    try:
        trade_date = date.fromisoformat(row.get('trade_date'))
    except (TypeError, ValueError) as exc:
        raise ValueError('trade_date must be YYYY-MM-DD') from exc
    if row.get('currency') != 'IRR':
        raise ValueError('currency must be stated explicitly (IRR)')
    record = {'instrument_id': instrument, 'trade_date': trade_date.isoformat(), 'currency': 'IRR'}
    for field in SIDES:
        record[field] = _decimal(row.get(field), field, integer=not field.endswith('_value'))
    total = {side: sum(Decimal(record[f'{w}_{side}_volume']) for w in ('individual', 'institutional')
                       if record[f'{w}_{side}_volume'] is not None) for side in ('buy', 'sell')}
    complete = all(record[f'{w}_{s}_volume'] is not None for w in ('individual', 'institutional') for s in ('buy', 'sell'))
    if complete and total['buy'] != total['sell']:
        raise ValueError('Bought and sold volumes must match across client types')
    return record


def import_flows(db: sqlite3.Connection, source_id: str, source_url: str, observed_at: str,
                 rows: list[dict]) -> int:
    if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
        raise ValueError('Source ID is required')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Nonempty flow array required')
    records = [_record(r) for r in rows]
    encoded = [json.dumps(r, sort_keys=True, separators=(',', ':')) for r in records]
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.executemany('''INSERT INTO client_flows(source_id,instrument_id,trade_date,observed_at,snapshot_id,record_json)
            VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING''',
                       [(source_id, r['instrument_id'], r['trade_date'], stamp, snapshot, c)
                        for r, c in zip(records, encoded)])
    return snapshot


def flow_history(db: sqlite3.Connection, instrument_id: str, *, as_of: str | None = None) -> list[dict]:
    """Latest version per trading day across sources, visible at as_of."""
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''SELECT trade_date, record_json, source_id, observed_at FROM client_flows
        WHERE instrument_id=? AND (? IS NULL OR observed_at<=?) ORDER BY trade_date, observed_at''',
                      (instrument_id, stamp, stamp)).fetchall()
    latest = {}
    for trade_date, record, source, observed in rows:
        latest[trade_date] = {**json.loads(record), 'source_id': source, 'observed_at': observed}
    return [latest[d] for d in sorted(latest)]


def flow_summary(history: list[dict], days: int = 20) -> dict | None:
    """Net individual inflow and buyer power over the last `days` rows with complete data."""
    basis = 'value'
    needed = ('individual_buy_value', 'individual_sell_value', 'individual_buy_count', 'individual_sell_count')
    usable = [r for r in history if all(r.get(k) is not None for k in needed)][-days:]
    if not usable:
        # Feeds without rial values (volume and counts only): buyer power per share instead of per rial.
        basis = 'volume'
        needed = ('individual_buy_volume', 'individual_sell_volume', 'individual_buy_count', 'individual_sell_count')
        usable = [r for r in history if all(r.get(k) is not None for k in needed)][-days:]
    if not usable:
        return None
    buy_value = sum(Decimal(r[f'individual_buy_{basis}']) for r in usable)
    sell_value = sum(Decimal(r[f'individual_sell_{basis}']) for r in usable)
    buy_count = sum(Decimal(r['individual_buy_count']) for r in usable)
    sell_count = sum(Decimal(r['individual_sell_count']) for r in usable)
    power = None
    if buy_count and sell_count and sell_value:
        power = (buy_value / buy_count) / (sell_value / sell_count)
    return {'days': len(usable), 'from': usable[0]['trade_date'], 'to': usable[-1]['trade_date'], 'basis': basis,
            'individual_net_inflow': format((buy_value - sell_value).normalize(), 'f') if basis == 'value' else None,
            'individual_net_volume': format((buy_value - sell_value).normalize(), 'f') if basis == 'volume' else None,
            'buyer_power': None if power is None else format(power.quantize(Decimal('0.01')), 'f')}

"""Financial facts (statements, monthly activity) with publication time for point-in-time use.

A fact is visible only from its ``published_at`` (when the filing became public), not from
its period end, so scores and backtests cannot see the future. Values may be negative
(losses); missing facts are absent, never zero. Units are normalized to rial exactly.
"""
import json
import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

from .catalog import utc_stamp
from .prices import _decimal
from .store import initialize, migrate, save_snapshot

METRICS = {
    # flow metrics (period) and stock metrics (balance at period end)
    'revenue': 'flow', 'gross_profit': 'flow', 'operating_income': 'flow', 'net_income': 'flow',
    'operating_cash_flow': 'flow', 'eps': 'per_share', 'dps': 'per_share',
    'total_assets': 'stock', 'total_liabilities': 'stock', 'total_equity': 'stock',
    'shares_outstanding': 'count',
}
UNITS = {'IRR': 1, 'IRR_thousand': 1_000, 'IRR_million': 1_000_000, 'IRR_billion': 1_000_000_000,
         'shares': 1}
SCOPES = {'consolidated', 'standalone'}
PERIOD_MONTHS = {1, 3, 6, 9, 12}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS financial_facts (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    metric TEXT NOT NULL,
    period_end TEXT NOT NULL,
    period_months INTEGER NOT NULL,
    scope TEXT NOT NULL,
    audited INTEGER NOT NULL,
    published_at TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    record_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, metric, period_end, period_months, scope, audited,
                 published_at, record_json)
);
CREATE INDEX IF NOT EXISTS facts_pit_idx
    ON financial_facts(instrument_id, metric, scope, published_at)
'''


def initialize_fundamentals(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'fundamentals', [SCHEMA])


def _signed_decimal(value, field: str) -> Decimal:
    if isinstance(value, str) and value.strip().startswith('-'):
        return -Decimal(_decimal(value.strip()[1:], field))
    if isinstance(value, int) and not isinstance(value, bool) and value < 0:
        return -Decimal(_decimal(-value, field))
    text = _decimal(value, field)
    if text is None:
        raise ValueError(f'{field} is required; omit facts that are not reported')
    return Decimal(text)


def _record(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ValueError('Fact must be an object')
    allowed = {'instrument_id', 'metric', 'period_end', 'period_months', 'scope', 'audited',
               'published_at', 'value', 'unit', 'currency', 'document_url'}
    if set(row) - allowed:
        raise ValueError(f'Unknown fields: {", ".join(sorted(set(row) - allowed))}')
    instrument = row.get('instrument_id')
    if not isinstance(instrument, str) or not instrument.strip() or instrument != instrument.strip():
        raise ValueError('Instrument ID must be a trimmed nonempty string')
    metric = row.get('metric')
    if metric not in METRICS:
        raise ValueError(f'Unknown metric: {metric}')
    try:
        period_end = date.fromisoformat(row.get('period_end'))
    except (TypeError, ValueError) as exc:
        raise ValueError('period_end must be YYYY-MM-DD') from exc
    months = row.get('period_months')
    if months not in PERIOD_MONTHS or isinstance(months, bool):
        raise ValueError('period_months must be 1, 3, 6, 9 or 12')
    if row.get('scope') not in SCOPES:
        raise ValueError('scope must be "consolidated" or "standalone"')
    if not isinstance(row.get('audited'), bool):
        raise ValueError('audited must be true or false')
    published = utc_stamp(row.get('published_at') or '')
    if date.fromisoformat(published[:10]) < period_end:
        raise ValueError('published_at is before period_end')
    unit = row.get('unit')
    if unit not in UNITS:
        raise ValueError(f'unit must be one of {", ".join(UNITS)}')
    if (METRICS[metric] == 'count') != (unit == 'shares'):
        raise ValueError('shares_outstanding uses unit "shares"; money metrics use an IRR unit')
    if unit != 'shares' and row.get('currency') != 'IRR':
        raise ValueError('currency must be stated explicitly (IRR)')
    value = _signed_decimal(row.get('value'), 'value') * UNITS[unit]
    if METRICS[metric] == 'count' and (value <= 0 or value != value.to_integral_value()):
        raise ValueError('shares_outstanding must be a positive whole number')
    document = row.get('document_url')
    if document is not None:
        url = urlsplit(document)
        if url.scheme != 'https' or not url.hostname or url.username or url.password:
            raise ValueError('document_url must be a credential-free HTTPS URL')
    return {'instrument_id': instrument, 'metric': metric, 'period_end': period_end.isoformat(),
            'period_months': months, 'scope': row['scope'], 'audited': row['audited'],
            'published_at': published, 'value': format(value.normalize(), 'f'),
            'document_url': document}


def import_facts(db: sqlite3.Connection, source_id: str, source_url: str, observed_at: str,
                 rows: list[dict]) -> int:
    if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
        raise ValueError('Source ID is required')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Nonempty fact array required')
    records = [_record(row) for row in rows]
    if any(r['published_at'] > stamp for r in records):
        raise ValueError('published_at is after the observation time')
    encoded = [json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(',', ':')) for r in records]
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.executemany('''INSERT INTO financial_facts
            (source_id,instrument_id,metric,period_end,period_months,scope,audited,published_at,
             observed_at,snapshot_id,record_json) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING''',
            [(source_id, r['instrument_id'], r['metric'], r['period_end'], r['period_months'], r['scope'],
              int(r['audited']), r['published_at'], stamp, snapshot, c) for r, c in zip(records, encoded)])
    return snapshot


def facts(db: sqlite3.Connection, instrument_id: str, metric: str, *, as_of: str | None = None,
          scope: str | None = None) -> list[dict]:
    """Best known value per (period_end, period_months) visible at as_of.

    Preference: consolidated over standalone (unless scope is fixed), audited over unaudited,
    then the latest publication. Rows carry source and document links.
    """
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''SELECT source_id, record_json, snapshot_id FROM financial_facts
        WHERE instrument_id=? AND metric=? AND (? IS NULL OR published_at<=?) AND (? IS NULL OR scope=?)''',
                      (instrument_id, metric, stamp, stamp, scope, scope)).fetchall()
    best = {}
    for source, record_json, snapshot in rows:
        r = json.loads(record_json)
        key = (r['period_end'], r['period_months'])
        rank = (r['scope'] == 'consolidated', r['audited'], r['published_at'])
        candidate = {**r, 'source_id': source, 'snapshot_id': snapshot}
        current = best.get(key)
        if current is None or rank > current[0]:
            best[key] = (rank, candidate, set())
        if current is not None and rank == current[0] and r['value'] != current[1]['value']:
            current[2].add(source)
    result = []
    for (_, record, conflicts) in sorted(best.values(), key=lambda x: (x[1]['period_end'], x[1]['period_months'])):
        result.append({**record, 'conflict': bool(conflicts)})
    return result


def trailing_twelve_months(db: sqlite3.Connection, instrument_id: str, metric: str, *,
                           as_of: str | None = None) -> dict | None:
    """TTM for a flow metric from the latest annual + interim facts; None if not derivable.

    TTM = latest cumulative interim + last annual − same interim of the prior year, all from the
    same fiscal calendar. If the latest fact is annual it is used directly.
    """
    if METRICS.get(metric) not in ('flow', 'per_share'):
        raise ValueError('TTM applies to flow and per-share metrics')
    rows = [r for r in facts(db, instrument_id, metric, as_of=as_of) if r['period_months'] != 1]
    if not rows:
        return None
    latest = max(rows, key=lambda r: (r['period_end'], r['period_months']))
    basis = [latest]
    if latest['period_months'] == 12:
        value = Decimal(latest['value'])
    else:
        end = date.fromisoformat(latest['period_end'])
        # Jalali fiscal periods drift by a day against Gregorian dates, so match within a week.
        low, high = (end - timedelta(days=372)).isoformat(), (end - timedelta(days=358)).isoformat()
        prior = [r for r in rows if r['period_months'] == latest['period_months'] and low <= r['period_end'] <= high]
        if not prior:
            return None
        annual = [r for r in rows if r['period_months'] == 12 and prior[0]['period_end'] < r['period_end'] < latest['period_end']]
        if not annual:
            return None
        value = Decimal(latest['value']) + Decimal(annual[-1]['value']) - Decimal(prior[0]['value'])
        basis += [annual[-1], prior[0]]
    return {'metric': metric, 'value': format(value.normalize(), 'f'), 'period_end': latest['period_end'],
            'basis': basis, 'conflict': any(b['conflict'] for b in basis)}


def latest_fact(db: sqlite3.Connection, instrument_id: str, metric: str, *, as_of: str | None = None) -> dict | None:
    rows = facts(db, instrument_id, metric, as_of=as_of)
    return max(rows, key=lambda r: (r['period_end'], r['period_months'])) if rows else None

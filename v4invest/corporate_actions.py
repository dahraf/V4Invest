"""Corporate actions (cash dividends, bonus and rights issues, splits) and derived price adjustment.

Events are imported with provenance like prices. Adjusted prices are *derived* from the
unadjusted series and the events, so the method is reproducible and auditable; a provider's
own adjusted series stays a separate observation and can be compared, not mixed.
"""
import json
import sqlite3
from datetime import date
from decimal import Decimal, localcontext
from urllib.parse import urlsplit

from .catalog import utc_stamp
from .prices import _decimal, price_history
from .store import initialize, migrate, save_snapshot

KINDS = {
    # kind: required numeric fields (all exact, positive)
    'cash_dividend': ('dps',),                       # rial per share paid to holders before ex_date
    'bonus_issue': ('ratio',),                       # new shares per existing share, e.g. 0.5 = +50%
    'rights_issue': ('ratio', 'subscription_price'), # new shares per share at a price (rial)
    'split': ('ratio',),                             # shares after per share before, e.g. 2
}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS corporate_actions (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    ex_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    record_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, ex_date, kind, observed_at, record_json)
)
'''


def initialize_actions(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'corporate_actions', [SCHEMA])


def _record(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ValueError('Action must be an object')
    kind = row.get('kind')
    if kind not in KINDS:
        raise ValueError(f'kind must be one of {", ".join(sorted(KINDS))}')
    allowed = {'instrument_id', 'ex_date', 'kind', 'currency', *KINDS[kind]}
    if set(row) - allowed:
        raise ValueError(f'Unknown fields for {kind}: {", ".join(sorted(set(row) - allowed))}')
    instrument = row.get('instrument_id')
    if not isinstance(instrument, str) or not instrument.strip() or instrument != instrument.strip():
        raise ValueError('Instrument ID must be a trimmed nonempty string')
    try:
        ex_date = date.fromisoformat(row.get('ex_date'))
    except (TypeError, ValueError) as exc:
        raise ValueError('ex_date must be YYYY-MM-DD') from exc
    record = {'instrument_id': instrument, 'ex_date': ex_date.isoformat(), 'kind': kind}
    if kind in ('cash_dividend', 'rights_issue'):
        if row.get('currency') != 'IRR':
            raise ValueError('currency must be stated explicitly (IRR)')
        record['currency'] = 'IRR'
    for field in KINDS[kind]:
        value = _decimal(row.get(field), field)
        if value is None or Decimal(value) == 0:
            raise ValueError(f'{field} is required and must be positive')
        record[field] = value
    return record


def import_actions(db: sqlite3.Connection, source_id: str, source_url: str,
                   observed_at: str, rows: list[dict]) -> int:
    if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
        raise ValueError('Source ID is required')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Nonempty action array required')
    records = [_record(row) for row in rows]
    encoded = [json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(',', ':')) for r in records]
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.executemany('''INSERT INTO corporate_actions
            (source_id,instrument_id,ex_date,kind,observed_at,snapshot_id,record_json)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING''',
            [(source_id, r['instrument_id'], r['ex_date'], r['kind'], stamp, snapshot, c)
             for r, c in zip(records, encoded)])
    return snapshot


def actions(db: sqlite3.Connection, source_id: str, instrument_id: str, *, as_of: str | None = None) -> list[dict]:
    """Latest version of each (ex_date, kind) known as of a time; same-time conflicts are flagged."""
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''WITH visible AS (
        SELECT * FROM corporate_actions WHERE source_id=? AND instrument_id=? AND (? IS NULL OR observed_at<=?)
    ), ranked AS (
        SELECT *, DENSE_RANK() OVER (PARTITION BY ex_date, kind ORDER BY observed_at DESC) AS r FROM visible
    ) SELECT record_json, observed_at, snapshot_id, COUNT(*) OVER (PARTITION BY ex_date, kind)
      FROM ranked WHERE r=1 ORDER BY ex_date, kind, record_json''', (source_id, instrument_id, stamp, stamp))
    return [{**json.loads(r), 'observed_at': o, 'snapshot_id': s, 'conflict': n > 1} for r, o, s, n in rows]


def _factor(event: dict, reference: Decimal) -> Decimal:
    """Multiplier for prices before ex_date, using the last unadjusted close before it."""
    if event['kind'] == 'cash_dividend':
        dps = Decimal(event['dps'])
        if dps >= reference:
            raise ValueError('Dividend is not below the reference close')
        return (reference - dps) / reference
    ratio = Decimal(event['ratio'])
    if event['kind'] in ('bonus_issue',):
        return 1 / (1 + ratio)
    if event['kind'] == 'split':
        return 1 / ratio
    terp = (reference + ratio * Decimal(event['subscription_price'])) / (1 + ratio)
    return terp / reference


def adjusted_history(db: sqlite3.Connection, price_source: str, action_source: str, instrument_id: str,
                     *, include_dividends: bool = True, as_of: str | None = None) -> dict:
    """Back-adjusted closes derived from unadjusted prices and imported events.

    status is 'ok', or 'unresolved' when an event lacks a usable reference close or conflicts;
    no price is adjusted silently past an unresolved event.
    """
    history = price_history(db, price_source, instrument_id, adjustment='unadjusted', as_of=as_of)
    events = actions(db, action_source, instrument_id, as_of=as_of)
    if not include_dividends:
        events = [e for e in events if e['kind'] != 'cash_dividend']
    problems, factors = [], []
    with localcontext() as ctx:
        ctx.prec = 34
        for event in events:
            before = [p for p in history if p['trade_date'] < event['ex_date']]
            if event['conflict']:
                problems.append({**event, 'problem': 'conflicting versions'})
            elif not before and event['kind'] in ('cash_dividend', 'rights_issue'):
                problems.append({**event, 'problem': 'no close before ex_date'})
            elif before and before[-1]['conflict']:
                problems.append({**event, 'problem': 'reference close conflicts'})
            else:
                try:
                    reference = Decimal(before[-1]['close']) if before else Decimal(1)
                    factors.append((event['ex_date'], _factor(event, reference), event))
                except ValueError as exc:
                    problems.append({**event, 'problem': str(exc)})
        cutoff = max((p['ex_date'] for p in problems), default=None)
        rows = []
        for price in history:
            if cutoff is not None and price['trade_date'] < cutoff:
                continue  # adjustment unknown before an unresolved event
            factor = Decimal(1)
            for ex_date, value, _ in factors:
                if price['trade_date'] < ex_date:
                    factor *= value
            rows.append({'trade_date': price['trade_date'], 'close': price['close'],
                         'factor': format(factor.normalize(), 'f'),
                         'adjusted_close': format((Decimal(price['close']) * factor).quantize(Decimal('0.0001')).normalize(), 'f'),
                         'currency': price['currency']})
    return {'status': 'unresolved' if problems else 'ok', 'problems': problems,
            'events_applied': [e for _, _, e in factors], 'rows': rows,
            'method': 'back-adjusted; dividends ' + ('included' if include_dividends else 'excluded')}

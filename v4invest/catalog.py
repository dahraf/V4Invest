"""Offline catalog baseline; imports normalized, authorized observations only."""
import argparse
import json
import sqlite3
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from .store import initialize, migrate, save_snapshot

SCHEMA = '''
CREATE TABLE IF NOT EXISTS catalog_observations (
    source_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    record_json TEXT NOT NULL,
    PRIMARY KEY (source_id, instrument_id, observed_at, record_json)
);
CREATE INDEX IF NOT EXISTS catalog_time_idx
    ON catalog_observations(source_id, instrument_id, observed_at DESC);
'''
OPTIONAL_FIELDS = ('isin', 'market', 'instrument_type', 'sector', 'industry', 'name_en')
# A share listed on more than one board keeps its company code in the ISIN and changes the last
# digits: 0001 is the main board; 0002-0004 are the block, odd-lot and wholesale boards
# (TSETMC shows them with a trailing digit, such as فملی2 or فملی3).
SECONDARY_BOARDS = ('0002', '0003', '0004')
_TRANSLATION = str.maketrans('يىك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', 'ییک01234567890123456789')


@lru_cache(maxsize=65536)
def normalize(text: str) -> str:
    text = unicodedata.normalize('NFKC', text).translate(_TRANSLATION).casefold()
    return ' '.join(''.join(' ' if ch in '\u200c\u200d' else ch
                            for ch in text if unicodedata.category(ch) != 'Mn').split())


def utc_stamp(value: str) -> str:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError('Timezone is required')
    return stamp.astimezone(timezone.utc).isoformat()


# The ISIN's first four letters say what an instrument is on the Tehran exchanges.
ISIN_KINDS = (('IRO', 'stock'), ('IRT', 'fund'), ('IRR', 'rights'), ('IRB', 'bond'), ('IRE', 'certificate'))
INSTRUMENT_TYPES = ('stock', 'fund', 'bond', 'certificate', 'rights')


def instrument_kind(isin: str | None) -> str | None:
    """stock, fund, rights, bond or certificate from an Iranian ISIN; None when it does not say."""
    code = (isin or '').upper()
    return next((kind for prefix, kind in ISIN_KINDS if code.startswith(prefix)), None)


def fund_kind(name: str | None) -> str:
    """fixed_income, commodity, leveraged, equity or other, from the wording fund names use
    (there is no field for it): «درآمد ثابت», «-ثابت» or «-د», «طلا»/«کالا», «اهرم», «سهام» or «-س»."""
    text = normalize(name or '')
    if 'اهرم' in text:
        return 'leveraged'
    if 'ثابت' in text or text.replace(' ', '').endswith('-د'):
        return 'fixed_income'
    if any(w in text for w in ('طلا', 'کالا', 'کالای', 'نقره', 'زعفران', 'سکه', 'شمش')):
        return 'commodity'
    if any(w in text for w in ('سهام', 'بخش', 'شاخص')) or text.replace(' ', '').endswith('-س'):
        return 'equity'
    return 'other'


def main_board_isin(isin: str | None) -> str | None:
    """The main-board ISIN of a share listed on a secondary board, else None."""
    if isinstance(isin, str) and len(isin) == 12 and isin.startswith('IRO') and isin[-4:] in SECONDARY_BOARDS:
        return isin[:8] + '0001'
    return None


def secondary_listings(records) -> dict[str, str]:
    """instrument_id -> main-board instrument_id, for secondary-board records whose main board
    is also present. `records` hold catalog records with instrument_id, isin and symbol.

    A secondary board keeps the company or fund code (the first 8 ISIN characters) and shows
    the main symbol with a trailing 2, 3 or 4 (فملی2, سپر4, چکاپا3); for shares the ISIN also
    ends 0002-0004 where the main board ends 0001."""
    by_isin = {r['isin']: r['instrument_id'] for r in records if r.get('isin')}
    by_symbol = {(normalize(r['symbol']), r['isin'][:8]): r['instrument_id']
                 for r in records if r.get('symbol') and r.get('isin')}
    out = {}
    for r in records:
        main = by_isin.get(main_board_isin(r.get('isin')))
        symbol, isin = normalize(r.get('symbol') or ''), r.get('isin') or ''
        if not main and len(symbol) > 1 and symbol[-1] in '234' and symbol[-2] != ' ' and len(isin) == 12:
            main = by_symbol.get((symbol[:-1], isin[:8]))
        if main and main != r['instrument_id']:
            out[r['instrument_id']] = main
    return out


def initialize_catalog(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'catalog', [SCHEMA])


def _record(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ValueError('Instrument must be an object')
    fields = ('instrument_id', 'symbol', 'name')
    if any(not isinstance(row.get(key), str) or not row[key].strip() for key in fields):
        raise ValueError('Instrument ID, symbol and name must be nonempty strings')
    if row['instrument_id'] != row['instrument_id'].strip():
        raise ValueError('Instrument ID must not contain surrounding whitespace')
    aliases = row.get('aliases', [])
    if not isinstance(aliases, list) or any(not isinstance(x, str) or not normalize(x) for x in aliases):
        raise ValueError('Aliases must be nonempty strings')
    if not normalize(row['symbol']) or not normalize(row['name']):
        raise ValueError('Empty normalized name or symbol')
    record = {**{key: row[key] for key in fields}, 'aliases': sorted(set(aliases))}
    for key in OPTIONAL_FIELDS:  # descriptive fields kept only when provided
        if row.get(key) is not None:
            if not isinstance(row[key], str) or not row[key].strip():
                raise ValueError(f'{key} must be a nonempty string when given')
            record[key] = row[key].strip()
    unknown = set(row) - {*fields, 'aliases', *OPTIONAL_FIELDS}
    if unknown:
        raise ValueError(f'Unknown fields: {", ".join(sorted(unknown))}')
    return record


def import_catalog(db: sqlite3.Connection, source_id: str, source_url: str,
                   observed_at: str, rows: list[dict]) -> int:
    """Validate the entire batch, then keep raw evidence and normalized versions."""
    if not isinstance(source_id, str) or not source_id.strip() or source_id != source_id.strip():
        raise ValueError('Source ID is required')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Nonempty instrument array required')
    records = [_record(row) for row in rows]
    encoded = [json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(',', ':')) for row in records]
    snapshot = save_snapshot(db, source_id, source_url, rows, stamp)
    with db:
        db.executemany('''INSERT INTO catalog_observations
            (source_id,instrument_id,observed_at,snapshot_id,record_json) VALUES(?,?,?,?,?)
            ON CONFLICT(source_id,instrument_id,observed_at,record_json) DO NOTHING''',
            [(source_id, row['instrument_id'], stamp, snapshot, content)
             for row, content in zip(records, encoded)])
    return snapshot


def search_catalog(db: sqlite3.Connection, query: str, *, as_of: str | None = None) -> list[dict]:
    """Latest known record per provider identity; retain equally dated conflicts."""
    term = normalize(query)
    if not term:
        raise ValueError('Search term is required')
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''WITH ranked AS (
        SELECT c.*, DENSE_RANK() OVER (
            PARTITION BY c.source_id,c.instrument_id ORDER BY c.observed_at DESC) AS version_rank
        FROM catalog_observations c WHERE (? IS NULL OR c.observed_at <= ?)
    ), latest AS (
        SELECT *, COUNT(*) OVER (PARTITION BY source_id,instrument_id) AS versions
        FROM ranked WHERE version_rank=1
    ) SELECT l.source_id,l.observed_at,l.record_json,l.versions,s.source_url,l.snapshot_id
      FROM latest l JOIN snapshots s ON s.id=l.snapshot_id''', (stamp, stamp))
    results = []
    compact = term.replace(' ', '')
    for source, observed, record_json, versions, url, snapshot in rows:
        record = json.loads(record_json)
        names = [normalize(record['symbol']), normalize(record['name']), *map(normalize, record['aliases'])]
        if not any(compact in name.replace(' ', '') for name in names):
            continue
        exact_symbol = compact == names[0].replace(' ', '')
        result = {**record, 'source_id': source, 'source_url': url, 'observed_at': observed,
                  'snapshot_id': snapshot, 'conflict': versions > 1}
        results.append((not exact_symbol, source, record['instrument_id'], record_json, result))
    results.sort(key=lambda item: item[:4])
    return [item[-1] for item in results]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('data/research.sqlite3'))
    sub = parser.add_subparsers(dest='command', required=True)
    ingest = sub.add_parser('import-json')
    ingest.add_argument('file', type=Path)
    ingest.add_argument('--source', required=True)
    ingest.add_argument('--url', required=True)
    ingest.add_argument('--observed-at', required=True)
    search = sub.add_parser('search')
    search.add_argument('query')
    search.add_argument('--as-of')
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(args.db) as db:
            initialize_catalog(db)
            if args.command == 'import-json':
                snapshot = import_catalog(db, args.source, args.url, args.observed_at,
                                          json.loads(args.file.read_text(encoding='utf-8')))
                print('Snapshot:', snapshot)
            else:
                print(json.dumps(search_catalog(db, args.query, as_of=args.as_of), ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'Catalog operation failed: {exc}\n')


if __name__ == '__main__':
    main()

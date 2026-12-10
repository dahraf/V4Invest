"""Market calendar: Jalali dates, weekly closed days, imported holidays/closures and coverage.

Holidays (many follow the lunar Hijri calendar) and unscheduled closures cannot be
computed reliably, so they are imported with provenance. A day outside an imported
coverage window is reported as unknown rather than guessed.
"""
import argparse
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .catalog import utc_stamp
from .store import initialize, migrate, save_snapshot

# Tehran securities markets have traded Saturday–Wednesday; Thursday and Friday are closed.
# Rules are dated so a future change of the official weekend can be recorded, not overwritten.
WEEKLY_CLOSED = {'tehran': [(date(1900, 1, 1), frozenset({3, 4}))]}  # Monday=0 … Thursday=3, Friday=4
KINDS = {'holiday', 'closure'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS market_closures (
    market TEXT NOT NULL,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    reason TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    observed_at TEXT NOT NULL,
    PRIMARY KEY (market, day, kind, reason)
);
CREATE TABLE IF NOT EXISTS market_calendar_coverage (
    market TEXT NOT NULL,
    start_day TEXT NOT NULL,
    end_day TEXT NOT NULL,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
    observed_at TEXT NOT NULL,
    PRIMARY KEY (market, start_day, end_day, snapshot_id)
)
'''


# --- Jalali (Solar Hijri) conversion, arithmetic algorithm valid for 1-3177 AP ---------------

_BREAKS = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192,
           2262, 2324, 2394, 2456, 3178]


def _jal_cal(jy: int) -> tuple[int, int, int]:
    """Return (leap, gregorian year, March day of Farvardin 1) for a Jalali year."""
    if not _BREAKS[0] <= jy < _BREAKS[-1]:
        raise ValueError(f'Jalali year {jy} out of supported range')
    gy, leap_j, jp = jy + 621, -14, _BREAKS[0]
    for jm in _BREAKS[1:]:
        jump = jm - jp
        if jy < jm:
            break
        leap_j += jump // 33 * 8 + (jump % 33) // 4
        jp = jm
    n = jy - jp
    leap_j += n // 33 * 8 + ((n % 33) + 3) // 4
    if jump % 33 == 4 and jump - n == 4:
        leap_j += 1
    leap_g = gy // 4 - (gy // 100 + 1) * 3 // 4 - 150
    march = 20 + leap_j - leap_g
    if jump - n < 6:
        n = n - jump + (jump + 4) // 33 * 33
    rest = (n + 1) % 33 - 1  # JavaScript-style remainder semantics from the reference algorithm
    leap = 4 if rest == -1 else rest % 4
    return leap, gy, march


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> date:
    if not 1 <= jm <= 12 or not 1 <= jd <= (31 if jm <= 6 else 30):
        raise ValueError('Invalid Jalali month/day')
    leap, gy, march = _jal_cal(jy)
    if jm == 12 and jd == 30 and leap != 0:
        raise ValueError(f'Esfand 30 does not exist in {jy}')
    offset = (jm - 1) * 31 + jd - 1 if jm <= 7 else 186 + (jm - 7) * 30 + jd - 1
    return date(gy, 3, march) + timedelta(days=offset)


def gregorian_to_jalali(day: date) -> tuple[int, int, int]:
    jy = day.year - 621
    start = date(day.year, 3, _jal_cal(jy)[2])
    if day < start:
        jy -= 1
        start = date(day.year - 1, 3, _jal_cal(jy)[2])
    k = (day - start).days
    if k < 186:
        return jy, k // 31 + 1, k % 31 + 1
    k -= 186
    return jy, k // 30 + 7, k % 30 + 1


def parse_day(text: str) -> date:
    """Accept Gregorian YYYY-MM-DD or Jalali YYYY/MM/DD (Persian or Latin digits)."""
    if not isinstance(text, str):
        raise ValueError('Date must be a string')
    text = text.strip().translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
    if '/' in text:
        parts = text.split('/')
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            raise ValueError(f'Invalid Jalali date: {text}')
        return jalali_to_gregorian(*map(int, parts))
    return date.fromisoformat(text)


# --- Calendar store ------------------------------------------------------------------------

def initialize_calendar(db: sqlite3.Connection) -> None:
    initialize(db)
    migrate(db, 'calendar', [SCHEMA])


def import_closures(db: sqlite3.Connection, market: str, source_url: str, observed_at: str,
                    start: str, end: str, closures: list[dict]) -> int:
    """Import every non-weekly closure of [start, end]; the window then counts as covered."""
    if market not in WEEKLY_CLOSED:
        raise ValueError(f'Unknown market: {market}')
    url = urlsplit(source_url)
    if url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError('Use a credential-free HTTPS evidence URL')
    stamp = utc_stamp(observed_at)
    first, last = parse_day(start), parse_day(end)
    if first > last:
        raise ValueError('Coverage start is after end')
    if not isinstance(closures, list):
        raise ValueError('Closures must be an array')
    rows = []
    for item in closures:
        if not isinstance(item, dict) or set(item) - {'day', 'kind', 'reason'}:
            raise ValueError('Closure needs day, kind and reason only')
        day = parse_day(item.get('day'))
        if not first <= day <= last:
            raise ValueError(f'{day} is outside the declared coverage window')
        if item.get('kind') not in KINDS:
            raise ValueError('kind must be "holiday" or "closure"')
        reason = item.get('reason')
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError('reason is required')
        rows.append((market, day.isoformat(), item['kind'], reason.strip()))
    payload = {'market': market, 'start': first.isoformat(), 'end': last.isoformat(), 'closures': closures}
    snapshot = save_snapshot(db, f'calendar:{market}', source_url, payload, stamp)
    with db:
        db.executemany('''INSERT INTO market_closures(market,day,kind,reason,snapshot_id,observed_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING''', [(*r, snapshot, stamp) for r in rows])
        db.execute('''INSERT INTO market_calendar_coverage(market,start_day,end_day,snapshot_id,observed_at)
            VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING''',
                   (market, first.isoformat(), last.isoformat(), snapshot, stamp))
    return snapshot


def _weekly_closed(market: str, day: date) -> bool:
    rules = [days for since, days in WEEKLY_CLOSED[market] if since <= day]
    return day.weekday() in rules[-1]


def _covered(db: sqlite3.Connection, market: str, day: date) -> bool:
    return db.execute('SELECT 1 FROM market_calendar_coverage WHERE market=? AND start_day<=? AND end_day>=?',
                      (market, day.isoformat(), day.isoformat())).fetchone() is not None


def is_trading_day(db: sqlite3.Connection, market: str, day: date) -> bool | None:
    """True/False when known; None when the day is outside imported coverage."""
    if market not in WEEKLY_CLOSED:
        raise ValueError(f'Unknown market: {market}')
    if _weekly_closed(market, day):
        return False
    if db.execute('SELECT 1 FROM market_closures WHERE market=? AND day=?',
                  (market, day.isoformat())).fetchone():
        return False
    return True if _covered(db, market, day) else None


def trading_days_after(db: sqlite3.Connection, market: str, start: date, end: date) -> int | None:
    """Trading days in (start, end]; None if any day in that span is not covered."""
    count, day = 0, start + timedelta(days=1)
    while day <= end:
        state = is_trading_day(db, market, day)
        if state is None:
            return None
        count += state
        day += timedelta(days=1)
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('data/research.sqlite3'))
    sub = parser.add_subparsers(dest='command', required=True)
    ingest = sub.add_parser('import-json', help='JSON array of {day, kind, reason}')
    ingest.add_argument('file', type=Path)
    ingest.add_argument('--market', default='tehran')
    ingest.add_argument('--url', required=True)
    ingest.add_argument('--observed-at', required=True)
    ingest.add_argument('--start', required=True, help='Coverage start, YYYY-MM-DD or Jalali YYYY/MM/DD')
    ingest.add_argument('--end', required=True)
    check = sub.add_parser('day')
    check.add_argument('day')
    check.add_argument('--market', default='tehran')
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(args.db) as db:
            initialize_calendar(db)
            if args.command == 'import-json':
                print('Snapshot:', import_closures(db, args.market, args.url, args.observed_at, args.start,
                                                   args.end, json.loads(args.file.read_text(encoding='utf-8'))))
            else:
                day = parse_day(args.day)
                jy, jm, jd = gregorian_to_jalali(day)
                state = is_trading_day(db, args.market, day)
                print(json.dumps({'day': day.isoformat(), 'jalali': f'{jy:04d}/{jm:02d}/{jd:02d}',
                                  'trading': state, 'state': {True: 'open', False: 'closed', None: 'unknown'}[state]}))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'Calendar operation failed: {exc}\n')


if __name__ == '__main__':
    main()

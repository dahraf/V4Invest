"""Codal statements collected by tools/codal/collector.py, as point-in-time financial facts.

    python -m v4invest.codal_facts import --zip codal-data.zip --store store/codal
    python -m v4invest.codal_facts load --db data/live.sqlite3 --store store/codal

The store keeps the few figures the site uses, not the letters. Each comes from the company's own statements
(not the consolidated ones) with the letter's number and publication time. A letter whose balance sheet does
not balance is not used at all. Row matching is adapted from iran-bourse-mcp (MIT, tools/codal/NOTICE.txt).
"""
import argparse
import gzip
import json
import re
import sqlite3
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

from .codal_page import grids, key, meta, period, pick, tidy, unit_multiplier
from .fundamentals import import_facts
from .market_calendar import jalali_to_gregorian
from .prices import MARKET_TZ

SOURCE_ID = 'codal'
MAX_MEMBER = 5_000_000
URL = re.compile(r'Reports/Decision\.aspx\?[\w%&=.+/-]{1,300}')
# metric -> labels; "=" is the whole label, otherwise its beginning
ROWS = {
    'income': {
        'revenue': ['=درآمدهایعملیاتی', '=درآمدعملیاتی', '=درآمدهایبیمهای', '=فروشخالص', '=فروشخالصودرآمدارائهخدمات',
                    '=جمعدرآمدهایعملیاتی', '=جمعدرآمدها'],
        'gross_profit': ['=سود(زیان)ناخالص', '=سود(زیان)ناخالصفعالیتهایبیمهای'],
        'operating_income': ['=سود(زیان)عملیاتی'],
        'net_income': ['=سود(زیان)خالص'],
        'eps': ['=سود(زیان)پایههرسهم', '=سود(زیان)پایههرسهم(ریال)', '=سود(زیان)خالصهرسهم–ریال', '=سود(زیان)خالصهرسهم-ریال'],
    },
    'balance': {
        'total_assets': ['=جمعداراییها'],
        'total_liabilities': ['=جمعبدهیها'],
        'total_equity': ['=جمعحقوقمالکانه', '=جمعحقوقصاحبانسهام'],
    },
    'cashflow': {'operating_cash_flow': ['جریانخالصورود(خروج)نقدحاصلازفعالیتهایعملیاتی']},
}


def _match(lab: str, patterns: list[str]) -> bool:
    k = key(lab)
    return any((k == p[1:]) if p.startswith("=") else k.startswith(p) for p in patterns)


def _columns_roles(columns: list[str], months: int) -> dict[str, int]:
    """Which value column is this period, the same period last year and the last full fiscal year.

    Codal's form fixes the order: this period, the same period last year, the last full year (an annual report leaves
    the middle one empty). Only the order is used, because companies often type a wrong date above the second and
    third columns. Change-% columns are skipped.
    """
    real = [i for i, c in enumerate(columns) if c and 'درصد' not in key(c)]
    dated = [i for i in real if re.search(r'\d{4}/\d{2}/\d{2}', columns[i])]
    if len(dated) < 2:
        return {'current': (dated or real)[0]} if real else {}
    if months == 12:
        return {'current': dated[0], 'last_year': dated[-1]}
    return dict(zip(('current', 'previous', 'last_year'), dated))


def _ends(period_end: str, months: int) -> dict[str, str]:
    """Jalali end of each column's period, from this period's end alone."""
    y, m, d = (int(x) for x in period_end.split('/'))
    ahead = m + 12 - months  # the month this fiscal year ends in
    year, month = (y - 1, ahead) if ahead <= 12 else (y, ahead - 12)
    last = 31 if month <= 6 else 30 if month < 12 else 29
    return {'current': period_end, 'previous': f'{y - 1}/{m:02d}/{min(d, 29) if m == 12 else d:02d}',
            'last_year': f'{year}/{month:02d}/{last if months != 12 else min(d, last):02d}'}


def halves(g: dict) -> list[dict]:
    """A table laid out side by side (assets left, liabilities and equity right, as insurers file it) as two tables.

    Such a table has, in some row, a label among the values: a text cell followed by numbers. Everything from that
    position on is the right-hand table, with that cell as its label."""
    split = None
    for row in g["rows"]:
        vals = row["values"]
        for j, v in enumerate(vals):
            if j > 0 and isinstance(v, str) and v.strip() and any(isinstance(x, (int, float)) for x in vals[j + 1:]):
                split = j
                break
        if split is not None:
            break
    if split is None:
        return [g]
    left = {**g, "columns": g["columns"][:split], "rows": [{"label": r["label"], "values": r["values"][:split]} for r in g["rows"]]}
    right_rows = []
    for r in g["rows"]:
        vals = r["values"]
        lab = vals[split] if len(vals) > split and isinstance(vals[split], str) else None
        right_rows.append({"label": tidy(lab) if lab else None, "values": vals[split + 1:]})
    right = {**g, "columns": g["columns"][split + 1:], "rows": right_rows}
    return [left, right]


def _day(text) -> str | None:
    found = re.search(r'(\d{4})/(\d{1,2})/(\d{1,2})', tidy(text))
    try:
        return jalali_to_gregorian(*(int(x) for x in found.groups())).isoformat() if found else None
    except ValueError:
        return None


def _moment(text) -> str | None:
    found = re.search(r'(\d{4}/\d{1,2}/\d{1,2})\s+(\d{1,2}):(\d{2})', tidy(text))
    day = _day(found[1]) if found else None
    return datetime.fromisoformat(f'{day}T{int(found[2]):02d}:{found[3]}:00').replace(tzinfo=MARKET_TZ) \
        .astimezone(timezone.utc).isoformat() if day else None


def _table(ds: dict, kind: str, months: int) -> dict:
    """{metric: {role: rial value}} of one sheet."""
    tables = grids(ds)
    if not tables:
        return {}
    parts = halves(tables[0])
    columns, unit, found = _columns_roles(parts[0]['columns'], months), unit_multiplier(tables[0]['unit_note']), {}
    for row in (r for part in parts for r in part['rows']):
        for metric, labels in ROWS[kind].items():
            if not row['label'] or not _match(row['label'], labels):
                continue
            scale = 1 if metric == 'eps' else unit
            values = {role: row['values'][i] * scale for role, i in columns.items()
                      if i < len(row['values']) and isinstance(row['values'][i], (int, float))}
            # a bank leaves the first EPS row at zero and reports the figure in the next one
            if values and (metric not in found or metric == 'eps' and not any(found[metric].values())):
                found[metric] = values
    return found


def balances(sheet: dict) -> bool:
    a, b, c = ((sheet.get(k) or {}).get('current') for k in ('total_assets', 'total_liabilities', 'total_equity'))
    return a is not None and b is not None and c is not None and a > 0 and abs(a - b - c) <= a * .005


def _address(letter: dict) -> str:
    return 'https://www.codal.ir/' + str(letter['Url']).lstrip('/')


def statement_facts(instrument_id: str, statement: dict) -> list[dict]:
    letter, sheets = statement['letter'], statement['sheets']
    about = meta(next(iter(sheets.values())))
    months, published = about['period_months'], _moment(letter.get('PublishDateTime'))
    if months not in (3, 6, 9, 12) or not published or _day(about['period_end']) is None:
        return []
    if 'balance' in sheets and not balances(_table(sheets['balance'], 'balance', months)):
        return []  # read wrongly, or odd: say nothing rather than something wrong
    audited, ends = 'حسابرسی شده' in tidy(letter.get('Title')), _ends(about['period_end'], months)
    rows = []
    for kind, ds in sheets.items():
        for metric, values in _table(ds, kind, months).items():
            for role, value in values.items():
                if kind == 'balance' and role != 'current':
                    continue  # its other column is the last year end, already in that year's letter
                if role != 'current' and value == 0:
                    continue  # an empty column, not a zero
                end = _day(ends[role])
                if end is None or end > published[:10]:
                    continue
                rows.append({'instrument_id': instrument_id, 'metric': metric, 'period_end': end,
                             'period_months': 12 if role == 'last_year' else months, 'scope': 'standalone',
                             'audited': audited, 'published_at': published, 'value': str(value), 'unit': 'IRR', 'currency': 'IRR',
                             'document_url': _address(letter)})
    return rows


def read_zip(path: Path) -> dict:
    """Checked content of a collected zip: {'facts': [...], 'letters': {id: newest letter read}, 'seen': counts}.
    The file comes from outside, so only expected names, sizes and shapes are taken."""
    facts, letters, read, foreign, seen = [], {}, set(), set(), {'companies': 0, 'with_statements': 0, 'used': 0}
    with zipfile.ZipFile(path) as bundle:
        for info in bundle.infolist()[:5000]:
            if not re.fullmatch(r'[0-9A-Za-z-]+\.json\.gz', info.filename) or info.file_size > MAX_MEMBER:
                continue
            try:
                with bundle.open(info) as raw, gzip.open(raw) as text:
                    body = text.read(MAX_MEMBER * 10 + 1)
                if len(body) > MAX_MEMBER * 10:
                    continue
                record = json.loads(body)
                iid = record['id']
                if not re.fullmatch(r'tse:\d{5,25}', iid):
                    continue
                statements = [s for s in record['statements'] if URL.fullmatch(str(s['letter'].get('Url') or '').lstrip('/'))]
                read |= {(iid, _address(s['letter'])) for s in statements}
                if statements and not (own := [s for s in statements if period(s['letter'])]):
                    print('a subsidiary, not the company:', info.filename)
                    foreign.add(iid)
                    continue
                statements = own if statements else []
                rows = [r for s in statements for r in statement_facts(iid, s)]
                day = datetime.fromisoformat(record['fetched_at']).date().isoformat()
            except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, IndexError):
                print('unreadable:', info.filename)
                continue
            seen['companies'] += 1
            seen['with_statements'] += bool(statements)
            seen['used'] += bool(rows)
            facts += rows
            letters[iid] = {'day': day, 'used': bool(rows), 'tried': record.get('tried'),
                            **({'no': statements[0]['letter'].get('TracingNo'), **(period(statements[0]['letter']) or {})} if statements else {})}
    return {'facts': facts, 'letters': letters, 'read': read, 'foreign': foreign, 'seen': seen}


def _stored(store: Path) -> dict:
    path = store / 'facts.json.gz'
    return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else {'facts': [], 'letters': {}}


def save(store: Path, new: dict) -> int:
    """Adds facts to the store. A letter read again replaces what was taken from it before; one that turned out to be a
    subsidiary's takes its figures away, and the company goes back on the list."""
    old = _stored(store)
    kept = [f for f in old['facts'] if (f['instrument_id'], f['document_url']) not in new['read']]
    merged = {json.dumps(r, ensure_ascii=False, sort_keys=True): r for r in kept + new['facts']}
    for iid in new['foreign']:
        old['letters'].pop(iid, None)
    store.mkdir(parents=True, exist_ok=True)
    payload = {'source_id': SOURCE_ID, 'updated_at': datetime.now(timezone.utc).isoformat(), 'facts': [merged[k] for k in sorted(merged)],
               'letters': {**old['letters'], **new['letters']}}
    (store / 'facts.json.gz').write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode(), mtime=0))
    return len(merged)


def _feed_letter(a: dict) -> dict:
    """A BrsApi announcement in the shape of Codal's own search."""
    link = str(a.get('link') or '')
    return {'TracingNo': a.get('tracing_no'), 'Symbol': a.get('l18'), 'Title': a.get('title'), 'HasHtml': True,
            'PublishDateTime': f"{str(a.get('date_publish') or '').replace('-', '/')} {a.get('time_publish') or ''}",
            'Url': link[link.find('/Reports/'):] if '/Reports/' in link else ''}


def work(store: Path, announcements: list[dict], rows: list[dict], today: date) -> list[dict]:
    """What the collector should read, most valuable companies first: those never read, and those that
    published a newer or an audited statement since. The announcements come from the cloud's own feed, so
    the device does not have to search Codal for them."""
    known, feed, due = _stored(store)['letters'], {}, []
    for a in announcements:
        if '&let=6&' in str(a.get('link')):
            feed.setdefault(key(a.get('l18')), []).append(_feed_letter(a))
    for r in sorted((r for r in rows if r['instrument_type'] == 'stock' and r['instrument_id'].startswith('tse:')),
                    key=lambda r: -float(r.get('market_cap') or 0)):
        have = known.get(r['instrument_id'])
        newest = next(iter(pick(feed.get(key(r['symbol']), []), r['symbol'])), None)
        about = period(newest) if newest else None
        if have and (not have.get('end') or not have['used']):  # nothing usable then: look again after a month
            needed = (today - date.fromisoformat(have['day'])).days >= 30 or newest and str(newest['TracingNo']) not in (str(have.get('no')), str(have.get('tried')))
        else:
            needed = not have or about and str(newest['TracingNo']) != str(have.get('tried')) and \
                (about['end'], about['months'], about['audited']) > (have['end'], have['months'], have['audited'])
        if needed:
            due.append({'id': r['instrument_id'], 'symbol': r['symbol'], **({'letter': newest} if newest else {}),
                        **({'annual': True} if 'بانک' in (r.get('sector') or '') else {})})
    return due


def load(db: sqlite3.Connection, store: Path) -> int:
    payload = _stored(store)
    if payload['facts']:
        import_facts(db, SOURCE_ID, 'https://www.codal.ir/', payload['updated_at'], payload['facts'])
    return len(payload['facts'])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    take = sub.add_parser('import', help='add the figures of a collected zip to the store')
    take.add_argument('--zip', type=Path, required=True)
    put = sub.add_parser('load', help='load the store into a site database')
    put.add_argument('--db', type=Path, required=True)
    for command in (take, put):
        command.add_argument('--store', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'load':
        with sqlite3.connect(args.db) as db:
            print('Codal facts:', load(db, args.store))
        return
    found = read_zip(args.zip)
    if not found['letters'] and not found['foreign']:
        with zipfile.ZipFile(args.zip) as bundle:
            if bundle.namelist() == ['log.txt']:  # Codal gave nothing; the collector says how it went
                print('Only a log')
                return
        raise SystemExit('Nothing usable in this file')
    print(found['seen'], 'facts in store:', save(args.store, found))


if __name__ == '__main__':
    main()

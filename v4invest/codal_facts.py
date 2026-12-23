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
from datetime import datetime, timezone
from pathlib import Path

from .codal_page import grids, key, meta, tidy, unit_multiplier
from .fundamentals import import_facts
from .market_calendar import jalali_to_gregorian
from .prices import MARKET_TZ

SOURCE_ID = 'codal'
MAX_MEMBER = 5_000_000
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


def _columns_roles(columns: list[str], fiscal_year_end: str | None = None) -> dict[str, int]:
    """Which value column is this period, the same period last year and the last full fiscal year.

    Decided by the dates in the headers: the first dated column is this period; a column ending on the same month and
    day a year earlier is the same period last year; a column ending on the fiscal year-end day is the last full year.
    Change-% columns are skipped.
    """
    dated = []
    for i, c in enumerate(columns):
        k = key(c)
        d = re.search(r"\d{4}/\d{2}/\d{2}", c or "")
        if c and "درصد" not in k and d:
            dated.append((i, d[0]))
    roles: dict[str, int] = {}
    if not dated:
        plain = [i for i, c in enumerate(columns) if c and "درصد" not in key(c)]
        return {"current": plain[0]} if plain else {}
    cur_i, cur_d = dated[0]
    roles["current"] = cur_i
    fy_md = (fiscal_year_end or "")[5:]
    for i, d in dated[1:]:
        if d[5:] == cur_d[5:] and "previous" not in roles:
            roles["previous"] = i
        elif fy_md and d[5:] == fy_md and "last_year" not in roles:
            roles["last_year"] = i
    return roles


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


def _table(ds: dict, kind: str, year_end: str | None) -> tuple[dict, dict]:
    """({metric: {role: rial value}}, {role: column title}) of one sheet."""
    tables = grids(ds)
    if not tables:
        return {}, {}
    parts = halves(tables[0])
    columns, unit, found = _columns_roles(parts[0]['columns'], year_end), unit_multiplier(tables[0]['unit_note']), {}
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
    return found, {role: parts[0]['columns'][i] for role, i in columns.items()}


def balances(sheet: dict) -> bool:
    a, b, c = ((sheet.get(k) or {}).get('current') for k in ('total_assets', 'total_liabilities', 'total_equity'))
    return a is not None and b is not None and c is not None and a > 0 and abs(a - b - c) <= a * .005


def statement_facts(instrument_id: str, statement: dict) -> list[dict]:
    letter, sheets = statement['letter'], statement['sheets']
    about = meta(next(iter(sheets.values())))
    year_end, months, published = about['fiscal_year_end'], about['period_months'], _moment(letter.get('PublishDateTime'))
    if months not in (3, 6, 9, 12) or not published or _day(about['period_end']) is None:
        return []
    if 'balance' in sheets and not balances(_table(sheets['balance'], 'balance', year_end)[0]):
        return []  # read wrongly, or odd: say nothing rather than something wrong
    audited = 'حسابرسی شده' in tidy(letter.get('Title'))
    rows = []
    for kind, ds in sheets.items():
        found, columns = _table(ds, kind, year_end)
        for metric, values in found.items():
            for role, value in values.items():
                if kind == 'balance' and role != 'current':
                    continue  # its other column is the last year end, already in that year's letter
                if role != 'current' and value == 0:
                    continue  # an empty column, not a zero
                end = _day(about['period_end'] if role == 'current' else columns[role])
                if end is None or end > published[:10]:
                    continue
                rows.append({'instrument_id': instrument_id, 'metric': metric, 'period_end': end,
                             'period_months': 12 if role == 'last_year' else months, 'scope': 'standalone',
                             'audited': audited, 'published_at': published, 'value': str(value), 'unit': 'IRR', 'currency': 'IRR',
                             'document_url': 'https://www.codal.ir/' + str(letter['Url']).lstrip('/')})
    return rows


def read_zip(path: Path) -> tuple[list[dict], dict]:
    facts, seen = [], {'companies': 0, 'with_statements': 0, 'used': 0}
    with zipfile.ZipFile(path) as bundle:
        for info in bundle.infolist():
            if not re.fullmatch(r'[0-9A-Za-z-]+\.json\.gz', info.filename) or info.file_size > MAX_MEMBER:
                continue
            with bundle.open(info) as raw, gzip.open(raw) as text:
                body = text.read(MAX_MEMBER * 10 + 1)
            if len(body) > MAX_MEMBER * 10:
                continue
            record = json.loads(body)
            if not re.fullmatch(r'tse:\d{5,25}', str(record.get('id'))):
                continue
            rows = [r for s in record['statements'] for r in statement_facts(record['id'], s)]
            seen['companies'] += 1
            seen['with_statements'] += bool(record['statements'])
            seen['used'] += bool(rows)
            facts += rows
    return facts, seen


def save(store: Path, new: list[dict]) -> int:
    """Adds facts to the store; the same fact twice stays one."""
    path = store / 'facts.json.gz'
    old = json.loads(gzip.decompress(path.read_bytes()))['facts'] if path.exists() else []
    merged = {json.dumps(r, ensure_ascii=False, sort_keys=True): r for r in old + new}
    store.mkdir(parents=True, exist_ok=True)
    payload = {'source_id': SOURCE_ID, 'updated_at': datetime.now(timezone.utc).isoformat(), 'facts': [merged[k] for k in sorted(merged)]}
    path.write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode(), mtime=0))
    return len(merged)


def load(db: sqlite3.Connection, store: Path) -> int:
    path = store / 'facts.json.gz'
    if not path.exists():
        return 0
    payload = json.loads(gzip.decompress(path.read_bytes()))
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
    facts, seen = read_zip(args.zip)
    print(seen, 'facts in store:', save(args.store, facts))


if __name__ == '__main__':
    main()

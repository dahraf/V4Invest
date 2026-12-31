"""The market's past, read once from TSETMC on a device in Iran (tools/codal/history.py) and kept on the `history` branch.

One file per instrument, history/<code>.json.gz: daily prices as traded (rial, not adjusted), buying and selling of
individuals and institutions since 2016, price adjustments and changes of capital; for an index its daily level.

    python -m v4invest.history import --zip upload.zip --store past/history
"""
import argparse
import gzip
import json
import re
import zipfile
from datetime import date, datetime
from pathlib import Path

NAME = re.compile(r'hist-tse-(\d{5,25})\.json\.gz')
WIDTHS = {'prices': 10, 'flows': 10, 'adjust': 3, 'capital': 3, 'index': 4}
MAX_FILE, MAX_BODY, MAX_ROWS = 3_000_000, 30_000_000, 12_000


def _rows(value: object, width: int) -> list[list]:
    """Rows of numbers that begin with a real day, each day once, in order; anything else is refused."""
    if not isinstance(value, list) or len(value) > MAX_ROWS:
        raise ValueError('rows')
    days = {}
    for row in value:
        if len(row) != width or any(type(x) not in (int, float) or not 0 <= x < 1e18 for x in row):
            raise ValueError('row')
        date(row[0] // 10000, row[0] // 100 % 100, row[0] % 100)
        days[row[0]] = row
    return [days[d] for d in sorted(days)]


def import_zip(path: Path, store: Path) -> dict:
    """Takes the expected files of an upload into the store. It comes from outside, so names, sizes and shapes are checked."""
    seen = {'instruments': 0, 'days': 0, 'refused': 0}
    store.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as bundle:
        for info in bundle.infolist()[:3000]:
            name = NAME.fullmatch(info.filename)
            if not name:
                continue
            try:
                if info.file_size > MAX_FILE:
                    raise ValueError('size')
                with bundle.open(info) as raw, gzip.open(raw) as text:
                    body = text.read(MAX_BODY + 1)
                if len(body) > MAX_BODY:
                    raise ValueError('size')
                record = json.loads(body)
                kept = {k: _rows(record[k], w) for k, w in WIDTHS.items() if k in record}
                if record['id'] != f'tse:{name[1]}' or not (kept.get('prices') or kept.get('index')):
                    raise ValueError('empty')
                kept = {'code': name[1], 'symbol': str(record['symbol'])[:60],
                        'fetched_at': datetime.fromisoformat(record['fetched_at']).isoformat(), **kept}
            except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError):
                seen['refused'] += 1
                print('not used:', info.filename)
                continue
            (store / f'{name[1]}.json.gz').write_bytes(
                gzip.compress(json.dumps(kept, ensure_ascii=False, separators=(',', ':')).encode(), mtime=0))
            seen['instruments'] += 1
            seen['days'] += len(kept.get('prices') or kept.get('index') or [])
    return seen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['import'])
    parser.add_argument('--zip', type=Path, required=True)
    parser.add_argument('--store', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(import_zip(args.zip, args.store)))


if __name__ == '__main__':
    main()

"""Export the web UI and precomputed JSON as a static site (for GitHub Pages).

    python -m v4invest.demo_data --db data/demo.sqlite3
    python -m v4invest.static_site --db data/demo.sqlite3 --out dist

Search runs in the browser over an exported index; market and dossier views are precomputed per
investment profile. The exported data is exactly what the database holds, so only publish a
database whose contents may be redistributed (the demo database is fictional).
"""
import argparse
import json
import shutil
import sqlite3
from pathlib import Path

from .catalog import normalize
from .dossier import build
from .market import coverage, overview
from .prices import price_history
from .scoring import PROFILES, score_all
from .search import _candidates, search

WEB = Path(__file__).resolve().parent.parent / 'web'
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'self'")


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':'), default=str), encoding='utf-8')


def export(db: sqlite3.Connection, out: Path, *, price_source: str, action_source: str | None, demo: bool) -> int:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ('app.js', 'style.css'):
        shutil.copy(WEB / name, out / name)
    html = (WEB / 'index.html').read_text(encoding='utf-8').replace(
        '<meta charset="utf-8">',
        f'<meta charset="utf-8">\n  <meta name="v4i-mode" content="static">\n'
        f'  <meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '  <meta name="referrer" content="no-referrer">', 1)
    (out / 'index.html').write_text(html, encoding='utf-8')
    (out / '.nojekyll').write_text('', encoding='utf-8')
    _write(out / 'data' / 'meta.json', {'demo': demo, 'profiles': list(PROFILES), 'price_source': price_source,
                                        'coverage': coverage(db, price_source)})
    scores = {p: score_all(db, price_source, profile=p, action_source=action_source) for p in PROFILES}
    candidates = _candidates(db, None)
    records = [r for r in candidates if r['source_id'] == price_source] or candidates
    index, files = [], 0
    for n, record in enumerate(sorted(records, key=lambda r: r['instrument_id'])):
        file = f'i{n}'
        index.append({'file': file, 'symbol': record['symbol'], 'name': record['name'], 'sector': record.get('sector'),
                      'k_symbol': normalize(record['symbol']), 'k_isin': normalize(record.get('isin', '')) or None,
                      'k_names': [normalize(x) for x in [record['name'], *record.get('aliases', []),
                                                         *([record['name_en']] if record.get('name_en') else [])]]})
        hits = search(db, record['symbol'], limit=5, candidates=candidates)
        for profile in PROFILES:
            dossier = build(db, record['symbol'], price_source=price_source, action_source=action_source, profile=profile,
                            scores=scores[profile], hits=hits)
            if dossier.get('found'):
                history = price_history(db, price_source, dossier['instrument_id'])[-120:]
                dossier['chart'] = [{'d': r['trade_date'], 'c': r['close']} for r in history if not r['conflict']]
            _write(out / 'data' / 'dossier' / f'{file}-{profile}.json', dossier)
            files += 1
    _write(out / 'data' / 'search.json', index)
    for profile in PROFILES:
        _write(out / 'data' / f'market-{profile}.json',
               overview(db, price_source, action_source=action_source, profile=profile, scores=scores[profile]))
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=Path('data/demo.sqlite3'))
    parser.add_argument('--out', type=Path, default=Path('dist'))
    parser.add_argument('--price-source', default='demo')
    parser.add_argument('--action-source')
    args = parser.parse_args()
    with sqlite3.connect(f'file:{args.db.resolve()}?mode=ro', uri=True) as db:
        count = export(db, args.out, price_source=args.price_source, action_source=args.action_source,
                       demo=args.price_source == 'demo')
    print(f'Static site in {args.out} ({count} dossiers)')


if __name__ == '__main__':
    main()

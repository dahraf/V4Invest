"""Export the web UI and precomputed JSON as a static site (for GitHub Pages).

    python -m v4invest.demo_data --db data/demo.sqlite3
    python -m v4invest.static_site --db data/demo.sqlite3 --out dist

Search runs in the browser over an exported index; market and dossier views are precomputed.
The exported data is exactly what the database holds, so only publish a database
whose contents may be redistributed (the demo database is fictional).
"""
import argparse
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .catalog import instrument_kind, normalize, secondary_listings
from .dossier import build
from .flows import flow_history
from . import checks, codal_facts, market_wide, track
from .market import coverage, overview
from .market_wide import Extras
from .prices import MARKET_TZ, best_history
from .scoring import score_all
from .search import _candidates, search

WEB = Path(__file__).resolve().parent.parent / 'web'
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'self'")


def chart_rows(db: sqlite3.Connection, price_source: str, instrument_id: str) -> list[dict]:
    """The last trading year of prices for the chart: day, open, high, low, close, volume."""
    return [{'d': r['trade_date'], 'c': r['close'], **{k: r[name] for k, name in
             (('o', 'open'), ('h', 'high'), ('l', 'low'), ('v', 'volume')) if r.get(name) is not None}}
            for r in best_history(db, price_source, instrument_id)[-250:] if not r['conflict']]


def flow_rows(db: sqlite3.Connection, instrument_id: str) -> list[dict]:
    """Net individual buying (shares) per session, last 30."""
    return [{'d': r['trade_date'], 'n': int(r['individual_buy_volume']) - int(r['individual_sell_volume'])}
            for r in flow_history(db, instrument_id)[-30:]
            if r.get('individual_buy_volume') is not None and r.get('individual_sell_volume') is not None]


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':'), default=str), encoding='utf-8')


def export(db: sqlite3.Connection, out: Path, *, price_source: str, action_source: str | None, demo: bool,
           store: Path | None = None) -> int:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ('app.js', 'markets.js', 'style.css', 'theme.js', 'icon.svg'):
        shutil.copy(WEB / name, out / name)
    shutil.copytree(WEB / 'fonts', out / 'fonts')
    html = (WEB / 'index.html').read_text(encoding='utf-8').replace(
        '<meta charset="utf-8">',
        f'<meta charset="utf-8">\n  <meta name="v4i-mode" content="static">\n'
        f'  <meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '  <meta name="referrer" content="no-referrer">', 1)
    (out / 'index.html').write_text(html, encoding='utf-8')
    (out / '.nojekyll').write_text('', encoding='utf-8')
    _write(out / 'data' / 'meta.json', {'demo': demo, 'markets': bool(store), 'price_source': price_source,
                                        'coverage': coverage(db, price_source)})
    stamp = datetime.now(timezone.utc).isoformat()
    scores = score_all(db, price_source, action_source=action_source, as_of=stamp)
    candidates = _candidates(db, None)
    records = [r for r in candidates if r['source_id'] == price_source] or candidates
    folded = secondary_listings(records)
    other_symbols: dict[str, list[str]] = {}
    for r in records:
        if r['instrument_id'] in folded:
            other_symbols.setdefault(folded[r['instrument_id']], []).append(normalize(r['symbol']))
    records = [r for r in records if r['instrument_id'] not in folded]  # their main board covers them
    market = overview(db, price_source, action_source=action_source, scores=scores)
    boards = {r['instrument_id']: r['boards'] for r in market['rows'] if r.get('boards')}
    extras = Extras(store) if store else None
    if store:
        _write(out / 'data' / 'markets.json', market_wide.overview(store))
        _write(out / 'data' / 'track.json', track.evaluate(store))
        _write(out / 'data' / 'codal-work.json', codal_facts.work(
            store.parent / 'codal', market_wide.codal(store), market['rows'], datetime.now(MARKET_TZ).date()))
        for name, content in market_wide.files(store, datetime.now(MARKET_TZ).date()).items():
            _write(out / 'data' / name, content)
    errors = [f"{r['symbol']}: {e}" for r in market['rows'] for e in checks.row_errors(r)]
    shown = {r['instrument_id'] for r in market['rows'] if r['instrument_type'] in ('stock', 'fund')}
    index, files, jumps = [], 0, []
    for n, record in enumerate(sorted(records, key=lambda r: r['instrument_id'])):
        file = f'i{n}'
        index.append({'file': file, 'symbol': record['symbol'], 'name': record['name'], 'sector': record.get('sector'),
                      'type': record.get('instrument_type') or instrument_kind(record.get('isin')),
                      'k_symbol': normalize(record['symbol']), 'k_isin': normalize(record.get('isin', '')) or None,
                      'k_names': [normalize(x) for x in [record['name'], *record.get('aliases', []),
                                                         *([record['name_en']] if record.get('name_en') else [])]]
                      + other_symbols.get(record['instrument_id'], [])})
        hits = search(db, record['symbol'], limit=5, candidates=candidates)
        base = build(db, record['symbol'], price_source=price_source, action_source=action_source,
                     as_of=None, scores=scores, hits=hits)
        if base.get('found'):
            base['chart'] = chart_rows(db, price_source, base['instrument_id'])
            base['flow_days'] = flow_rows(db, base['instrument_id'])
            base['boards'] = boards.get(base['instrument_id'], [])
            if extras:
                base.update(extras.for_instrument(record['symbol'], record.get('name')))
            errors += [f"{record['symbol']}: {e}" for e in checks.dossier_errors(base)]
            if base['instrument_id'] in shown:
                jumps += [f"{record['symbol']} {j}" for j in checks.jumps(base['chart'])]
        _write(out / 'data' / 'dossier' / f'{file}.json', base)
        files += 1
    _write(out / 'data' / 'search.json', index)
    _write(out / 'data' / 'market-balanced.json', market)
    if jumps:
        print(f'{len(jumps)} price jumps to look at: ' + '; '.join(jumps[:20]))
    if errors:
        raise ValueError(f'{len(errors)} contradictory figures, not published: ' + '; '.join(errors[:20]))
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=Path('data/demo.sqlite3'))
    parser.add_argument('--out', type=Path, default=Path('dist'))
    parser.add_argument('--price-source', default='demo')
    parser.add_argument('--action-source')
    parser.add_argument('--store', type=Path, help='BrsApi store with market-wide snapshots and Codal (optional)')
    args = parser.parse_args()
    with sqlite3.connect(f'file:{args.db.resolve()}?mode=ro', uri=True) as db:
        count = export(db, args.out, price_source=args.price_source, action_source=args.action_source,
                       demo=args.price_source == 'demo', store=args.store)
    print(f'Static site in {args.out} ({count} dossiers)')


if __name__ == '__main__':
    main()

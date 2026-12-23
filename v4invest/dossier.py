"""One instrument's full research file: identity, prices, actions, fundamentals, flows, score,
and an explicit list of what is missing. Everything carries its source and observation time.

CLI:
    python -m v4invest.dossier --db data/research.sqlite3 search فولاد
    python -m v4invest.dossier --db data/research.sqlite3 show فولاد --price-source tsetmc
"""
import argparse
import json
from datetime import datetime, timezone
import sqlite3
from pathlib import Path

from .catalog import initialize_catalog
from .corporate_actions import actions
from .flows import flow_history, flow_summary
from .fundamentals import METRICS as FACT_METRICS, latest_fact, trailing_twelve_months
from .market_calendar import initialize_calendar
from .prices import best_history, freshness
from .quotes import latest_holders, latest_quote
from .scoring import initialize_scoring, score
from .search import search

def initialize_all(db: sqlite3.Connection) -> None:
    initialize_catalog(db)
    initialize_calendar(db)
    initialize_scoring(db)


def build(db: sqlite3.Connection, query: str, *, price_source: str, action_source: str | None = None,
          profile: str = 'balanced', as_of: str | None = None, scores: dict | None = None,
          hits: list[dict] | None = None) -> dict:
    """`scores` may carry precomputed score_all results for the same source, profile and time."""
    if hits is None:
        hits = search(db, query, limit=5, as_of=as_of)
    if not hits:
        return {'query': query, 'found': False, 'suggestions': []}
    top = hits[0]
    ids = [r['instrument_id'] for r in top['records'] if r['source_id'] == price_source] or \
          [r['instrument_id'] for r in top['records']]
    instrument_id = ids[0]
    missing = []
    now = datetime.now(timezone.utc).isoformat()
    history = best_history(db, price_source, instrument_id, as_of=as_of)
    prices = None
    if history:
        last = history[-1]
        prices = {'last': last, 'days': len(history), 'first_date': history[0]['trade_date'],
                  'freshness': freshness(db, price_source, instrument_id, now=as_of or now,
                                         max_age_days=5, market='tehran')}
    else:
        missing.append(f'daily prices from {price_source}')
    events = actions(db, action_source, instrument_id, as_of=as_of) if action_source else []
    if not action_source and not any(r.get('adjustment') == 'adjusted' for r in history):
        missing.append('corporate-action source')
    fundamentals = {}
    for metric, kind in FACT_METRICS.items():
        fact = trailing_twelve_months(db, instrument_id, metric, as_of=as_of) if kind in ('flow', 'per_share') else None
        fundamentals[metric] = fact or latest_fact(db, instrument_id, metric, as_of=as_of)
    absent = [m for m, v in fundamentals.items() if v is None]
    if absent:
        missing.append('financial facts: ' + ', '.join(absent))
    flows = flow_summary(flow_history(db, instrument_id, as_of=as_of))
    if flows is None:
        missing.append('individual/institutional flows')
    scored = None
    if history and scores is not None and instrument_id in scores:
        scored = scores[instrument_id]
    elif history:
        try:
            scored = score(db, price_source, instrument_id, profile=profile, action_source=action_source, as_of=as_of)
        except ValueError as exc:
            missing.append(f'score: {exc}')
    parts = [1.0, float(bool(history)), float(bool(action_source) or any(r.get('adjustment') == 'adjusted' for r in history)),
             (len(FACT_METRICS) - len(absent)) / len(FACT_METRICS), float(flows is not None)]
    return {'query': query, 'found': True, 'identity': top, 'other_matches': hits[1:],
            'instrument_id': instrument_id, 'prices': prices, 'corporate_actions': events,
            'fundamentals': fundamentals, 'flows': flows, 'score': scored,
            'quote': latest_quote(db, instrument_id, as_of=as_of),
            'holders': latest_holders(db, instrument_id, as_of=as_of),
            'missing': missing, 'completeness': _completeness(parts, scored), 'completeness_parts': parts}


def _completeness(parts: list[float], scored: dict | None) -> float:
    return round((sum(parts) + float(bool(scored) and scored['stance'] != 'insufficient_data')) / (len(parts) + 1), 2)


def with_score(dossier: dict, scored: dict | None) -> dict:
    """The same dossier under another investment profile's score."""
    return {**dossier, 'score': scored, 'completeness': _completeness(dossier['completeness_parts'], scored)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=Path('data/research.sqlite3'))
    sub = parser.add_subparsers(dest='command', required=True)
    find = sub.add_parser('search')
    find.add_argument('query')
    find.add_argument('--limit', type=int, default=10)
    find.add_argument('--as-of')
    for name in ('market', 'instrument-type', 'sector'):
        find.add_argument(f'--{name}')
    show = sub.add_parser('show')
    show.add_argument('query')
    show.add_argument('--price-source', required=True)
    show.add_argument('--action-source')
    show.add_argument('--profile', default='balanced')
    show.add_argument('--as-of')
    args = parser.parse_args()
    try:
        with sqlite3.connect(args.db) as db:
            initialize_all(db)
            if args.command == 'search':
                result = search(db, args.query, limit=args.limit, as_of=args.as_of, market=args.market,
                                instrument_type=args.instrument_type, sector=args.sector)
            else:
                result = build(db, args.query, price_source=args.price_source, action_source=args.action_source,
                               profile=args.profile, as_of=args.as_of)
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'Dossier failed: {exc}\n')


if __name__ == '__main__':
    main()

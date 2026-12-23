"""The model's track record: every trading day's scores, frozen when they were made, and what the
shares did afterwards.

    python -m v4invest.track record --store store/brsapi --db data/live.sqlite3

`record` writes brsapi/scores/<trade date>.json.gz once per trading day and never rewrites it, so a
later model cannot improve its own past. `evaluate` reads those files and the stored daily closes:
forward return of each group over 5, 20 and 60 stored sessions, against the equal-weighted average
of every scored share on the same day. Daily returns use the exchange's own previous close, so
capital increases and dividends do not distort them. Shares that stop trading keep their last price
and stay in the average (no survivorship bias).
"""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .brsapi import SOURCE_ID, _num, _read, _rows, _text, instrument_id, stored_days
from .brsapi_history import _write
from .prices import action_factor, sessions_between
from .scoring import MODEL_VERSION, score_all

HORIZONS = (5, 20, 60)
GROUPS = ('buy_candidate', 'hold', 'sell_candidate', 'top_fifth', 'bottom_fifth')


def record(store: Path, db: sqlite3.Connection, *, now: datetime | None = None) -> Path | None:
    """Freeze the scores of the newest stored trading day; None when it is already recorded."""
    days = stored_days(store)
    if not days:
        return None
    day = days[-1][1]['trade_date']
    path = store / 'scores' / f'{day}.json.gz'
    if path.exists():
        return None
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    rows = [{'id': i, 'composite': s['composite'], 'confidence': s['confidence'], 'stance': s['stance'],
             'preliminary': s['preliminary'], 'price': s['price']}
            for i, s in sorted(score_all(db, SOURCE_ID, as_of=stamp).items())
            if s['composite'] is not None and not s['secondary'] and s['last_trade_date'] == day]
    if not rows:
        return None
    _write(path, {'trade_date': day, 'recorded_at': stamp, 'model_version': MODEL_VERSION, 'profile': 'balanced',
                  'rows': rows})
    return path


def _daily_returns(days: list[tuple[Path, dict]]) -> list[dict[str, float]]:
    """Per stored session, each instrument's growth factor since the session stored before it."""
    out: list[dict[str, float]] = []
    closes: dict[str, float] = {}
    last_day = None
    for _, day in days:
        gap = sessions_between(last_day, day['trade_date']) if last_day else 0
        factors = {}
        for row in _rows(day['payload']):
            close, before = _num(row.get('pc')), _num(row.get('py'))
            if not close or close <= 0:
                continue
            iid = instrument_id(row, _text(row.get('l18')) or '')
            known = closes.get(iid)
            if known:
                action = action_factor(before, known, gap)
                factors[iid] = float(close) / (known * action if action else known)
            closes[iid] = float(close)
        out.append(factors)
        last_day = day['trade_date']
    return out


def evaluate(store: Path) -> dict:
    """Average forward return per group and horizon, over every recorded day old enough."""
    days = stored_days(store)
    position = {day['trade_date']: n for n, (_, day) in enumerate(days)}
    records = [_read(p) for p in sorted((store / 'scores').glob('*.json.gz'))]
    records = [r for r in records if r['trade_date'] in position]
    out = {'recorded_days': len(records), 'first_day': records[0]['trade_date'] if records else None,
           'model_versions': sorted({r['model_version'] for r in records}), 'horizons': []}
    growth = _daily_returns(days) if records else []
    for horizon in HORIZONS:
        sums = {g: [0, 0.0, 0] for g in GROUPS}  # observations, sum of excess return, beats average
        market, scored_days = [], 0
        for r in records:
            start = position[r['trade_date']]
            if start + horizon >= len(days):
                continue
            forward = {}
            for row in r['rows']:
                value = 1.0
                for factors in growth[start + 1:start + 1 + horizon]:
                    value *= factors.get(row['id'], 1.0)
                forward[row['id']] = value - 1
            average = sum(forward.values()) / len(forward)
            market.append(average)
            scored_days += 1
            ranked = sorted((row for row in r['rows'] if not row['preliminary']), key=lambda row: row['composite'])
            fifth = len(ranked) // 5
            groups = {g: [row for row in ranked if row['stance'] == g] for g in GROUPS[:3]}
            groups['top_fifth'] = ranked[-fifth:] if fifth else []
            groups['bottom_fifth'] = ranked[:fifth]
            for name, members in groups.items():
                for row in members:
                    excess = forward[row['id']] - average
                    sums[name][0] += 1
                    sums[name][1] += excess
                    sums[name][2] += excess > 0
        out['horizons'].append({
            'sessions': horizon, 'days': scored_days, 'market': sum(market) / len(market) if market else None,
            'groups': {g: {'n': n, 'excess': total / n, 'beat': wins / n} for g, (n, total, wins) in sums.items() if n}})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('record')
    run.add_argument('--store', type=Path, required=True)
    run.add_argument('--db', type=Path, required=True)
    show = sub.add_parser('evaluate')
    show.add_argument('--store', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'evaluate':
        print(json.dumps(evaluate(args.store), indent=2))
        return
    with sqlite3.connect(args.db) as db:
        path = record(args.store, db)
    print(f'recorded scores in {path}' if path else 'scores already recorded; nothing written')


if __name__ == '__main__':
    main()

"""Market overview: one row per instrument plus summary, movers and sector heat map.

Changes use the stored unadjusted closes of the price source; a corporate action inside the window
distorts them, and rows say whether an adjustment source was used.
"""
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal

from statistics import median

from .catalog import fund_kind, instrument_kind, normalize, secondary_listings, utc_stamp
from .flows import flow_history, flow_summary
from .fundamentals import latest_fact, trailing_twelve_months
from .prices import best_history, year_range
from .quotes import latest_quote
from .scoring import DIMENSIONS, score_all

RATED = ('buy_candidate', 'hold', 'sell_candidate')
WINDOWS = {'change_1d': 1, 'change_7d': 5, 'change_30d': 22}  # trading days


def _catalog(db: sqlite3.Connection, source_id: str, stamp: str) -> dict[str, dict]:
    rows = db.execute('''SELECT instrument_id, record_json FROM catalog_observations
        WHERE source_id=? AND observed_at<=? ORDER BY observed_at''', (source_id, stamp)).fetchall()
    return {iid: json.loads(record) for iid, record in rows}


def coverage(db: sqlite3.Connection, price_source: str) -> dict:
    """What the published data covers: trading days held, first and last day, last observation."""
    row = db.execute('''SELECT COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date), MAX(observed_at)
        FROM price_observations WHERE source_id=?''', (price_source,)).fetchone()
    daily = db.execute('''SELECT COUNT(DISTINCT trade_date), MIN(trade_date) FROM price_observations
        WHERE source_id=? AND adjustment != ?''', (price_source, 'adjusted')).fetchone()
    full = db.execute('''SELECT COUNT(DISTINCT instrument_id) FROM price_observations
        WHERE source_id=? AND adjustment = ?''', (price_source, 'adjusted')).fetchone()
    return {'trading_days': row[0], 'first_trade_date': row[1], 'last_trade_date': row[2], 'observed_at': row[3],
            'snapshot_days': daily[0], 'first_snapshot_date': daily[1], 'instruments_with_history': full[0]}


def _change(closes: list[Decimal], n: int) -> float | None:
    if len(closes) <= n or closes[-1 - n] == 0:
        return None
    return round(float(closes[-1] / closes[-1 - n] - 1), 5)


def _flow_today(history: list[dict], day: str, price: Decimal) -> dict:
    """The last session's individual net buying (rial, from volume at the closing price when the feed
    gives no rial value) and buyer power, plus buyer power over the last 5 sessions held."""
    today = flow_summary([r for r in history if r['trade_date'] == day])
    week = flow_summary(history, days=5)
    net = None
    if today:
        net = today['individual_net_inflow'] or (
            str(int(Decimal(today['individual_net_volume']) * price)) if today['individual_net_volume'] else None)
    return {'net_individual': net, 'buyer_power': float(today['buyer_power']) if today and today['buyer_power'] else None,
            'buyer_power_5d': float(week['buyer_power']) if week and week['buyer_power'] else None}


def _sector_pe(rows: list[dict]) -> None:
    """The median P/E of a share's sector (at least 5 profitable shares), for comparison."""
    groups: dict[str, list[float]] = {}
    for r in rows:
        if r['instrument_type'] in ('stock', None) and r['pe'] and r['sector']:
            groups.setdefault(normalize(r['sector']), []).append(r['pe'])
    for r in rows:
        peers = groups.get(normalize(r['sector'] or ''), [])
        r['sector_pe'] = round(median(peers), 1) if len(peers) >= 5 and r['instrument_type'] in ('stock', None) else None


def overview(db: sqlite3.Connection, price_source: str, *, catalog_source: str | None = None,
             action_source: str | None = None, profile: str = 'balanced', as_of: str | None = None,
             scores: dict | None = None) -> dict:
    stamp = utc_stamp(as_of) if as_of else datetime.now(timezone.utc).isoformat()
    catalog = _catalog(db, catalog_source or price_source, stamp)
    if scores is None:
        scores = score_all(db, price_source, profile=profile, action_source=action_source, as_of=stamp)
    rows = []
    for iid, scored in scores.items():
        history = [r for r in best_history(db, price_source, iid, as_of=stamp) if not r['conflict']]
        if not history:
            continue
        closes = [Decimal(r['close']) for r in history]
        last = history[-1]
        info = catalog.get(iid, {})
        shares = latest_fact(db, iid, 'shares_outstanding', as_of=stamp)
        eps = trailing_twelve_months(db, iid, 'eps', as_of=stamp)
        price = closes[-1]
        quote = latest_quote(db, iid, as_of=stamp)
        market_cap = str(price * Decimal(shares['value'])) if shares else (
            str(price * Decimal(quote['shares'])) if quote and quote.get('shares') else None)
        net = trailing_twelve_months(db, iid, 'net_income', as_of=stamp)
        per_share = None  # one figure behind both the EPS and the P/E shown, so the two always agree
        if net and quote and quote.get('shares'):
            # Company profit over today's shares: an EPS from before a capital increase makes a share look too cheap,
            # and a trailing EPS across one can even turn negative.
            per_share = Decimal(net['value']) / Decimal(quote['shares'])
        elif eps:
            per_share = Decimal(eps['value'])
        elif not net and quote and quote.get('reported_eps'):
            per_share = Decimal(quote['reported_eps'])
        pe = float(price / per_share) if per_share and per_share > 0 else None
        row = {
            'instrument_id': iid, 'symbol': info.get('symbol', iid), 'name': info.get('name'),
            'sector': info.get('sector'), 'instrument_type': info.get('instrument_type') or instrument_kind(info.get('isin')),
            'price': str(price), 'last_trade_date': last['trade_date'],
            'value': last.get('value'), 'volume': last.get('volume'),
            'market_cap': market_cap, 'pe': None if pe is None else round(pe, 2),
            'eps': None if per_share is None else round(float(per_share), 2),
            'dims': [scored['dimensions'][d]['score'] for d in DIMENSIONS] if scored['composite'] is not None else None,
            'spark': [str(c) for c in closes[-30:]],
            'stance': scored['stance'], 'preliminary': bool(scored.get('preliminary')), 'composite': scored['composite'], 'confidence': scored['confidence'],
            'freshness': scored['freshness']['state'], 'adjusted': bool(action_source),
        }
        row.update({key: _change(closes, n) for key, n in WINDOWS.items()})
        if quote and quote.get('yesterday_close') and quote['trade_date'] == last['trade_date']:
            # The exchange's own previous close: right across capital increases and dividends.
            row['change_1d'] = round(float(price / Decimal(quote['yesterday_close']) - 1), 5)
            traded_at = last.get('last')
            if traded_at and quote.get('limit_high') and Decimal(traded_at) >= Decimal(quote['limit_high']):
                row['at_limit'] = 'up'
            elif traded_at and quote.get('limit_low') and Decimal(traded_at) <= Decimal(quote['limit_low']):
                row['at_limit'] = 'down'
        if quote:
            row.update({'free_float': quote.get('free_float_pct'), 'price_to_sales': quote.get('price_to_sales')})
        if span := year_range(history):
            row['low_1y'], row['high_1y'] = (format(x.normalize(), 'f') for x in span)
        if row['instrument_type'] == 'fund':
            row['fund_type'] = fund_kind(row['name'])
        row.update(_flow_today(flow_history(db, iid, as_of=stamp), last['trade_date'], price))
        rows.append(row)
    # One row per company: a secondary board (block, odd lot, wholesale) folds into its main board.
    folded = secondary_listings([{'instrument_id': iid, **catalog[iid]} for iid in catalog])
    by_id = {r['instrument_id']: r for r in rows}
    for row in rows:
        main = by_id.get(folded.get(row['instrument_id']))
        if main:
            main.setdefault('boards', []).append(
                {k: row[k] for k in ('instrument_id', 'symbol', 'price', 'value', 'last_trade_date')})
    rows = [r for r in rows if r['instrument_id'] not in folded or folded[r['instrument_id']] not in by_id]
    _sector_pe(rows)
    rows.sort(key=lambda r: (-(float(r['market_cap']) if r['market_cap'] else -1), r['symbol']))
    ranks: Counter = Counter()  # rank by market cap within shares, within funds, and so on
    for row in rows:
        ranks[row['instrument_type']] += 1
        row['rank'] = ranks[row['instrument_type']]
    # Movers and breadth count shares only: a rights issue or a bond moving 50% says nothing about
    # the market, and fixed-income funds would fill the most-traded list every day.
    stocks = [r for r in rows if r['instrument_type'] == 'stock'] or rows
    moved = [r for r in stocks if r['change_1d'] is not None]
    traded = [r for r in rows if r['value'] is not None]
    sectors: dict[str, dict] = {}
    for r in stocks:
        sector = sectors.setdefault(r['sector'] or 'نامشخص', {'sector': r['sector'] or 'نامشخص', 'count': 0,
                                                             'market_cap': Decimal(0), 'value': Decimal(0),
                                                             '_weighted': Decimal(0), '_weight': Decimal(0),
                                                             '_changes': []})
        sector['count'] += 1
        if r['value'] is not None:
            sector['value'] += Decimal(r['value'])
        if r['change_1d'] is not None:
            sector['_changes'].append(r['change_1d'])
            if r['market_cap']:
                cap = Decimal(r['market_cap'])
                sector['market_cap'] += cap
                sector['_weighted'] += cap * Decimal(str(r['change_1d']))
                sector['_weight'] += cap
    sector_rows = []
    for s in sectors.values():
        change = (float(s['_weighted'] / s['_weight']) if s['_weight']
                  else (sum(s['_changes']) / len(s['_changes']) if s['_changes'] else None))
        sector_rows.append({'sector': s['sector'], 'count': s['count'], 'market_cap': str(s['market_cap']),
                            'value': str(s['value']), 'change_1d': change,
                            'weighting': 'market cap' if s['_weight'] else 'equal'})
    sector_rows.sort(key=lambda s: -Decimal(s['market_cap']))
    caps = [Decimal(r['market_cap']) for r in stocks if r['market_cap']]
    summary = {
        'instruments': len(rows), 'market_cap': str(sum(caps)) if caps else None,
        'value': str(sum(Decimal(r['value']) for r in traded)) if traded else None,
        'advancers': sum(1 for r in moved if r['change_1d'] > 0),
        'decliners': sum(1 for r in moved if r['change_1d'] < 0),
        'unchanged': sum(1 for r in moved if r['change_1d'] == 0),
        'buy_candidates': sum(1 for r in rows if r['stance'] == 'buy_candidate'),
        'sell_candidates': sum(1 for r in rows if r['stance'] == 'sell_candidate'),
        'net_individual': str(sum(Decimal(r['net_individual']) for r in stocks if r.get('net_individual'))),
        'at_limit_up': sum(1 for r in stocks if r.get('at_limit') == 'up'),
        'at_limit_down': sum(1 for r in stocks if r.get('at_limit') == 'down'),
        'full_scores': sum(1 for r in stocks if r['stance'] in RATED and not r['preliminary']),
        'last_trade_date': max((r['last_trade_date'] for r in rows), default=None),
        'by_type': dict(Counter(r['instrument_type'] or 'other' for r in rows)),
        'stock_value': str(sum(Decimal(r['value']) for r in stocks if r['value'] is not None)),
    }
    # Many shares close on the daily limit; among equals the more traded one ranks first.
    by = lambda key, reverse: sorted((r for r in stocks if r[key] is not None),  # noqa: E731
                                     key=lambda r: (float(r[key]) * (1 if reverse else -1), float(r['value'] or 0)),
                                     reverse=True)[:5]
    brief = lambda r: {k: r[k] for k in ('symbol', 'name', 'price', 'change_1d', 'value', 'stance', 'instrument_type')}  # noqa: E731
    return {'as_of': stamp, 'price_source': price_source, 'profile': profile, 'summary': summary,
            'gainers': [brief(r) for r in by('change_1d', True)], 'losers': [brief(r) for r in by('change_1d', False)],
            'most_traded': [brief(r) for r in by('value', True)], 'sectors': sector_rows, 'rows': rows}

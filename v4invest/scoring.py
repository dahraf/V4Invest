"""V4Score: transparent, point-in-time research scores and a buy/hold/sell *candidate* stance.

Every number comes from stored observations visible at ``as_of``; nothing is estimated by a
model. Only shares are scored: funds, bonds, certificates and rights get `not_rated`, because
earnings and momentum rules made for companies say nothing about them. Metrics are ranked against
the other main-board shares of the same price source (percentiles) when at least MIN_PEERS have
the metric, otherwise against documented absolute bands; earnings yield is ranked inside the
share's own sector when the sector is large enough. A preliminary score never gives a buy or
sell candidate. Dimensions without enough inputs are left unscored, and no stance is given when data
coverage or confidence is too low. This is a research aid, not investment advice.
"""
import json
import math
import sqlite3
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone
from decimal import Decimal
from statistics import median, pstdev

from .catalog import instrument_kind, normalize, secondary_listings, utc_stamp
from .corporate_actions import adjusted_history, initialize_actions
from .flows import flow_history, flow_summary, initialize_flows
from .fundamentals import initialize_fundamentals, latest_fact, trailing_twelve_months
from .prices import best_history, freshness, initialize_prices, year_range
from .quotes import latest_quote
from .store import migrate

MODEL_VERSION = 'v4score-0.3'
MIN_PEERS = 5
MIN_SECTOR_PEERS = 8
# Their earnings are mostly gains on the shares they hold, so a low P/E is not cheapness; without
# a net asset value they get no valuation from earnings reported to the exchange.
HOLDING_SECTORS = {normalize(s) for s in ('سرمایه‌گذاری‌ها', 'شرکت‌های چند رشته‌ای صنعتی')}
TRADING_DAYS_PER_YEAR = 240

# metric: (dimension, higher_is_better, absolute bands low→high mapped to 0..100)
METRICS = {
    'return_20d': ('momentum', True, (-0.15, 0.15)),
    'return_60d': ('momentum', True, (-0.25, 0.25)),
    'return_120d': ('momentum', True, (-0.35, 0.35)),
    'above_sma50': ('momentum', True, (-0.10, 0.10)),
    'sma50_over_sma200': ('momentum', True, (-0.10, 0.10)),
    'range_position_52w': ('momentum', True, (0.0, 1.0)),
    'return_5d': ('momentum', True, (-0.08, 0.08)),
    'volatility_60d': ('risk', False, (0.20, 0.80)),
    'max_drawdown_240d': ('risk', False, (0.10, 0.60)),
    'median_value_60d': ('liquidity', True, (1e9, 1e11)),
    'free_float': ('liquidity', True, (0.05, 0.40)),
    'earnings_yield': ('valuation', True, (0.0, 0.25)),
    'book_to_price': ('valuation', True, (0.05, 0.6)),
    'dividend_yield': ('valuation', True, (0.0, 0.20)),
    'price_to_sales': ('valuation', False, (0.3, 8.0)),
    'roe': ('quality', True, (0.0, 0.50)),
    'net_margin': ('quality', True, (0.0, 0.40)),
    'operating_cash_conversion': ('quality', True, (0.0, 1.5)),
    'buyer_power_20d': ('flow', True, (0.7, 1.5)),
    'net_inflow_ratio_20d': ('flow', True, (-0.2, 0.2)),
}
# Used when known, but their absence does not lower a dimension's coverage.
OPTIONAL = {'free_float', 'price_to_sales', 'range_position_52w'}
# Stands in for momentum only while no longer return is known; it never counts as coverage.
FALLBACK = {'return_5d'}
SECTOR_RANKED = {'earnings_yield', 'price_to_sales'}
DIMENSIONS = ('momentum', 'risk', 'liquidity', 'valuation', 'quality', 'flow')
PROFILES = {
    'balanced': {'momentum': .2, 'risk': .15, 'liquidity': .1, 'valuation': .25, 'quality': .2, 'flow': .1},
    'value': {'momentum': .05, 'risk': .15, 'liquidity': .1, 'valuation': .4, 'quality': .3, 'flow': 0},
    'momentum': {'momentum': .4, 'risk': .1, 'liquidity': .15, 'valuation': .1, 'quality': 0, 'flow': .25},
}
STANCE_BANDS = (35.0, 65.0)  # composite <= 35: sell candidate, >= 65: buy candidate
MIN_WEIGHT, MIN_CONFIDENCE = 0.6, 50
# Below those a composite is still given as *preliminary* when enough is known to say something
# (for example valuation, liquidity and flows from the first daily snapshots), capped at hold.
PRELIMINARY_WEIGHT, PRELIMINARY_CONFIDENCE = 0.3, 15

SCHEMA = '''
CREATE TABLE IF NOT EXISTS score_runs (
    instrument_id TEXT NOT NULL,
    price_source TEXT NOT NULL,
    profile TEXT NOT NULL,
    model_version TEXT NOT NULL,
    as_of TEXT NOT NULL,
    created_at TEXT NOT NULL,
    result_json TEXT NOT NULL,
    PRIMARY KEY (instrument_id, price_source, profile, model_version, as_of)
)
'''


def initialize_scoring(db: sqlite3.Connection) -> None:
    initialize_prices(db)
    initialize_actions(db)
    initialize_fundamentals(db)
    initialize_flows(db)
    migrate(db, 'scoring', [SCHEMA])


def _series(db, price_source, action_source, instrument_id, as_of):
    """Adjusted closes when an action source resolves cleanly, else unadjusted, with notes."""
    notes = []
    raw = best_history(db, price_source, instrument_id, as_of=as_of)
    rows = [(r['trade_date'], float(Decimal(r['close'])), r) for r in raw if not r['conflict']]
    if len(rows) < len(raw):
        notes.append('conflicting price days excluded')
    if action_source:
        adjusted = adjusted_history(db, price_source, action_source, instrument_id, as_of=as_of)
        if adjusted['status'] == 'ok':
            factors = {r['trade_date']: float(Decimal(r['factor'])) for r in adjusted['rows']}
            rows = [(d, c * factors.get(d, 1.0), r) for d, c, r in rows]
            notes.append(f"adjusted for {len(adjusted['events_applied'])} corporate action(s)")
        else:
            notes.append('corporate actions unresolved; unadjusted prices used')
    elif rows and rows[0][2].get('adjustment') == 'adjusted':
        tail = sum(1 for _, _, r in rows if r.get('adjustment') != 'adjusted')
        notes.append('source-adjusted prices' + (f'; last {tail} day(s) unadjusted' if tail else ''))
    else:
        notes.append('no corporate-action source; unadjusted prices used')
    return rows, notes


def _reference(db, price_source, stamp):
    """instrument_id -> (kind, normalized sector, on a secondary board) from the newest catalog record."""
    records = {}
    for iid, record in db.execute('''SELECT instrument_id, record_json FROM catalog_observations
            WHERE source_id=? AND observed_at<=? ORDER BY observed_at''', (price_source, stamp)):
        records[iid] = {**json.loads(record), 'instrument_id': iid}
    folded = secondary_listings(list(records.values()))
    return {iid: (r.get('instrument_type') or instrument_kind(r.get('isin')) or 'stock',
                  normalize(r.get('sector') or ''), iid in folded) for iid, r in records.items()}


def _ret(closes, n):
    return closes[-1] / closes[-1 - n] - 1 if len(closes) > n and closes[-1 - n] > 0 else None


def raw_metrics(db: sqlite3.Connection, price_source: str, instrument_id: str, *,
                action_source: str | None = None, fact_instrument_id: str | None = None,
                as_of: str | None = None) -> dict:
    rows, notes = _series(db, price_source, action_source, instrument_id, as_of)
    closes = [c for _, c, _ in rows]
    m: dict[str, float | None] = {k: None for k in METRICS}
    if closes:
        m['return_20d'], m['return_60d'], m['return_120d'] = (_ret(closes, n) for n in (20, 60, 120))
        m['return_5d'] = _ret(closes, 5)
        if len(closes) >= 50:
            sma50 = sum(closes[-50:]) / 50
            m['above_sma50'] = closes[-1] / sma50 - 1
            if len(closes) >= 200:
                m['sma50_over_sma200'] = sma50 / (sum(closes[-200:]) / 200) - 1
        if len(closes) >= 61:
            daily = [closes[i] / closes[i - 1] - 1 for i in range(len(closes) - 60, len(closes))]
            m['volatility_60d'] = pstdev(daily) * math.sqrt(TRADING_DAYS_PER_YEAR)
        if len(closes) >= 120:
            window, peak, worst = closes[-TRADING_DAYS_PER_YEAR:], 0.0, 0.0
            for c in window:
                peak = max(peak, c)
                worst = max(worst, 1 - c / peak)
            m['max_drawdown_240d'] = worst
        values = [float(Decimal(r['value'])) if r.get('value') is not None
                  else (float(Decimal(r['close']) * Decimal(r['volume'])) if r.get('volume') is not None else None)
                  for _, _, r in rows[-60:]]
        values = [v for v in values if v is not None]
        if values:
            m['median_value_60d'] = median(values)
            if len(values) < 20:
                notes.append(f'liquidity from {len(values)} trading day(s)')
        # same series as the returns; with an action source its records are not adjusted, so closes only
        span = year_range([{'trade_date': d, 'close': str(c)} if action_source else r for d, c, r in rows])
        if span and span[1] > span[0]:
            m['range_position_52w'] = (closes[-1] - float(span[0])) / float(span[1] - span[0])
    price = float(Decimal(rows[-1][2]['close'])) if rows else None
    fid = fact_instrument_id or instrument_id
    eps = trailing_twelve_months(db, fid, 'eps', as_of=as_of)
    net = trailing_twelve_months(db, fid, 'net_income', as_of=as_of)
    revenue = trailing_twelve_months(db, fid, 'revenue', as_of=as_of)
    ocf = trailing_twelve_months(db, fid, 'operating_cash_flow', as_of=as_of)
    equity = latest_fact(db, fid, 'total_equity', as_of=as_of)
    shares = latest_fact(db, fid, 'shares_outstanding', as_of=as_of)
    dps = latest_fact(db, fid, 'dps', as_of=as_of)
    facts_used = [f for f in (eps, net, revenue, ocf, equity, shares, dps) if f]
    quote = latest_quote(db, instrument_id, as_of=as_of)
    # today's share count, so a capital increase after the statement does not inflate per-share figures
    count = float(quote['shares']) if quote and quote.get('shares') else float(Decimal(shares['value'])) if shares else None
    if price and quote:
        if quote.get('free_float_pct') is not None:
            m['free_float'] = float(quote['free_float_pct']) / 100
        if quote.get('price_to_sales') is not None and float(quote['price_to_sales']) > 0:
            m['price_to_sales'] = float(quote['price_to_sales'])
    if price:
        if net and quote and quote.get('shares'):
            m['earnings_yield'] = float(Decimal(net['value'])) / count / price
        elif eps:
            m['earnings_yield'] = float(Decimal(eps['value'])) / price
        elif net and count:
            m['earnings_yield'] = float(Decimal(net['value'])) / count / price
        elif quote and quote.get('reported_eps') is not None:
            m['earnings_yield'] = float(Decimal(quote['reported_eps'])) / price
            notes.append(f"earnings yield from exchange-reported EPS ({quote['source_id']}), not audited statements")
        if equity and count:
            m['book_to_price'] = float(Decimal(equity['value'])) / count / price
        if dps and dps['period_months'] == 12:
            m['dividend_yield'] = float(Decimal(dps['value'])) / price
    if net and equity and Decimal(equity['value']) > 0:
        m['roe'] = float(Decimal(net['value']) / Decimal(equity['value']))
    if net and revenue and Decimal(revenue['value']) > 0:
        m['net_margin'] = float(Decimal(net['value']) / Decimal(revenue['value']))
    if ocf and net and Decimal(net['value']) > 0:
        m['operating_cash_conversion'] = float(Decimal(ocf['value']) / Decimal(net['value']))
    flows = flow_summary(flow_history(db, instrument_id, as_of=as_of))
    if flows and flows['days'] < 10:
        notes.append(f"flows from {flows['days']} trading day(s)")
    if flows:
        if flows['buyer_power'] is not None:
            m['buyer_power_20d'] = float(Decimal(flows['buyer_power']))
        if m['median_value_60d'] and flows['individual_net_inflow'] is not None:
            m['net_inflow_ratio_20d'] = float(Decimal(flows['individual_net_inflow'])) / (m['median_value_60d'] * flows['days'])
    earned = net or eps  # net income first: a capital increase distorts a trailing EPS
    if earned and Decimal(earned['value']) <= 0:
        notes.append('loss-making on trailing earnings')
    return {'metrics': m, 'price': price, 'last_trade_date': rows[-1][0] if rows else None,
            'notes': notes, 'facts': facts_used, 'flows': flows,
            'conflicts': any(f.get('conflict') for f in facts_used)}


def _percentile(value: float, peers: list[float]) -> float:
    """Share of the sorted peers below the value, ties counted half."""
    return (bisect_left(peers, value) + bisect_right(peers, value)) / 2 / len(peers)


def _band(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def universe(db, price_source, action_source, stamp):
    ids = [r[0] for r in db.execute(
        'SELECT DISTINCT instrument_id FROM price_observations WHERE source_id=? AND observed_at<=?',
        (price_source, stamp))]
    reference = _reference(db, price_source, stamp)
    data = {}
    for i in ids:
        own = raw_metrics(db, price_source, i, action_source=action_source, as_of=stamp)
        own['kind'], own['sector'], own['secondary'] = reference.get(i, ('stock', '', False))
        if own['sector'] in HOLDING_SECTORS:  # their P/E follows portfolio gains, not cheapness
            own['metrics']['earnings_yield'] = own['metrics']['price_to_sales'] = None
            own['notes'] = [n for n in own['notes'] if 'exchange-reported EPS' not in n]
            own['notes'].append('no valuation: investment company without a net asset value')
        data[i] = own
    return data


def _peers(data):
    """Sorted values per metric, for all main-board shares and per sector."""
    peers: dict = {}
    for own in data.values():
        if own['kind'] != 'stock' or own['secondary']:
            continue
        for name, value in own['metrics'].items():
            if value is not None:
                peers.setdefault((name, None), []).append(value)
                if name in SECTOR_RANKED and own['sector']:
                    peers.setdefault((name, own['sector']), []).append(value)
    return {k: sorted(v) for k, v in peers.items()}


def score(db: sqlite3.Connection, price_source: str, instrument_id: str, *, profile: str = 'balanced',
          action_source: str | None = None, as_of: str | None = None, freshness_days: int = 5,
          market: str | None = 'tehran', record: bool = False) -> dict:
    if profile not in PROFILES:
        raise ValueError(f'profile must be one of {", ".join(PROFILES)}')
    stamp = utc_stamp(as_of) if as_of else datetime.now(timezone.utc).isoformat()
    data = universe(db, price_source, action_source, stamp)
    return _evaluate(db, data, price_source, instrument_id, profile=profile, stamp=stamp,
                     freshness_days=freshness_days, market=market, record=record)


def score_all(db: sqlite3.Connection, price_source: str, *, profile: str = 'balanced',
              action_source: str | None = None, as_of: str | None = None, freshness_days: int = 5,
              market: str | None = 'tehran', metrics: dict | None = None) -> dict[str, dict]:
    """Score every instrument of a price source in one pass (metrics are computed once).

    `metrics` is an earlier universe() result, to score several profiles from the same metrics."""
    if profile not in PROFILES:
        raise ValueError(f'profile must be one of {", ".join(PROFILES)}')
    stamp = utc_stamp(as_of) if as_of else datetime.now(timezone.utc).isoformat()
    data = metrics if metrics is not None else universe(db, price_source, action_source, stamp)
    peers = _peers(data)
    return {i: _evaluate(db, data, price_source, i, peers=peers, profile=profile, stamp=stamp,
                         freshness_days=freshness_days, market=market, record=False) for i in data}


def _evaluate(db, data, price_source, instrument_id, *, profile, stamp, freshness_days, market, record, peers=None):
    if instrument_id not in data:
        raise ValueError('No price observations for this instrument as of the requested time')
    peer_count = sum(1 for d in data.values() if d['kind'] == 'stock' and not d['secondary'])
    own = data[instrument_id]
    rated = own['kind'] == 'stock'
    peers = _peers(data) if peers is None else peers
    metric_scores = {}
    longer = any(own['metrics'][n] is not None for n in ('return_20d', 'return_60d', 'return_120d'))
    for name, (dimension, higher, (low, high)) in METRICS.items():
        value = own['metrics'][name]
        if value is None or not rated or (name in FALLBACK and longer):
            continue
        everyone, sector = peers.get((name, None), []), peers.get((name, own['sector']), [])
        if name in SECTOR_RANKED and len(sector) >= MIN_SECTOR_PEERS:
            unit, method = _percentile(value, sector), f'percentile among {len(sector)} in sector'
        elif len(everyone) >= MIN_PEERS:
            unit, method = _percentile(value, everyone), f'percentile among {len(everyone)}'
        else:
            unit, method = _band(value, low, high), 'absolute band'
        if not higher:
            unit = 1 - unit
        metric_scores[name] = {'dimension': dimension, 'value': round(value, 6),
                               'score': round(unit * 100, 1), 'method': method}
    dimensions = {}
    for dim in DIMENSIONS:
        names = [n for n, spec in METRICS.items() if spec[0] == dim]
        have = [metric_scores[n]['score'] for n in names if n in metric_scores]
        core = [n for n in names if n not in OPTIONAL and n not in FALLBACK]
        coverage = sum(1 for n in core if n in metric_scores) / len(core)
        # A dimension is scored from what it has; its coverage lowers confidence instead.
        dimensions[dim] = {'score': round(sum(have) / len(have), 1) if have else None,
                           'coverage': round(coverage, 2)}
    fresh = freshness(db, price_source, instrument_id, now=stamp, max_age_days=freshness_days, market=market)
    confidence = 100 * sum(d['coverage'] for d in dimensions.values()) / len(DIMENSIONS)
    penalties = []
    if fresh['state'] != 'fresh':
        penalties.append(f"price data {fresh['state']}"); confidence -= 30
    if own['conflicts']:
        penalties.append('conflicting financial facts'); confidence -= 40
    if any('unresolved' in n for n in own['notes']):
        penalties.append('unresolved corporate actions'); confidence -= 30
    elif any('no corporate-action source' in n for n in own['notes']):
        confidence -= 10
    confidence = max(0, round(confidence))
    weights = PROFILES[profile]
    used = {d: w for d, w in weights.items() if w and dimensions[d]['score'] is not None}
    weight = sum(used.values())
    composite = round(sum(dimensions[d]['score'] * w for d, w in used.items()) / weight, 1) if weight else None
    reasons = []
    full = composite is not None and weight >= MIN_WEIGHT and confidence >= MIN_CONFIDENCE
    preliminary = (not full and composite is not None and weight >= PRELIMINARY_WEIGHT
                   and confidence >= PRELIMINARY_CONFIDENCE)
    if not rated:
        stance, composite, confidence = 'not_rated', None, 0
        reasons.append(f"not scored: {own['kind']}")
    elif not full and not preliminary:
        stance = 'insufficient_data'
        reasons.append(f'scored weight {weight:.2f} (needs {PRELIMINARY_WEIGHT}), '
                       f'confidence {confidence} (needs {PRELIMINARY_CONFIDENCE})')
    else:
        if preliminary:
            reasons.append(f'preliminary: scored weight {weight:.2f} and confidence {confidence} '
                           f'are below {MIN_WEIGHT} and {MIN_CONFIDENCE}')
        low, high = STANCE_BANDS
        stance = 'buy_candidate' if composite >= high else ('sell_candidate' if composite <= low else 'hold')
        if preliminary and stance != 'hold':
            stance = 'hold'; reasons.append('capped at hold: preliminary')
        liquidity = dimensions['liquidity']['score']
        if stance == 'buy_candidate' and liquidity is not None and liquidity < 20:
            stance = 'hold'; reasons.append('capped at hold: low liquidity')
        if stance == 'buy_candidate' and any('loss-making' in n for n in own['notes']):
            stance = 'hold'; reasons.append('capped at hold: loss-making')
    ranked = sorted(metric_scores.items(), key=lambda kv: kv[1]['score'])
    strengths = [f"{k} {v['score']:.0f}" for k, v in reversed(ranked[-3:]) if v['score'] >= 60]
    weaknesses = [f"{k} {v['score']:.0f}" for k, v in ranked[:3] if v['score'] <= 40]
    result = {
        'instrument_id': instrument_id, 'kind': own['kind'], 'secondary': own['secondary'], 'price_source': price_source, 'as_of': stamp, 'profile': profile,
        'model_version': MODEL_VERSION, 'stance': stance, 'preliminary': preliminary, 'composite': composite, 'confidence': confidence,
        'dimensions': dimensions, 'metrics': metric_scores, 'strengths': strengths, 'weaknesses': weaknesses,
        'reasons': reasons + penalties + own['notes'], 'freshness': fresh, 'price': own['price'],
        'last_trade_date': own['last_trade_date'], 'universe_size': peer_count,
        'disclaimer': 'Research signal from stored data, not investment advice.',
    }
    if record:
        with db:
            db.execute('''INSERT INTO score_runs(instrument_id,price_source,profile,model_version,as_of,created_at,result_json)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING''',
                       (instrument_id, price_source, profile, MODEL_VERSION, stamp,
                        datetime.now(timezone.utc).isoformat(), json.dumps(result, ensure_ascii=False, sort_keys=True)))
    return result

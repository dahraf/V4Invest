"""V4Score: transparent, point-in-time research scores and a buy/hold/sell *candidate* stance.

Every number comes from stored observations visible at ``as_of``; nothing is estimated by a
model. Metrics are ranked against the other instruments of the same price source
(percentiles) when at least MIN_PEERS have the metric, otherwise against documented absolute
bands. Dimensions without enough inputs are left unscored, and no stance is given when data
coverage or confidence is too low. This is a research aid, not investment advice.
"""
import json
import math
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from statistics import median, pstdev

from .catalog import utc_stamp
from .corporate_actions import adjusted_history, initialize_actions
from .flows import flow_history, flow_summary, initialize_flows
from .fundamentals import initialize_fundamentals, latest_fact, trailing_twelve_months
from .prices import best_history, freshness, initialize_prices
from .quotes import latest_quote
from .store import migrate

MODEL_VERSION = 'v4score-0.2'
MIN_PEERS = 5
TRADING_DAYS_PER_YEAR = 240

# metric: (dimension, higher_is_better, absolute bands low→high mapped to 0..100)
METRICS = {
    'return_20d': ('momentum', True, (-0.15, 0.15)),
    'return_60d': ('momentum', True, (-0.25, 0.25)),
    'return_120d': ('momentum', True, (-0.35, 0.35)),
    'above_sma50': ('momentum', True, (-0.10, 0.10)),
    'sma50_over_sma200': ('momentum', True, (-0.10, 0.10)),
    'volatility_60d': ('risk', False, (0.20, 0.80)),
    'max_drawdown_240d': ('risk', False, (0.10, 0.60)),
    'median_value_60d': ('liquidity', True, (1e9, 1e11)),
    'earnings_yield': ('valuation', True, (0.0, 0.25)),
    'book_to_price': ('valuation', True, (0.05, 0.6)),
    'dividend_yield': ('valuation', True, (0.0, 0.20)),
    'roe': ('quality', True, (0.0, 0.50)),
    'net_margin': ('quality', True, (0.0, 0.40)),
    'operating_cash_conversion': ('quality', True, (0.0, 1.5)),
    'buyer_power_20d': ('flow', True, (0.7, 1.5)),
    'net_inflow_ratio_20d': ('flow', True, (-0.2, 0.2)),
}
DIMENSIONS = ('momentum', 'risk', 'liquidity', 'valuation', 'quality', 'flow')
PROFILES = {
    'balanced': {'momentum': .2, 'risk': .15, 'liquidity': .1, 'valuation': .25, 'quality': .2, 'flow': .1},
    'value': {'momentum': .05, 'risk': .15, 'liquidity': .1, 'valuation': .4, 'quality': .3, 'flow': 0},
    'momentum': {'momentum': .4, 'risk': .1, 'liquidity': .15, 'valuation': .1, 'quality': 0, 'flow': .25},
}
STANCE_BANDS = (35.0, 65.0)  # composite <= 35: sell candidate, >= 65: buy candidate
MIN_WEIGHT, MIN_CONFIDENCE = 0.6, 50
# Below those, a stance is still given as *preliminary* when enough is known to say something
# (for example valuation, liquidity and flows from the first daily snapshots), and says so.
PRELIMINARY_WEIGHT, PRELIMINARY_CONFIDENCE = 0.3, 15
PRELIMINARY_BANDS = (30.0, 70.0)  # a preliminary stance needs a clearer composite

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
    if price:
        if eps:
            m['earnings_yield'] = float(Decimal(eps['value'])) / price
        elif net and shares:
            m['earnings_yield'] = float(Decimal(net['value']) / Decimal(shares['value'])) / price
        elif quote and quote.get('reported_eps') is not None:
            m['earnings_yield'] = float(Decimal(quote['reported_eps'])) / price
            notes.append(f"earnings yield from exchange-reported EPS ({quote['source_id']}), not audited statements")
        if equity and shares:
            m['book_to_price'] = float(Decimal(equity['value']) / Decimal(shares['value'])) / price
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
    if eps and Decimal(eps['value']) <= 0:
        notes.append('loss-making on trailing earnings')
    return {'metrics': m, 'price': price, 'last_trade_date': rows[-1][0] if rows else None,
            'notes': notes, 'facts': facts_used, 'flows': flows,
            'conflicts': any(f.get('conflict') for f in facts_used)}


def _percentile(value: float, peers: list[float]) -> float:
    below = sum(1 for p in peers if p < value)
    equal = sum(1 for p in peers if p == value)
    return (below + 0.5 * equal) / len(peers)


def _band(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _universe(db, price_source, action_source, stamp):
    universe = [r[0] for r in db.execute(
        'SELECT DISTINCT instrument_id FROM price_observations WHERE source_id=? AND observed_at<=?',
        (price_source, stamp))]
    return {i: raw_metrics(db, price_source, i, action_source=action_source, as_of=stamp) for i in universe}


def score(db: sqlite3.Connection, price_source: str, instrument_id: str, *, profile: str = 'balanced',
          action_source: str | None = None, as_of: str | None = None, freshness_days: int = 5,
          market: str | None = 'tehran', record: bool = False) -> dict:
    if profile not in PROFILES:
        raise ValueError(f'profile must be one of {", ".join(PROFILES)}')
    stamp = utc_stamp(as_of) if as_of else datetime.now(timezone.utc).isoformat()
    data = _universe(db, price_source, action_source, stamp)
    return _evaluate(db, data, price_source, instrument_id, profile=profile, stamp=stamp,
                     freshness_days=freshness_days, market=market, record=record)


def score_all(db: sqlite3.Connection, price_source: str, *, profile: str = 'balanced',
              action_source: str | None = None, as_of: str | None = None, freshness_days: int = 5,
              market: str | None = 'tehran') -> dict[str, dict]:
    """Score every instrument of a price source in one pass (metrics are computed once)."""
    if profile not in PROFILES:
        raise ValueError(f'profile must be one of {", ".join(PROFILES)}')
    stamp = utc_stamp(as_of) if as_of else datetime.now(timezone.utc).isoformat()
    data = _universe(db, price_source, action_source, stamp)
    return {i: _evaluate(db, data, price_source, i, profile=profile, stamp=stamp,
                         freshness_days=freshness_days, market=market, record=False) for i in data}


def _evaluate(db, data, price_source, instrument_id, *, profile, stamp, freshness_days, market, record):
    if instrument_id not in data:
        raise ValueError('No price observations for this instrument as of the requested time')
    universe = list(data)
    own = data[instrument_id]
    metric_scores = {}
    for name, (dimension, higher, (low, high)) in METRICS.items():
        value = own['metrics'][name]
        if value is None:
            continue
        peers = [d['metrics'][name] for d in data.values() if d['metrics'][name] is not None]
        if len(peers) >= MIN_PEERS:
            unit, method = _percentile(value, peers), f'percentile among {len(peers)}'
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
        coverage = len(have) / len(names)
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
    if not full and not preliminary:
        stance = 'insufficient_data'
        reasons.append(f'scored weight {weight:.2f} (needs {PRELIMINARY_WEIGHT}), '
                       f'confidence {confidence} (needs {PRELIMINARY_CONFIDENCE})')
    else:
        if preliminary:
            reasons.append(f'preliminary: scored weight {weight:.2f} and confidence {confidence} '
                           f'are below {MIN_WEIGHT} and {MIN_CONFIDENCE}')
        low, high = PRELIMINARY_BANDS if preliminary else STANCE_BANDS
        stance = 'buy_candidate' if composite >= high else ('sell_candidate' if composite <= low else 'hold')
        liquidity = dimensions['liquidity']['score']
        if stance == 'buy_candidate' and liquidity is not None and liquidity < 20:
            stance = 'hold'; reasons.append('capped at hold: low liquidity')
        if stance == 'buy_candidate' and any('loss-making' in n for n in own['notes']):
            stance = 'hold'; reasons.append('capped at hold: loss-making')
    ranked = sorted(metric_scores.items(), key=lambda kv: kv[1]['score'])
    strengths = [f"{k} {v['score']:.0f}" for k, v in reversed(ranked[-3:]) if v['score'] >= 60]
    weaknesses = [f"{k} {v['score']:.0f}" for k, v in ranked[:3] if v['score'] <= 40]
    result = {
        'instrument_id': instrument_id, 'price_source': price_source, 'as_of': stamp, 'profile': profile,
        'model_version': MODEL_VERSION, 'stance': stance, 'preliminary': preliminary, 'composite': composite, 'confidence': confidence,
        'dimensions': dimensions, 'metrics': metric_scores, 'strengths': strengths, 'weaknesses': weaknesses,
        'reasons': reasons + penalties + own['notes'], 'freshness': fresh, 'price': own['price'],
        'last_trade_date': own['last_trade_date'], 'universe_size': len(universe),
        'disclaimer': 'Research signal from stored data, not investment advice.',
    }
    if record:
        with db:
            db.execute('''INSERT INTO score_runs(instrument_id,price_source,profile,model_version,as_of,created_at,result_json)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING''',
                       (instrument_id, price_source, profile, MODEL_VERSION, stamp,
                        datetime.now(timezone.utc).isoformat(), json.dumps(result, ensure_ascii=False, sort_keys=True)))
    return result

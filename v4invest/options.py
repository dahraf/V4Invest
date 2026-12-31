"""Option chains: break-even, distance to it, and implied volatility.

Exchange options on shares are exercised at expiry (European), so Black-Scholes applies. The rate is
the median treasury-bill yield of the same day (bonds.risk_free). Implied volatility is shown only
for contracts that traded and whose price lies inside the model's range; the rest stay empty.
"""
import math
from statistics import median

from .brsapi import _num, trade_date

LOW, HIGH = 0.01, 5.0
NEAR = (0.65, 1.5)  # strike / spot: further out, one stale trade moves the volatility by hundreds of percent


def _cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def value(kind: str, spot: float, strike: float, years: float, rate: float, vol: float) -> float:
    d1 = (math.log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * math.sqrt(years))
    d2, discounted = d1 - vol * math.sqrt(years), strike * math.exp(-rate * years)
    if kind == 'call':
        return spot * _cdf(d1) - discounted * _cdf(d2)
    return discounted * _cdf(-d2) - spot * _cdf(-d1)


def implied_volatility(kind: str, price: float, spot: float, strike: float, years: float, rate: float) -> float | None:
    if min(price, spot, strike, years) <= 0:
        return None
    lo, hi = LOW, HIGH
    if not value(kind, spot, strike, years, rate, lo) < price < value(kind, spot, strike, years, rate, hi):
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value(kind, spot, strike, years, rate, mid) < price else (lo, mid)
    return (lo + hi) / 2


def contract(r: dict, rate: float | None) -> dict | None:
    kind, strike, days = r.get('type'), _num(r.get('price_strike')), _num(r.get('day_remain'))
    spot = _num(r.get('base_pl')) or _num(r.get('base_pc'))
    if kind not in ('call', 'put') or not strike or not spot or days is None:
        return None
    strike, spot, days = float(strike), float(spot), int(days)
    traded = float(_num(r.get('tval')) or 0)
    price = float(_num(r.get('pl')) or 0) if traded else 0.0
    even = (strike + price if kind == 'call' else strike - price) if price else None
    iv = None
    if price and days > 0 and rate and NEAR[0] <= strike / spot <= NEAR[1]:
        iv = implied_volatility(kind, price, spot, strike, days / 365, math.log(1 + rate))
    return {'s': str(r.get('l18') or '').strip(), 'k': strike, 'p': price or None,
            'ch': float(_num(r.get('plp')) or 0) / 100 if price else None, 'oi': int(_num(r.get('interest_open')) or 0),
            'val': traded, 'even': even, 'need': even / spot - 1 if even else None, 'iv': iv,
            'size': int(_num(r.get('size_contract')) or 0) or None}


def chains(rows: list[dict], rate: float | None) -> list[dict]:
    """One entry per underlying, most traded first: expiries, each with strikes and both sides."""
    bases: dict[str, dict] = {}
    for r in rows:
        c = contract(r, rate)
        if not c or int(_num(r.get('day_remain'))) <= 0:  # its last session is over
            continue
        base = str(r.get('base_l18') or '').strip()
        b = bases.setdefault(base, {
            'base': base, 'spot': float(_num(r.get('base_pl')) or _num(r.get('base_pc'))),
            'change': float(_num(r.get('base_plp')) or 0) / 100, 'calls': 0, 'puts': 0, 'call_value': 0.0,
            'put_value': 0.0, 'oi': 0, 'expiries': {}})
        side = 'call' if r['type'] == 'call' else 'put'
        b[side + 's'] += 1
        b[side + '_value'] += c['val']
        b['oi'] += c['oi']
        e = b['expiries'].setdefault(str(r.get('date_end')), {'days': int(_num(r.get('day_remain'))), 'strikes': {},
                                                            'date': day.isoformat() if (day := trade_date(r.get('date_end'))) else None})
        e['strikes'].setdefault(c['k'], {'k': c['k']})[side] = c
    out = []
    for b in bases.values():
        near = [c['iv'] for e in b['expiries'].values() if 10 <= e['days'] <= 120 for s in e['strikes'].values()
                for c in (s.get('call'), s.get('put')) if c and c['iv'] and abs(c['k'] / b['spot'] - 1) <= 0.1]
        b['iv'] = median(near) if len(near) >= 2 else None  # contracts within 10% of the money
        b['value'] = b['call_value'] + b['put_value']
        b['expiries'] = [{**e, 'strikes': [e['strikes'][k] for k in sorted(e['strikes'])]}
                         for e in sorted(b['expiries'].values(), key=lambda e: e['days'])]
        out.append(b)
    return sorted(out, key=lambda b: -b['value'])

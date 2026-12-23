"""Net asset value of listed funds (BrsApi Tsetmc/Nav.php), and the bubble it implies.

The service answers one fund per request and the free plan allows about 20 a day, so each evening
the largest funds are read first and the rest take turns, longest-unread first. The price seen in
the same run is stored next to the NAV: a bubble compares two numbers of one moment or is not shown.

    bubble = last price / redemption NAV - 1

File on the data branch: brsapi/nav/funds.json.gz, {"funds": {symbol: [reading, ...]}}, oldest first.
"""
from datetime import datetime, timezone
from pathlib import Path

from .brsapi import _num, _read, _rows, stored_days, trade_date
from .catalog import fund_kind, instrument_kind, normalize

EVERY_DAY = 10   # the largest funds, read at each collection
KINDS = ('commodity', 'leveraged', 'equity')  # a fixed-income fund trades at its NAV by design
KEEP = 400
PATH = 'nav/funds.json.gz'


def load(store: Path) -> dict[str, list[dict]]:
    path = store / PATH
    return _read(path)['funds'] if path.exists() else {}


def _main(symbol: str) -> bool:
    return not symbol[-1:].isdigit()  # secondary boards end in a digit and do not trade


def quotes(store: Path, ime_funds: list[dict]) -> dict[str, dict]:
    """symbol -> price and size of every fund a NAV is useful for; commodity-exchange rows win
    because those funds trade until 18:00, after the stock snapshot was taken."""
    out, days = {}, stored_days(store)
    rows = _rows(days[-1][1]['payload']) if days else []
    for r, commodity in [*((r, False) for r in rows), *((r, True) for r in ime_funds)]:
        symbol = normalize(str(r.get('l18') or ''))
        if not symbol or not _main(symbol) or not commodity and instrument_kind(r.get('isin')) != 'fund':
            continue
        kind = 'commodity' if commodity else fund_kind(r.get('l30'))
        price = _num(r.get('pl')) or _num(r.get('pc'))
        if kind in KINDS and price:
            out[symbol] = {'symbol': str(r['l18']).strip(), 'kind': kind, 'price': float(price),
                           'size': float(_num(r.get('mv')) or 0)}
    return out


def order(funds: dict[str, dict], known: dict[str, list[dict]], today: str, limit: int) -> list[str]:
    left = [s for s in sorted(funds, key=lambda s: -funds[s]['size'])
            if not known.get(s) or known[s][-1]['read'][:10] < today]
    first = [s for s in left if s in sorted(funds, key=lambda s: -funds[s]['size'])[:EVERY_DAY]]
    rest = sorted((s for s in left if s not in first),
                  key=lambda s: known[s][-1]['read'] if known.get(s) else '')  # stable: size within ties
    return (first + rest)[:max(0, limit)]


def reading(payload, price: float, now: datetime) -> dict | None:
    """One stored reading, or None when the answer holds no NAV."""
    if not isinstance(payload, dict):
        return None
    day, redeem, issue = trade_date(payload.get('date')), _num(payload.get('predtran')), _num(payload.get('psubtran'))
    if day is None or not redeem or redeem <= 0:
        return None
    return {'day': day.isoformat(), 'time': str(payload.get('time') or '')[:5], 'redeem': float(redeem),
            'issue': float(issue) if issue and issue > 0 else None, 'price': price,
            'read': now.astimezone(timezone.utc).isoformat(timespec='seconds')}


def add(known: dict[str, list[dict]], symbol: str, row: dict | None, now: datetime) -> None:
    """Append a reading (replacing one of the same NAV day). A fund without a NAV is remembered
    as asked, so it does not take the place of the others every day."""
    row = row or {'day': None, 'read': now.astimezone(timezone.utc).isoformat(timespec='seconds')}
    known[symbol] = [r for r in known.get(symbol, []) if r['day'] is not None and r['day'] != row['day']][-KEEP:] + [row]


def bubbles(known: dict[str, list[dict]]) -> dict[str, dict]:
    """symbol -> newest NAV, its bubble, and the bubble's history for the chart."""
    out = {}
    for symbol, rows in known.items():
        rows = [r for r in rows if r.get('redeem')]
        if rows:
            last = rows[-1]
            out[symbol] = {'day': last['day'], 'time': last['time'], 'nav': last['redeem'], 'issue': last['issue'],
                           'price': last['price'], 'bubble': last['price'] / last['redeem'] - 1,
                           'history': [{'d': r['day'], 'v': r['price'] / r['redeem'] - 1} for r in rows]}
    return out

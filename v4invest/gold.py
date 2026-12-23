"""Gold, coin and silver of the commodity exchange against their world price in rials.

    world value of a gram = ounce (USD) / 31.1035 * purity * free-market dollar
    bubble                = exchange price / world value - 1
    implied dollar        = the dollar at which the exchange price equals the world price

The ounce and the dollar are the last ones known on the exchange's own trading day, so the numbers
compare one evening, not two. A missing leg leaves the comparison empty.
"""
from datetime import date

from .brsapi import _num, trade_date
from .brsapi_market import items

OUNCE = 31.1034768
# code -> title, unit, quote multiplier to that unit, pure grams of metal in it, metal, free-market twin
ITEMS = {'GoldBar': ('شمش طلا', 'هر گرم', 10, 0.995, 'xau', None),
         'GoldCoin': ('سکه امامی', 'هر سکه', 1000, 8.133 * 0.9, 'xau', 'coin_emami'),
         'SilverBar': ('شمش نقره', 'هر گرم', 1, 0.9999, 'xag', None)}


def _until(rows: list, day: str, days: int = 5):
    """The last value on or before `day`, not older than a few days."""
    found = next((r for r in reversed(rows) if r[0] <= day), None)
    return found[1] if found and (date.fromisoformat(day) - date.fromisoformat(found[0])).days <= days else None


def history(snapshots: list) -> dict[str, dict[str, dict]]:
    """code -> trading day -> row, from the stored certificate snapshots."""
    out: dict[str, dict[str, dict]] = {}
    for _, payload in snapshots:
        for r in items(payload):
            day, price = trade_date(r.get('date_update')), _num(r.get('pl'))
            if day and price:
                out.setdefault(str(r.get('contract_code')), {})[day.isoformat()] = r
    return out


def center(snapshots: list, free: dict[str, list]) -> dict:
    past, out = history(snapshots), []
    for code, (title, unit, multiplier, pure, metal, twin) in ITEMS.items():
        days = past.get(code) or {}
        if not days:
            continue
        points = []
        for day in sorted(days):
            price = float(_num(days[day]['pl'])) * multiplier
            ounce, usd = _until(free.get(metal) or [], day), _until(free.get('usd') or [], day)
            fair = ounce / OUNCE * pure * usd if ounce and usd else None
            points.append({'d': day, 'v': price, 'fair': fair, 'ounce': ounce, 'usd': usd})
        last, row = points[-1], days[max(days)]
        out.append({'code': code, 'title': title, 'unit': unit, 'price': last['v'], 'day': last['d'],
                    'change': float(_num(row.get('plp')) or 0) / 100, 'value': float(_num(row.get('tval')) or 0) * 1000,
                    'fair': last['fair'], 'bubble': last['v'] / last['fair'] - 1 if last['fair'] else None,
                    'implied_usd': last['v'] / (last['ounce'] / OUNCE * pure) if last['ounce'] else None,
                    'ounce': last['ounce'], 'usd': last['usd'],
                    'street': _until(free.get(twin) or [], last['d']) if twin else None,
                    'history': [{'d': p['d'], 'v': p['v'], 'f': p['fair']} for p in points]})
    names = {'usd': ('دلار آزاد', 'تهران', False), 'gold_18k': ('طلای 18 عیار', 'هر گرم، بازار آزاد', False),
             'coin_emami': ('سکه امامی', 'بازار آزاد', False), 'xau': ('انس طلا', 'دلار آمریکا', True), 'xag': ('انس نقره', 'دلار آمریکا', True)}
    street = []
    for key, (title, unit, dollars) in names.items():
        rows = free.get(key) or []
        if len(rows) > 1:
            street.append({'code': key, 'title': title, 'unit': unit, 'dollars': dollars, 'price': rows[-1][1], 'day': rows[-1][0],
                           'change': rows[-1][1] / rows[-2][1] - 1, 'history': [{'d': d, 'v': p} for d, p in rows]})
    return {'exchange': out, 'street': street, 'source': 'priceto.day (tgju.org)'}

"""Numbers on one page that must agree. `static_site` runs this last: a contradiction stops the
publish, so the previous site stays up instead of a page that disproves itself.

Only relations that hold by construction are errors. A price jump may be real (a reopening after a
long halt has no price limit), so jumps are reported and do not stop anything."""

JUMP = 1.6  # a day-to-day ratio beyond this usually means a missed capital increase or unit split


def _f(value) -> float | None:
    return None if value is None else float(value)


def row_errors(row: dict) -> list[str]:
    price, pe, eps, low, high = (_f(row.get(k)) for k in ('price', 'pe', 'eps', 'low_1y', 'high_1y'))
    out = []
    if pe is not None and (not eps or eps <= 0):
        out.append(f'P/E {pe} without a positive EPS')
    elif pe is not None and abs(pe * eps - price) > 0.006 * eps + 0.006 * pe + 0.01 * price:
        out.append(f'P/E {pe} times EPS {eps} is not the price {price}')
    if low is not None and high is not None and not low <= price <= high:
        out.append(f'price {price} outside the year range {low} to {high}')
    if row.get('composite') is not None and not 0 <= row['composite'] <= 100:
        out.append(f"score {row['composite']} outside 0 to 100")
    return out


def dossier_errors(dossier: dict) -> list[str]:
    return [f"option {o.get('l18')} has expired" for o in dossier.get('options') or []
            if o.get('day_remain') is not None and float(o['day_remain']) <= 0]


def jumps(chart: list[dict]) -> list[str]:
    out = []
    for a, b in zip(chart, chart[1:]):
        ratio = float(b['c']) / float(a['c']) if float(a['c']) else 0
        if ratio and not 1 / JUMP <= ratio <= JUMP:
            out.append(f"{a['d']} to {b['d']}: x{ratio:.2f}")
    return out

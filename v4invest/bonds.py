"""Debt securities from the daily bond snapshot: maturity, price and, for treasury bills, yield.

A treasury bill (اخزا) pays one million rials at maturity and nothing before, so its yearly yield
follows from the price alone: (1,000,000 / price) ** (365 / days) - 1. Other bonds pay coupons whose
rate and dates the feed does not give; their yield is left out, never guessed. The maturity is the
six Jalali digits that end the instrument's name (050 -> 1405).
"""
import re
from datetime import date
from statistics import median

from .brsapi import _num
from .market_calendar import jalali_to_gregorian

FACE = 1_000_000
KINDS = (('اسناد خزانه', 'treasury'), ('اسنادخزانه', 'treasury'), ('عام دولت', 'government'), ('منفعت دولت', 'government'),
         ('مشارکت ش', 'municipal'), ('گام', 'gam'), ('گواهی اعتبار', 'gam'))
MIN_DAYS = 14  # a few days from maturity a one-rial move swings the yearly rate


def maturity(name: str) -> date | None:
    found = re.search(r'(\d{2})(\d{2})(\d{2})$', name.strip())
    if not found:
        return None
    y, m, d = map(int, found.groups())
    try:
        return jalali_to_gregorian(1400 + y, m, d) if y < 60 else None
    except ValueError:
        return None


def bill_yield(price: float, days: int) -> float | None:
    if not price or price <= 0 or days < MIN_DAYS:
        return None
    return (FACE / price) ** (365 / days) - 1


def table(rows: list[dict], today: date) -> dict:
    """Bonds once each, treasury bills first by maturity, then the others by traded value."""
    out, boards, mains = [], {}, set()
    for r in rows:
        isin = str(r.get('isin') or '')
        boards[isin[:11]] = boards.get(isin[:11], 0) + float(_num(r.get('tval')) or 0)
        if isin[-1:] == '1':
            mains.add(isin[:11])
    for r in rows:
        isin, name = str(r.get('isin') or ''), ' '.join(str(r.get('l30') or '').split())
        price = float(_num(r.get('pc')) or 0)
        if not price or isin[-1:] != '1' and isin[:11] in mains:
            continue  # the wholesale board of a bond listed above
        kind = next((k for word, k in KINDS if word in name), 'corporate')
        due, rate = maturity(name), re.search(r'(\d{1,2}(?:\.\d)?)%', name)
        days = (due - today).days if due else None
        traded = (_num(r.get('tval')) or 0) > 0
        if days is not None and days < 0:
            due = days = None  # not a maturity after all
        out.append({'symbol': str(r['l18']).strip(), 'name': name, 'kind': kind, 'price': price,
                    'change': float(_num(r.get('pcp')) or 0) / 100, 'value': boards.get(isin[:11], 0), 'traded': traded,
                    'due': due.isoformat() if due else None, 'days': days, 'rate': float(rate[1]) / 100 if rate else None,
                    'ytm': bill_yield(price, days) if kind == 'treasury' and days is not None else None})
    out.sort(key=lambda b: (b['kind'] != 'treasury', b['days'] or 0 if b['kind'] == 'treasury' else -b['value']))
    return {'rows': out, 'risk_free': risk_free(out)}


def risk_free(rows: list[dict]) -> float | None:
    """Median yearly yield of the treasury bills that traded and mature in 90 days or more."""
    rates = [b['ytm'] for b in rows if b['ytm'] is not None and b['traded'] and b['days'] >= 90]
    return median(rates) if len(rates) >= 3 else None

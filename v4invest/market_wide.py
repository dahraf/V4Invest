"""Views of the market-wide BrsApi snapshots and the Codal feed, for the site.

Reads the store written by brsapi_market.py; nothing here calls the network. Values keep the
source's units: TSETMC values are rials, IME values carry their own unit (thousand rials).
"""
import re
from datetime import date
from pathlib import Path

from . import bonds, freemarket, gold, nav, options
from .brsapi import _read, stored_days, trade_date
from .brsapi_market import codal, items, latest, series
from .catalog import normalize

OPTION_FIELDS = ('l18', 'l30', 'type', 'price_strike', 'date_end', 'day_remain', 'pc', 'pcp', 'interest_open',
                 'tval', 'base_pc')


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pick(row: dict, fields) -> dict:
    return {k: row.get(k) for k in fields}


def _snap(store: Path, name: str):
    found = latest(store, name)
    return (found[0], found[2]) if found else (None, None)


def _traded(payload) -> bool:
    """An index snapshot of a session; on a closed day the feed shows no trades."""
    return isinstance(payload, dict) and (payload.get('tno') is None or (_num(payload.get('tno')) or 0) > 0)


def _announcement(a: dict) -> dict:
    return _pick(a, ('tracing_no', 'l18', 'l30', 'title', 'code', 'date_send', 'time_send', 'link', 'link_pdf'))


def _ime_title(row: dict) -> dict:
    """Underlying and expiry month, which the exchange writes only in the contract's sentence."""
    text = str(row.get('call_contract_description') or row.get('put_contract_description') or '')
    found = re.search(r'اختیار معامله (?:خرید|فروش) (.+?) سررسید (.+?) با قیمت', text)
    return {'title': found[1].replace('واحدهای سرمایه گذاری ', ''), 'due': found[2]} if found else {}


def overview(store: Path, codal_rows: int = 150) -> dict:
    out: dict = {'source': 'BrsApi.ir (TSETMC, IME, Codal)'}
    sessions = [(d, p) for d, p in series(store, 'index_tse') if _traded(p)]
    day, tse = sessions[-1] if sessions else (None, None)
    ifb = dict(series(store, 'index_ifb')).get(day)
    selected = dict(series(store, 'index_selected')).get(day)
    out['indices'] = {'day': day, 'tse': tse if isinstance(tse, dict) else None,
                      'ifb': ifb if isinstance(ifb, dict) else None, 'selected': items(selected),
                      'tse_history': [{'d': d, 'v': p.get('index'), 'e': p.get('index_equalWeight')} for d, p in sessions]}
    day, commodity = _snap(store, 'commodity')
    groups = {'metal_precious': 'فلزات گران‌بها', 'metal_base': 'فلزات اساسی', 'energy': 'انرژی'}
    out['commodity'] = {'day': day, 'groups': [
        {'name': title, 'items': commodity.get(key, [])} for key, title in groups.items()
        if isinstance(commodity, dict) and isinstance(commodity.get(key), list)]}
    day, cert = _snap(store, 'ime_certificate')
    out['ime_certificate'] = {'day': day, 'rows': [
        _pick(r, ('commodity', 'contract_description', 'pl', 'plp', 'py', 'tvol', 'tval', 'tval_unit', 'date_update'))
        for r in items(cert)]}
    day, warehouse = _snap(store, 'warehouse')
    out['warehouse'] = {'day': day, 'rows': [
        _pick(r, ('l18', 'l30', 'pc', 'pcp', 'tval')) for r in sorted(items(warehouse), key=lambda r: -(_num(r.get('tval')) or 0))
        if (_num(r.get('tval')) or 0) > 0]}
    day, fund = _snap(store, 'ime_fund')
    funds = sorted(items(fund), key=lambda r: -(_num(r.get('tval')) or 0))
    out['ime_fund'] = {'day': day, 'rows': [_pick(r, ('l18', 'l30', 'pc', 'pcp', 'pl', 'tval', 'mv')) for r in funds]}
    day, fut = _snap(store, 'ime_futures')
    out['ime_futures'] = {'day': day, 'rows': [
        _pick(r, ('contract_code', 'contract_description', 'pl', 'plp', 'interest_open', 'tvol', 'tval', 'tval_unit',
                  'date_update')) for r in sorted(items(fut), key=lambda r: -(_num(r.get('tval')) or 0))]}
    day, phys = _snap(store, 'ime_physical')
    physical = sorted(items(phys), key=lambda r: -(_num(r.get('tval')) or 0))
    out['ime_physical'] = {'day': day, 'count': len(physical), 'rows': [
        _pick(r, ('l30', 'producer', 'market_hall', 'type_contract', 'unit', 'pc', 'price_base_offer',
                  'volume_offer', 'volume_contract', 'demand', 'tval', 'date_trade')) for r in physical[:60]]}
    day, ime_opt = _snap(store, 'ime_option')
    categories: dict[str, dict] = {}
    for r in items(ime_opt):
        name = str(r.get('contract_category_sub') or r.get('contract_category') or '').strip()
        c = categories.setdefault(name, {'category': name, 'contracts': 0, 'open_interest': 0.0, 'value': 0.0,
                                         **_ime_title(r)})
        for side in ('call', 'put'):
            if r.get(f'{side}_contract_code'):
                c['contracts'] += 1
                c['open_interest'] += _num(r.get(f'{side}_interest_open')) or 0
                c['value'] += _num(r.get(f'{side}_tval')) or 0
    out['ime_option'] = {'day': day, 'unit': 'هزار ریال',
                         'rows': sorted(categories.values(), key=lambda c: -c['value'])[:30]}
    day, opt = _snap(store, 'option')
    bases: dict[str, dict] = {}
    for r in items(opt):
        base = str(r.get('base_l18') or '').strip()
        b = bases.setdefault(base, {'base': base, 'calls': 0, 'puts': 0, 'open_interest': 0.0, 'value': 0.0,
                                    'base_pc': r.get('base_pc')})
        b['calls' if r.get('type') == 'call' else 'puts'] += 1
        b['open_interest'] += _num(r.get('interest_open')) or 0
        b['value'] += _num(r.get('tval')) or 0
    out['option'] = {'day': day, 'contracts': len(items(opt)),
                     'rows': sorted(bases.values(), key=lambda b: -b['value'])[:40]}
    announcements = codal(store)
    out['codal'] = {'count': len(announcements), 'rows': [_announcement(a) for a in announcements[:codal_rows]]}
    return out


def session(store: Path) -> str | None:
    """The last stored trading day; prices in every newer snapshot still belong to it."""
    days = stored_days(store)
    return days[-1][0].name[:10] if days else None


def futures(store: Path) -> list[dict]:
    """Futures on shares and funds, by underlying and expiry (the date is in the name)."""
    _, payload = _snap(store, 'stock_futures')
    out = []
    for r in items(payload):
        name = str(r.get('l30') or '').strip()
        found = re.match(r'آتی (.+)-(\d{4}/\d\d/\d\d)$', name)
        due = trade_date(found[2]) if found else None
        out.append({'symbol': str(r.get('l18') or '').strip(), 'name': name, 'base': found[1].strip() if found else None,
                    'due': due.isoformat() if due else None, 'price': _num(r.get('pl')) or _num(r.get('pc')),
                    'change': (_num(r.get('plp')) or 0) / 100, 'value': _num(r.get('tval')) or 0})
    return sorted(out, key=lambda r: -r['value'])


MEETING = re.compile(r'زمان برگزاری:\s*(\d{4}/\d\d/\d\d)(?: ساعت (\d\d?:\d\d))?')
TITLE_DATE = re.compile(r'مجمع.*در تاریخ\s*(\d{4}/\d\d/\d\d)')


def meetings(store: Path, since: str) -> list[dict]:
    """Shareholder meetings from `since` on: from company profiles (with time) and from Codal
    titles that name the day. Only companies whose profile was read are covered."""
    found: dict[tuple, dict] = {}
    for path in (store / 'info').glob('*.json.gz'):
        profile = _read(path).get('symbol') or {}
        for a in profile.get('assembly') or [] if isinstance(profile, dict) else []:
            when = MEETING.search(str(a.get('content') or ''))
            day = trade_date(when[1]) if when else None
            if day and day.isoformat() >= since:
                symbol = str(profile.get('l18') or '').strip()
                found[symbol, day] = {'d': day.isoformat(), 'time': when[2], 'symbol': symbol,
                                      'text': re.split(r' دوره| ?\(', str(a.get('title')))[0].replace('آگهی دعوت به ', '')}
    for a in codal(store):
        when = TITLE_DATE.search(str(a.get('title') or ''))
        day = trade_date(when[1]) if when else None
        if day and day.isoformat() >= since:
            symbol = str(a.get('l18') or '').strip()
            found.setdefault((symbol, day), {'d': day.isoformat(), 'time': None, 'symbol': symbol, 'text': 'مجمع'})
    return sorted(found.values(), key=lambda m: (m['d'], m['symbol']))


def files(store: Path, today: date) -> dict[str, object]:
    """Path under data/ -> content, for the gold, bond, option, calendar and search views."""
    day = session(store) or today.isoformat()
    at = date.fromisoformat(day)
    free = freemarket.load(store.parent / 'priceto')
    debt = bonds.table(items(_snap(store, 'bond')[1]), at)
    chains = options.chains(items(_snap(store, 'option')[1]), debt['risk_free'])
    house = [{'symbol': str(r.get('l18')).strip(), 'name': str(r.get('l30')).strip(), 'price': _num(r.get('pc')),
              'change': (_num(r.get('pcp')) or 0) / 100, 'value': _num(r.get('tval')) or 0}
             for r in items(_snap(store, 'housing')[1])]
    fut = futures(store)
    events = [{**m, 'type': 'meeting'} for m in meetings(store, today.isoformat())]
    events += [{'d': b['due'], 'type': 'bill', 'symbol': b['symbol'], 'text': 'سررسید اسناد خزانه'}
               for b in debt['rows'] if b['kind'] == 'treasury' and b['due']]
    ends: dict[str, list[str]] = {}
    for c in chains:
        for e in c['expiries']:
            if e['date']:
                ends.setdefault(e['date'], []).append(c['base'])
    events += [{'d': d, 'type': 'option', 'symbols': names, 'text': 'سررسید اختیار معامله'} for d, names in ends.items()]
    events = sorted((e for e in events if e['d'] >= today.isoformat()), key=lambda e: e['d'])
    out: dict[str, object] = {
        'gold.json': {'day': day, **gold.center(series(store, 'ime_certificate'), free), 'nav': nav.bubbles(nav.load(store))},
        'bonds.json': {'day': day, **debt, 'housing': house},
        'futures.json': {'day': day, 'rows': fut},
        'options.json': {'day': day, 'risk_free': debt['risk_free'], 'rows': [
            {k: v for k, v in c.items() if k != 'expiries'} | {'file': f'o{i}', 'expiries': len(c['expiries'])}
            for i, c in enumerate(chains)]},
        'calendar.json': {'day': today.isoformat(), 'rows': events}}
    for i, c in enumerate(chains):
        out[f'options/o{i}.json'] = {'day': day, 'risk_free': debt['risk_free'], **c}
    out['more.json'] = finder(store, out, free, chains)
    return _tidy(out)


def _tidy(value):
    """Decimals as numbers, with the digits a reader can see: 5 decimals below 100, else 2."""
    if isinstance(value, dict):
        return {k: _tidy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_tidy(v) for v in value]
    if isinstance(value, float):
        short = round(value, 5 if abs(value) < 100 else 2)
        return int(short) if short == int(short) else short
    return value


# Words people type for things that are not symbols, next to the name shown.
WORDS = {'GoldBar': 'طلا gold شمش gold bar', 'GoldCoin': 'سکه coin طلا gold', 'SilverBar': 'نقره silver', 'usd': 'دلار dollar usd ارز',
         'gold_18k': 'طلا gold 18', 'coin_emami': 'سکه coin', 'xau': 'اونس gold xau طلا جهانی', 'xag': 'اونس silver xag', 'Cu': 'copper',
         'BRENT': 'oil نفت brent', 'WTI': 'oil نفت wti'}


def finder(store: Path, out: dict, free: dict, chains: list[dict]) -> list[dict]:
    """Everything the search finds besides symbols: title, kind, address, words, price in rials
    (or `usd`) and change."""
    rows = []

    def add(title, kind, to, words='', price=None, change=None, usd=False):
        rows.append({'t': title, 'g': kind, 'u': to, 'k': normalize(f'{title} {words}'),
                     **({'p': price} if price else {}), **({'c': change} if change is not None else {}), **({'usd': 1} if usd else {})})
    center = out['gold.json']
    for x in center['exchange']:
        add(x['title'], 'بورس کالا', f"#/markets/gold/{x['code']}", WORDS.get(x['code'], ''), x['price'], x['change'])
    for x in center['street']:
        add(x['title'], 'بازار آزاد' if not x['dollars'] else 'بازار جهانی', f"#/markets/gold/{x['code']}", WORDS.get(x['code'], ''),
            x['price'], x['change'], x['dollars'])
    for r in items(_snap(store, 'ime_certificate')[1]):
        if r.get('contract_code') not in gold.ITEMS:
            add(str(r.get('commodity')).strip(), 'گواهی سپرده', '#/markets/certificates', str(r.get('contract_description')), _num(r.get('pl')),
                (_num(r.get('plp')) or 0) / 100)
    for r in items(_snap(store, 'warehouse')[1]):
        if (_num(r.get('tval')) or 0) > 0:
            add(str(r.get('l18')).strip(), 'گواهی انبار', '#/markets/certificates', str(r.get('l30')), _num(r.get('pc')),
                (_num(r.get('pcp')) or 0) / 100)
    _, world = _snap(store, 'commodity')
    for group in ('metal_precious', 'metal_base', 'energy'):
        for r in (world or {}).get(group) or [] if isinstance(world, dict) else []:
            if r.get('symbol') not in ('XAUUSD', 'XAGUSD'):
                add(str(r.get('name')).strip(), 'بازار جهانی', '#/markets/world', f"{r.get('symbol')} {WORDS.get(str(r.get('symbol')), '')}",
                    _num(r.get('price')), (_num(r.get('change_percent')) or 0) / 100, True)
    sessions = [p for _, p in series(store, 'index_selected')]
    for r in items(sessions[-1]) if sessions else []:
        add(str(r.get('name')).strip(), 'شاخص', '#/markets/indices', 'index tedpix' if r.get('name') == 'شاخص کل' else 'index')
    for b in out['bonds.json']['rows']:
        add(b['symbol'], 'اوراق', f"#/markets/bonds?q={b['symbol']}", b['name'], b['price'], b['change'])
    for h in out['bonds.json']['housing']:
        add(h['symbol'], 'تسهیلات مسکن', '#/markets/bonds?kind=housing', h['name'] + ' وام', h['price'], h['change'])
    for f in out['futures.json']['rows']:
        add(f['symbol'], 'آتی', '#/markets/futures', f['name'], f['price'], f['change'])
    for c in chains:
        add(f"اختیار {c['base']}", 'زنجیره‌ی اختیار', f"#/options/{c['base']}", 'option')
        for e in c['expiries']:
            for s in e['strikes']:
                for side in ('call', 'put'):
                    if s.get(side):
                        rows.append({'t': s[side]['s'], 'g': 'اختیار خرید' if side == 'call' else 'اختیار فروش',
                                     'u': f"#/options/{c['base']}?e={e['date']}", 'k': normalize(s[side]['s']),
                                     **({'p': s[side]['p'], 'c': s[side]['ch']} if s[side]['p'] else {})})
    return rows


class Extras:
    """Per-instrument additions to a dossier: its announcements, its options and the commodity
    exchange's physical sales where the company is the producer."""

    def __init__(self, store: Path):
        self.codal: dict[str, list[dict]] = {}
        for a in codal(store):
            self.codal.setdefault(normalize(str(a.get('l18') or '')), []).append(_announcement(a))
        _, opt = _snap(store, 'option')
        self.options: dict[str, list[dict]] = {}
        # Contracts on their last day are over once the session is; the busiest of the rest come first.
        for r in sorted((r for r in items(opt) if _num(r.get('day_remain')) is None or _num(r['day_remain']) > 0),
                        key=lambda r: -(_num(r.get('tval')) or 0)):
            self.options.setdefault(normalize(str(r.get('base_l18') or '')), []).append(_pick(r, OPTION_FIELDS))
        _, phys = _snap(store, 'ime_physical')
        self.physical: dict[str, list[dict]] = {}
        for r in sorted(items(phys), key=lambda r: -(_num(r.get('tval')) or 0)):
            row = _pick(r, ('l30', 'type_contract', 'unit', 'pc', 'volume_contract', 'tval', 'date_trade'))
            for who in {normalize(str(r.get('producer') or '')), normalize(str(r.get('supplier') or ''))} - {''}:
                self.physical.setdefault(who, []).append(row)

    def for_instrument(self, symbol: str, name: str | None) -> dict:
        return {'codal': self.codal.get(normalize(symbol), [])[:30],
                'options': self.options.get(normalize(symbol), [])[:20],
                'ime_physical': self.physical.get(normalize(name or ''), [])[:20]}

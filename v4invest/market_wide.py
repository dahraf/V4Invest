"""Views of the market-wide BrsApi snapshots and the Codal feed, for the site.

Reads the store written by brsapi_market.py; nothing here calls the network. Values keep the
source's units: TSETMC values are rials, IME values carry their own unit (thousand rials).
"""
from pathlib import Path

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


def overview(store: Path, codal_rows: int = 150) -> dict:
    out: dict = {'source': 'BrsApi.ir (TSETMC, IME, Codal)'}
    sessions = [(d, p) for d, p in series(store, 'index_tse') if _traded(p)]
    day, tse = sessions[-1] if sessions else (None, None)
    ifb = dict(series(store, 'index_ifb')).get(day)
    selected = dict(series(store, 'index_selected')).get(day)
    out['indices'] = {'day': day, 'tse': tse if isinstance(tse, dict) else None,
                      'ifb': ifb if isinstance(ifb, dict) else None, 'selected': items(selected),
                      'tse_history': [{'d': d, 'v': p.get('index')} for d, p in sessions]}
    day, commodity = _snap(store, 'commodity')
    groups = {'metal_precious': 'فلزات گران‌بها', 'metal_base': 'فلزات اساسی', 'energy': 'انرژی'}
    out['commodity'] = {'day': day, 'groups': [
        {'name': title, 'items': commodity.get(key, [])} for key, title in groups.items()
        if isinstance(commodity, dict) and isinstance(commodity.get(key), list)]}
    day, cert = _snap(store, 'ime_certificate')
    out['ime_certificate'] = {'day': day, 'rows': [
        _pick(r, ('commodity', 'contract_description', 'pl', 'plp', 'py', 'tvol', 'tval', 'tval_unit', 'date_update'))
        for r in items(cert)]}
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
        c = categories.setdefault(name, {'category': name, 'contracts': 0, 'open_interest': 0.0, 'value': 0.0})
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


class Extras:
    """Per-instrument additions to a dossier: its announcements, its options and the commodity
    exchange's physical sales where the company is the producer."""

    def __init__(self, store: Path):
        self.codal: dict[str, list[dict]] = {}
        for a in codal(store):
            self.codal.setdefault(normalize(str(a.get('l18') or '')), []).append(_announcement(a))
        _, opt = _snap(store, 'option')
        self.options: dict[str, list[dict]] = {}
        for r in sorted(items(opt), key=lambda r: -(_num(r.get('tval')) or 0)):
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

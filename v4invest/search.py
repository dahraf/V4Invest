"""Instrument search: Persian-aware lexical ranking with typo and keyboard-layout tolerance.

Ranking tiers (higher first): exact symbol, exact ISIN, exact alias/name, symbol prefix,
word prefix, substring, then fuzzy (trigram similarity / one edit for short symbols).
Results group provider records that share an ISIN, keep every source's evidence, and
explain why they matched. Filters: market, instrument_type, sector.
"""
import json
import re
import sqlite3
from functools import lru_cache

from .catalog import normalize, search_catalog, utc_stamp

# Persian standard keyboard typed with a Latin layout (e.g. "t,ghn" → "فولاد").
_LATIN_TO_PERSIAN = str.maketrans({
    'q': 'ض', 'w': 'ص', 'e': 'ث', 'r': 'ق', 't': 'ف', 'y': 'غ', 'u': 'ع', 'i': 'ه', 'o': 'خ', 'p': 'ح',
    '[': 'ج', ']': 'چ', 'a': 'ش', 's': 'س', 'd': 'ی', 'f': 'ب', 'g': 'ل', 'h': 'ا', 'j': 'ت', 'k': 'ن',
    'l': 'م', ';': 'ک', "'": 'گ', 'z': 'ظ', 'x': 'ط', 'c': 'ز', 'v': 'ر', 'b': 'ذ', 'n': 'د', 'm': 'پ',
    ',': 'و', '\\': 'پ', 'H': 'آ',
})
_ISIN = re.compile(r'^ir[a-z0-9]{10}$')


@lru_cache(maxsize=65536)
def _trigrams(text: str) -> frozenset[str]:
    padded = f'  {text} '
    return frozenset(padded[i:i + 3] for i in range(len(padded) - 2))


def _similarity(a: str, b: str) -> float:
    x, y = _trigrams(a), _trigrams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def _within_one_edit(a: str, b: str) -> bool:
    """Damerau-Levenshtein distance <= 1 (one insert, delete, substitute or adjacent swap)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i, (p, q) in enumerate(zip(a, b)) if p != q]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _score(term: str, record: dict) -> tuple[float, str] | None:
    compact = term.replace(' ', '')
    symbol = normalize(record['symbol']).replace(' ', '')
    names = [normalize(record['name'])] + [normalize(a) for a in record.get('aliases', [])]
    if record.get('name_en'):
        names.append(normalize(record['name_en']))
    isin = normalize(record.get('isin', ''))
    if compact == symbol:
        return 100.0, 'exact symbol'
    if isin and compact == isin:
        return 98.0, 'exact ISIN'
    if any(compact == n.replace(' ', '') for n in names):
        return 95.0, 'exact name or alias'
    if symbol.startswith(compact):
        return 90.0 - min(len(symbol) - len(compact), 9), 'symbol prefix'
    if any(word.startswith(term) for n in names for word in n.split()) or \
            any(n.startswith(term) for n in names):
        return 80.0, 'name prefix'
    if compact in symbol or any(compact in n.replace(' ', '') for n in names):
        return 70.0, 'contains'
    if len(compact) >= 3 and _within_one_edit(compact, symbol):
        return 65.0, 'symbol, one typo'
    best = max([_similarity(compact, symbol)] + [_similarity(term, n) for n in names])
    if best >= 0.35:
        return 30.0 + 30.0 * best, f'similar spelling ({best:.2f})'
    return None


def _candidates(db: sqlite3.Connection, as_of: str | None) -> list[dict]:
    # search_catalog needs a term; reuse its point-in-time selection with a match-all pass.
    stamp = utc_stamp(as_of) if as_of is not None else None
    rows = db.execute('''WITH ranked AS (
        SELECT c.*, DENSE_RANK() OVER (PARTITION BY c.source_id,c.instrument_id ORDER BY c.observed_at DESC) AS r
        FROM catalog_observations c WHERE (? IS NULL OR c.observed_at <= ?)
    ), latest AS (SELECT *, COUNT(*) OVER (PARTITION BY source_id,instrument_id) AS versions FROM ranked WHERE r=1)
    SELECT l.source_id,l.observed_at,l.record_json,l.versions,s.source_url,l.snapshot_id
    FROM latest l JOIN snapshots s ON s.id=l.snapshot_id''', (stamp, stamp)).fetchall()
    return [{**json.loads(record), 'source_id': source, 'source_url': url, 'observed_at': observed,
             'snapshot_id': snapshot, 'conflict': versions > 1}
            for source, observed, record, versions, url, snapshot in rows]


def search(db: sqlite3.Connection, query: str, *, limit: int = 10, as_of: str | None = None,
           market: str | None = None, instrument_type: str | None = None,
           sector: str | None = None, candidates: list[dict] | None = None) -> list[dict]:
    """`candidates` may carry a precomputed _candidates(db, as_of) list for repeated searches."""
    term = normalize(query)
    if not term:
        raise ValueError('Search term is required')
    records = list(candidates) if candidates is not None else _candidates(db, as_of)
    filters = {'market': market, 'instrument_type': instrument_type, 'sector': sector}
    for key, wanted in filters.items():
        if wanted is not None:
            records = [r for r in records if normalize(r.get(key, '')) == normalize(wanted)]

    def rank(text: str, layout_fix: bool) -> list[tuple[float, str, dict]]:
        hits = []
        for record in records:
            scored = _score(text, record)
            if scored:
                score, reason = scored
                if layout_fix:
                    score, reason = score - 5, f'{reason} (keyboard layout corrected)'
                hits.append((score, reason, record))
        return hits

    hits = rank(term, False)
    if query.isascii() and not _ISIN.match(term.replace(' ', '')) and not any(h[0] >= 90 for h in hits):
        fixed = normalize(query.strip().translate(_LATIN_TO_PERSIAN))
        if fixed and fixed != term:
            hits += rank(fixed, True)

    groups: dict[str, dict] = {}
    for score, reason, record in sorted(hits, key=lambda h: (-h[0], h[2]['source_id'], h[2]['instrument_id'])):
        key = f"isin:{record['isin']}" if record.get('isin') else f"{record['source_id']}:{record['instrument_id']}"
        group = groups.setdefault(key, {'key': key, 'symbol': record['symbol'], 'name': record['name'],
                                        'score': round(score, 2), 'match': reason, 'records': []})
        if all(r['source_id'] != record['source_id'] or r['instrument_id'] != record['instrument_id']
               for r in group['records']):
            group['records'].append(record)
    results = sorted(groups.values(), key=lambda g: (-g['score'], g['symbol']))[:max(1, limit)]
    for group in results:
        symbols = {normalize(r['symbol']) for r in group['records']}
        names = {normalize(r['name']) for r in group['records']}
        group['identity_conflict'] = len(symbols) > 1 or len(names) > 1 or any(r['conflict'] for r in group['records'])
        for field in ('isin', 'market', 'instrument_type', 'sector', 'industry'):
            values = {r[field] for r in group['records'] if r.get(field)}
            group[field] = values.pop() if len(values) == 1 else (sorted(values) or None)
    return results


__all__ = ['search', 'search_catalog']

"""Reads the statement sheets of a Codal letter page (codal.ir/Reports/Decision.aspx).

Adapted from iran-bourse-mcp (https://github.com/msmahdinejad/iran-bourse-mcp), Copyright (c) 2026
Mohammad Saleh Mahdinejad, MIT License; the full notice is in tools/codal/NOTICE.txt.

A structured letter carries its content as JSON in ``var datasource = {...}``: one sheet per page, the
others listed in a drop-down and fetched with ``&sheetId=``. Pure functions, standard library only and no
package imports: the collector kit ships this file beside tools/codal/collector.py.
"""
import json
import re
from html import unescape

_ZW = dict.fromkeys(map(ord, "‌‍‎‏­ـًٌٍَُِّْٰٔ"), None)
_LETTERS = str.maketrans({"ي": "ی", "ك": "ک", "ى": "ی", "ة": "ه", "ۀ": "ه", "أ": "ا", "إ": "ا", "ؤ": "و"})
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def tidy(s) -> str:
    """Human text: Arabic letters to Persian, digits to ASCII, collapsed spaces."""
    if s is None:
        return ""
    s = unescape(str(s)).translate(_LETTERS).translate(_DIGITS).replace("­", "")
    return re.sub(r"\s+", " ", s).strip()


def key(s) -> str:
    """Matching key: tidy text without spaces, joiners, diacritics or a trailing colon."""
    return re.sub(r"[\s:：]+", "", tidy(s).translate(_ZW)).rstrip(".")


def number(v) -> float | int | None:
    """Codal cell value -> number. '--', '' and text give None; '(123)' is negative; integers stay int."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    t = tidy(v)
    if not t or not re.fullmatch(r"[\d,٬.()/\-+ ]+", t):
        return None
    s = t.replace(",", "").replace("٬", "").replace("/", ".").replace(" ", "")
    if s in {"-", "--", "."}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        f = float(s)
    except ValueError:
        return None
    f = -f if neg else f
    return int(f) if f.is_integer() and abs(f) < 1e18 else round(f, 6)


# ------------------------------------------------------------------------------ the page


def datasource(html: str) -> dict | None:
    i = html.find("var datasource = ")
    if i < 0:
        return None
    try:
        d, _ = json.JSONDecoder().raw_decode(html, i + len("var datasource = "))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def sheets(html: str) -> list[dict]:
    m = re.search(r'<select[^>]*name="ctl00\$ddlTable".*?</select>', html, re.S)
    if not m:
        return []
    return [{"sheet": int(v), "name": tidy(n)} for v, n in re.findall(r'<option[^>]*value="(-?\d+)"[^>]*>([^<]*)', m[0])]


def selected_sheet(html: str) -> int | None:
    m = re.search(r'<option[^>]*selected="selected"[^>]*value="(-?\d+)"', html) or re.search(
        r'<option[^>]*value="(-?\d+)"[^>]*selected="selected"', html
    )
    return int(m[1]) if m else None


def _rows(table: dict) -> dict[int, list[dict]]:
    rows: dict[int, list[dict]] = {}
    for c in table.get("cells") or []:
        if isinstance(c, dict):
            rows.setdefault(c.get("rowSequence") or 0, []).append(c)
    for r in rows.values():
        r.sort(key=lambda c: c.get("columnSequence") or 0)
    return rows


def grid(table: dict) -> dict:
    """One Codal table as columns + rows.

    Header rows (possibly two, with column spans) become one label per column, e.g. ``دوره یک ماهه منتهی به
    1405/07/30 | مبلغ فروش (میلیون ریال)``. Body rows become ``{"label", "values"}`` with numbers parsed; rows the
    page hides (every cell invisible) are dropped.
    """
    rows = _rows(table)
    width = 0
    for cells in rows.values():
        width = max(width, max(((c.get("columnSequence") or 1) + (c.get("colSpan") or 1) - 1) for c in cells))
    headers: list[list[str]] = []
    body: list[list[dict]] = []
    for seq in sorted(rows):
        cells = rows[seq]
        if cells[0].get("cellGroupName") == "Header":
            line = [""] * width
            for c in cells:
                start, span = (c.get("columnSequence") or 1) - 1, c.get("colSpan") or 1
                for k in range(start, min(width, start + span)):
                    line[k] = tidy(c.get("value"))
            headers.append(line)
        elif any(c.get("isVisible", True) for c in cells):
            body.append(cells)
    columns = []
    for k in range(width):
        parts = []
        for line in headers:
            if line[k] and line[k] not in parts:
                parts.append(line[k])
        columns.append(" | ".join(parts))
    out_rows = []
    for cells in body:
        values: list = [None] * width
        for c in cells:
            k = (c.get("columnSequence") or 1) - 1
            if 0 <= k < width:
                raw = tidy(c.get("value"))
                n = number(raw)
                values[k] = n if n is not None else (raw or None)
        lab = values[0] if isinstance(values[0], str) else None
        if lab is None and not any(v is not None for v in values[1:]):
            continue
        out_rows.append({"label": lab, "values": values[1:]})
    return {
        "title": tidy(table.get("title_Fa")) or None,
        "title_en": tidy(table.get("title_En")) or None,
        "code": table.get("code"),
        "unit_note": tidy(table.get("description")) or None,
        "columns": columns[1:],
        "rows": out_rows,
    }


def grids(ds: dict) -> list[dict]:
    out = []
    for sheet in ds.get("sheets") or []:
        for t in sheet.get("tables") or []:
            g = grid(t)
            if g["rows"]:
                out.append(g)
    return out


def meta(ds: dict) -> dict:
    return {
        "report": tidy(ds.get("title_Fa")) or None,
        "report_en": tidy(ds.get("title_En")) or None,
        "period_months": ds.get("period"),
        "period_end": tidy(ds.get("periodEndToDate")) or None,
        "fiscal_year_end": tidy(ds.get("yearEndToDate")) or None,
        "audited": ds.get("isAudited"),
        "consolidated": ds.get("isConsolidated"),
        "published": tidy(ds.get("publishDateTime")) or None,
        "tracing_no": ds.get("tracingNo"),
    }


def unit_multiplier(note: str | None) -> int:
    """'کليه مبالغ به ميليون ريال است' -> 1_000_000 (to Rial)."""
    k = key(note or "")
    if "میلیاردریال" in k:
        return 1_000_000_000
    if "میلیونریال" in k:
        return 1_000_000
    if "هزارریال" in k:
        return 1_000
    return 1_000_000 if not k else 1


SHEET_NAMES = {  # sheet drop-down names, matched with key()
    "income": ["صورتسودوزیان", "سودوزیان"],
    "balance": ["صورتوضعیتمالی", "ترازنامه"],
    "cashflow": ["صورتجریانهاینقدی", "جریانوجوهنقد"],
}


def pick_sheet(options: list[dict], kind: str) -> int | None:
    for want in SHEET_NAMES[kind]:
        for o in options:
            k = key(o["name"])
            if k.startswith(want) and "جامع" not in k and "تلفیقی" not in k:
                return o["sheet"]
    return None


CELL_KEYS = ("cellGroupName", "rowSequence", "columnSequence", "colSpan", "isVisible", "value")


def slim(ds: dict) -> dict:
    """The sheet with only the cell fields this module reads: about a tenth of the page."""
    out = {k: v for k, v in ds.items() if not isinstance(v, (list, dict))}
    out["sheets"] = [{"tables": [{**{k: t.get(k) for k in ("title_Fa", "code", "description")},
                                  "cells": [{k: c[k] for k in CELL_KEYS if k in c} for c in t.get("cells") or [] if isinstance(c, dict)]}
                                 for t in sheet.get("tables") or []]} for sheet in ds.get("sheets") or []]
    return out


def period(letter: dict) -> dict | None:
    """What the title says: period end, months, audited, consolidated. None for a subsidiary's report."""
    title = tidy(letter.get('Title'))
    end = re.search(r'منتهی به\s*(\d{4}/\d{2}/\d{2})', title)
    if not end or re.search(r'\(\s*شرکت[^)]*\)\s*$', title):
        return None
    months = re.search(r'(\d+)\s*ماهه', title)
    return {'end': end[1], 'months': int(months[1]) if months else 12, 'audited': 'حسابرسی شده' in title,
            'consolidated': 'تلفیقی' in title}


def pick(letters: list[dict], symbol: str) -> list[dict]:
    """The company's own readable statements, best first: newest period, the company alone before the
    consolidated one, audited, newest publication."""
    own = []
    for letter in letters:
        about = period(letter)
        if about and key(letter.get('Symbol')) == key(symbol) and letter.get('HasHtml') and not letter.get('IsEstimate') \
                and str(letter.get('Url') or '').lstrip('/').startswith('Reports/Decision.aspx'):
            own.append((about['end'], about['months'], not about['consolidated'], about['audited'],
                        tidy(letter.get('PublishDateTime')), letter))
    return [x[-1] for x in sorted(own, key=lambda x: x[:-1], reverse=True)]

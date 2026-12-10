# Market calendar and corporate actions (offline)

Partial delivery of #1 / Phase 2 data core. Standard library only; all inputs are imported with provenance, nothing is fetched.

## Market calendar — `v4invest/market_calendar.py`

- **Jalali dates.** Exact arithmetic conversion (Solar Hijri, 33-year cycle algorithm) both ways; `parse_day` accepts `YYYY-MM-DD` or Jalali `YYYY/MM/DD` with Persian or Latin digits.
- **Weekly closed days.** Tehran markets trade Saturday to Wednesday. The rule is dated so a future official weekend change can be added without rewriting history.
- **Holidays and closures** are imported, not computed: many follow the lunar Hijri calendar, and unscheduled closures happen (for example the 80-day market closure in 2026). An import declares a coverage window and *every* non-weekly closure inside it.
- `is_trading_day` returns `True`, `False` or `None` (unknown, outside imported coverage). `trading_days_after` returns `None` rather than guessing across an uncovered day.

```sh
python -m v4invest.market_calendar --db data/demo.sqlite3 import-json closures.json --url https://example.org/calendar --observed-at 2026-01-01T09:00:00+03:30 --start 1404/10/13 --end 1404/10/24
python -m v4invest.market_calendar --db data/demo.sqlite3 day ۱۴۰۴/۱۰/۱۷
```

## Corporate actions — `v4invest/corporate_actions.py`

| kind | fields | factor applied to prices before `ex_date` |
|---|---|---|
| `cash_dividend` | `dps`, `currency: IRR` | `(P − DPS) / P` |
| `bonus_issue` | `ratio` (new shares per share) | `1 / (1 + ratio)` |
| `rights_issue` | `ratio`, `subscription_price`, `currency: IRR` | `TERP / P`, `TERP = (P + ratio × S) / (1 + ratio)` |
| `split` | `ratio` (shares after per share before) | `1 / ratio` |

`P` is the last unadjusted close before `ex_date` from the same price source. `adjusted_history` derives a back-adjusted series with the factor per row, so the method is reproducible; dividends can be included (total-return style) or excluded (price-only). A provider's own adjusted series stays a separate observation for comparison.

An event with no usable reference close, a dividend not below that close, or conflicting versions makes the result `unresolved`; rows before that event are left out instead of being adjusted silently.

## Not yet covered

Per-symbol trading status (halts), the exact adjustment conventions used by TSETMC (to be compared once live data is reachable), and real holiday data with provenance.

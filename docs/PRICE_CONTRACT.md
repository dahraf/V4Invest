# Daily price contract (offline)

Partial delivery of #1, built on the [offline catalog](OFFLINE_CATALOG.md). It imports an explicitly normalized, authorized JSON array of daily prices. It is not a live TSETMC parser, and no provider is enabled.

## Row contract

| Field | Rule |
|---|---|
| `instrument_id` | Provider-scoped ID, trimmed nonempty string; not merged across sources |
| `trade_date` | Gregorian `YYYY-MM-DD` market date; not after the observation date in Tehran time (UTC+03:30) |
| `currency` | Required, explicit; only `IRR` is accepted today (toman must be converted before import, never guessed) |
| `adjustment` | `unadjusted` or `adjusted`; the two series are stored and queried separately |
| `open`, `high`, `low`, `close`, `last` | Integer or decimal **string**; floats are rejected. `close` is required. `null` means missing; zero is rejected |
| `volume`, `trade_count` | Whole numbers or `null` |
| `value` | Decimal or `null` |

Ranges are checked (`low <= open/close/last <= high`). Unknown fields are rejected so schema drift fails loudly. A batch is validated in full before anything is written, and two different rows for the same instrument/day/adjustment in one batch are rejected.

## Storage and queries

The raw input is kept as a snapshot (see `store.py`); each normalized row is kept per observation time, so revisions are history rather than overwrites. Re-importing identical data is idempotent.

- `price_history(...)` returns the latest known version of each trading day as of an optional time, with `revised` (more than one distinct version seen) and `conflict` (different values at the same observation time) flags, plus source URL, observation time and snapshot ID.
- `freshness(...)` returns `unknown`, `fresh`, `stale` or `conflict`. With `market='tehran'` it counts trading days when the [market calendar](MARKET_CALENDAR.md) covers the gap (`basis: trading_days`); otherwise it falls back to calendar days and says so (`basis: calendar_days`).

```sh
python -m v4invest.prices --db data/demo.sqlite3 import-json prices.json --source synthetic --url https://example.org/synthetic --observed-at 2026-01-04T16:00:00+03:30
python -m v4invest.prices --db data/demo.sqlite3 history 00123 --source synthetic --start 2026-01-01 --as-of 2026-01-05T00:00:00+03:30
```

## Not yet covered

Per-instrument trading status (symbol halts), toman/rial unit detection from providers, cross-source reconciliation, and any live schema. These remain #1 / Phase 2 gates.

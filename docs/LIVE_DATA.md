# Live market data

**Status (2026-12-10):** the public site switches from the fictional demo to real data once the
first trading day is collected. Owner decision 2026-12-10: BrsApi.ir is the authorized route.

## Why BrsApi

TSETMC answers only browser traffic from outside Iran, and Codal, TSE, IFB, IME, Fipiran and SEO do
not answer foreign IPs at all (tested from a GitHub runner on 2026-12-10). Circumventing TSETMC's bot
filter is not allowed. BrsApi publishes a free keyed API that serves TSETMC data for every Bourse
and Farabourse symbol, and it answers GitHub runners.

## What one snapshot holds

All symbols, today only: open/high/low/close/last, volume, value, trade count, individual and
institutional buy/sell volume and count, market value, shares, exchange-reported EPS and P/E, free
float, price limits and five levels of best bids/asks. No history, ISIN, TSETMC code, rial values
for client-type flows, corporate actions or financial statements.

## Pipeline

1. `.github/workflows/collect.yml` runs at 13:45 Tehran, Saturday to Wednesday (and on demand).
   It calls BrsApi once with the `BRSAPI_KEY` secret and, if the snapshot has trades dated today,
   stores the raw response as `brsapi/YYYY-MM-DD.json.gz` on the `data` branch.
2. It then calls the Pages workflow. `scripts/build_site.sh` rebuilds the database from every
   stored day (`python -m v4invest.brsapi build`) and exports the static site with
   `--price-source brsapi`. Without stored days the demo is published.

## Mapping and checks (`v4invest/brsapi.py`)

| BrsApi | Contract |
| --- | --- |
| `l18`, `l30`, `m`, `cs` | catalog: symbol, name, market, sector; id `brs:<symbol>` |
| `ltd` (Jalali) | trade date; rows dated after the observation's market day are dropped |
| `pf`, `pmax`, `pmin`, `pc`, `pl`, `tvol`, `tval`, `tno` | prices (unadjusted, IRR) |
| `Buy_/Sell_ I/N _Volume`, `Buy_/Sell_CountI/N` | flows by volume; kept only if bought = sold |
| `mv`, `z`, `eps`, `pe`, `ff`, `py`, `tmin`, `tmax`, `bvol` | `quotes.py` market-reported figures |

Zero means missing. When the closing price lies outside the day's high-low range (thin trading),
the close is kept and the range dropped. Buyer power uses volume per ticket when rial values are
absent (`flows.flow_summary` basis `volume`), and net individual inflow in rial is then not scored.
Earnings yield and P/E fall back to the exchange-reported EPS only when no audited fact exists, and
the score notes it.

## Limits to know

- History starts on the first collected day. Trend and risk metrics need 20 to 200 trading days, so
  scores stay partly `insufficient_data` for the first months.
- Prices are unadjusted until a corporate-action source exists; a capital increase looks like a drop.
- Symbol renames create a new instrument id.
- BrsApi publishes no terms or rate limits; the site credits BrsApi and TSETMC.

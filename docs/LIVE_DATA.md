# Live market data

**Status (2026-12-10):** the public site switches from the fictional demo to real data once the
first trading day is collected. Owner decision 2026-12-10: BrsApi.ir is the authorized route.

## Why BrsApi

TSETMC answers only browser traffic from outside Iran, and Codal, TSE, IFB, IME, Fipiran and SEO do
not answer foreign IPs at all (tested from a GitHub runner on 2026-12-10). Circumventing TSETMC's bot
filter is not allowed. BrsApi publishes a free keyed API that serves TSETMC data for every Bourse
and Farabourse symbol, and it answers GitHub runners.

## Endpoint and terms

`https://Api.BrsApi.ir/Tsetmc/AllSymbols.php?key=…` (base moved from `BrsApi.ir/Api` on 1405/02/05;
announcements: https://brsapi.ir/category/api-updates/). Terms on the key-request page: one key per
person; no reselling the data as an API; free plans not from Google Sheets, Cloudflare Workers,
Supabase and similar; no proxies or CORS relays; daily quota in the panel, 300 requests per 5 minutes,
at least 300 ms between requests. We send one request per trading day from GitHub Actions.

## What one snapshot holds

About 1,200 instruments (shares, funds, rights), today only: TSETMC code (`id`), ISIN, sector,
open/high/low/close/last, volume, value, trade count, individual and institutional buy/sell volume
and count, market value, shares, exchange-reported EPS and P/E, price limits and five order-book
levels. No trade date, history, rial values for client-type flows, corporate actions or statements.

The trade date is assigned at collection: the Tehran market day if the snapshot was taken Saturday
to Wednesday after 12:45 Tehran (trading runs 09:00 to 12:30; earlier snapshots are intraday and are
never stored) and differs from the last stored day (an unchanged snapshot means a holiday). Symbols
with no trade that day get no price row. The order-book levels are dropped before storing.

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
| `id`, `isin`, `l18`, `l30`, `cs` | catalog: id `tse:<code>` (else `brs:<symbol>`), ISIN, symbol, name, sector |
| (none) | trade date assigned at collection; a row's own `ltd`, if present, wins |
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
- The site credits BrsApi and TSETMC.
- If the first collection happens on a holiday that falls Saturday to Wednesday, that one day is
  mislabelled; later holidays are detected by comparison.

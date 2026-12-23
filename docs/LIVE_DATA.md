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
never stored) and differs from the last stored day. On a closed day the feed repeats the last session, sometimes with a few symbols
revised, so a snapshot counts as a repeat when more than half of its traded symbols show the same trades, volume and
close (`brsapi.repeats`; on 2026-12-22 and 23, both closed, over 90% matched). Repeated days already stored are skipped
when the database is built (`brsapi.stored_days`). Symbols
with no trade that day get no price row. The order-book levels are dropped before storing.

## Pipeline

1. `.github/workflows/collect.yml` runs every half hour from 12:45 to 20:15 Tehran, Saturday to
   Wednesday (and on demand). GitHub starts scheduled runs late or skips them (on 2026-12-12/13 by
   up to 12 hours), so each run checks what is due and makes no request when nothing is: the
   all-symbols day once after 12:45 Tehran, market-wide snapshots once per phase, history up to the
   daily limit, Codal until a known announcement.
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
P/E uses company net income over today's share count when Codal statements are read, so a capital increase does not distort it.
Earnings yield and P/E fall back to the exchange-reported EPS only when no audited fact exists, and
the score notes it.

## Per-symbol history and profile (`v4invest/brsapi_history.py`)

After the daily snapshot, the collection calls four more BrsApi services, shares
first. The free plan allows **20 requests a day per service** (panel, 2026-12-12; AllSymbols and
Index allow 100). The run keeps a ledger, `brsapi/usage.json` on the data branch, of requests spent
per service on the current Tehran date and stops each service at `BRSAPI_DAILY_LIMIT` (default 18,
leaving room for manual checks). A failed request still counts. The workflow input
`history_budget` caps the total requests of one run on top of that.

| Service | Gives | Stored as | Loaded as |
| --- | --- | --- | --- |
| `Candlestick.php?type=3` | adjusted daily OHLCV, up to 750 days kept | `brsapi/history/<code>.json.gz` | prices, `adjustment=adjusted` (last 260 days) |
| `History.php?type=1` | daily individual/institutional volumes, counts and rial values | same file | flows (last 60 days) |
| `Symbol.php` | EPS, P/E, group P/E, P/S, board, sub-industry, English name, 52-week range, monthly average volume | `brsapi/info/<code>.json.gz` | catalog and quotes under `brsapi_symbol`, merged by ISIN |
| `Shareholder.php` | holders over 1% | same file | `major_holders` |

Priority (2026-12-23): main-board shares without history, by market value; then histories fetched before a
capital increase or dividend (the reported yesterday price is over 1% below our previous close); then funds
other than fixed income, by traded value; then profiles older than 30 days and histories older than 120 days.
If over a quarter of the symbols look stale at once, a day is missing and none is refreshed. Rights, bonds,
certificates, secondary boards and fixed-income funds get no history. Requests are 1.2 s apart and a
run stops at the first failure. All four services answered on the free key (2026-12-12); BrsApi's
Codal service (also 20 a day) is used by `brsapi_market.py` below.

Scoring and the site use `prices.best_history`: adjusted history, continued by the unadjusted
daily snapshots after its last day. When a later day's reported yesterday price shows a corporate action, earlier
prices are rescaled by it, so the series stays continuous.

BrsApi's documentation (read 2026-12-12) lists no financial-statement service; its Codal service returns only
announcements. The quality dimension stays empty until another authorized source of statements exists.

## Market-wide services and Codal (`v4invest/brsapi_market.py`)

Each answers for the whole market in one request. Snapshots are taken once after the stock market's
close settles (12:45 Tehran) and once after the commodity exchange closes (17:00), never before:

| Service | Stored as `brsapi/market/<day>/` | Shown |
| --- | --- | --- |
| `Tsetmc/Index.php` type 1, 2, 3 | `index_tse`, `index_ifb`, `index_selected` | headline and selected indices; the TSE index chart grows one day per run |
| `Market/Commodity.php` | `commodity` | world precious and base metals and energy (USD) |
| `IME/Certificate.php`, `Fund.php`, `Futures.php`, `Option.php`, `Physical.php` | `ime_*` | gold and commodity certificates, commodity funds, futures, options by category, the physical market's trades |
| `Tsetmc/Option.php` | `option` | equity options by underlying; each dossier lists the options on that symbol |
| `Codal/v2/Announcement.php` | `brsapi/codal/announcements.json.gz` | newest announcements, up to 3 pages of 20 a run (18 a day), merged by tracing number, about six months kept; each dossier lists its own |

Order books are dropped before storing (about 200 KB a day compressed). The dossier also lists the
physical-market sales whose producer or supplier is the company (matched by name). `Transaction.php`
needs one request per symbol and is not used.

## Bonds, futures, NAV and the free-market dollar (2026-12-23)

All tried from a GitHub runner on 2026-12-23 with the free key; every one answered.

| Service | Stored as | Used for |
| --- | --- | --- |
| `AllSymbols.php` type 4 | `market/<day>/bond` | about 650 debt securities; yield to maturity of treasury bills (`bonds.py`) |
| type 3, 2, 5 | `stock_futures`, `warehouse`, `housing` | futures on shares, warehouse certificates (saffron), housing-loan rights |
| `Tsetmc/Nav.php?l18=` | `brsapi/nav/funds.json.gz` | fund NAV and bubble (`nav.py`), 18 funds an evening: the ten largest daily, the rest in turn |
| `api.priceto.day/v1/history` (no key) | `priceto/history.json.gz` | free-market dollar, 18k gold, coin and ounces (`freemarket.py`), from tgju.org |

- **Bubble of a fund** = last price / redemption NAV - 1, both read in the same run. Fixed-income funds are not read.
- **World value of gold** (`gold.py`) = ounce / 31.1035 x pure grams x free-market dollar of that trading day; minting,
  storage and fees are not in it. GoldBar is quoted per 0.1 g, GoldCoin per 0.001 coin, SilverBar per gram.
- **Treasury-bill yield** = (1,000,000 / price) ^ (365 / days) - 1, compounded; none within 14 days of maturity. The
  maturity is read from the name. Coupon bonds get no yield because the feed has no coupon rate or dates.
- **Options** (`options.py`): break-even and implied volatility (Black-Scholes, European exercise, the day's median
  treasury-bill yield as the rate), only for traded contracts with strike / spot between 0.65 and 1.5.
- **Calendar**: meetings whose date stands in a stored profile or a Codal title (incomplete), option and bill expiries.

Free routes that did not work the same day: `Market/Gold_Currency.php` (403, no longer offered), Codal, TSETMC and IFB
from a GitHub runner (time out). FundAI has statements and gives 100 free credits, but its API page allows personal and
internal use only and forbids showing the data to others, so a public site cannot use it.

## Duplicate boards

TSETMC lists the block, odd-lot and wholesale boards of a share or fund as separate symbols with a
trailing digit (فملی2, فملی3, سپر4, چکاپا3); the ISIN keeps the company or fund code (first 8
characters). A record folds into its main board when its ISIN ends 0002-0004 and the 0001 board
exists, or when its symbol is the main symbol plus 2, 3 or 4 with the same code. Bond series such
as «کم ر 2» (digit after a space) are separate instruments. The market table and search show one
row per company or fund; a dossier lists its other boards (`catalog.secondary_listings`).

## Instrument types

The ISIN's first letters give each row a type: `IRO` share, `IRT` fund, `IRR` rights, `IRB` bond,
`IRE` certificate (electricity and similar). The market page's breadth, market value, gainers,
losers and most-traded count shares only, so a rights issue up 98% or a fixed-income fund's daily
turnover no longer fills those lists. Rank is by market value within each type, and the table has a
type filter (shares by default) and shows 50 rows at a time.

## Accuracy checks (2026-12-13, against the day's BrsApi snapshot)

- Price is the official closing price (`pc`) for all 1124 instruments traded that day.
- Day change uses the exchange's previous close (`py`) and matches TSETMC's reported percent for
  every instrument (it previously differed for instruments with adjusted history, because the
  adjusted candles close at the last trade, not the closing price; `prices.best_history` now
  prefers our own daily records on the days we hold them).
- Market value, P/E and traded value match the snapshot.
- No two rows share a symbol or a company name.

## Missed days

GitHub starts scheduled runs late or drops them (on 2026-12-14 and 15 the only runs came before
the open, and those days were lost). The snapshot keeps the last session's settled close until the
next session, so `recorded_day` assigns a run between 00:00 and 07:30 Tehran, or on Thursday or
Friday, to the last session (Wednesday for the weekend). Such a snapshot is stored only when at least
100 symbols show trades, so one already reset for the next day is never stored, and only when it
differs from the last stored day, so a holiday stores nothing. Morning runs at 05:00, 06:00 and
07:00 Tehran make no request once the day is stored.

A free Cloudflare Worker, `v4invest-collect-trigger` ([code](../ops/cloudflare/collect-trigger.js)),
starts the workflow at 14:00 and 17:30 Tehran, Saturday to Wednesday, because Cloudflare's cron
fires on time. It only calls GitHub's workflow-dispatch API, with the Worker secret `GH_TOKEN`: a
fine-grained token for this repository with only *Actions: read and write*. Without the secret it
does nothing, and the GitHub schedule still runs. It has no public URL. None of this needs Claude.

## Limits to know

- About 18 instruments a day get full history and a profile, most traded first (the top 200 in
  about 11 trading days); until then their scores rely on the daily snapshots only and are marked
  preliminary («اولیه»).
- The site credits BrsApi and TSETMC.
- If the first collection happens on a holiday that falls Saturday to Wednesday, that one day is
  mislabelled; later holidays are detected by comparison.

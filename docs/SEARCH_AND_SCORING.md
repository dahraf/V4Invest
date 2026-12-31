# Search, dossier and V4Score

Offline and deterministic; every number comes from stored observations with provenance. Not investment advice.

## Search — `v4invest/search.py`

Ranking tiers: exact symbol → exact ISIN → exact name/alias → symbol prefix → word prefix → substring →
one typo in a symbol (Damerau-Levenshtein) → similar spelling (trigram similarity). Persian normalization
(Arabic ي/ك, Persian/Arabic digits, ZWNJ, diacritics) comes from `catalog.normalize`. A Latin query typed
on the wrong keyboard layout (`t,ghn`) is retried as Persian (`فولاد`). Records from several sources that
share an ISIN are grouped, keep every source's evidence, and are flagged when their names disagree.
Filters: `market`, `instrument_type`, `sector`; `as_of` gives point-in-time results.

The site adds two things on top (`web/app.js`). A Latin word is also matched by its consonants, so `foolad`,
`khodro` and `shapna` find فولاد, خودرو and شپنا, and by the company code in the ISIN. `data/more.json` lists what
is not a symbol page: gold, dollar, world prices, bonds, futures, options, indices and the site's own sections.

Relevance is measured by an evaluation set in `tests/test_search.py` (20 queries; currently MRR 1.0 on the
synthetic catalog). Add real ambiguous queries there when a real catalog is admitted. Scale: a linear pass
over the latest catalog records, fine for the few thousand Tehran instruments; switch to an FTS5 trigram
prefilter (available in the SQLite used here) if the catalog grows well beyond that.

## Dossier — `v4invest/dossier.py`

`build(db, query, price_source=..., action_source=...)` returns identity, latest prices and freshness,
corporate actions, fundamentals (TTM where derivable), individual/institutional flows, the score, a
`missing` list and a `completeness` ratio, so gaps are shown instead of hidden.

```sh
python -m v4invest.dossier --db data/research.sqlite3 search "بانک ملت"
python -m v4invest.dossier --db data/research.sqlite3 show فولاد --price-source tsetmc --action-source codal
```

## Fundamentals and flows

`fundamentals.py`: revenue, profits, EPS, DPS, assets, liabilities, equity, operating cash flow and shares,
with period, consolidated/standalone, audited flag and **publication time**: a fact is invisible before it was
published. Preference: consolidated, then audited, then latest publication; disagreeing sources are flagged.
TTM = latest interim + last annual − prior-year interim (periods matched within a week because Jalali fiscal
ends drift against Gregorian dates).

`codal_facts.py`: the figures collected from Codal (`docs/SOURCE_QUALIFICATION.md`), the company's own statements, not the
consolidated ones. A letter whose assets differ from liabilities plus equity by more than 0.5 % is not used. Earnings and
book value per share use the exchange's current share count, so a later capital increase does not distort them.

`flows.py`: daily individual/institutional buy/sell volume, value and count; volumes must balance. Summary:
individual net inflow and buyer power (average individual buy ticket ÷ average sell ticket).

## V4Score — `v4invest/scoring.py` (`v4score-0.3`)

| Dimension | Metrics |
|---|---|
| momentum | 20/60/120-day return, price vs SMA50, SMA50 vs SMA200, place in the 52-week range; the 5-day return only when nothing longer exists (adds no coverage) |
| risk (lower is better) | 60-day annualized volatility, 240-day max drawdown |
| liquidity | median daily traded value, 60 days; free float |
| valuation | earnings yield (E/P) and P/S within the sector, book-to-price, dividend yield |
| quality | ROE, net margin, operating cash flow ÷ net income |
| flow | buyer power, individual net inflow ÷ traded value (20 days) |

**Only shares are rated.** Funds, bonds, certificates and rights get the stance `not_rated` and no composite:
the same yardstick would mislead. Peers are main-board shares. Earnings yield and price-to-sales are ranked inside
the sector when at least 8 of its shares have them, otherwise against the market. Investment and multi-industry
holding companies get no valuation from P/E or P/S, because their earnings follow portfolio gains; they need a net
asset value. `OPTIONAL` metrics count when present and do not lower coverage when absent.

Each metric is a percentile against the other instruments of the same price source when at least 5 have it,
otherwise a documented absolute band. A dimension is scored from the metrics it has (0.2: no longer needs
half); its coverage lowers confidence. Liquidity and flows use the days available and say how many. Profiles weight dimensions
(`balanced`, `value`, `momentum`). The site shows only `balanced`, plus two questions computed in the browser
from the same dimensions: «ارزان است؟» is valuation alone, «از بازار جلوتر است؟» is momentum alone and always relative: a share can rise and
still trail the others, so its own 20-day move is stated first. 60 and above is yes, 40 and below is no. The visitor chooses no profile. Confidence starts from coverage and is reduced for stale prices, conflicting
facts and unresolved or missing corporate-action adjustment.

Stance: `buy_candidate` (composite ≥ 65), `hold`, `sell_candidate` (≤ 35). When the scored weight is below
0.6 or confidence below 50 but at least 0.3 and 15, the stance is given with `preliminary: true` (shown as
«اولیه») and is always `hold`: thin data never yields a buy or sell candidate. This is typical for shares with only daily snapshots, before their price history arrives.
Below that it is `insufficient_data`. A buy is capped at hold for very low liquidity or
trailing losses. Results list strengths, weaknesses and reasons. `record=True` stores the run with its model
version and `as_of` in `score_runs`, so outcomes can later be evaluated point-in-time against a benchmark.

## Track record — `v4invest/track.py`

`record` freezes the balanced scores of each trading day in `brsapi/scores/<date>.json.gz` on the data branch and
never rewrites a day. `evaluate` compares each group (buy, hold, sell candidates, top and bottom fifth of complete
scores) with the equal-weighted average of all scored shares after 5, 20 and 60 stored sessions. Shares that stop
trading stay in at their last price. The site's «کارنامه» page shows the result, or says it is too early.

**Not validated.** Thresholds and weights are starting assumptions. Before any claim of usefulness, run the
recorded scores against later total returns versus a predeclared benchmark (TEDPIX total return) on
admitted, point-in-time data, out of sample.

## Figures that must agree

- EPS and P/E come from one figure: the last four quarters' company profit over today's share count (`market.py`).
- The one-year low and high come from the adjusted price series and only when it reaches back a year and
  holds at least 100 sessions of it (the market was closed for weeks in spring 2026). The feed's own 52-week figures are fetched on rotating days and ignore capital increases, so they are not used.
- `checks.py` runs at the end of every site build. A contradiction (P/E × EPS is not the price, a price outside its year
  range, an expired option) fails the build, and the previous site stays up. Large price jumps are printed, not blocked.

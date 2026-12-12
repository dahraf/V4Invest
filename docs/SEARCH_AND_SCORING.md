# Search, dossier and V4Score

Offline and deterministic; every number comes from stored observations with provenance. Not investment advice.

## Search — `v4invest/search.py`

Ranking tiers: exact symbol → exact ISIN → exact name/alias → symbol prefix → word prefix → substring →
one typo in a symbol (Damerau-Levenshtein) → similar spelling (trigram similarity). Persian normalization
(Arabic ي/ك, Persian/Arabic digits, ZWNJ, diacritics) comes from `catalog.normalize`. A Latin query typed
on the wrong keyboard layout (`t,ghn`) is retried as Persian (`فولاد`). Records from several sources that
share an ISIN are grouped, keep every source's evidence, and are flagged when their names disagree.
Filters: `market`, `instrument_type`, `sector`; `as_of` gives point-in-time results.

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

`flows.py`: daily individual/institutional buy/sell volume, value and count; volumes must balance. Summary:
individual net inflow and buyer power (average individual buy ticket ÷ average sell ticket).

## V4Score — `v4invest/scoring.py` (`v4score-0.2`)

| Dimension | Metrics |
|---|---|
| momentum | 20/60/120-day return, price vs SMA50, SMA50 vs SMA200 |
| risk (lower is better) | 60-day annualized volatility, 240-day max drawdown |
| liquidity | median daily traded value, 60 days |
| valuation | earnings yield (E/P), book-to-price, dividend yield |
| quality | ROE, net margin, operating cash flow ÷ net income |
| flow | buyer power, individual net inflow ÷ traded value (20 days) |

Each metric is a percentile against the other instruments of the same price source when at least 5 have it,
otherwise a documented absolute band. A dimension is scored from the metrics it has (0.2: no longer needs
half); its coverage lowers confidence. Liquidity and flows use the days available and say how many. Profiles weight dimensions
(`balanced`, `value`, `momentum`). Confidence starts from coverage and is reduced for stale prices, conflicting
facts and unresolved or missing corporate-action adjustment.

Stance: `buy_candidate` (composite ≥ 65), `hold`, `sell_candidate` (≤ 35). When the scored weight is below
0.6 or confidence below 50 but at least 0.3 and 15, the stance is given with `preliminary: true` (shown as
«اولیه») with wider bands (buy ≥ 70, sell ≤ 30), typically from the first daily snapshots: valuation, liquidity and flows without price history.
Below that it is `insufficient_data`. A buy is capped at hold for very low liquidity or
trailing losses. Results list strengths, weaknesses and reasons. `record=True` stores the run with its model
version and `as_of` in `score_runs`, so outcomes can later be evaluated point-in-time against a benchmark.

**Not validated.** Thresholds and weights are starting assumptions. Before any claim of usefulness, run the
recorded scores against later total returns versus a predeclared benchmark (TEDPIX total return) on
admitted, point-in-time data, out of sample.

# V4Invest

**Discover. Verify. Invest.**

An evidence-first investment search and discovery engine for Iran's capital market. V4Invest aims to combine trustworthy financial data, market intelligence, independent research and transparent opportunity ranking. Iran-first; market-neutral identifiers and adapter contracts leave room for other markets without committing to global coverage.

## Status — foundation prototype

This is the public repository `dahraf/V4Invest`. The code is licensed under [Apache-2.0](LICENSE) (owner decision, 2026-12-10). The license covers code only; provider data keeps its own terms. This is not a production service.

Implemented in the foundation: local SQLite snapshot storage, deduplication, observation history, JSON import, experimental read-only TSETMC and Codal adapters, and offline tests. The source registry contains research candidates, not certified providers. An offline Persian instrument catalog is also implemented for explicitly normalized imports; see [offline catalog](docs/OFFLINE_CATALOG.md). An offline daily price contract (exact decimals, explicit currency and adjustment, revision history, freshness states) is implemented for the same kind of imports; see [price contract](docs/PRICE_CONTRACT.md). A Tehran market calendar (Jalali dates, imported holidays and closures) and corporate actions with derived back-adjusted prices are implemented offline; see [market calendar](docs/MARKET_CALENDAR.md). Offline search (Persian, typo and keyboard-layout tolerant), a per-instrument dossier, financial facts, individual/institutional flows and a transparent V4Score with buy/hold/sell *candidate* stances are implemented over imported data; see [search and scoring](docs/SEARCH_AND_SCORING.md). Scores are not validated and are not investment advice. A local Persian web demo with fictional data runs with `python -m v4invest.demo_data && python -m v4invest.web`; see [web demo](docs/WEB_DEMO.md). Daily live collection of prices and individual/institutional volumes for all Tehran symbols runs through BrsApi.ir (owner decision 2026-12-10) and feeds the public site at https://dahraf.github.io/V4Invest/; see [live data](docs/LIVE_DATA.md). Financial statements, source rights, market-wide coverage, financial scoring, and AI are not yet validated or implemented. No real portfolio or market observations are bundled.

## Local development (Python 3.11+, standard library)

The same offline tests run in GitHub Actions on every pull request (Python 3.11 and 3.13). Schema changes are applied as ordered, additive steps recorded in a `schema_versions` table; a database written by newer code is refused rather than silently downgraded.

```sh
python -m unittest discover -s tests -v
python -m v4invest init
python -m v4invest status
```

Experimental collection is opt-in and is refused unless the source's entry in `config/sources.json` has both `enabled` and `access_terms_verified` set to `true`; no source is admitted today. These endpoints are not guaranteed supported APIs. Codal currently retrieves the first search page, not financial statements. TSETMC retrieves a market-watch snapshot. Neither collector is certified for scheduling.

```sh
# After source access approval and a controlled integration check:
python -m v4invest collect tsetmc
python -m v4invest collect codal --symbol فملی
```

Import authorized public JSON with explicit provenance:

```sh
python -m v4invest import-json source.json --source example --url https://example.com/data --retrieved-at 2026-11-24T12:00:00+03:30
```

## Project documents

- [Product vision](docs/PRODUCT_VISION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Source and tool evaluation](docs/DATA_SOURCES.md)
- [Data rights and privacy](docs/DATA_GOVERNANCE.md)
- [Development instructions](AGENTS.md)
- [Candidate registry](config/sources.json)
- [Offline catalog](docs/OFFLINE_CATALOG.md)
- [Daily price contract](docs/PRICE_CONTRACT.md)
- [Market calendar and corporate actions](docs/MARKET_CALENDAR.md)
- [Search, dossier and V4Score](docs/SEARCH_AND_SCORING.md)
- [Data coverage plan](docs/DATA_COVERAGE.md)
- [Web demo](docs/WEB_DEMO.md)
- [Live data](docs/LIVE_DATA.md)
- [Source qualification](docs/SOURCE_QUALIFICATION.md)
- [Continuous intelligence](docs/CONTINUOUS_INTELLIGENCE.md)
- [Technology discovery](docs/TECHNOLOGY_DISCOVERY.md)

Contributions: see [CONTRIBUTING](CONTRIBUTING.md); security reports: [SECURITY](SECURITY.md).

Public code does not imply unrestricted redistribution of provider data. Keep private portfolios, credentials, restricted content, and local database files outside Git. V4Invest supports research and informed decisions, not brokerage order execution.

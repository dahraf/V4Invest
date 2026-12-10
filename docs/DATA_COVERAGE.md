# Data coverage plan: what a full stock dossier needs and where it can come from

Goal: every searched instrument shows the most complete, verifiable picture. Each row lists candidate
sources (registry IDs in `config/sources.json`) and code candidates. **Nothing here is admitted**:
each source still needs the rights/terms review and a live probe from an Iranian network path
(foreign runners are blocked, see [SOURCE_QUALIFICATION](SOURCE_QUALIFICATION.md)).

| Dossier field | Contract in code | Primary candidate | Fallback / cross-check | Code candidates (audit before use) |
|---|---|---|---|---|
| Identity: symbol, name, ISIN, market, sector, type | `catalog.py` | `tsetmc` instrument list | `codal` company list, `fipiran` | [5j9/tsetmc](https://github.com/5j9/tsetmc), [mahs4d/tsetmc-api](https://github.com/mahs4d/tsetmc-api), [shahradelahi/tsetmc-client](https://github.com/shahradelahi/tsetmc-client) |
| Daily OHLC, value, volume, trade count | `prices.py` | `tsetmc` | `brsapi` (third-party API), broker public data (`emofid`) | [pytse-client](https://github.com/Glyphack/pytse-client), [finpy-tse](https://github.com/ARahimiQuant/finpy-tse), [algotik_tse](https://github.com/mohsenalipour/algotik_tse), [tse-client (npm)](https://www.npmjs.org/package/tse-client) |
| Individual/institutional flows (حقیقی/حقوقی) | `flows.py` | `tsetmc_client_types` | `brsapi` | same TSETMC libraries |
| Corporate actions: dividends, capital increases | `corporate_actions.py` | `codal` (AGM decisions, capital-increase notices) | `tsetmc` adjusted series (compare only), `fipiran` | [codalpy](https://context7.com/yghaderi/codalpy/llms.txt?tokens=10000), [codal-tsetmc](https://pypi.org/project/codal-tsetmc/) |
| Financial statements: revenue, profit, EPS, equity, cash flow | `fundamentals.py` | `codal` (interim and annual, audited flag) | `fipiran`, `rahavard`, `fundai` (paid, not authorized) | [codal_scraper](https://github.com/netecoder/codal_scraper), [codal-mcp](https://github.com/sepehr071/codal-mcp), [5j9/fipiran](https://github.com/5j9/fipiran) |
| Monthly sales (گزارش فعالیت ماهانه) | `fundamentals.py` (`period_months=1`) | `codal_monthly_activity` | `rahavard` | codal libraries above |
| Market calendar: holidays, closures | `market_calendar.py` | `tse` / `seo` official notices | `ifb` | none needed |
| FX and gold (sector drivers, exporters) | not yet | `cbi` (official), `tgju` | `nobitex` (USDT/IRT), `alanchand`, `bonbast` | [tgju_api](https://github.com/amirh0ss3in/tgju_api) |
| Commodities (steel, copper, petrochemicals) | not yet | `ime` (Iran Mercantile Exchange) | `worldbank_commodities`, `fred` | none yet |
| News and disclosures timeline | not yet | `codal` filings, `sena` (SEO news) | `boursepress`, `eghtesadonline`, other registry news sites | [iran-mcp](https://github.com/sepehr071/iran-mcp) catalog |

Discovery catalog for further APIs: [APIs made in Iran](https://github.com/Hameds/APIs-made-in-Iran).

## Admission order (most value per review effort)

1. `tsetmc` (identity, prices, flows): one source fills three dossier sections.
2. `codal` (statements, monthly sales, corporate actions): unlocks valuation and quality scores.
3. `tse`/`seo` holiday notices: makes freshness trading-day exact.
4. `cbi`/`tgju` and `ime`: macro and commodity context for sector views.

For each: pin one library version (or write a thin adapter on the documented endpoint), record terms,
run one bounded probe from the chosen Iranian path, store a public-safe schema fingerprint and a
synthetic fixture, then set `enabled` and `access_terms_verified` in the registry.

**Live (2026-12-10):** prices, flows (by volume) and market-reported figures come from `brsapi`; see [LIVE_DATA](LIVE_DATA.md).

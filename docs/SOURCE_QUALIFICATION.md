# Phase 1 — Source qualification, 2026-11-24

Status: documentation review only; no live adapter execution, package installation, source permission, or production certification.

## Evidence and shortlist

| Candidate | Documented coverage | Code license evidence | Role |
|---|---|---|---|
| [yfinance-ir](https://github.com/Fazel94/yfinance-ir) | TSETMC, Codal, TGJU, CPI; replayed offline fixtures documented | MIT per README | P0 Python integration candidate |
| [finpy-tse](https://github.com/ARahimiQuant/finpy-tse) | Historical/real-time TSE data | BSD-3-Clause per repository | P0 independent historical cross-check |
| [iran-bourse-mcp](https://github.com/msmahdinejad/iran-bourse-mcp) | Quotes, history, instruments, filings, market and commodity coverage | Pending direct license audit | P0 read-only research interface/reference |
| [codal-mcp](https://github.com/sepehr071/codal-mcp) | Filing search, statements, monthly activity, meeting decisions | Pending direct license audit | P0 disclosure parser candidate |
| [pytse-client](https://github.com/Glyphack/pytse-client) | Historical and intraday prices | Pending compatibility review | P1 comparison candidate |
| [iran-mcp](https://github.com/sepehr071/iran-mcp) | Catalog of Iranian data interfaces, including finance, laws and economic news | Review each component separately | P1 discovery catalog, not a bulk install |
| [iran-brokers-mcp](https://github.com/sepehr071/iran-brokers-mcp) | Public research/market endpoints of Mofid and Agah | Pending | P1 corroboration, never authenticated brokerage access |
| [tehran-market-data](https://github.com/Amir-Shokat/tehran-market-data) | Fund panel, NAV, ownership and price history | Pending | P1 fund and ownership candidate |
| [tse-market-data](https://github.com/BabakEslami/tse-market-data) | Community endpoint reference | Pending | Diagnostic reference only |
| [FundAI developer API](https://fundai.ir/developers) | Financial statements, market, sales, commodities | Read 2026-12-23: personal and internal use only, showing the data to others is not allowed; 100 free credits, then paid | Not usable for the public site |

Evidence: upstream public documentation, not an independent code or supply-chain audit. The yfinance-ir README documents offline tests and a separate live suite requiring Iranian network access. The iran-bourse-mcp [source guide](https://github.com/msmahdinejad/iran-bourse-mcp/blob/main/docs/DATA_SOURCES.md) distinguishes instrument IDs and data surfaces. Some tools use the same upstream endpoints; agreement across wrappers is not independent confirmation of underlying data. A [news report](https://www.tasnimnews.ir/fa/news/1404/10/06/3481080) describes a newer TSETMC REST service; obtain official access conditions directly before choosing between licensed service and community endpoint wrappers. No inference of API or redistribution permission from public accessibility or code license.

## Codal statements from the owner's devices (2026-12-23)

Codal answers only Iranian addresses, so Farhad chose to collect on their own devices in Iran (`tools/codal/`: Windows,
macOS, Android), not on a paid server. The collector reads public letters one at a time, 3 seconds apart, and stops after
about 8 minutes; the next run continues with the largest companies still missing. It is not made faster on purpose: the
upstream projects document that bursts bring a security code and a block of up to an hour. It waits when that happens and
never answers the code.
After a block it stays quiet for 30 minutes. Each zip carries `log.txt`: time, duration, size and
outcome of every request, so the pace can be judged from what Codal answered. Nothing about the device is in it.

The live test is off until someone at the device turns it on, and ends after two hours or with the stop button. Batches of
Codal addresses are then written into the Worker's KV by hand (`live/<session>/job/<n>`), and the device fetches them and
returns what Codal answered. It refuses every address outside Codal, runs at most three requests side by side, and ends a
batch at the first refusal.

What it showed on 2026-12-24 and the earlier runs' times: search answers HTTP 429 and reports show a security code "because
many reports were viewed", both together. That came after 15 to 42 pages in most runs, but one run read 1,222 pages in 108
minutes without it, and a batch at 4.5 seconds met it after 31 pages. So the pace is not what decides, and the cause is not
known; the address may be shared with other people. Codal was still shut after 15 minutes and open after 30. What
saves time is asking for less: with the newest letter known from BrsApi, a company takes three pages and no search.

Columns are read by the order Codal's form fixes, not by the dates above them, which companies often mistype. On
2026-12-24, net income over today's shares was within 3 % of the exchange's EPS for 712 of 781 companies; the rest are
mostly reports newer than the exchange's figure.

A run asks the Worker (`ops/cloudflare/collect-trigger.js`) for the list of due letters, `data/codal-work.json` of the site,
and sends its zip there with the owner's upload code. The Worker keeps the zip for two days and starts
`codal-import.yml`, which keeps only the figures and a link to each letter (`v4invest.codal_facts`), commits them to the
`data` branch and publishes the site. The code is only in the owner's own copies: never in this repository or in CI files.
Without the Worker, `python -m v4invest.codal_facts import` takes a `codal-data.zip` by hand.

Parser adapted from iran-bourse-mcp (MIT, `tools/codal/NOTICE.txt`). Codal's own terms page could not be read from here, so
the registry entry stays unreviewed.

## Qualification matrix

Use a fixed public test universe (e.g. فملی، فولاد، وبملت، شپنا, one ETF, one rights instrument if currently listed). Include inactive/renamed tickers in historical coverage tests. No private holdings or user account data.

1. Pin exact upstream commit/version; inspect LICENSE and dependencies, execution paths, network destinations, telemetry, write actions, auth and update behavior. Reject unexpected side effects. No automatic installation of the whole catalog.
2. Record source terms, allowed acquisition/storage/AI use/redistribution, cost, rate limits and review date. Disabled until permissions and security checks pass; do not bypass CAPTCHA or access controls.
3. Run offline fixture tests first. If authorized, use bounded read-only live probes (one request per endpoint initially) from the intended environment; record UTC time, environment, HTTP status, latency, schema fingerprint, row count and failure state. No repeated traffic to a blocked endpoint.
4. Reconcile stable instrument IDs, market, units, trading dates, last and closing prices, and corporate actions against original exchange records. Compare adjusted and unadjusted returns explicitly. Verify multiple filing revisions, periods, currency/unit and consolidated vs standalone scopes against originals. Reject empty, HTML, stale and inconsistent responses.
5. Choose one primary and one fallback per capability based on demonstrated completeness, correctness, reliability, maintenance and resource cost. Use independent upstream sources when possible; distinguish wrapper fallback from upstream fallback.
6. Preserve public-safe evidence summaries and synthetic fixtures in Git; keep actual restricted response bodies and logs outside Git. Never mark an adapter enabled just because its README claims coverage.

## First vertical slice

Source review -> qualified instrument master -> daily prices -> filing discovery -> Persian symbol search -> one company evidence view. Keep SQLite and offline unit tests initially. Build deterministic normalization, provenance, stale/failure states and idempotency. Do not add a model provider, full MCP catalog, vector database, UI framework, paid infrastructure or live scheduling before requirements and qualification justify them.

## Research expansion

Discover FIPIRAN, IFB, IME, CBI, industry news and official issuer feeds. Qualify research/social sources individually; public profile URLs, dated claims and permitted citations only. Automated ingestion of Instagram/Telegram and video transcription remain disabled pending verified platform and content rights. Track claim outcomes against predeclared total-return benchmarks with point-in-time data.

## Reachability evidence

2026-12-10, GitHub-hosted runner (public IP in the US), one request per landing page, status only: `www.tsetmc.com` and `cdn.tsetmc.com` answered HTTP 403; `codal.ir`, `search.codal.ir`, `www.tse.ir` and `www.ifb.ir` timed out. Foreign cloud runners therefore cannot be the collection environment; live probes need an environment with an Iranian network path, chosen by the owner. Re-run with the `Source reachability` workflow (manual dispatch).

## Status

No source admitted. No adapter certified. No code dependency adopted. No live probe results. License selection, upstream terms, runtime reachability, security and data redistribution remain open.

## The market's past (2026-12-31)

BrsApi's free plan fills price history at 18 instruments a day, so only 139 of 798 shares have enough of it. `tools/codal/history.py`
reads the past once from TSETMC's public site on the same computer in Iran: raw daily prices, individual and institutional trades since
2016, price adjustments, capital changes, and 61 indices. It asks for one page at a time, about two seconds apart, and waits half an hour when
refused. The service is unofficial and has no published terms we could read, so it is a one-time read, not a daily source, and showing it on a
paid site needs permission first. Uploads go through the same Worker; `codal-import.yml` recognises them and keeps them on the `history`
branch (`v4invest/history.py`). The site does not use them yet. Not yet tried against the real site: the tests use a local stand-in with
the field names of recorded answers.

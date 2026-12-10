# Web demo (local, read-only)

A Persian, right-to-left web page over the search, dossier and V4Score engine. Standard library only
(`http.server`), no framework, no build step, no hosting cost.

```sh
python -m v4invest.demo_data --db data/demo.sqlite3      # 18 fictional instruments, regenerated each run
python -m v4invest.web --db data/demo.sqlite3              # → http://127.0.0.1:8080/
```

With a real database: `python -m v4invest.web --db data/research.sqlite3 --price-source tsetmc --action-source codal`.

- **Market view (home):** totals (market cap, traded value, advancers/decliners, buy/sell candidates), top gainers,
  losers and most traded, a sector heat map sized by market cap and coloured by the day's change, and a table of all
  instruments ranked by market cap with price, 1-day / 1-week / 1-month change, market cap, traded value, P/E, V4Score
  stance and a 30-day sparkline. Columns sort on click; filters for sector, watchlist (stored in the browser) and
  stance. Rows open the stock dossier (`#/s/<symbol>`), and the browser back button returns to the market.
- **Search box** with live suggestions, arrow-key navigation, typo and wrong-keyboard tolerance; `?q=` links are shareable.
- **Dossier:** stance badge, composite score, data confidence, last price, 120-day price line, six dimension bars,
  strengths and weaknesses, trailing fundamentals, individual money flow, every metric with its score, and the
  list of missing data. Investment style (balanced / value / momentum) re-scores in place.
- Light and dark (system setting or toggle), phone and desktop layouts, keyboard focus, reduced motion.

Safety: the database is opened read-only per request, the server binds to `127.0.0.1` by default, queries are
length-limited and not logged, all server text is inserted with `textContent`, and a strict Content Security
Policy allows only same-origin scripts and styles. A demo banner is shown whenever the price source is `demo`.

## Static site on GitHub Pages

`python -m v4invest.static_site --db data/demo.sqlite3 --out dist` exports the same UI with precomputed JSON
(market per profile, a dossier per instrument and profile, a search index); search runs in the browser with the
same Persian normalization, typo and keyboard-layout handling. The `Pages` workflow rebuilds the fictional demo and
deploys it on every push to `main` that touches `v4invest/` or `web/`. Pages must be enabled once in
**Settings → Pages → Source: GitHub Actions**. Only publish databases whose contents may be redistributed.

Not a production site: no accounts, TLS, rate limiting or caching. Publishing it needs the owner's decision on
hosting (see the reachability notes in `SOURCE_QUALIFICATION.md`).

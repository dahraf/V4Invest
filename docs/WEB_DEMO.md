# Web demo (local, read-only)

A Persian, right-to-left web page over the search, dossier and V4Score engine. Standard library only
(`http.server`), no framework, no build step, no hosting cost.

```sh
python -m v4invest.demo_data --db data/demo.sqlite3      # 18 fictional instruments, regenerated each run
python -m v4invest.web --db data/demo.sqlite3              # → http://127.0.0.1:8080/
```

With a real database: `python -m v4invest.web --db data/research.sqlite3 --price-source tsetmc --action-source codal`.

- **Market (home):** the index's move, breadth, headline figures, and a market map: every tile is a share, sized by market
  value or traded value, grouped by sector and coloured by the day, week or month. Below it: movers (including
  individual money in and out), the highest complete scores and the newest Codal announcements.
- **Search** opens from the header, the phone's bottom bar, `/` or Ctrl+K: recent symbols, the watchlist and the most traded
  before typing; then symbols and sectors, with type chips, arrow keys, typo and wrong-keyboard tolerance. `?q=` links work.
- **Screener (`#/screen`):** ready-made views (complete score, cheaper than its sector, individual inflow, near the year's
  low, at the price limit and so on), type, sector, P/E and size filters. Filters are in the URL. A sortable table on wide
  screens, cards on phones.
- **Dossier (`#/s/<symbol>`):** price, line or candle chart with dates and touch values, 52-week range, the score with
  its six dimensions and three viewpoints, key figures, money flow, Codal, options, physical sales, sector peers and holders.
  Empty rows are left out. A preliminary score is labelled so and has no direction.
- **Watchlists (`#/watch`):** several named lists. They stay in the browser (`v4i-lists`); all access goes through the
  `lists` object in `app.js`, the one place to change when accounts exist. There is no sign-up yet.
- **Also:** compare up to four symbols, commodities and world prices, Codal feed, the model's track record, about the data.
- Six bars stand for the six dimensions wherever a score appears; an empty slot means no data.
- Toman or rial, Latin digits, Jalali dates, light and dark, phone and desktop, keyboard focus, reduced motion.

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

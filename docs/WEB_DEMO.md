# Web demo (local, read-only)

A Persian, right-to-left web page over the search, dossier and V4Score engine. Standard library only
(`http.server`), no framework, no build step, no hosting cost.

```sh
python -m v4invest.demo_data --db data/demo.sqlite3      # fictional instruments, regenerated each run
python -m v4invest.web --db data/demo.sqlite3              # → http://127.0.0.1:8080/
```

With a real database: `python -m v4invest.web --db data/research.sqlite3 --price-source tsetmc --action-source codal`.

- **Search box** with live suggestions, arrow-key navigation, typo and wrong-keyboard tolerance; `?q=` links are shareable.
- **Dossier:** stance badge, composite score, data confidence, last price, 120-day price line, six dimension bars,
  strengths and weaknesses, trailing fundamentals, individual money flow, every metric with its score, and the
  list of missing data. Investment style (balanced / value / momentum) re-scores in place.
- Light and dark (system setting or toggle), phone and desktop layouts, keyboard focus, reduced motion.

Safety: the database is opened read-only per request, the server binds to `127.0.0.1` by default, queries are
length-limited and not logged, all server text is inserted with `textContent`, and a strict Content Security
Policy allows only same-origin scripts and styles. A demo banner is shown whenever the price source is `demo`.

Not a production site: no accounts, TLS, rate limiting or caching. Publishing it needs the owner's decision on
hosting (see the reachability notes in `SOURCE_QUALIFICATION.md`).

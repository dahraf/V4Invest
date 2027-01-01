# The new front

React and TypeScript. It reads the same JSON as the current site in `web/` and will replace it when every page exists here; until then
it is not deployed. Done: home, symbol page, search, watchlist (kept in the browser).

    python -m v4invest.static_site ...   # or scripts/build_site.sh, writes dist/data
    cd site && npm ci && npm run build
    VITE_PREVIEW=1 npx vite build        # relative paths and packed dossiers, for a shareable preview

Colour has one meaning each: blue is what can be pressed or chosen, and the V4 score; green and red are the direction of price and money,
always with a sign; saffron is gold and cautions; turquoise is the market line. Every section asks a question, its headline is the answer.

Rules learnt from the review of 2026-12-31: a sentence never contradicts the chart beside it (`verdict`, `thin`); a minus is never dropped; a
loss hangs below the line; a gap to real worth is not coloured as good or bad; funds have their own page parts; the map has one tab stop, and on
a phone the first tap shows the share and the second opens it.
A shortened list always says how many there are and opens in place (`More`). The page guide measures positions itself, because an
IntersectionObserver ignores its margins inside another site's frame, where the preview is shown.
Design criteria and tokens: [DESIGN.md](DESIGN.md).

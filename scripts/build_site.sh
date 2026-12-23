#!/usr/bin/env bash
# Build the static site into dist/: live data when the `data` branch holds collected days,
# otherwise the fictional demo. Used by the Pages workflow.
set -euo pipefail
if [ ! -d store ] && git ls-remote --exit-code --heads origin data > /dev/null 2>&1; then
  git fetch --depth=1 origin data
  git worktree add --detach store FETCH_HEAD
fi
if compgen -G 'store/brsapi/*.json.gz' > /dev/null; then
  python -m v4invest.brsapi build --store store/brsapi --db data/live.sqlite3
  python -m v4invest.codal_facts load --db data/live.sqlite3 --store store/codal
  python -m v4invest.static_site --db data/live.sqlite3 --out dist --price-source brsapi --store store/brsapi
else
  echo 'No collected days yet; publishing the demo.'
  python -m v4invest.demo_data --db data/demo.sqlite3
  python -m v4invest.static_site --db data/demo.sqlite3 --out dist
fi

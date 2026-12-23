"""Free-market dollar, gold and coin prices from priceto.day, one short read per collection.

priceto.day (github.com/margani/pricedb, MIT) publishes tgju.org prices as an open API without a
key. The dollar is what turns a rial price of gold into a world-price comparison, so without it no
bubble or implied dollar can be shown. Prices are rial, except the ounce series (US dollar).

File on the data branch: priceto/history.json.gz, {"series": {name: [[day, close], ...]}}.

    python -m v4invest.freemarket collect --store store/priceto
"""
import argparse
import gzip
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from .brsapi import _read
from .prices import MARKET_TZ
from .sources import NoRedirect, require_admitted

SOURCE_ID = 'priceto'
BASE = 'https://api.priceto.day/v1/history/'
SERIES = {'usd': 'irr/usd', 'gold_18k': 'irr/gold-18k', 'coin_emami': 'irr/coin-emami',
          'xau': 'usd/gold-ounce', 'xag': 'usd/silver-ounce'}
FIRST_DAYS, REFRESH_DAYS, KEEP = 400, 10, 400
MAX_BYTES = 2 * 1024 * 1024


def _get(path: str, since: date):
    request = Request(f'{BASE}{path}?from={since.isoformat()}',
                      headers={'Accept': 'application/json', 'User-Agent': 'V4Invest/0.1 (research; read-only)'})
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        return json.loads(response.read(MAX_BYTES))


def rows(payload) -> list[list]:
    """[Tehran day, price] pairs of a history response; bad rows are left out."""
    out = {}
    for r in payload.get('result') or [] if isinstance(payload, dict) else []:
        try:
            moment, price = datetime.fromisoformat(r['time'].replace('Z', '+00:00')), float(r['price'])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if price > 0:
            out[moment.astimezone(MARKET_TZ).date().isoformat()] = price
    return [[d, p] for d, p in sorted(out.items())]


def collect(store: Path, *, now: datetime | None = None, sleep=time.sleep) -> dict:
    require_admitted(SOURCE_ID)
    now = now or datetime.now(timezone.utc)
    path = store / 'history.json.gz'
    series = _read(path)['series'] if path.exists() else {}
    done = {'updated': [], 'stopped': None}
    for name, route in SERIES.items():
        known = dict(series.get(name) or [])
        since = now.date() - timedelta(days=REFRESH_DAYS if known else FIRST_DAYS)
        try:
            fresh = dict(rows(_get(route, since)))
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            done['stopped'] = f'{name}: {type(exc).__name__}'
            break
        if fresh:
            series[name] = [[d, p] for d, p in sorted((known | fresh).items())][-KEEP:]
            done['updated'].append(name)
        sleep(1)
    if done['updated']:
        store.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        with gzip.open(tmp, 'wt', encoding='utf-8') as handle:
            json.dump({'source_id': SOURCE_ID, 'updated_at': now.isoformat(), 'series': series}, handle,
                      separators=(',', ':'))
        tmp.replace(path)
    return done


def load(store: Path) -> dict[str, list[list]]:
    path = store / 'history.json.gz'
    return _read(path)['series'] if path.exists() else {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['collect'])
    parser.add_argument('--store', type=Path, required=True)
    args = parser.parse_args()
    print(f'free market: {collect(args.store)}')


if __name__ == '__main__':
    main()

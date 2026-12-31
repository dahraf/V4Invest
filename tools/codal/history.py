"""Reads the past of the Iranian market once from TSETMC, on a device with an Iranian connection.

The daily collection knows only the days since it began. This reads, for every share and every fund whose price
moves, all daily prices, the buying and selling of individuals and institutions since 2016, the price adjustments
and the changes of capital, and the past of the indices. One request at a time, a pause between them; when the
site refuses or answers with something else, it waits. What is read stays on the device and goes to the
project in parts. It uses the page, the pauses and the sending of collector.py.

    python history.py            # opens the page with the start button
    python history.py --plain    # in the terminal, nothing sent
"""
import argparse
import json
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collector as kit

SITE = 'https://cdn.tsetmc.com'
GAP = 2.0
FLOWS_SINCE = 20160320  # 1 Farvardin 1395
HEADERS = {'User-Agent': 'V4Invest-history/1 (research; read-only)', 'Accept': 'application/json', 'Accept-Encoding': 'gzip'}
# what is kept of each answer, in this order; the first is the day
PRICES = ('dEven', 'priceFirst', 'priceMax', 'priceMin', 'pClosing', 'pDrCotVal', 'priceYesterday', 'qTotTran5J', 'qTotCap', 'zTotTran')
FLOWS = ('recDate', 'buy_I_Volume', 'buy_N_Volume', 'sell_I_Volume', 'buy_I_Value', 'sell_I_Value', 'buy_I_Count', 'buy_N_Count',
         'sell_I_Count', 'sell_N_Count')
SERVICES = {  # name -> (address, list inside the answer, fields)
    'prices': ('/api/ClosingPrice/GetClosingPriceDailyList/{}/0', 'closingPriceDaily', PRICES),
    'flows': ('/api/ClientType/GetClientTypeHistory/{}', 'clientType', FLOWS),
    'adjust': ('/api/ClosingPrice/GetPriceAdjustList/{}', 'priceAdjust', ('dEven', 'pClosing', 'pClosingNotAdjusted')),
    'capital': ('/api/Instrument/GetInstrumentShareChange/{}', 'instrumentShareChange', ('dEven', 'numberOfShareNew', 'numberOfShareOld')),
}
INDEX = {'index': ('/api/Index/GetIndexB2History/{}', 'indexB2', ('dEven', 'xNivInuClMresIbs', 'xNivInuPbMresIbs', 'xNivInuPhMresIbs'))}


class Exchange(kit.Codal):
    def __init__(self, site=SITE, gap=GAP):
        super().__init__(search=site, site=site, gap=gap)
        self.headers = HEADERS

    def rows(self, address: str, name: str, fields: tuple) -> list[list]:
        text = self._get(self.site + address)
        try:
            found = json.loads(text)[name] or []
        except (ValueError, KeyError, TypeError):
            raise self.refused(text) from None  # a page instead of data: the site wants a pause
        # a renamed field must stop here, not become an empty history
        return sorted([x if x % 1 else int(x) for x in (float(row[f] or 0) for f in fields)] for row in found)


def instrument(site: Exchange, item: dict) -> dict:
    code = item['id'].removeprefix('tse:')
    record = {'id': item['id'], 'symbol': item['symbol'], 'statements': []}
    for name, (address, inside, fields) in (INDEX if item.get('index') else SERVICES).items():
        rows = site.rows(address.format(code), inside, fields)
        record[name] = [r for r in rows if r[0] >= FLOWS_SINCE] if name == 'flows' else rows
    record['statements'] = record.get('prices') or record.get('index') or []  # what the page counts as found
    return record


class History(kit.Job):
    prefix = 'hist-'

    def __init__(self, *args, **more):
        super().__init__(*args, minutes=0, send_every=20, **more)

    def items(self) -> list[dict]:
        return self.bundled

    def fetch(self, item: dict) -> dict:
        if self.state['failed'] >= 5 and not self.state['done']:
            self.stop()  # the site's answers have changed: asking a thousand more times would not help
        return instrument(self.codal, item)

    def due(self, items: list[dict]) -> list[dict]:
        return [i for i in items if not self.path(i).exists()]

    def run(self, all_of_it: bool = True) -> None:
        super().run(True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--plain', action='store_true')
    args = parser.parse_args()
    sync = None if args.plain else kit.Sync(kit.SYNC, HERE / 'code.txt')
    job = History(Exchange(), sync, HERE / 'data', kit.bundled(HERE / 'symbols.json'))
    if args.plain:
        job.run()
        return
    address = kit.serve(job)
    print('Page:', address)
    print('Keep this window open while it works.')
    webbrowser.open(address)
    threading.Event().wait()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass

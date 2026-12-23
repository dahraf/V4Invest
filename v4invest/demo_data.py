"""Build a demo database of FICTIONAL instruments so the web UI can be tried offline.

Every name, price, statement and flow here is generated; none of it describes a real company.
    python -m v4invest.demo_data --db data/demo.sqlite3
"""
import argparse
import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .catalog import import_catalog
from .dossier import initialize_all
from .flows import import_flows
from .fundamentals import import_facts
from .prices import import_prices

URL = 'https://example.org/v4invest-demo'
# symbol, name, sector, drift per day, wave, daily value (rial), eps, equity (IRR million), dps, buyer bias
COMPANIES = [
    ('آهن‌نما', 'فولاد نمونه شرق', 'فلزات اساسی', 0.0022, 0.02, 8e10, 1400, 90000, 600, 1.3),
    ('مسنما', 'مس نمونه کویر', 'فلزات اساسی', 0.0012, 0.03, 5e10, 900, 70000, 400, 1.1),
    ('بانکا', 'بانک نمونه آینده', 'بانک‌ها', -0.0006, 0.02, 4e10, 120, 50000, 0, 0.9),
    ('پالانما', 'پالایش نمونه جنوب', 'فرآورده‌های نفتی', 0.0016, 0.025, 6e10, 2100, 120000, 1500, 1.2),
    ('دارونما', 'داروسازی نمونه البرز', 'مواد دارویی', 0.0009, 0.015, 1.5e10, 650, 30000, 300, 1.05),
    ('خودرونما', 'خودروسازی نمونه پارس', 'خودرو', -0.0025, 0.05, 3e10, -150, 20000, 0, 0.75),
    ('سیمانا', 'سیمان نمونه زاگرس', 'سیمان', 0.0004, 0.02, 7e9, 500, 15000, 350, 1.0),
    ('شیمیا', 'پتروشیمی نمونه خلیج', 'شیمیایی', 0.0018, 0.02, 9e10, 1800, 150000, 1100, 1.25),
    ('کم‌نما', 'صنایع نمونه کم‌معامله', 'ماشین‌آلات', 0.0, 0.04, 4e8, 200, 5000, 0, 1.0),
    ('بیمانا', 'بیمه نمونه ایرانیان', 'بیمه', 0.0007, 0.02, 1.2e10, 300, 25000, 150, 1.05),
    ('کاشینا', 'کاشی نمونه یزد', 'کاشی و سرامیک', -0.0011, 0.03, 3e9, 250, 8000, 100, 0.9),
    ('غذانما', 'صنایع غذایی نمونه', 'غذایی', 0.0014, 0.015, 6e9, 700, 12000, 450, 1.15),
    ('مخابرا', 'مخابرات نمونه', 'ارتباطات', 0.0003, 0.01, 2.5e10, 400, 60000, 300, 1.0),
    ('معدنا', 'معدن نمونه سنگان', 'کانه‌های فلزی', 0.0019, 0.035, 3.5e10, 1100, 45000, 500, 1.2),
    ('قندنما', 'قند نمونه خراسان', 'قند و شکر', -0.0004, 0.025, 2e9, 150, 6000, 0, 0.95),
    ('برقا', 'نیروگاه نمونه', 'برق', 0.0008, 0.02, 9e9, 350, 40000, 200, 1.0),
    ('لاستیکا', 'لاستیک نمونه البرز', 'لاستیک', -0.0018, 0.04, 4e9, -60, 7000, 0, 0.8),
    ('حملا', 'حمل‌ونقل نمونه دریا', 'حمل‌ونقل', 0.0011, 0.03, 1e10, 600, 18000, 250, 1.1),
]


def trading_days(n: int, end: date) -> list[date]:
    days, day = [], end
    while len(days) < n:
        if day.weekday() not in (3, 4):
            days.append(day)
        day -= timedelta(days=1)
    return list(reversed(days))


def build(db: sqlite3.Connection, today: date) -> str:
    initialize_all(db)
    observed = datetime.combine(today, datetime.min.time(), timezone(timedelta(hours=3, minutes=30))) + timedelta(hours=17)
    stamp = observed.isoformat()
    days = trading_days(260, today if today.weekday() not in (3, 4) else today - timedelta(days=(today.weekday() - 2)))
    catalog, prices, facts, flows = [], [], [], []
    for n, (symbol, name, sector, drift, wave, value, eps, equity, dps, bias) in enumerate(COMPANIES):
        iid = f'demo{n + 1}'
        catalog.append({'instrument_id': iid, 'symbol': symbol, 'name': name, 'sector': sector,
                        'instrument_type': 'stock', 'market': 'demo', 'aliases': [name.split()[0]]})
        base = 4000 + 1500 * n
        for i, d in enumerate(days):
            close = round(base * math.exp(drift * i + wave * math.sin(i / (6 + n)) + 0.01 * math.sin(i * 1.3 + n)))
            high, low = round(close * 1.02), round(close * 0.98)
            prices.append({'instrument_id': iid, 'trade_date': d.isoformat(), 'currency': 'IRR',
                           'adjustment': 'unadjusted', 'open': str(round(close * 0.995)), 'high': str(high),
                           'low': str(low), 'close': str(close), 'last': str(close),
                           'value': str(int(value * (1 + 0.3 * math.sin(i / 5)))), 'volume': str(int(value / close))})
        common = {'instrument_id': iid, 'period_end': (today - timedelta(days=265)).isoformat(), 'period_months': 12,
                  'scope': 'consolidated', 'audited': True, 'currency': 'IRR',
                  'published_at': (observed - timedelta(days=200)).isoformat()}
        shares = 2_000_000_000 * (1 + n % 7)
        net = eps * shares // 1_000_000
        facts += [dict(common, metric='eps', value=str(eps), unit='IRR'),
                  dict(common, metric='net_income', value=str(net), unit='IRR_million'),
                  dict(common, metric='revenue', value=str(abs(net) * (4 + n % 5) + 1000), unit='IRR_million'),
                  dict(common, metric='operating_cash_flow', value=str(int(net * 1.1)), unit='IRR_million'),
                  dict(common, metric='total_equity', value=str(abs(net) * (3 + n % 4) + equity), unit='IRR_million'),
                  dict(common, metric='shares_outstanding', value=str(shares), unit='shares', currency=None)]
        if dps:
            facts.append(dict(common, metric='dps', value=str(dps), unit='IRR'))
        for i, d in enumerate(days[-30:]):
            buyers, sellers = 400, round(400 * bias)
            flows.append({'instrument_id': iid, 'trade_date': d.isoformat(), 'currency': 'IRR',
                          'individual_buy_value': str(int(value * 0.6 * (0.9 + 0.2 * (bias > 1)))),
                          'individual_sell_value': str(int(value * 0.6 * (0.9 + 0.2 * (bias < 1)))),
                          'individual_buy_count': buyers, 'individual_sell_count': sellers})
    import_catalog(db, 'demo', URL, stamp, catalog)
    import_prices(db, 'demo', URL, stamp, prices)
    import_facts(db, 'demo', URL, stamp, facts)
    import_flows(db, 'demo', URL, stamp, flows)
    return stamp


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=Path('data/demo.sqlite3'))
    args = parser.parse_args()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    if args.db.exists():
        args.db.unlink()
    with sqlite3.connect(args.db) as db:
        # Observed at 17:00 Tehran: before that hour use yesterday, or every row would lie in the future.
        day = (datetime.now(timezone.utc) - timedelta(hours=13, minutes=30)).date()
        print('Demo data observed at', build(db, day), '→', args.db)


if __name__ == '__main__':
    main()

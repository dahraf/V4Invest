"""Builds the collector for each device: Windows (with the official Python inside), macOS, and the sources of
the Android app.

    python tools/codal/build_kit.py --market dist/data/market-balanced.json --out build/

Windows needs nothing installed: the kit carries python.exe from the `python` package the Python project
publishes on nuget.org, checked against its catalogue hash. macOS uses its own python3. `--code` puts
the owner's upload code into the desktop kits; never publish such a kit.
"""
import argparse
import base64
import hashlib
import io
import json
import shutil
import zipfile
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
VERSION = '3.13.5'
FEED = 'https://api.nuget.org/v3-flatcontainer/python'
SKIP = ('tools/lib/test/', 'tools/lib/ensurepip/', 'tools/lib/idlelib/', 'tools/lib/tkinter/', 'tools/lib/site-packages/',
        'tools/lib/turtledemo/', 'tools/lib/pydoc_data/', 'tools/include/', 'tools/libs/', 'tools/scripts/', 'tools/lib/lib2to3/')
WINDOWS = '@echo off\r\ncd /d "%~dp0"\r\npython\\python.exe -X utf8 collector.py %*\r\npause\r\n'
UNIX = '''#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! python3 -c 1 2>/dev/null; then
  echo "Python 3 روی این مک نیست. پنجره‌ای برای نصب باز می‌شود. Install را بزن و بعد از پایان نصب، دوباره همین کار را بکن."
  xcode-select --install 2>/dev/null
  exit 1
fi
exec python3 -X utf8 collector.py "$@"
'''
README = '''جمع‌آوری صورت‌های مالی از کدال برای V4 Invest

۱. فایل zip را کامل در یک پوشه باز کن (Extract All).
۲. VPN را خاموش کن.
۳. ویندوز: روی start.bat دو بار بزن. مک: در Terminal بنویس sh، یک فاصله بگذار، فایل start.command را بکش داخل پنجره و Enter بزن.
۴. صفحه‌ای باز می‌شود. «شروع» را بزن. پنجرهٔ سیاه را نبند.

هر بار حدود ۸ دقیقه کار می‌کند و نتیجه را خودش به سایت می‌فرستد. بار بعد از همان‌جا ادامه می‌دهد.
«همه را پشت سر هم بخوان» تا آخر فهرست می‌رود. دستگاه باید روشن بماند.

برنامه فقط گزارش‌های عمومی کدال را می‌خواند. همراه آن‌ها گزارش کار خودش را هم می‌فرستد: ساعت، سرعت و خطای هر درخواست به کدال.
به فایل‌های دیگر این دستگاه دست نمی‌زند.

«آزمایش زنده» خاموش است تا خودت روشنش کنی. وقتی روشن است، سازندهٔ برنامه می‌تواند از راه دور فقط از سایت کدال صفحه بخواهد.
به فایل‌ها، صفحه و برنامه‌های دیگر دسترسی ندارد. با زدن توقف، بستن پنجره یا بعد از دو ساعت خاموش می‌شود.

این پوشه کد ارسال به سایت را دارد. آن را پخش نکن.
'''


def symbols(market: Path) -> list[dict]:
    """Shares only, the most traded first, so a part of the run is already useful."""
    rows = [r for r in json.loads(market.read_text(encoding='utf-8'))['rows'] if r['instrument_type'] == 'stock']
    rows.sort(key=lambda r: -float(r.get('market_cap') or 0))
    return [{'id': r['instrument_id'], 'symbol': r['symbol'], **({'annual': True} if 'بانک' in (r.get('sector') or '') else {})} for r in rows]


def windows_python() -> list[tuple[str, bytes]]:
    package = urlopen(f'{FEED}/{VERSION}/python.{VERSION}.nupkg', timeout=120).read()
    entry = json.loads(urlopen(f'https://api.nuget.org/v3/registration5-semver1/python/{VERSION}.json', timeout=60).read())
    catalog = json.loads(urlopen(entry['catalogEntry'], timeout=60).read())
    digest = base64.b64encode(hashlib.new(catalog['packageHashAlgorithm'].lower(), package).digest()).decode()
    if digest != catalog['packageHash']:
        raise SystemExit('The Python package does not match its published hash')
    files = []
    with zipfile.ZipFile(io.BytesIO(package)) as bundle:
        for name in bundle.namelist():
            low = name.lower()
            if low.startswith('tools/') and not low.startswith(SKIP) and '__pycache__' not in low and not name.endswith('/'):
                files.append(('python/' + name[len('tools/'):], bundle.read(name)))
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--market', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--code', default='')
    args = parser.parse_args()
    listed = symbols(args.market)
    shared = {'collector.py': (HERE / 'collector.py').read_bytes(), 'progress.html': (HERE / 'progress.html').read_bytes(),
              'codal_page.py': (HERE.parent.parent / 'v4invest' / 'codal_page.py').read_bytes(),
              'symbols.json': json.dumps(listed, ensure_ascii=False).encode()}
    android = args.out / 'android'
    shutil.rmtree(android, ignore_errors=True)
    shutil.copytree(HERE / 'android', android)
    sources = android / 'app' / 'src' / 'main' / 'python'
    sources.mkdir(parents=True)
    for name, body in shared.items():
        (sources / name).write_bytes(body)
    common = {**shared, 'NOTICE.txt': (HERE / 'NOTICE.txt').read_bytes(),
              'README-fa.txt': b'\xef\xbb\xbf' + README.replace('\n', '\r\n').encode(), **({'code.txt': args.code.encode()} if args.code else {})}
    for system, extra in (('windows', {'start.bat': WINDOWS.encode(), **dict(windows_python())}), ('mac', {})):
        target = args.out / f'v4invest-codal-{system}.zip'
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as kit:
            for name, body in {**common, **extra}.items():
                kit.writestr(f'v4invest-codal/{name}', body)
            if system == 'mac':
                script = zipfile.ZipInfo('v4invest-codal/start.command')
                script.external_attr = 0o755 << 16
                kit.writestr(script, UNIX)
        print(target.name, target.stat().st_size // 1024, 'KB')
    print(len(listed), 'companies')


if __name__ == '__main__':
    main()

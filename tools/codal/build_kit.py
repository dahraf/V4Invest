"""Builds v4invest-codal.zip: the collector, the company list and, for Windows, the official Python.

    python tools/codal/build_kit.py --market dist/data/market-balanced.json --out v4invest-codal.zip

Windows needs nothing installed: the kit carries python.exe from the `python` package the Python project
publishes on nuget.org, checked against its catalogue hash. macOS and Linux use their own python3.
"""
import argparse
import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
VERSION = '3.13.5'
FEED = 'https://api.nuget.org/v3-flatcontainer/python'
SKIP = ('tools/lib/test/', 'tools/lib/ensurepip/', 'tools/lib/idlelib/', 'tools/lib/tkinter/', 'tools/lib/site-packages/',
        'tools/lib/turtledemo/', 'tools/lib/pydoc_data/', 'tools/include/', 'tools/libs/', 'tools/scripts/', 'tools/lib/lib2to3/')
WINDOWS = '@echo off\r\ncd /d "%~dp0"\r\npython\\python.exe -X utf8 collector.py %*\r\npause\r\n'
UNIX = '#!/bin/sh\ncd "$(dirname "$0")" && exec python3 -X utf8 collector.py "$@"\n'
README = '''جمع‌آوری صورت‌های مالی از کدال برای V4 Invest

۱. فایل zip را کامل در یک پوشه باز کن (Extract All).
۲. VPN را خاموش کن.
۳. ویندوز: روی start.bat دو بار بزن. مک: در Terminal بنویس sh و فایل start.command را بکش داخل پنجره، بعد Enter.
۴. صفحه‌ای باز می‌شود که پیشرفت کار را نشان می‌دهد. پنجرهٔ سیاه را نبند.
۵. آخر کار فایل codal-data.zip را در گفت‌وگو بفرست.

کار چند ساعت طول می‌کشد چون عمداً آرام است. هر وقت خواستی ببندش و دوباره اجرا کن، از همان‌جا ادامه می‌دهد.
برنامه فقط گزارش‌های عمومی کدال را می‌خواند و چیزی از کامپیوترت جایی نمی‌فرستد.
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
    args = parser.parse_args()
    listed = symbols(args.market)
    files = [('collector.py', (HERE / 'collector.py').read_bytes()), ('progress.html', (HERE / 'progress.html').read_bytes()),
             ('NOTICE.txt', (HERE / 'NOTICE.txt').read_bytes()),
             ('codal_page.py', (HERE.parent.parent / 'v4invest' / 'codal_page.py').read_bytes()),
             ('symbols.json', json.dumps(listed, ensure_ascii=False).encode()), ('start.bat', WINDOWS.encode()),
             ('README-fa.txt', b'\xef\xbb\xbf' + README.replace('\n', '\r\n').encode()), *windows_python()]
    with zipfile.ZipFile(args.out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as kit:
        for name, body in files:
            kit.writestr(f'v4invest-codal/{name}', body)
        unix = zipfile.ZipInfo('v4invest-codal/start.command')
        unix.external_attr = 0o755 << 16
        kit.writestr(unix, UNIX)
    print(len(listed), 'companies,', args.out.stat().st_size // 1024, 'KB')


if __name__ == '__main__':
    main()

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


HISTORY_README = '''گرفتن تاریخچهٔ بازار برای V4 Invest

۱. فایل zip را باز کن.
۲. VPN را خاموش کن.
۳. در Terminal بنویس sh، یک فاصله بگذار، فایل start.command را بکش داخل پنجره و Enter بزن.
۴. صفحه‌ای باز می‌شود. «شروع» را بزن. پنجرهٔ سیاه را نبند و درِ لپ‌تاپ را باز بگذار.

این کار فقط یک بار لازم است و حدود سه ساعت طول می‌کشد. اگر وسط کار بسته شد، دوباره بازش کن؛ از همان‌جا ادامه می‌دهد.
نتیجه خودش تکه‌تکه ارسال می‌شود. ممکن است تا حدود ۲ گیگابایت اینترنت مصرف کند.

برنامه فقط اطلاعات عمومی سایت بورس (tsetmc.com) را می‌خواند: قیمت‌های روزانه، خرید و فروش حقیقی و حقوقی، تعدیل قیمت، سرمایه و شاخص‌ها.
همراه آن‌ها گزارش کار خودش را هم می‌فرستد: ساعت، سرعت و خطای هر درخواست. به فایل‌های دیگر این دستگاه دست نمی‌زند.

این پوشه کد ارسال به سایت را دارد. آن را پخش نکن.
'''
# the collector's page, in the words of the history kit
HISTORY_PAGE = (
    ('<title>کدال | V4 Invest', '<title>تاریخچهٔ بازار | V4 Invest'), ('به‌روزرسانی صورت‌های مالی', 'گرفتن تاریخچهٔ بازار'),
    ("هر بار حداکثر حدود '+s.minutes+' دقیقه کار می‌کند.", 'حدود سه ساعت طول می‌کشد و فقط یک بار لازم است.'),
    ("$('all').hidden=!idle||s.phase==='done'&&!s.left", "$('all').hidden=true"), ("$('test').hidden=!idle||!s.code", "$('test').hidden=true"),
    ('نتیجه ارسال شد و سایت تا چند دقیقهٔ دیگر به‌روز می‌شود. ', 'نتیجه ارسال شد. '), ('صورت مالی تازه‌ای برای خواندن نیست.', 'چیزی برای خواندن نمانده است.'),
    ('این صفحه را باز نگه دار.', 'پنجرهٔ سیاه را نبند و کامپیوتر را روشن نگه دار.'),
)
INDICES = {  # TSETMC codes of the indices whose past is kept: the whole market, then each industry
    '32097828799138957': 'شاخص کل', '67130298613737946': 'شاخص هم‌وزن', '43685683301327984': 'شاخص کل فرابورس', '3454456635278563': 'شاخص هم‌وزن فرابورس',
    '10523825119011581': 'شاخص ۳۰ شرکت بزرگ', '49579049405614711': 'شاخص آزاد شناور', '43754960038275285': 'شاخص صنعت',
    **dict.fromkeys('''34408080767216529 19219679288446732 13235969998952202 62691002126902464 59288237226302898 69306841376553334
        58440550086834602 30106839080444358 25766336681098389 12331083953323969 36469751685735891 47946228513774508 32453344048876642
        1123534346391630 11451389074113298 33878047680249697 24733701189547084 61848754958448778 20213770409093165 58231368623465359
        29331053506731535 21948907150049163 40355846462826897 54843635503648458 15508900928481581 3615666621538524 33626672012415176
        41934470778361119 65986638607018835 57616105980228781 70077233737515808 14651627750314021 64514606457616199 34295935482222451
        72002976013856737 25163959460949732 24187097921483699 41867092385281437 61247168213690670 61985386521682984 4654922806626448
        8900726085939949 18780171241610744 47233872677452574 65675836323214668 59105676994811497'''.split(), 'شاخص صنعت'),
}


def history_kit(market: Path, target: Path, code: str) -> int:
    rows = [r for r in json.loads(market.read_text(encoding='utf-8'))['rows'] if r['instrument_id'].startswith('tse:')]
    shares = [r for r in rows if r['instrument_type'] == 'stock']
    funds = [r for r in rows if r['instrument_type'] == 'fund' and r.get('fund_type') != 'fixed_income']
    listed = [{'id': f'tse:{i}', 'symbol': name, 'index': True} for i, name in INDICES.items()]
    for group, size in ((shares, 'market_cap'), (funds, 'value')):
        listed += [{'id': r['instrument_id'], 'symbol': r['symbol']} for r in sorted(group, key=lambda r: -float(r.get(size) or 0))]
    page = (HERE / 'progress.html').read_text(encoding='utf-8')
    for old, new in HISTORY_PAGE:
        if old not in page:
            raise SystemExit(f'progress.html changed: {old}')
        page = page.replace(old, new)
    page = page.replace('کدال', 'سایت بورس').replace('شرکت', 'نماد')
    files = {**{n: (HERE / n).read_bytes() for n in ('collector.py', 'history.py', 'NOTICE.txt')},
             'codal_page.py': (HERE.parent.parent / 'v4invest' / 'codal_page.py').read_bytes(), 'progress.html': page.encode(),
             'symbols.json': json.dumps(listed, ensure_ascii=False).encode(), 'README-fa.txt': HISTORY_README.encode(),
             **({'code.txt': code.encode()} if code else {})}
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as kit:
        for name, body in files.items():
            kit.writestr(f'v4invest-history/{name}', body)
        script = zipfile.ZipInfo('v4invest-history/start.command')
        script.external_attr = 0o755 << 16
        # caffeinate: the Mac does not fall asleep while it works
        kit.writestr(script, UNIX.replace('exec python3 -X utf8 collector.py', 'exec caffeinate -i python3 -X utf8 history.py'))
    return len(listed)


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
    parser.add_argument('--history', action='store_true', help="only the kit that reads the market's past, for macOS")
    args = parser.parse_args()
    if args.history:
        args.out.mkdir(parents=True, exist_ok=True)
        print(history_kit(args.market, args.out / 'v4invest-history-mac.zip', args.code), 'instruments')
        return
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

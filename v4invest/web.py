"""Read-only local web UI and JSON API for search, dossier and V4Score (standard library only).

    python -m v4invest.demo_data --db data/demo.sqlite3
    python -m v4invest.web --db data/demo.sqlite3 --price-source demo
    → http://127.0.0.1:8080/

The database is opened read-only per request; the server binds to localhost by default.
"""
import argparse
import json
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .dossier import build
from .market import coverage, overview
from .scoring import PROFILES
from .search import search
from .static_site import chart_rows, flow_rows

STATIC = Path(__file__).resolve().parent.parent / 'web'
FILES = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
         '/markets.js': ('markets.js', 'text/javascript; charset=utf-8'),
         '/style.css': ('style.css', 'text/css; charset=utf-8'),
         '/theme.js': ('theme.js', 'text/javascript; charset=utf-8'),
         '/icon.svg': ('icon.svg', 'image/svg+xml'),
         '/fonts/Manrope-Latin.woff2': ('fonts/Manrope-Latin.woff2', 'font/woff2'),
         '/fonts/Vazirmatn.woff2': ('fonts/Vazirmatn.woff2', 'font/woff2')}
HEADERS = {
    'Content-Security-Policy': "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                               "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'Cache-Control': 'no-store',
}
MAX_QUERY = 80


def make_handler(db_path: Path, price_source: str, action_source: str | None, demo: bool,
                 allowed_hosts: set[str] | None = None):
    uri = f'file:{db_path.resolve()}?mode=ro'

    class Handler(BaseHTTPRequestHandler):
        server_version = 'V4Invest'
        sys_version = ''

        def log_message(self, fmt, *args):  # keep queries out of logs
            pass

        def send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            for key, value in HEADERS.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def json(self, status: int, payload) -> None:
            self.send(status, json.dumps(payload, ensure_ascii=False, default=str).encode('utf-8'),
                      'application/json; charset=utf-8')

        def do_GET(self) -> None:
            host = (self.headers.get('Host') or '').lower()
            port = self.server.server_address[1]
            hosts = allowed_hosts or {f'127.0.0.1:{port}', f'localhost:{port}', f'[::1]:{port}'}
            if host not in hosts:  # DNS-rebinding defence: only answer for the address we serve
                return self.json(HTTPStatus.MISDIRECTED_REQUEST, {'error': 'unexpected Host header'})
            url = urlsplit(self.path)
            if url.path in FILES:
                name, content_type = FILES[url.path]
                return self.send(HTTPStatus.OK, (STATIC / name).read_bytes(), content_type)
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            query = params.get('q', '').strip()
            if url.path == '/api/meta':
                with sqlite3.connect(uri, uri=True) as db:
                    cover = coverage(db, price_source)
                return self.json(HTTPStatus.OK, {'demo': demo, 'profiles': list(PROFILES), 'price_source': price_source,
                                                 'coverage': cover})
            if url.path == '/api/market':
                profile = params.get('profile', 'balanced')
                if profile not in PROFILES:
                    return self.json(HTTPStatus.BAD_REQUEST, {'error': 'unknown profile'})
                try:
                    with sqlite3.connect(uri, uri=True) as db:
                        return self.json(HTTPStatus.OK, overview(db, price_source, action_source=action_source,
                                                                 profile=profile))
                except sqlite3.Error:
                    return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {'error': 'database unavailable'})
            if url.path not in ('/api/search', '/api/dossier'):
                return self.json(HTTPStatus.NOT_FOUND, {'error': 'not found'})
            if not query or len(query) > MAX_QUERY:
                return self.json(HTTPStatus.BAD_REQUEST, {'error': f'q is required (1-{MAX_QUERY} characters)'})
            try:
                with sqlite3.connect(uri, uri=True) as db:
                    if url.path == '/api/search':
                        return self.json(HTTPStatus.OK, search(db, query, limit=8))
                    profile = params.get('profile', 'balanced')
                    if profile not in PROFILES:
                        return self.json(HTTPStatus.BAD_REQUEST, {'error': 'unknown profile'})
                    result = build(db, query, price_source=price_source, action_source=action_source,
                                   profile=profile)
                    if result.get('found'):
                        result['chart'] = chart_rows(db, price_source, result['instrument_id'])
                        result['flow_days'] = flow_rows(db, result['instrument_id'])
                    return self.json(HTTPStatus.OK, result)
            except ValueError as exc:
                return self.json(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
            except sqlite3.Error:
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {'error': 'database unavailable'})

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, default=Path('data/demo.sqlite3'))
    parser.add_argument('--price-source', default='demo')
    parser.add_argument('--action-source')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    args = parser.parse_args()
    if not args.db.exists():
        parser.exit(1, f'No database at {args.db}; run python -m v4invest.demo_data first\n')
    hosts = {f'{args.host}:{args.port}'.lower()}
    if args.host in ('127.0.0.1', 'localhost'):
        hosts |= {f'127.0.0.1:{args.port}', f'localhost:{args.port}'}
    handler = make_handler(args.db, args.price_source, args.action_source, demo=args.price_source == 'demo',
                           allowed_hosts=hosts)
    print(f'V4Invest on http://{args.host}:{args.port}/ (read-only {args.db})')
    ThreadingHTTPServer((args.host, args.port), handler).serve_forever()


if __name__ == '__main__':
    main()

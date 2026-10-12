"""Пересобирает данные из new_source и запускает локальный сервер: http://127.0.0.1:8000"""
import functools
import http.server
from pathlib import Path

import build_catalog

PORT = 8000
WEB = Path(__file__).resolve().parent / 'web'

if __name__ == '__main__':
    build_catalog.main()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
    with http.server.ThreadingHTTPServer(('127.0.0.1', PORT), handler) as srv:
        print(f'Каталог: http://127.0.0.1:{PORT}  (Ctrl+C — остановить)')
        srv.serve_forever()

import csv, sqlite3
from retail.orchestrator import run
import json
import os
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl
from game import UnknownStore, connect, play, report

ROOT = Path(__file__).parent
DB = os.environ.get('LAVKA_DB', ROOT / 'game.sqlite')
FILES = {'/retail': ('retail.html','text/html'),'/': ('index.html','text/html'), '/app.js': ('app.js','text/javascript'),
         '/style.css': ('style.css','text/css'), '/town.png': ('town.png','image/png')}


class Handler(BaseHTTPRequestHandler):
    def send(self, data, mime='application/json', status=200):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in FILES:
            name, mime = FILES[url.path]
            return self.send((ROOT/'static'/name).read_bytes(), mime)
        if url.path != '/api':
            return self.send_error(404)
        try:
            with closing(connect(DB)) as db:
                self.send(report(db, dict(parse_qsl(url.query))))
        except UnknownStore as e:
            self.send({'error':str(e), 'code':'unknown_store'}, status=400)
        except (ValueError, OverflowError):
            self.send({'error':'Проверьте номер точки, страницу и диапазон дней'}, status=400)

    def do_POST(self):
        if self.path == '/api/retail/workflow':
            try:
                host = self.headers.get('Host', '')
                if host.split(':')[0] not in ('localhost','127.0.0.1') or self.headers.get('Origin', 'http://'+host) != 'http://'+host:
                    return self.send({'code':'origin'}, status=403)
                size = int(self.headers['Content-Length'])
                if self.headers.get_content_type() != 'application/json' or not 0 < size <= 600000:
                    raise ValueError('Ожидается JSON до 600 КБ')
                p = json.loads(self.rfile.read(size))
                if not isinstance(p, dict):
                    raise ValueError('Объект JSON')
                return self.send(run(str(DB)+'.retail.sqlite', p))
            except (TypeError, KeyError, ValueError, OverflowError, csv.Error, RecursionError, sqlite3.Error) as e:
                msg = str(e) if type(e) is ValueError else 'Проверьте запрос и формат файла'
                return self.send({'error':msg, 'code':'invalid'}, status=409 if msg.startswith('Устарело') else 400)

        if self.path != '/api' or self.headers.get_content_type() != 'application/json':
            return self.send_error(400)
        try:
            size = int(self.headers['Content-Length'])
            if not 0 < size <= 4096:
                return self.send_error(400)
            params = json.loads(self.rfile.read(size))
            if not isinstance(params, dict):
                return self.send_error(400)
            with closing(connect(DB)) as db:
                self.send(play(db, params))
        except (ValueError, TypeError, KeyError) as e:
            self.send({'error':str(e)}, status=400)


if __name__ == '__main__':
    port = int(os.environ.get('LAVKA_PORT', 8765))
    with HTTPServer(('127.0.0.1', port), Handler) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        server.serve_forever()

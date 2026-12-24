from retail.access import Access
from retail.http import handle
import json
import os
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl
from game import UnknownStore, connect, play, report

ROOT = Path(__file__).parent
DB = os.environ.get("LAVKA_DB", ROOT / "game.sqlite")
FILES = {
    "/retail-view.js": ("retail-view.js", "text/javascript"),
    "/retail.js": ("retail.js", "text/javascript"),
    "/retail.css": ("retail.css", "text/css"),
    "/retail-icons.svg": ("retail-icons.svg", "image/svg+xml"),
    "/retail": ("retail.html", "text/html"),
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/town.png": ("town.png", "image/png"),
}


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        # Never log query strings, credentials or request bodies.
        self.log_message("%s %s", self.command, code)

    def send(self, data, mime="application/json", status=200):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        if status == 405:
            self.send_header("Allow", "POST")
        if self.path.startswith(("/retail", "/api/retail/")):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def unsupported(self):
        if self.path.startswith("/api/retail/"):
            return handle(self, str(DB) + ".retail.sqlite")
        return self.send_error(501)

    do_PATCH = do_DELETE = do_PUT = do_OPTIONS = unsupported

    def do_GET(self):
        if self.path.startswith("/api/retail/"):
            return handle(self, str(DB) + ".retail.sqlite")
        url = urlsplit(self.path)
        if url.path in FILES:
            name, mime = FILES[url.path]
            return self.send((ROOT / "static" / name).read_bytes(), mime)
        if url.path != "/api":
            return self.send_error(404)
        try:
            with closing(connect(DB)) as db:
                self.send(report(db, dict(parse_qsl(url.query))))
        except UnknownStore as e:
            self.send({"error": str(e), "code": "unknown_store"}, status=400)
        except (ValueError, OverflowError):
            self.send(
                {"error": "Проверьте номер точки, страницу и диапазон дней"}, status=400
            )

    def do_POST(self):
        if self.path.startswith("/api/retail/"):
            return handle(self, str(DB) + ".retail.sqlite")
        if self.path != "/api" or self.headers.get_content_type() != "application/json":
            return self.send_error(400)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 4096:
                return self.send_error(400)
            params = json.loads(self.rfile.read(size))
            if not isinstance(params, dict):
                return self.send_error(400)
            with closing(connect(DB)) as db:
                self.send(play(db, params))
        except (ValueError, TypeError, KeyError) as e:
            self.send({"error": str(e)}, status=400)


if __name__ == "__main__":
    port = int(os.environ.get("LAVKA_PORT", 8765))
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.access = Access(os.environ.get("RETAIL_PASSWORD"))
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()

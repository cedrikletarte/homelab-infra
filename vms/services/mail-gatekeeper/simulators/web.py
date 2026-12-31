"""A small HTTP server that runs in a thread and can be made to fail."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Simulator:
    """Subclasses answer in `handle`. `url` is known once started."""

    def __init__(self, port=0, host="127.0.0.1"):
        self.lock = threading.RLock()
        simulator = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                url = urlsplit(self.path)
                status, payload = simulator.handle(
                    self.command, url.path, parse_qs(url.query), self.headers, body
                )
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # The client gave up waiting.

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _answer

            def log_message(self, *_):
                pass

        self._address = (host, port)
        self._handler = Handler
        self._server = None
        self.start()

    def start(self):
        self._server = ThreadingHTTPServer(self._address, self._handler)
        self._server.daemon_threads = True
        self._address = self._server.server_address  # The same port after a restart.
        threading.Thread(target=self._server.serve_forever, args=(0.02,), daemon=True).start()

    def stop(self):
        """Refuses connections, until `start`."""
        self._server.shutdown()
        self._server.server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self._address[1]}"

    def handle(self, method, path, query, headers, body):
        raise NotImplementedError

"""HTTP, on both sides, with JSON bodies."""

import http.client
import json
import socket
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .log import log_error

MAX_BODY = 64 * 1024

# No proxy from the environment: every address is a setting.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Unreachable(Exception):
    """No answer. `absent` when nobody listens there, rather than an answer that never came."""

    def __init__(self, absent=False):
        super().__init__()
        self.absent = absent


def call(method, url, *, json_body=None, form=None, headers=None, timeout=30):
    """(status, bytes), whatever the status."""
    headers = dict(headers or {})
    data = form
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _opener.open(request, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        with error:
            try:
                return error.code, error.read()
            except (OSError, http.client.HTTPException):
                raise Unreachable from None
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", error)
        raise Unreachable(isinstance(reason, (ConnectionRefusedError, socket.gaierror))) from None


def serve(port, answer):
    """Serves `answer(method, path, headers, body)` in the background.

    `answer` returns (status, payload): text, anything JSON can hold, or None for an empty body.
    """

    class Handler(BaseHTTPRequestHandler):
        timeout = 30
        protocol_version = "HTTP/1.1"

        def _handle(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 <= length <= MAX_BODY:
                    status, payload = 413, {"error": "too_large"}
                    self.close_connection = True  # The body was not read.
                else:
                    raw = self.rfile.read(length)
                    try:
                        body = json.loads(raw) if raw else None
                    except ValueError:
                        body = None
                    status, payload = answer(self.command, urlsplit(self.path), self.headers, body)
            except Exception as error:
                log_error("request_failed", error)
                status, payload = 500, {"error": "internal"}
                self.close_connection = True
            text = isinstance(payload, str)
            data = b"" if payload is None else (payload if text else json.dumps(payload)).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; version=0.0.4" if text else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

        def log_message(self, *_):
            pass  # The default log shows paths.

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            """The default prints a whole traceback. A client that left is nothing to report."""
            error = sys.exception()
            if not isinstance(error, OSError):
                log_error("connection_failed", error)

    server = Server(("", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

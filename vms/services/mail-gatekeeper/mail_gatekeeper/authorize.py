"""Gives Jarvis access to the mailbox: run by the owner, on a computer with a browser.

    python3 -m mail_gatekeeper authorize client_secret.json

The file is the OAuth client (type "Desktop app") downloaded from Google Cloud. Prints the refresh
token, to put in the Secrets Repo.
"""

import base64
import hashlib
import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .settings import setting
from .web import call

SCOPE = "https://www.googleapis.com/auth/gmail.modify"


def run(path):
    client = json.loads(Path(path).read_text())["installed"]
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = {key: values[0] for key, values in parse_qs(urlsplit(self.path).query).items()}
            if query.get("state") == state:
                received.update(query)
            self.send_response(200 if received else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"You can close this page and go back to the terminal.")

        def log_message(self, *_):
            pass  # The address holds the code.

    server = HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    address = setting("MAIL_GATEKEEPER_GMAIL_AUTH_URL", "https://accounts.google.com/o/oauth2/v2/auth") + "?" + urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        # Without these, Google gives no refresh token the second time.
        "access_type": "offline", "prompt": "consent",
    })
    print(f"Open this address and accept:\n\n{address}\n", file=sys.stderr, flush=True)
    webbrowser.open(address)
    while not received:
        server.handle_request()
    server.server_close()
    if "code" not in received:
        sys.exit("The access was refused")
    status, answer = call("POST", setting("MAIL_GATEKEEPER_GMAIL_TOKEN_URL", "https://oauth2.googleapis.com/token"),
                          form=urlencode({
                              "client_id": client["client_id"], "client_secret": client["client_secret"],
                              "code": received["code"], "code_verifier": verifier,
                              "grant_type": "authorization_code", "redirect_uri": redirect,
                          }).encode())
    granted = json.loads(answer) if status == 200 else {}
    if "refresh_token" not in granted:
        sys.exit(f"Google gave no refresh token (status {status})")
    print(granted["refresh_token"])

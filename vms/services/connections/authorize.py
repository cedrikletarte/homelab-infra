#!/usr/bin/env python3
"""Gives the connections read access to the owner's Google account, on a computer with a browser.

    ./authorize.py <where to write>

Takes the newest "Desktop app" client downloaded from Google Cloud (~/Downloads/client_secret*.json).
Writes the three CONNECTIONS_GOOGLE_* variables, for the Secrets Repo, in a file that only its owner
reads: delete it afterwards, and the client's file too. Shows no secret.

A new Google connection adds its permissions to SCOPES; run this again, the access is one for all.
"""

import base64
import hashlib
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

SCOPES = ["https://www.googleapis.com/auth/" + scope for scope in (
    "calendar.calendarlist.readonly",
    "calendar.events.readonly",
)]

if len(sys.argv) != 2:
    sys.exit(__doc__)
found = [path for folder in ("Downloads", "Téléchargements")
         for path in (Path.home() / folder).glob("client_secret*.json")]
if not found:
    sys.exit("No client_secret*.json in ~/Downloads.")
path = max(found, key=lambda p: p.stat().st_mtime)
content = json.loads(path.read_text())
if "installed" not in content:
    sys.exit(f'{path.name} is not a "Desktop app" client: create that type in Google Cloud.')
client = content["installed"]
print(f"Client: {path.name}")
state, verifier, received = secrets.token_urlsafe(32), secrets.token_urlsafe(64), {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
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
address = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
    "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
    "scope": " ".join(SCOPES), "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
    "access_type": "offline", "prompt": "consent"})
print(f"Open this address and accept:\n\n{address}\n", flush=True)
webbrowser.open(address)
while not received:
    server.handle_request()
if "code" not in received:
    sys.exit("The access was refused.")
form = urlencode({"client_id": client["client_id"], "client_secret": client["client_secret"], "code": received["code"],
                  "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect}).encode()
try:
    granted = json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", form, timeout=20))
except urllib.error.HTTPError as error:
    sys.exit(f"Google refused: {json.load(error).get('error')}")
if missing := [s for s in SCOPES if s not in granted.get("scope", "").split()]:
    sys.exit("Not granted, tick every box: " + ", ".join(missing))
if "refresh_token" not in granted:
    sys.exit("Google gave no lasting access.")
values = {"CLIENT_ID": client["client_id"], "CLIENT_SECRET": client["client_secret"],
          "REFRESH_TOKEN": granted["refresh_token"]}
with open(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
    file.writelines(f"CONNECTIONS_GOOGLE_{name}: {json.dumps(value)}\n" for name, value in values.items())
if "refresh_token_expires_in" in granted:
    print(f"Google ends this access in {granted['refresh_token_expires_in'] // 86400} days: is the app in Testing?")
print(f"Written in {sys.argv[1]}.")

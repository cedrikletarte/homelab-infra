"""A fake Gmail: OAuth tokens, history, messages, conversations and labels.

It follows the shapes of Gmail's API v1 that the gatekeeper uses, and records every request.
"""

import base64
import json
import re
import time
from email.header import Header
from urllib.parse import parse_qs

from .web import Simulator

SYSTEM_LABELS = ["INBOX", "UNREAD", "SENT", "DRAFT", "SPAM", "TRASH", "STARRED", "IMPORTANT"]
API = "/gmail/v1/users/me"


class FakeGmail(Simulator):
    client_id = "client-id"
    client_secret = "client-secret"
    refresh_token = "refresh-token"

    def __init__(self, port=0, host="127.0.0.1", now=time.time):
        self.now = now
        self.labels = {name: name for name in SYSTEM_LABELS}  # id -> name
        self.colors = {}  # label id -> its two colours
        self.messages = {}
        self.delivered = 0
        self.history = []  # (history id, message id)
        self.history_id = 1000
        self.oldest_history = 0
        self.requests = []  # (method, path, body)
        self.denied = False  # The authorization was revoked.
        self.failing = None  # An HTTP status every API request gets.
        self.broken = set()  # Messages whose own requests always fail.
        self.expired_tokens = 0  # How many API requests find their token expired.
        self.before = None  # Called with (method, path) before each API request.
        self.page_size = 100
        super().__init__(port, host)

    # What a test does as the sender or the owner.

    def deliver(self, subject="Hello", text="Some text.", sender="Someone <someone@example.com>",
                conversation=None, labels=("INBOX", "UNREAD"), html=None, received=None,
                charset="utf-8", history=True, attached=None):
        """A new message arrives. Returns its identifier."""
        with self.lock:
            self.delivered += 1
            identifier = f"m{self.delivered:04d}"
            self.messages[identifier] = {
                "id": identifier,
                "threadId": conversation or f"t-{identifier}",
                "labelIds": list(labels),
                "internalDate": str(int((received or self.now()) * 1000)),
                "payload": _payload(subject, sender, text, html, charset, attached),
            }
            self.history_id += 1
            if history:
                self.history.append((self.history_id, identifier))
            return identifier

    def conversation(self, message):
        return self.messages[message]["threadId"]

    def label(self, message, *names):
        """The owner adds labels by hand."""
        with self.lock:
            for name in names:
                self.messages[message]["labelIds"].append(self._label_id(name, create=True))

    def unlabel(self, message, *names):
        """The owner removes labels by hand."""
        with self.lock:
            for name in names:
                self.messages[message]["labelIds"].remove(self._label_id(name))

    def labels_of(self, message):
        with self.lock:
            return {self.labels[i] for i in self.messages[message]["labelIds"]}

    def our_labels(self, message):
        """The user labels, except the only one the tests give the owner."""
        with self.lock:
            return {self.labels[i] for i in self.messages[message]["labelIds"]
                    if i.startswith("Label_")} - {"Travail"}

    def color_of(self, name):
        with self.lock:
            return self.colors.get(self._label_id(name), {}).get("backgroundColor")

    def forget_history(self):
        self.oldest_history = self.history_id + 1
        self.history_id += 10

    def writes(self):
        """Everything received that is not a read, as (method, path, body)."""
        with self.lock:
            return [r for r in self.requests if r[0] != "GET" and r[1] != "/token"]

    def _label_id(self, name, create=False):
        for identifier, known in self.labels.items():
            if known == name:
                return identifier
        if not create:
            raise KeyError(name)
        identifier = f"Label_{len(self.labels)}"
        self.labels[identifier] = name
        return identifier

    # The API.

    def handle(self, method, path, query, headers, body):
        if self.before and path != "/token":
            self.before(method, path)
        with self.lock:
            if path == "/token":
                self.requests.append((method, path, None))
                return self._token(parse_qs(body.decode()))
            data = json.loads(body) if body else None
            self.requests.append((method, path, data))
            if self.failing:
                return self.failing, _error(self.failing, "backendError")
            if headers.get("Authorization") != "Bearer access-token" or self.denied:
                return 401, _error(401, "authError")
            if self.expired_tokens:
                self.expired_tokens -= 1
                return 401, _error(401, "authError")
            if not path.startswith(API):
                return 404, _error(404, "notFound")
            return self._api(method, path[len(API):], query, data)

    def _token(self, form):
        if self.failing:
            return self.failing, {"error": "internal_failure"}
        fields = {key: values[0] for key, values in form.items()}
        if (fields.get("client_id"), fields.get("client_secret")) != (self.client_id, self.client_secret):
            return 401, {"error": "invalid_client"}
        if fields.get("grant_type") == "authorization_code":
            if fields.get("code") != "a-code" or not fields.get("code_verifier"):
                return 400, {"error": "invalid_grant"}
            return 200, {"access_token": "access-token", "expires_in": 3599,
                         "refresh_token": self.refresh_token}
        if self.denied or fields.get("refresh_token") != self.refresh_token:
            return 400, {"error": "invalid_grant"}
        return 200, {"access_token": "access-token", "expires_in": 3599}

    def _api(self, method, path, query, data):
        if (method, path) == ("GET", "/profile"):
            return 200, {"emailAddress": "owner@example.com", "historyId": str(self.history_id)}
        if (method, path) == ("GET", "/history"):
            return self._history(query)
        if (method, path) == ("GET", "/labels"):
            return 200, {"labels": [
                {"id": i, "name": n, "type": "system" if i in SYSTEM_LABELS else "user",
                 **({"color": self.colors[i]} if i in self.colors else {})}
                for i, n in self.labels.items()]}
        if (method, path) == ("POST", "/labels"):
            if data["name"] in self.labels.values():
                return 409, _error(409, "aborted")
            identifier = self._label_id(data["name"], create=True)
            return self._change_label(identifier, data)
        if method == "PATCH" and (match := re.fullmatch(r"/labels/([^/]+)", path)):
            if match[1] not in self.labels or match[1] in SYSTEM_LABELS:
                return 404, _error(404, "notFound")
            if data.get("name") in self.labels.values():
                return 409, _error(409, "aborted")
            return self._change_label(match[1], data)
        if (method, path) == ("POST", "/messages/batchModify"):
            if len(data["ids"]) > 1000 or not {*data["addLabelIds"], *data["removeLabelIds"]} <= set(self.labels):
                return 400, _error(400, "invalidArgument")
            for message in (self.messages[i] for i in data["ids"] if i in self.messages):
                kept = [i for i in message["labelIds"] if i not in data["removeLabelIds"]]
                message["labelIds"] = list(dict.fromkeys(kept + data["addLabelIds"]))
            return 204, b""
        if (method, path) == ("GET", "/messages"):
            return self._list(query)
        if match := re.fullmatch(r"/threads/([^/]+)", path):
            messages = [_minimal(m) for m in self.messages.values() if m["threadId"] == match[1]]
            if not messages:
                return 404, _error(404, "notFound")
            return 200, {"id": match[1], "messages": messages}
        if match := re.fullmatch(r"/messages/([^/]+)(/modify)?", path):
            if match[1] in self.broken:
                return 500, _error(500, "backendError")
            message = self.messages.get(match[1])
            if not message:
                return 404, _error(404, "notFound")
            if method == "GET" and not match[2]:
                return 200, message
            if method == "POST" and match[2]:
                for label in data.get("addLabelIds", []):
                    if label not in self.labels:
                        return 400, _error(400, "invalidArgument")
                    if label not in message["labelIds"]:
                        message["labelIds"].append(label)
                for label in data.get("removeLabelIds", []):
                    message["labelIds"].remove(label)
                return 200, _minimal(message)
        return 404, _error(404, "notFound")

    def _change_label(self, identifier, data):
        self.labels[identifier] = data.get("name", self.labels[identifier])
        if "color" in data:
            self.colors[identifier] = data["color"]
        return 200, {"id": identifier, "name": self.labels[identifier]}

    def _history(self, query):
        start = int(query["startHistoryId"][0])
        if start < self.oldest_history:
            return 404, _error(404, "notFound")
        wanted = query.get("labelId", [None])[0]
        records = []
        for history_id, message in self.history:
            labels = self.messages.get(message, {}).get("labelIds", [])
            if history_id > start and (not wanted or wanted in labels):
                short = {"id": message, "threadId": self.messages[message]["threadId"]}
                records.append({"id": str(history_id), "messages": [short],
                                "messagesAdded": [{"message": short}]})
        page, following = self._page(records, query)
        answer = {"historyId": str(self.history_id), **following}
        if page:
            answer["history"] = page
        return 200, answer

    def _list(self, query):
        wanted = set(query.get("labelIds", []))
        after = re.search(r"after:(\d+)(?!\S)", query.get("q", [""])[0])
        found = [
            {"id": m["id"], "threadId": m["threadId"]}
            for m in sorted(self.messages.values(), key=lambda m: -int(m["internalDate"]))
            if wanted <= set(m["labelIds"])
            and (not after or int(m["internalDate"]) >= int(after[1]) * 1000)
            and _fits(m, query.get("q", [""])[0])
        ]
        page, following = self._page(found, query)
        return 200, {**({"messages": page} if page else {}), "resultSizeEstimate": len(found), **following}

    def _page(self, items, query):
        start = int(query.get("pageToken", ["0"])[0])
        end = start + self.page_size
        return items[start:end], ({"nextPageToken": str(end)} if end < len(items) else {})


def _fits(message, query):
    """The part of Gmail's search that the gatekeeper uses. An operator it does not know fails."""
    headers = {h["name"]: h["value"] for h in message["payload"]["headers"]}
    text = "\n".join(base64.urlsafe_b64decode(p["body"]["data"]).decode(errors="replace")
                     for p in message["payload"]["parts"][0]["parts"])
    everything = f"{headers['From']}\n{headers['Subject']}\n{text}".lower()
    received = time.strftime("%Y/%m/%d", time.localtime(int(message["internalDate"]) / 1000))
    for operator, quoted, plain in re.findall(r'(-?\w+:)?(?:"([^"]*)"|(\S+))', query):
        value = (quoted or plain).lower()
        if operator == "from:":
            fits = value in headers["From"].lower()
        elif operator == "after:":
            fits = value.isdigit() or received >= value
        elif operator == "before:":
            fits = received < value
        elif operator == "-in:":
            fits = {"spam": "SPAM", "trash": "TRASH", "drafts": "DRAFT"}[value] not in message["labelIds"]
        else:
            assert not operator, f"Unknown operator {operator}"
            fits = value in everything
        if not fits:
            return False
    return True


def _minimal(message):
    return {key: message[key] for key in ("id", "threadId", "labelIds", "internalDate")}


def _error(status, reason):
    return {"error": {"code": status, "message": reason, "errors": [{"reason": reason}]}}


def _payload(subject, sender, text, html, charset, attached):
    def part(kind, content):
        return {
            "mimeType": kind,
            "filename": "",
            "headers": [{"name": "Content-Type", "value": f'{kind}; charset="{charset}"'}],
            "body": {"data": base64.urlsafe_b64encode(content.encode(charset)).decode()},
        }

    parts = [part("text/plain", text)] if text is not None else []
    if html is not None:
        parts.append(part("text/html", html))
    attachment = {"mimeType": "application/pdf", "filename": "file.pdf", "headers": [],
                  "body": {"attachmentId": "attachment-1", "size": 1000}}
    email = {"mimeType": "message/rfc822", "filename": "email.eml", "headers": [], "body": {"size": 0},
             "parts": [part("text/plain", attached or "")]}
    return {
        "mimeType": "multipart/mixed",
        "filename": "",
        "headers": [
            {"name": "From", "value": sender},
            {"name": "Subject", "value": Header(subject).encode() if charset != "utf-8" else subject},
        ],
        "body": {"size": 0},
        "parts": [{"mimeType": "multipart/alternative", "filename": "", "headers": [],
                   "body": {"size": 0}, "parts": parts}, attachment, email],
    }

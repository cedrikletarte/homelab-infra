"""Gmail's API. Only the gatekeeper uses this module: it holds the secret of the mailbox."""

import base64
import json
import re
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from urllib.parse import quote, urlencode

from .settings import now, setting
from .web import Unreachable, call

RATE_LIMITS = {"rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded", "quotaExceeded"}


class GmailDenied(Exception):
    """The authorization must be given again."""


class GmailUnreachable(Exception):
    """Gmail does not answer, or fails."""


class NotFound(Exception):
    pass


class PointForgotten(Exception):
    """Gmail no longer knows what changed since that point."""


class Gmail:
    def __init__(self):
        self._api = setting("MAIL_GATEKEEPER_GMAIL_API_URL", "https://gmail.googleapis.com") + "/gmail/v1/users/me"
        self._token_url = setting("MAIL_GATEKEEPER_GMAIL_TOKEN_URL", "https://oauth2.googleapis.com/token")
        self._secret = {
            "client_id": setting("MAIL_GATEKEEPER_GMAIL_CLIENT_ID"),
            "client_secret": setting("MAIL_GATEKEEPER_GMAIL_CLIENT_SECRET"),
            "refresh_token": setting("MAIL_GATEKEEPER_GMAIL_REFRESH_TOKEN"),
            "grant_type": "refresh_token",
        }
        self._token = None
        self._token_ends = 0
        self._labels = {}  # id -> name, the owner's labels and Jarvis's

    # What the gatekeeper needs.

    def current_point(self):
        return self._get("/profile")["historyId"]

    def added_since(self, point):
        """(new point, identifiers of the messages added to the inbox since `point`)."""
        query = {"startHistoryId": point, "historyTypes": "messageAdded", "labelId": "INBOX"}
        try:
            pages = list(self._pages("/history", query))
        except NotFound:
            raise PointForgotten from None
        added = [
            entry["message"]["id"]
            for page in pages for record in page.get("history", ())
            for entry in record.get("messagesAdded", ())
        ]
        # The first page's point: what arrives while the others are read is seen again, not missed.
        return pages[0]["historyId"], list(dict.fromkeys(added))

    def inbox_after(self, seconds):
        """Identifiers of the inbox's messages received after a time, oldest first."""
        query = {"labelIds": "INBOX", "q": f"after:{int(seconds)}", "maxResults": 500}
        found = [m["id"] for page in self._pages("/messages", query) for m in page.get("messages", ())]
        return found[::-1]

    def search(self, words, sender, after, before, label, count):
        """Identifiers of the last messages that fit, except spam, trash and drafts. The words and the
        sender are quoted, so that Gmail reads no operator in them."""
        query = " ".join([
            *(f'"{word}"' for word in words), *([f'from:"{sender}"'] if sender else []),
            *([f"after:{after:%Y/%m/%d}"] if after else []), *([f"before:{before:%Y/%m/%d}"] if before else []),
            "-in:spam -in:trash -in:drafts",
        ])
        filters = {"q": query, "maxResults": count, **({"labelIds": self._identifier(label)} if label else {})}
        return [m["id"] for m in self._get("/messages", filters).get("messages", ())][:count]

    def message(self, identifier):
        message = self._get(f"/messages/{quote(identifier, safe='')}", {"format": "full"})
        payload = message.get("payload", {})
        headers = {h["name"].lower(): h["value"] for h in reversed(payload.get("headers", ()))}
        content = {"text/plain": [], "text/html": []}
        _collect_text(payload, content)
        labels = set(message.get("labelIds", ()))
        return {
            "id": message["id"],
            "conversation": message["threadId"],
            "received": int(message["internalDate"]) / 1000,
            "in_inbox": "INBOX" in labels and not labels & {"SPAM", "TRASH", "DRAFT"},
            "discarded": bool(labels & {"SPAM", "TRASH"}),
            "readable": not labels & {"SPAM", "TRASH", "DRAFT"},
            "only_sent": "SENT" in labels and "INBOX" not in labels,
            "labels": self._names(labels),
            "sender": _decoded(headers.get("from", "")),
            "subject": _decoded(headers.get("subject", "")),
            "text": "\n".join(content["text/plain"]),
            "html": "\n".join(content["text/html"]),
        }

    def conversation(self, identifier):
        """The labels of each message of a conversation, oldest first."""
        thread = self._get(f"/threads/{quote(identifier, safe='')}", {"format": "minimal"})
        messages = sorted(thread.get("messages", ()), key=lambda m: int(m["internalDate"]))
        return [{"id": m["id"], "labels": self._names(m.get("labelIds", ()))} for m in messages]

    def label_names(self):
        self._read_labels()
        return sorted(self._labels.values())

    def create_label(self, name, color=None):
        body = {"name": name, **({"color": _color(color)} if color else {})}
        self._request("POST", "/labels", body=body, accepted=(200, 409))
        self._read_labels()

    def change_label(self, name, new_name=None, color=None):
        """Another name or another colour. The messages keep the label."""
        body = {**({"name": new_name} if new_name else {}), **({"color": _color(color)} if color else {})}
        self._request("PATCH", f"/labels/{quote(self._identifier(name), safe='')}", body=body)
        self._read_labels()

    def labelled(self, name):
        """Identifiers of every message that has a label, except spam and trash."""
        query = {"labelIds": self._identifier(name), "maxResults": 500}
        return [m["id"] for page in self._pages("/messages", query) for m in page.get("messages", ())]

    def label_colors(self):
        """name -> background colour or None."""
        return {label["name"]: label.get("color", {}).get("backgroundColor")
                for label in self._user_labels()}

    def change_messages(self, messages, add=(), remove=()):
        """The same labels for at most 1,000 messages, all at once."""
        self._request("POST", "/messages/batchModify", accepted=(200, 204), body={
            "ids": list(messages),
            "addLabelIds": [self._identifier(name) for name in add],
            "removeLabelIds": [self._identifier(name) for name in remove],
        })

    def add_labels(self, message, names):
        """All at once, so a message is never half labelled."""
        if not set(names) <= set(self._labels.values()):
            self._read_labels()
        identifiers = {name: identifier for identifier, name in self._labels.items()}
        if not set(names) <= identifiers.keys():
            raise NotFound
        self._request("POST", f"/messages/{quote(message, safe='')}/modify",
                      body={"addLabelIds": [identifiers[name] for name in names]})

    # Labels.

    def _read_labels(self):
        self._labels = {
            label["id"]: label["name"]
            for label in self._user_labels()
        }

    def _user_labels(self):
        return [label for label in self._get("/labels").get("labels", ()) if label.get("type") == "user"]

    def _identifier(self, name):
        for attempt in (1, 2):
            for identifier, known in self._labels.items():
                if known == name:
                    return identifier
            if attempt == 1:
                self._read_labels()
        raise NotFound

    def _names(self, identifiers):
        """The names of the user labels among them. Gmail's own labels stay here."""
        custom = {i for i in identifiers if i.startswith("Label_")}
        if not custom <= self._labels.keys():
            self._read_labels()
        return sorted(self._labels[i] for i in custom if i in self._labels)

    # Requests.

    def _get(self, path, query=None):
        return self._request("GET", path, query)

    def _pages(self, path, query):
        while True:
            page = self._get(path, query)
            yield page
            if not page.get("nextPageToken"):
                return
            query = {**query, "pageToken": page["nextPageToken"]}

    def _request(self, method, path, query=None, body=None, accepted=(200,)):
        url = self._api + path + (f"?{urlencode(query)}" if query else "")
        for attempt in (1, 2):
            try:
                status, answer = call(method, url, json_body=body, headers={
                    "Authorization": f"Bearer {self._access_token(renew=attempt == 2)}"})
            except Unreachable:
                raise GmailUnreachable from None
            if status != 401:
                break
        if status in accepted:
            return json.loads(answer or b"{}")
        if status == 404:
            raise NotFound
        if status == 401 or status == 403 and not _reasons(answer) & RATE_LIMITS:
            raise GmailDenied
        if status in (403, 429) or status >= 500:
            raise GmailUnreachable
        raise RuntimeError(f"Gmail answered {status}")

    def _access_token(self, renew):
        if renew or not self._token or now() >= self._token_ends:
            try:
                status, answer = call("POST", self._token_url, form=urlencode(self._secret).encode())
            except Unreachable:
                raise GmailUnreachable from None
            if status == 429 or status >= 500:
                raise GmailUnreachable
            if status != 200:
                raise GmailDenied
            granted = json.loads(answer)
            self._token = granted["access_token"]
            self._token_ends = now() + granted.get("expires_in", 3600) - 60
        return self._token


def _color(background):
    """Black or white text, whichever is easier to read."""
    red, green, blue = (int(background[i:i + 2], 16) for i in (1, 3, 5))
    light = red * 0.299 + green * 0.587 + blue * 0.114 > 140
    return {"backgroundColor": background, "textColor": "#000000" if light else "#ffffff"}


def _reasons(answer):
    try:
        return {error.get("reason") for error in json.loads(answer)["error"]["errors"]}
    except (ValueError, KeyError, TypeError, AttributeError):
        return set()


def _collect_text(part, content):
    """The text parts, without the attachments, an attached email included."""
    if part.get("filename") or part.get("mimeType", "").lower() == "message/rfc822":
        return
    for child in part.get("parts", ()):
        _collect_text(child, content)
    data = part.get("body", {}).get("data")
    kind = part.get("mimeType", "").lower()
    if not data or kind not in content:
        return
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    declared = "".join(h["value"] for h in part.get("headers", ()) if h["name"].lower() == "content-type")
    charset = re.search(r"charset=[\"']?([\w.:-]+)", declared, re.IGNORECASE)
    for encoding in ("utf-8", charset[1] if charset else "latin-1", "latin-1"):
        try:
            content[kind].append(raw.decode(encoding))
            return
        except (UnicodeDecodeError, LookupError):
            continue


def _decoded(header):
    try:
        header = str(make_header(decode_header(header)))
    except (HeaderParseError, UnicodeError, LookupError, ValueError):
        pass
    # Some encodings give lone surrogates, which neither SQLite nor UTF-8 accept.
    return header.encode(errors="replace").decode()

"""The mailbox, as the rest of the program may use it: a few actions, and none of them sends, deletes,
moves or marks anything. The only labels it creates or adds are those of `labels.py` and of the
owner's labels file. Nothing specific to Gmail goes out, except opaque identifiers.
"""

import threading

from .gmail import GmailDenied, GmailUnreachable, NotFound, PointForgotten
from .labels import COLORS
from .log import log

__all__ = ["Mailbox", "MailboxDown", "NotFound", "PointForgotten", "Refused"]


class MailboxDown(Exception):
    """No access to the mailbox. `cause`: gmail_denied or gmail_unreachable."""

    def __init__(self, cause):
        super().__init__()
        self.cause = cause


class Refused(Exception):
    """An action the mailbox does not do."""


class Mailbox:
    def __init__(self, gmail, labels):
        self._gmail = gmail
        self._labels = labels
        self._lock = threading.Lock()

    def point(self):
        return self._ask(self._gmail.current_point)

    def changes(self, since):
        return self._ask(self._gmail.added_since, since)

    def inbox(self, after):
        return self._ask(self._gmail.inbox_after, after)

    def message(self, identifier):
        message = self._ask(self._gmail.message, identifier)
        return {**message, "labels": self._ours(message["labels"])}

    def search(self, words, sender, after, before, label, count):
        try:
            return self._ask(self._gmail.search, words, sender, after, before, label, count)
        except NotFound:
            return []  # The label was never created.

    def conversation(self, identifier):
        return [{**m, "labels": self._ours(m["labels"])}
                for m in self._ask(self._gmail.conversation, identifier)]

    def labels(self):
        return self._ours(self._ask(self._gmail.label_names))

    def create_label(self, name, color):
        if name not in self._labels or color is not None and color not in COLORS.values():
            raise Refused
        self._ask(self._gmail.create_label, name, color)

    def add_labels(self, message, names):
        if not names or not all(name in self._labels for name in names):
            raise Refused
        self._ask(self._gmail.add_labels, message, names)

    def _ours(self, names):
        return [name for name in names if name in self._labels]

    def _ask(self, action, *arguments):
        try:
            with self._lock:
                return action(*arguments)
        except (GmailDenied, GmailUnreachable) as error:
            cause = "gmail_denied" if isinstance(error, GmailDenied) else "gmail_unreachable"
            log(cause)
            raise MailboxDown(cause) from None

"""The Mail Gatekeeper: the only program with the Gmail secret, without AI.

Three ports: MCP for Hermes, the API of the Absence Summary for the owner's computer, the metrics.
"""

import sqlite3
import time
from pathlib import Path

from .chats import Chats
from .gmail import Gmail
from .labels import Labels
from .log import log, log_error
from .mailbox import Mailbox
from .mcp import Door
from .metrics import Metrics
from .rules import Rules
from .settings import now, setting
from .sorting import Sorter
from .store import Store
from .summary import Summary
from .web import serve


class Gatekeeper:
    def __init__(self):
        folder = Path(setting("MAIL_GATEKEEPER_DATA_DIR", "/data"))
        self._store = Store(folder / "jarvis.db")  # The name from before this program had its own.
        if self._store.fact("first_started") is None:
            self._store.remember("first_started", now())
        first = self._store.fact("first_started")
        self._metrics = Metrics(self._store.fact("last_call", first), self._store.fact("last_progress", first),
                                self._store.fact("unusable_answers", 0))
        self._metrics.pending = self._store.pending_count()
        labels = Labels()
        mailbox = Mailbox(Gmail(), labels)
        self._sorter = Sorter(self._store, mailbox, labels, Rules(folder), self._metrics)
        self._summary = Summary(self._store, mailbox, labels, self._metrics)
        self._door = Door({
            "sorting": (setting("MAIL_GATEKEEPER_SORTING_TOKEN"), self._sorter),
            "summary": (setting("MAIL_GATEKEEPER_SUMMARY_TOKEN"), self._summary),
            "chats": (setting("MAIL_GATEKEEPER_CHATS_TOKEN"), Chats(self._store, mailbox, labels)),
        }, self._called, self._failed)

    def _called(self):
        self._metrics.last_call = now()
        try:
            self._store.remember("last_call", self._metrics.last_call)
        except sqlite3.Error as error:
            log_error("call_not_noted", error)  # What Hermes asked says it better.

    def _failed(self, use, cause):
        if use == "sorting":
            self._metrics.stopped(cause)

    def _answer_metrics(self, method, url, _headers, _body):
        if (method, url.path) == ("GET", "/healthz"):
            return 200, {}
        if (method, url.path) == ("GET", "/metrics"):
            return 200, self._metrics.text()
        return 404, {"error": "not_found"}

    def run(self):
        tick = float(setting("MAIL_GATEKEEPER_TICK", "30"))
        serve(int(setting("MAIL_GATEKEEPER_METRICS_PORT", "9090")), self._answer_metrics)
        serve(int(setting("MAIL_GATEKEEPER_API_PORT", "8080")), self._summary.answer)
        serve(int(setting("MAIL_GATEKEEPER_MCP_PORT", "8090")), self._door.answer)
        log("gatekeeper_started")
        while True:
            try:
                self._store.forget_old(now())
                self._summary.tick()
            except Exception as error:
                log_error("tick_failed", error)
            time.sleep(tick)


def run():
    Gatekeeper().run()

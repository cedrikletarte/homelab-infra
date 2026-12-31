"""The Absence Summary: a few sentences on the important emails since the last one that was read.

Hermes writes it ahead of time, in a job of its own, from all the messages at once. This module says
when there is something to write, checks the text, and falls back on a fixed sentence.

One file holds it, in memory only (a tmpfs), replaced each time it is written and deleted once read
or after 7 days. Its version names the last message it covers, so marking a version as read never
hides a message that arrived after it.
"""

import json
import os
import re
import secrets
import threading
from pathlib import Path

from .labels import ACTION, CHECK
from .log import log, log_error
from .mailbox import MailboxDown, NotFound
from .mcp import ToolError, same, text_of, tool
from .prompts import SUMMARY
from .settings import now, setting
from .text import body_of, cut, quoted, size

PERIOD = 7 * 86400
KEPT = 7 * 86400
STOPPED_AFTER = 3600
MAX_SENTENCES = 5
# While emails wait to be sorted, so that a backlog does not write the summary again at each run.
MAX_WAIT = 30 * 60
# Without a text from Hermes for this long after that, the fixed sentence is served meanwhile.
PATIENCE = 15 * 60
MAX_RUNS = 3
# Hermes cuts the result of a tool at 50,000 characters.
MAX_TOLD = 40000

# What is mentioned, in this order: what the model is told, then the counted form in each language.
MENTIONED = {
    ACTION: ("requires an action",
             ("message that requires an action", "messages that require an action"),
             ("message à traiter", "messages à traiter")),
    "security": ("security of an account",
                 ("security message", "security messages"),
                 ("message de sécurité", "messages de sécurité")),
    "personal": ("personal message",
                 ("personal message", "personal messages"),
                 ("message personnel", "messages personnels")),
    "appointment": ("appointment",
                    ("message about an appointment", "messages about appointments"),
                    ("message de rendez-vous", "messages de rendez-vous")),
}
NOTHING = {
    "en": "Nothing requires your attention, sir.",
    "fr": "Rien ne requiert votre attention, monsieur.",
}
STOPPED = {
    "en": "Sir, the sorting of your email has stopped, so I may not know everything.",
    "fr": "Monsieur, le tri de vos courriels est arrêté, et je ne sais peut-être pas tout.",
}

_DIGIT = "zero|one|two|three|four|five|six|seven|eight|nine|zéro|un|une|deux|trois|quatre|cinq|sept|huit|neuf"
# Better a fixed sentence than a code read aloud: these refuse too much rather than too little.
FORBIDDEN = [re.compile(pattern, flags) for pattern, flags in [
    (r"://|\bwww\.", re.IGNORECASE),
    (r"\b[\w-]+\.[a-z]{2,}\b", re.IGNORECASE),  # A domain name.
    (r"@|\barobase\b|\b(?:dot|point) (?:com|ca|org|net|fr)\b", re.IGNORECASE),
    (r"\d{4}", 0),                                         # Digits in a row: a code, a year too.
    (r"\d{3}[\s.-]\d{3}", 0),
    (r"(?:\d[\s().-]*){7}", 0),                            # A phone number.
    (r"(?:\b\d[\s,.-]+){3}\d\b", 0),                       # Digits one by one.
    (r"\b(?=[\w-]*\d)(?=[\w-]*[a-z])(?!\d{1,2}h\d{2}\b)[\w-]{5,}\b", re.IGNORECASE),  # Letters and digits.
    (r"\b[A-Z]{3,}-[A-Z]{3,}\b|\b[A-Z]{6,}\b", 0),
    (rf"\b(?:(?:{_DIGIT})[\s,-]+){{3}}(?:{_DIGIT})\b", re.IGNORECASE),
]]


class Batch:
    """What one job of Hermes summarizes."""

    def __init__(self, covers, last_read, groups, to_check):
        self.reference = secrets.token_hex(4)
        self.covers = covers
        self.last_read = last_read
        self.fixed = _with_count(_counts(groups), to_check)
        self.to_check = to_check
        self.messages = sum(map(len, groups.values()))
        self.emails = _told(groups)
        self.refused = False


class Summary:
    def __init__(self, store, mailbox, labels, metrics):
        self._store = store
        self._mailbox = mailbox
        self._labels = labels
        self._metrics = metrics
        self._token = setting("MAIL_GATEKEEPER_API_TOKEN")
        self._file = Path(setting("MAIL_GATEKEEPER_SUMMARY_FILE", "/run/mail-gatekeeper/summary.json"))
        self._lock = threading.RLock()  # The file.
        self._writing = threading.RLock()  # Taken first. The API never waits for it, nor for Gmail.
        self._batch = None
        self._runs = (0, 0)  # (last important message, runs without a text since it arrived)
        self._wanted_since = self._ready_since = None
        self.tools = [
            tool("read_important_emails", "The emails to summarize, with a reference, or done when there is none."),
            tool("submit_summary", SUMMARY, {
                "reference": {"type": "string", "description": "The reference given with the emails."},
                "en": {"type": "string"}, "fr": {"type": "string"},
            }, ("reference", "en", "fr")),
        ]

    # When there is something to write.

    def waiting(self):
        """1 when Hermes has a summary to write, or 0."""
        with self._writing:
            self._batch = None
            missing, rows, last_read = self._state(final=True)
            if not missing or not self._is_ready():
                return 0
            newest, runs = self._runs
            runs = runs if newest == missing else 0
            if runs >= MAX_RUNS:
                return 0
            batch = Batch(rows[-1][0], last_read, *self._read_messages(rows))
            if not batch.emails:
                self._save(batch, batch.fixed)
                return 0
            self._runs = (missing, runs + 1)
            self._batch = batch
            return 1

    def tick(self):
        """Serves the fixed sentence when Hermes did not write in time."""
        with self._writing:
            with self._lock:
                self._current()  # Deletes it after 7 days.
            missing, rows, last_read = self._state(final=False)
            if not missing:
                self._wanted_since = self._ready_since = None
            elif self._is_ready() and now() - self._ready_since >= PATIENCE:
                try:
                    batch = Batch(rows[-1][0], last_read, *self._read_messages(rows))
                except MailboxDown:
                    return
                self._save(batch, batch.fixed, final=False)

    def _is_ready(self):
        """Whether the sorting is over, or was waited for long enough."""
        self._wanted_since = self._wanted_since or now()
        if not self._store.pending_count() or now() - self._wanted_since >= MAX_WAIT:
            self._ready_since = self._ready_since or now()
        return bool(self._ready_since)

    def _state(self, final):
        """(last important message missing from the summary, messages since the last read, last read).

        With `final`, a fixed sentence served meanwhile counts for nothing."""
        with self._lock:
            current = self._current()
            last_read = self._last_read()
        if current and final and not current["final"]:
            current = None
        rows = self._store.sorted_after(last_read, now() - PERIOD)
        return _missing(rows, current["covers"] if current else last_read), rows, last_read

    def _read_messages(self, rows):
        """The messages to mention, by reason, and how many to check. Their labels of now decide."""
        groups = {reason: [] for reason in MENTIONED}
        to_check = 0
        for _, identifier, _ in rows:
            try:
                message = self._mailbox.message(identifier)
            except NotFound:
                continue
            if message["discarded"]:
                continue
            labels = self._labels.identifiers(message["labels"])
            reason = next((r for r in MENTIONED if r in labels), None)
            if reason:
                groups[reason].append(message)
            elif CHECK in labels:
                to_check += 1
        return {reason: messages for reason, messages in groups.items() if messages}, to_check

    # What Hermes calls.

    def call(self, name, arguments):
        with self._writing:
            if name == "submit_summary":
                return self._submit(**{k: arguments.get(k) for k in ("reference", "en", "fr")})
            if not self._batch:
                return text_of({"done": True})
            return text_of({"reference": self._batch.reference, "emails": self._batch.emails})

    def _submit(self, reference, en, fr):
        batch = self._batch
        if not batch or reference != batch.reference:
            raise ToolError("Refused: this reference is not the current one. Stop here.")
        texts = {"en": en, "fr": fr}
        reasons = [f"{language}: {reason}" for language, text in texts.items()
                   if (reason := _refusal(text, MAX_SENTENCES - bool(batch.to_check)))]
        if reasons:
            log("summary_refused")
            if not batch.refused:
                batch.refused = True
                raise ToolError(f"Refused. {' '.join(reasons)} Correct it and submit once more.")
            self._save(batch, batch.fixed)
            raise ToolError("Refused twice. Stop here.")
        texts = {language: " ".join(text.split()) for language, text in texts.items()}
        self._save(batch, _with_count(texts, batch.to_check), by="hermes")
        return "Accepted. Stop here."

    def _save(self, batch, texts, by="fixed", final=True):
        if batch is self._batch:  # Not when `tick` writes while Hermes does.
            self._batch = None
        summary = {"covers": batch.covers, "written": now(), "texts": texts, "final": final}
        with self._lock:
            # Otherwise the owner read the previous one meanwhile: the next run starts from there.
            if self._last_read() != batch.last_read:
                return
            self._write_file(summary)
        self._wanted_since = self._ready_since = None
        if texts:
            self._metrics.summary_written(by)
        log("summary_written", by=by, messages=batch.messages, to_check=batch.to_check)

    # The file.

    def _current(self):
        try:
            summary = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except ValueError as error:
            log_error("summary_damaged", error)
            summary = None
        if summary is None or now() - summary["written"] >= KEPT:
            self._file.unlink()
            return None
        return summary

    def _write_file(self, summary):
        temporary = self._file.with_suffix(".new")
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump(summary, file, ensure_ascii=False)
        temporary.replace(self._file)

    def _last_read(self):
        return self._store.fact("last_read", 0)

    # The API, for the owner's computer.

    def answer(self, method, url, headers, body):
        if not same(headers.get("Authorization") or "", f"Bearer {self._token}"):
            return 401, {"error": "unauthorized"}
        if (method, url.path) == ("GET", "/summary"):
            shown = self._show()
            return (200, shown) if shown else (503, {"error": "not_ready"})
        if (method, url.path) == ("POST", "/summary/read"):
            version = body.get("version") if isinstance(body, dict) else None
            return (200, {}) if self._mark_read(version) else (409, {"error": "unknown_version"})
        return 404, {"error": "not_found"}

    def _show(self):
        """None when there is something to say, but not written yet: silence would mislead."""
        with self._lock:
            summary = self._current()
            last_read = self._last_read()
            if not summary and _missing(self._store.sorted_after(last_read, now() - PERIOD), last_read):
                return None
        shown = summary and summary["texts"]
        texts = shown or NOTHING
        if now() - self._metrics.last_progress > STOPPED_AFTER:
            texts = {language: f"{STOPPED[language]} {text}" for language, text in texts.items()}
        return {
            "nothing": not shown,
            "version": self._version(summary["covers"]) if shown else None,
            "written": summary["written"] if shown else None,
            **texts,
        }

    def _version(self, position):
        # With the database's identity: after a lost database, an old version means nothing.
        return f"{self._store.identity()}-{position}"

    def _mark_read(self, version):
        identity, _, position = version.rpartition("-") if isinstance(version, str) else ("", "", "")
        if identity != self._store.identity() or not re.fullmatch(r"[0-9]{1,15}", position):
            return False
        with self._lock:
            if int(position) > self._store.last_position():
                return False
            self._store.remember("last_read", max(self._last_read(), int(position)))
            # Also when a newer one replaced it: what remains to say is written at the next run.
            self._file.unlink(missing_ok=True)
        log("summary_read")
        return True


def _missing(rows, covered):
    """The position of the last message to mention or to count that is not covered, or None."""
    return next((position for position, _, labels in reversed(rows)
                 if position > covered and {*MENTIONED, CHECK} & set(labels)), None)


def _told(groups):
    """The emails as the model gets them, or None when there is none, or too many to be useful."""
    messages = [(MENTIONED[reason][0], m) for reason, found in groups.items() for m in found]
    if not messages:
        return None
    emails = [{"about": about, "from": cut(m["sender"], 200), "subject": cut(m["subject"], 300), "text": ""}
              for about, m in messages]
    room = (MAX_TOLD - size(quoted(emails)) - 100) // len(emails)  # Shared equally.
    if room < 100:
        log("too_many_emails", count=len(emails))
        return None  # Counting them all is better than leaving some out.
    for email, (_, message) in zip(emails, messages):
        email["text"] = cut(body_of(message), room)
    return emails


def _refusal(text, max_sentences):
    """Why a text cannot be read aloud, or None."""
    if not isinstance(text, str) or not text.strip():
        return "The text is missing."
    if any(pattern.search(text) for pattern in FORBIDDEN):
        return ("No code, number of four digits or more, link, address, phone number, "
                "nor word in capitals of six letters or more.")
    if _sentences(text) > max_sentences:
        return "At most four sentences."
    return None


def _sentences(text):
    text = re.sub(r"\b(Mrs?|Ms|Dr|Drs|St|Prof|M|Mme|Mlle|Me)\.", r"\1", text)
    text = re.sub(r"\b([ap])\.m\.(?=\s+[a-z])", r"\1m", text)
    return len([s for s in re.split(r"[.!?…]+[\"”’»)]*(?:\s|$)", text) if s.strip()])


def _counts(groups):
    """The fixed sentence: how many messages of each kind."""
    if not groups:
        return {"en": "", "fr": ""}
    forms = [(len(messages), MENTIONED[reason]) for reason, messages in groups.items()]
    return {
        "en": f"Sir, you have received {_enumerated([_counted(n, f[1]) for n, f in forms], 'and')}.",
        "fr": f"Monsieur, vous avez reçu {_enumerated([_counted(n, f[2]) for n, f in forms], 'et')}.",
    }


def _with_count(texts, to_check):
    """The texts, and how many messages remain to be checked. None when there is nothing to say."""
    count = _count_to_check(to_check)
    texts = {language: " ".join(filter(None, (texts[language], count[language]))) for language in texts}
    return texts if any(texts.values()) else None


def _count_to_check(count):
    if not count:
        return {"en": "", "fr": ""}
    return {
        "en": _counted(count, ("message remains to be checked.", "messages remain to be checked.")),
        "fr": _counted(count, ("message reste à vérifier.", "messages restent à vérifier.")),
    }


def _counted(count, forms):
    return f"{count} {forms[count > 1]}"


def _enumerated(items, word):
    return f" {word} ".join(filter(None, (", ".join(items[:-1]), items[-1])))

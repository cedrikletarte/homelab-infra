"""Sorts the new messages with Hermes: it gives an opinion, this module decides the labels.

A run is what one job of Hermes does. It starts when the script before the job asks what waits, and
offers a few messages one after the other. A message is never touched twice.
"""

import secrets
import threading

from .labels import ACTION, CHECK, NEVER_ACTION, NONE, STANDALONE, UNCERTAIN
from .log import log, log_error
from .mailbox import MailboxDown, NotFound, PointForgotten
from .mcp import ToolError, text_of, tool
from .prompts import sorting
from .settings import now
from .text import body_of, cut

READ_AGAIN = 7 * 86400
# A hostile message may influence the next ones, but only in the same run.
PER_RUN = 5
# A message that failed in this many runs, while others succeeded, is left to the owner.
MAX_FAILURES = 3
MAX_GROUPS = 2
MAX_HEADER = 1000
# In bytes. Five of them and the instructions stay well under the model's context.
MAX_TEXT = 20000


class Run:
    def __init__(self):
        self.served = 0
        self.settled = 0
        self.valid = 0
        self.failed = []
        self.tried = set()
        self.ready = None  # The next message, already read.
        self.current = None  # (reference, message)
        self.refused = False  # The first answer for the current message was invalid.


class Sorter:
    def __init__(self, store, mailbox, labels, rules, metrics):
        self._store = store
        self._mailbox = mailbox
        self._labels = labels
        self._rules = rules
        self._metrics = metrics
        self._lock = threading.RLock()
        self._run = None
        self._natures = [*labels.natures, NONE, UNCERTAIN]
        self._groups = list(labels.groups)
        groups = {"type": "array", "maxItems": MAX_GROUPS if self._groups else 0}
        if self._groups:  # An empty enumeration is not a valid schema.
            groups["items"] = {"type": "string", "enum": self._groups}
        self.tools = [
            tool("next_email", "The next email to sort, with its reference, or done when none is left. "
                               "The first one comes with the owner's own rules."),
            tool("classify", sorting(labels), {
                "reference": {"type": "string", "description": "The reference given with the email."},
                "nature": {"type": "string", "enum": self._natures},
                "groups": groups,
                "action_required": {"type": "boolean"},
            }, ("reference", "nature", "groups", "action_required")),
        ]

    # What Hermes calls.

    def waiting(self):
        """Closes the last run and starts another one. Returns how many messages wait."""
        with self._lock:
            self._close()
            rules = self._rules.read()
            self._metrics.rules_readable = self._rules.readable
            self._collect()
            if rules is None:
                self._metrics.stopped("no_rules")
                return 0
            self._run = Run()
            self._run.ready = self._find()
            if not self._run.ready:
                self._finish()
                return 0
            log("run_started")
            return self._count()

    def call(self, name, arguments):
        with self._lock:
            return self._next() if name == "next_email" else self._classify(**_known(arguments))

    # A run.

    def _next(self):
        run = self._run
        if run and run.current:
            raise ToolError(f"Classify the email {run.current[0]} first.")
        message = None
        if run and run.served < PER_RUN:
            message = run.ready or self._find()
            run.ready = None
        if not message:
            if run and run.served < PER_RUN:
                self._finish()
            return text_of({"done": True})
        run.served += 1
        run.refused = False
        run.current = (secrets.token_hex(4), message)
        rules = {"owner_rules": self._rules.read()} if run.served == 1 else {}
        return text_of({"reference": run.current[0], **rules, "email": {
            "from": cut(message["sender"], MAX_HEADER), "subject": cut(message["subject"], MAX_HEADER),
            "text": cut(body_of(message), MAX_TEXT)}})

    def _classify(self, unknown=(), reference=None, nature=None, groups=None, action_required=None):
        run = self._run
        if not run or not run.current or reference != run.current[0]:
            raise ToolError("Refused: this reference is not the current one. Call next_email.")
        message = run.current[1]
        wrong = [f"unknown argument {name}" for name in unknown]
        if nature not in self._natures:
            wrong.append(f"nature must be one of {', '.join(self._natures)}")
        if not isinstance(groups, list) or len(groups) > MAX_GROUPS or \
                not all(isinstance(g, str) and g in self._groups for g in groups):
            wrong.append(f"groups must be a list of at most {MAX_GROUPS} among: {', '.join(self._groups)}")
        if not isinstance(action_required, bool):
            wrong.append("action_required must be true or false")
        if wrong:
            log("invalid_answer", message=message["id"])
            if not run.refused:
                run.refused = True
                raise ToolError(f"Refused: {'; '.join(wrong)}. Try once more.")
        run.current = None  # Whatever follows: a message whose labels fail waits for the next run.
        if wrong:
            self._label(message, [CHECK])
            self._metrics.unusable(self._store.count("unusable_answers"))
        else:
            self._label(message, self._decide(message, nature, groups, action_required))
            self._store.remember("unusable_answers", 0)
            self._metrics.unusable(0)
            run.valid += 1
        run.settled += 1
        self._progress()
        more = run.served < PER_RUN and self._count()
        verdict = "Refused twice: the owner will check this email." if wrong else "Classified."
        return f"{verdict} {'Call next_email.' if more else 'Nothing left: stop here.'}"

    def _close(self):
        """The message Hermes left without an answer failed, and so did those Gmail could not give."""
        run, self._run = self._run, None
        if not run:
            return
        if run.current:
            identifier = run.current[1]["id"]
            log("left_without_answer", message=identifier)
            run.failed.append(identifier)
            self._store.postpone(identifier, now())
        if run.valid:
            for identifier in run.failed:
                self._count_failure(identifier)
        if not run.settled and (run.current or run.ready):
            self._metrics.stopped("no_answer")

    def _finish(self):
        """No message is left, or only some that Gmail cannot give."""
        if self._run.failed and not self._run.settled:
            self._metrics.stopped("gmail_unreachable")
        else:
            self._progress()

    def _progress(self):
        done = now()
        self._store.remember("last_progress", done)
        self._metrics.progressed(done)
        self._count()

    def _count(self):
        self._metrics.pending = self._store.pending_count()
        return self._metrics.pending

    # The messages.

    def _collect(self):
        """Notes the new messages of the inbox, and the point up to which it was read.

        Without a point, this is either the very first start, and the past is left alone, or the
        database was lost: labels in the mailbox tell the two apart.
        """
        point = self._store.fact("point")
        try:
            if point is not None:
                try:
                    self._store.collect(*self._mailbox.changes(point))
                    return
                except PointForgotten:
                    log("history_forgotten")
            again = point is not None or bool(self._mailbox.labels())
            point = self._mailbox.point()
            self._store.collect(point, self._mailbox.inbox(now() - READ_AGAIN) if again else [])
        finally:
            self._count()

    def _find(self):
        """The next message that needs an opinion. Settles those that do not."""
        run = self._run
        for identifier in self._store.pending():
            if identifier in run.tried:
                continue
            run.tried.add(identifier)
            try:
                message = self._mailbox.message(identifier)
            except NotFound:
                self._store.drop(identifier)
                continue
            except MailboxDown:
                self._mailbox.labels()  # Raises too, unless this message alone is the problem.
                self._store.postpone(identifier, now())
                run.failed.append(identifier)
                continue
            if message["labels"]:
                # By a run that was interrupted, before the database was lost, or by the owner.
                self._store.sorted(message, self._labels.identifiers(message["labels"]), now())
            elif not message["in_inbox"]:
                self._store.drop(identifier)
            else:
                return message
        return None

    def _decide(self, message, nature, groups, action):
        """The labels to add. These rules are not left to the model."""
        groups = [group for group in self._groups if group in groups]
        earlier_nature, earlier_groups = self._conversation(message)
        if nature not in STANDALONE:
            nature = earlier_nature or nature
        groups = earlier_groups or groups
        if nature == UNCERTAIN or nature == NONE and not groups:
            return [CHECK, *groups]
        labels = groups if nature == NONE else [nature, *groups]
        return [*labels, ACTION] if action and nature not in NEVER_ACTION else labels

    def _conversation(self, message):
        """The nature and the groups on the oldest message that has some, read in the mailbox: the
        owner's corrections count."""
        try:
            conversation = self._mailbox.conversation(message["conversation"])
        except NotFound:
            return None, []
        names = [other["labels"] for other in conversation]
        return (next(filter(None, map(self._labels.nature, names)), None),
                next(filter(None, map(self._labels.groups_of, names)), []))

    def _label(self, message, labels):
        names = self._labels.names(labels)
        try:
            missing = set(names) - set(self._mailbox.labels())
            for name in names:
                if name in missing:
                    self._mailbox.create_label(name, self._labels.color(name))
            self._mailbox.add_labels(message["id"], names)
        except NotFound:
            self._store.drop(message["id"])  # Deleted meanwhile.
            return
        self._store.sorted(message, labels, now())
        log("message_sorted", message=message["id"])

    def _count_failure(self, identifier):
        if self._store.failed(identifier) < MAX_FAILURES:
            return
        log("message_given_up", message=identifier)
        try:
            message = self._mailbox.message(identifier)
            if message["labels"]:
                self._store.sorted(message, self._labels.identifiers(message["labels"]), now())
            else:
                self._label(message, [CHECK])
        except NotFound:
            self._store.drop(identifier)
        except Exception as error:
            log_error("message_failed", error, message=identifier)


def _known(arguments):
    names = ("reference", "nature", "groups", "action_required")
    return {**{k: v for k, v in arguments.items() if k in names},
            "unknown": sorted(set(arguments) - set(names))}

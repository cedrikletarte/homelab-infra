"""The metrics Prometheus reads. Never a sender, a subject nor a label."""

import threading

CAUSES = ("gmail_denied", "gmail_unreachable", "no_answer", "no_rules", "internal_error")
SUMMARIES = ("hermes", "fixed")


class Metrics:
    """Set as things happen, so that a scrape never waits for the database."""

    def __init__(self, last_call, last_progress, unusable):
        self._lock = threading.Lock()
        self._cause = None
        self._summaries = dict.fromkeys(SUMMARIES, 0)
        self._unusable = unusable
        self.last_call = last_call
        self.last_progress = last_progress
        self.pending = 0
        self.rules_readable = True

    def stopped(self, cause):
        with self._lock:
            self._cause = cause

    def progressed(self, when):
        with self._lock:
            self._cause = None
            self.last_progress = when

    def unusable(self, count):
        self._unusable = count

    def summary_written(self, by):
        with self._lock:
            self._summaries[by] += 1

    def text(self):
        with self._lock:
            lines = [
                *_metric("last_call_timestamp_seconds", "gauge",
                         "When Hermes last called; before the first time, when the program first started.",
                         {"": f"{self.last_call:.3f}"}),
                *_metric("last_progress_timestamp_seconds", "gauge",
                         "When a message was last sorted, or none was waiting.", {"": f"{self.last_progress:.3f}"}),
                *_metric("sorting_stopped", "gauge", "1 for what stops the sorting.",
                         {f'{{cause="{c}"}}': int(c == self._cause) for c in CAUSES}),
                *_metric("unusable_answers", "gauge", "Messages in a row left to the owner after invalid answers.",
                         {"": self._unusable}),
                *_metric("rules_readable", "gauge", "Whether the file of sorting rules is readable.",
                         {"": int(self.rules_readable)}),
                *_metric("pending_messages", "gauge", "Messages that wait to be sorted.", {"": self.pending}),
                *_metric("summaries_total", "counter", "Absence Summaries, by who wrote the text.",
                         {f'{{by="{by}"}}': n for by, n in self._summaries.items()}),
            ]
        return "\n".join(lines) + "\n"


def _metric(name, kind, description, values):
    yield f"# HELP mail_gatekeeper_{name} {description}"
    yield f"# TYPE mail_gatekeeper_{name} {kind}"
    for suffix, value in values.items():
        yield f"mail_gatekeeper_{name}{suffix} {value}"

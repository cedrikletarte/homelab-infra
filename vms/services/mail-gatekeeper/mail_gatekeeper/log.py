"""Logs without any content of an email: identifiers, durations and causes only.

An exception's message can quote the data that caused it, so only its type and place are logged.
"""

import sys
import threading
import traceback


def log(event, **fields):
    print(" ".join([event, *(f"{key}={value}" for key, value in fields.items())]), flush=True)


def log_error(event, error, **fields):
    frames = traceback.extract_tb(error.__traceback__)
    place = f"{frames[-1].filename.rpartition('/')[2]}:{frames[-1].lineno}" if frames else "unknown"
    log(event, **fields, error=type(error).__name__, at=place)


def keep_exceptions_silent():
    """An exception nobody caught follows the same rule."""
    sys.excepthook = lambda kind, error, trace: log_error("crash", error)
    threading.excepthook = lambda args: log_error("thread_crash", args.exc_value)

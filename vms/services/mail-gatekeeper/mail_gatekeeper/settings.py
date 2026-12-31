"""Settings, from the environment, and the clock."""

import os
import time
from pathlib import Path


def setting(name, default=None):
    """An empty variable counts as absent. Without a default, the setting is required."""
    value = os.environ.get(name) or default
    if value is None:
        raise SystemExit(f"The setting {name} is missing")
    return value


def now():
    """The time in seconds. Tests move it with a file that holds an offset."""
    offset_file = os.environ.get("MAIL_GATEKEEPER_CLOCK_OFFSET_FILE")
    return time.time() + (float(Path(offset_file).read_text()) if offset_file else 0)

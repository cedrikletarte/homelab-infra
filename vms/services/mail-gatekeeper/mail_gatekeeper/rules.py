"""The owner's sorting rules: a Markdown file in plain language, read before each run."""

from pathlib import Path

from .log import log, log_error
from .settings import setting

# Leaves most of the model's context to the email.
MAX_SIZE = 12 * 1024


class Rules:
    def __init__(self, folder):
        self._file = Path(setting("MAIL_GATEKEEPER_RULES_FILE", "/rules/mail-rules.md"))
        self._last_valid = folder / "mail-rules.last-valid.md"
        self.readable = True

    def read(self):
        """The rules, or their last valid version. None when there never was one."""
        text = _valid(self._file)
        if self.readable != (text is not None):
            log("rules_readable" if text else "rules_unreadable")
        self.readable = text is not None
        if text is None:
            return _valid(self._last_valid)
        if text != _valid(self._last_valid):
            temporary = self._last_valid.with_suffix(".new")
            temporary.write_text(text, encoding="utf-8")
            temporary.replace(self._last_valid)
        return text


def _valid(path):
    try:
        with path.open("rb") as file:
            data = file.read(MAX_SIZE + 1)
        text = data.decode("utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        log_error("file_unreadable", error)
        return None
    if len(data) > MAX_SIZE or not text.strip() or "\0" in text or text.startswith("$ANSIBLE_VAULT"):
        return None
    return text

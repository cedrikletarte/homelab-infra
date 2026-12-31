"""The labels: English identifiers for the code, French names for the mailbox.

A message gets one nature (what it is), any number of groups (whom it is about: a school, an
employer) and "action" when it expects one. The groups are private: they only exist in the owner's
labels file, which can also rename, redefine and colour the others.
"""

import json
import re
from pathlib import Path

from .log import log
from .settings import setting

# Where the labels were until version 0.2: only `relabel` still knows it, to move them.
OLD_PREFIX = "Jarvis/"
ACTION, CHECK, UNCERTAIN, NONE = "action", "check", "uncertain", "none"

# In order of priority: when several fit, the first one wins.
NATURES = {
    "security": ("Sécurité", "access to an account (sign-in, code, password)."),
    "invoice": ("Factures", "proof of an amount due or paid (invoice, receipt, statement, refund)."),
    "appointment": ("Rendez-vous", "a dated and confirmed event (appointment, reservation, ticket, trip)."),
    "order": ("Commandes", "the progress of a purchase (confirmation, shipping, delivery, return)."),
    "admin": ("Administratif",
              "an official message, or one about a contract (bank, government, insurance, health, housing)."),
    "personal": ("Personnel", "written by a real person, for the owner."),
    "newsletter": ("Infolettres", "content to read that the owner subscribed to."),
    "promotion": ("Promotions", "aims to make the owner buy something."),
    "notification": ("Notifications",
                     "an automatic message from a service, with no consequence if it is not read."),
}
OTHERS = {ACTION: "À traiter", CHECK: "À vérifier"}

# These keep their own nature in a conversation that has another one.
STANDALONE = {"security", "invoice"}
# An expected action is a commercial trick there.
NEVER_ACTION = {"promotion", "newsletter"}

# Gmail refuses any colour outside its own palette. These belong to it.
COLORS = {
    "red": "#fb4c2f", "orange": "#ffad47", "yellow": "#fad165", "green": "#16a766", "mint": "#43d692",
    "blue": "#4a86e8", "purple": "#a479e2", "pink": "#f691b3", "grey": "#999999", "brown": "#7a4706",
    "light orange": "#ffd6a2", "light green": "#b9e4d0", "light blue": "#a4c2f4",
    "light purple": "#d0bcf1", "light pink": "#fbc8d9", "light grey": "#cccccc",
    "dark green": "#0b804b", "dark blue": "#285bac", "dark purple": "#653e9b", "dark pink": "#b65775",
}
# Leaves most of the model's context to the rules and the email.
MAX_DEFINITION = 400
MAX_GROUPS = 20


class Labels:
    """Read once, at the start: an invalid file stops the server rather than mislabel the mailbox."""

    def __init__(self):
        file = _read(Path(setting("MAIL_GATEKEEPER_LABELS_FILE", "/rules/mail-labels.json")))
        base, groups = file.get("base", {}), file.get("groups", {})
        if set(file) - {"base", "groups"} or not isinstance(base, dict) or not isinstance(groups, dict):
            _refuse('only "base" and "groups" are expected, each an object')
        if unknown := set(base) - {*NATURES, *OTHERS}:
            _refuse(f"unknown in base: {', '.join(sorted(unknown))}")
        if len(groups) > MAX_GROUPS:
            _refuse(f"more than {MAX_GROUPS} groups")
        for identifier in groups:
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", identifier) or \
                    identifier in {*NATURES, *OTHERS, UNCERTAIN, NONE}:
                _refuse(f"invalid group identifier: {identifier}")
        self._names, self._colors, definitions = {}, {}, {}
        defaults = {**NATURES, **{i: (None, None) for i in groups}, **{i: (n, "") for i, n in OTHERS.items()}}
        for identifier, (name, definition) in defaults.items():
            chosen = {**base, **groups}.get(identifier, {})
            if not isinstance(chosen, dict) or set(chosen) - {"name", "definition", "color"}:
                _refuse(f"{identifier}: only name, definition and color are expected")
            name, definition = chosen.get("name", name), chosen.get("definition", definition)
            if not isinstance(name, str) or not name.strip() or name != name.strip():
                _refuse(f"{identifier}: invalid name")
            if not isinstance(definition, str) or len(definition) > MAX_DEFINITION or "\n" in definition \
                    or identifier not in OTHERS and not definition.strip():
                _refuse(f"{identifier}: invalid definition")
            if chosen.get("color") not in {None, *COLORS}:
                _refuse(f"{identifier}: unknown color")
            self._names[identifier] = name
            self._colors[name] = COLORS.get(chosen.get("color"))
            definitions[identifier] = definition
        if len({name.lower() for name in self._names.values()}) < len(self._names):
            _refuse("two labels have the same name")
        self.natures = {i: definitions[i] for i in NATURES}
        self.groups = {i: definitions[i] for i in groups}

    def __contains__(self, name):
        """Whether Jarvis may use this label: the limit of what it changes in the mailbox."""
        return isinstance(name, str) and name in self._colors

    def all_names(self):
        return list(self._names.values())

    def names(self, identifiers):
        return [self._names[i] for i in identifiers]

    def color(self, name):
        return self._colors[name]

    def identifiers(self, names):
        """In order of priority. An unknown name is left out."""
        return [i for i, name in self._names.items() if name in names]

    def nature(self, names):
        return next((i for i in self.identifiers(names) if i in self.natures), None)

    def groups_of(self, names):
        return [i for i in self.identifiers(names) if i in self.groups]


def _read(path):
    try:
        file = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        log("no_labels_file")
        return {}
    except (OSError, ValueError):
        _refuse("not readable, or not JSON")
    return file if isinstance(file, dict) else _refuse("not an object")


def _refuse(reason):
    raise SystemExit(f"Labels file: {reason}")

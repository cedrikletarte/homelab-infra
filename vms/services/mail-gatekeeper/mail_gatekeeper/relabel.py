"""Reorganizes the labels of the whole mailbox, once. It runs by hand, in the gatekeeper's container.

    python -m mail_gatekeeper relabel state   prints the user labels, and which messages have them
    python -m mail_gatekeeper relabel change  makes the changes read on the standard input

`state` changes nothing: it is the backup, and what a plan starts from. `change` reads JSON:

    {"rename": {"Jarvis/Factures": "Factures"}, "color": {"Factures": "green"},
     "messages": [{"add": ["Factures"], "remove": [], "ids": ["..."]}]}

As with the gatekeeper, only Jarvis's labels change (and those under Jarvis/, where they were until
version 0.2), and nothing is sent, deleted, archived or marked. The whole plan is checked before the
first change. Each finished step is printed; after an interruption, the same plan can run again. The
reverse plan goes back.
"""

import json
import sys

from .gmail import Gmail, GmailDenied, GmailUnreachable, NotFound
from .labels import COLORS, OLD_PREFIX, Labels

BATCH = 1000


def run(action):
    try:
        _state(Gmail()) if action == "state" else _change(Gmail(), json.load(sys.stdin))
    except (GmailDenied, GmailUnreachable, NotFound) as error:
        sys.exit(f"Stopped: {type(error).__name__}. What was printed is done; the same plan can run again.")


def _state(gmail):
    colors = gmail.label_colors()
    print(json.dumps({name: {"color": color, "ids": gmail.labelled(name)} for name, color in colors.items()}))


def _change(gmail, plan):
    renames, colors, groups = _checked(plan, Labels())
    existing = set(gmail.label_names())
    for old, new in renames.items():
        if old in existing and new in existing:
            sys.exit("Refused: a new name is already taken")
    for old, new in renames.items():
        if old in existing:
            gmail.change_label(old, new_name=new)
            _done("renamed", 1)
    existing = set(gmail.label_names())
    for name in {**colors, **{name: None for group in groups for name in group["add"]}}:
        if name not in existing:
            gmail.create_label(name, COLORS.get(colors.get(name)))
            _done("created", 1)
        elif name in colors:
            gmail.change_label(name, color=COLORS[colors[name]])
            _done("coloured", 1)
    for group in groups:
        for start in range(0, len(group["ids"]), BATCH):
            messages = group["ids"][start:start + BATCH]
            gmail.change_messages(messages, group["add"], group["remove"])
            _done("messages", len(messages))


def _checked(plan, labels):
    """(renames, colours, groups of messages), or stops when anything in the plan is not allowed."""
    try:
        renames, colors = dict(plan.get("rename", {})), dict(plan.get("color", {}))
        groups = [{"add": list(g.get("add", ())), "remove": list(g.get("remove", ())), "ids": list(g["ids"])}
                  for g in plan.get("messages", ())]
        names = [*renames, *renames.values(), *colors, *(n for g in groups for n in g["add"] + g["remove"])]
        allowed = (
            not set(plan) - {"rename", "color", "messages"}
            and all(n in labels or n.startswith(OLD_PREFIX) and n[len(OLD_PREFIX):].strip() for n in names)
            and set(colors.values()) <= set(COLORS)
            and len(set(renames.values())) == len(renames)
            and all(isinstance(i, str) and i for g in groups for i in g["ids"])
            and all(g["add"] or g["remove"] for g in groups)
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        allowed = False
    if not allowed:
        sys.exit("Refused: the plan has something else than changes of Jarvis's labels")
    return renames, colors, groups


def _done(step, count):
    print(json.dumps({"done": step, "count": count}), flush=True)

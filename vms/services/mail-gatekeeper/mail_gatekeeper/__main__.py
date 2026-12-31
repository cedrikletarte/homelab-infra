"""The commands: `serve`, the program, `authorize`, for the owner, and `relabel`, to reorganize the
labels of the whole mailbox once."""

import signal
import sys

from . import log


def main():
    match sys.argv[1:]:
        case ["serve"]:
            from .gatekeeper import run
        case ["authorize", path]:
            from .authorize import run
            return run(path)
        case ["relabel", ("state" | "change") as action]:
            from .relabel import run
            return run(action)
        case _:
            sys.exit("Usage: python -m mail_gatekeeper serve | authorize <client_secret.json>"
                     " | relabel state|change")
    log.keep_exceptions_silent()
    # As a container's first process, Python would ignore SIGTERM.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    run()


main()

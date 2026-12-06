#!/usr/bin/env bash
# Serves the working clone read-only over git:// to the lab's Doco-CD instances, which follow
# its local main branch: a local commit is enough to deploy in the lab, no push.
#   lab/git-daemon.sh [start|stop|status]
# Runs in WSL on port 9418. Windows forwards <lab-gateway>:9418, on the lab switch, to it
# (setup-host.ps1), so the VMs clone git://<lab-gateway>/<clone-folder>/.git.
# Only that repository is served (--strict-paths): not the issues repo in .beads/, nor any other
# folder. Nothing can be pushed (git daemon only serves upload-pack by default).
set -euo pipefail

repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
gitdir="$repo/.git"
state="${XDG_STATE_HOME:-$HOME/.local/state}/homelab"
pidfile="$state/git-daemon.pid"
logfile="$state/git-daemon.log"

running() { [[ -f $pidfile ]] && kill -0 "$(cat "$pidfile")" 2>/dev/null; }

case "${1:-start}" in
  start)
    if running; then
      echo "git daemon already running (pid $(cat "$pidfile"))."
    else
      mkdir -p "$state"
      git daemon --detach --reuseaddr --strict-paths --export-all --informative-errors \
        --listen=0.0.0.0 --port=9418 --base-path="$(dirname "$repo")" \
        --pid-file="$pidfile" --log-destination=stderr "$gitdir" 2>>"$logfile"
      sleep 1
      running || { echo "git daemon did not start, see $logfile" >&2; exit 1; }
      echo "git daemon serving git://<lab-gateway>/$(basename "$repo")/.git (pid $(cat "$pidfile"))."
    fi
    ;;
  stop)
    if running; then kill "$(cat "$pidfile")" && rm -f "$pidfile" && echo "git daemon stopped."
    else echo "git daemon not running."; fi
    ;;
  status)
    if running; then echo "git daemon running (pid $(cat "$pidfile"))."
    else echo "git daemon not running."; exit 3; fi
    ;;
  *) echo "usage: $0 [start|stop|status]" >&2; exit 2 ;;
esac

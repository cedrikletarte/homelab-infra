#!/bin/sh
# Checks a change here before it is pushed: the tests of our tools, then the gateway's own opinion of its
# file. Needs Docker or Podman.
set -eu
cd "$(dirname "$0")"
docker=$(command -v docker || command -v podman)
python3 -B -m unittest discover -s tests
image=$(sed -n 's/^ *image: \(.*agentgateway:.*\)$/\1/p' compose.yaml)
variables=$(grep -v '^ *#' gateway.yaml | grep -o '\${[A-Z_]*}' | tr -d '${}' | sort -u)
set --
for name in $variables; do set -- "$@" -e "$name=x"; done
"$docker" run --rm --network none --security-opt label=disable -v "$PWD/gateway.yaml:/gateway.yaml:ro" "$@" \
  "$image" --validate-only -f /gateway.yaml

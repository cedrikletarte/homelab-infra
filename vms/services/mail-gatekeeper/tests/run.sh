#!/bin/sh
# Runs the whole suite, one process per test file. Needs Python only.
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d)
trap 'rm -r "$out"' EXIT
for file in tests/test_*.py; do
  name=$(basename "$file" .py)
  (python3 -B -W error -m unittest "tests.$name" > "$out/$name" 2>&1 || touch "$out/failed") &
done
wait
cat "$out"/test_*
[ ! -e "$out/failed" ]

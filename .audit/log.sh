#!/usr/bin/env bash
# Append one row to the adk-port decision trail. Exactly 6 args, no tabs or
# newlines inside cells: TS PHASE DECISION WHY EVIDENCE RESULT
set -euo pipefail
[ "$#" -eq 6 ] || { echo "usage: log.sh TS PHASE DECISION WHY EVIDENCE RESULT" >&2; exit 2; }
for arg in "$@"; do
  case "$arg" in *$'\t'*|*$'\n'*) echo "cell contains tab or newline" >&2; exit 2;; esac
done
printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$@" >> "$(dirname "$0")/adk-port.tsv"
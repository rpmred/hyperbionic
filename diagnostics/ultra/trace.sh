#!/bin/sh
set -eu
: "${SERIAL:?set SERIAL}"
for mode in "$@"; do
    echo "$mode" >&2
    ./hb exec --serial "$SERIAL" -- python3 -I -c "$(cat diagnostics/ultra/loops.py)" "$mode" --trace "$(cat diagnostics/early/calls.c)"
done

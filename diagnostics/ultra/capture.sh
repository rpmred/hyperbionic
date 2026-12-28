#!/bin/sh
set -eu
: "${SERIAL:?set SERIAL}"
mkdir "$1"
for mode in checkout web registry native storage python rust golang; do
    echo "$mode" >&2
    ./hb exec --serial "$SERIAL" -- python3 -I -c "$(cat diagnostics/ultra/loops.py)" "$mode" >"$1/$mode.json"
done

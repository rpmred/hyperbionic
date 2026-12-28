#!/bin/sh
set -eu
: "${SERIAL:?set SERIAL}"
p=diagnostics/ultra
lock=$(gzip -nc "$p/lint/package-lock.json" | base64 | tr -d '\n')
script=$(gzip -nc "$p/loops.py" | base64 | tr -d '\n')
# Both arguments are decoded by the guest.
# shellcheck disable=SC2016
./hb exec --serial "$SERIAL" -- sh -ec \
    'printf %s "$1" | base64 -d | gzip -d | python3 -I - eslint "$2"' hb "$script" "$lock"

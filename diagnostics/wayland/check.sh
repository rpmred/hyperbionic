#!/bin/sh
set -eu
: "${SERIAL:?set SERIAL}"
dir=diagnostics/wayland
./hb exec --preview --serial "$SERIAL" -- python3 -I -c "$(cat "$dir/probe.py")" "$(cat "$dir/server.c")" "$(cat "$dir/client.c")" "$@"

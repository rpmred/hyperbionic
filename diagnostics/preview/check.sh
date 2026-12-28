#!/bin/sh
# Use a dedicated test install. The seed downloads locked packages without lifecycle scripts.
set -eu
: "${SERIAL:?set SERIAL to one device}"
preview_exec() {
    ./hb exec --serial "$SERIAL" --preview -- "$@"
}
case "${1:-smoke}" in
    seed)
        lock=$(gzip -nc diagnostics/ultra/lint/package-lock.json | base64 | tr -d '\n')
        preview_exec sh -ec "$(cat diagnostics/preview/seed.sh)" hb "$lock"
        ;;
    after)
        preview_exec sh -ec "$(cat diagnostics/preview/after.sh)"
        ;;
    paths)
        preview_exec python3 -I -c "$(cat diagnostics/preview/paths.py)" "$(cat diagnostics/early/statx.c)"
        ;;
    search)
        preview_exec python3 -I -c "$(cat diagnostics/ultra/directories.py)" "$(cat diagnostics/early/calls.c)"
        ;;
    trace)
        for group in golang registry; do
            preview_exec python3 -I -c "$(cat diagnostics/ultra/loops.py)" "$group" --trace "$(cat diagnostics/early/calls.c)"
        done
        ;;
    smoke)
        for group in native web registry golang; do
            preview_exec python3 -I -c "$(cat diagnostics/ultra/loops.py)" "$group" --cached-headers
        done
        preview_exec sh -ec '
            d=$(mktemp -d)
            trap '\''rm -rf "$d"'\'' EXIT
            cd "$d"
            printf "%s\n" "$1" > server.cjs
            printf "%s\n" "$2" > test.cjs
            node test.cjs
        ' hb "$(cat experiments/pong/server.cjs)" "$(cat experiments/pong/test.cjs)"
        ;;
    *) echo "Use seed, after, paths, search, trace or smoke" >&2; exit 2 ;;
esac

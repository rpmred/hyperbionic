#!/bin/sh
set -eu
: "${SERIAL:?set SERIAL}"
guest() { ./hb exec --preview --serial "$SERIAL" -- "$@"; }
case "${1:-paths}" in
    paths)
        guest python3 -I -c "$(cat diagnostics/compat/paths.py)" "$(cat diagnostics/early/calls.c)" "${2:-6}" "${3:-5000}" ;;
    bench)
        guest python3 -I -c "$(cat diagnostics/compat/bench.py)" "${2:-21}" "${3:-314159}" ;;
    seed)
        guest sh -ec '
            hb-apt install libwayland-dev wayland-utils wayland-protocols
            sha256sum /usr/bin/hello /usr/include/wayland-client.h \
                /usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml \
                /usr/bin/wayland-info /usr/bin/wayland-scanner /usr/lib/aarch64-linux-gnu/libwayland-client.so.0 >/work/hb-pkg.sha
            cp /var/lib/hyperbionic/installed.json /work/pkg-old.json
            hb-apt clean' ;;
    after)
        guest sh -ec "$(cat diagnostics/compat/packages.sh)" ;;
    *) echo "Use seed, after, paths or bench" >&2; exit 2 ;;
esac

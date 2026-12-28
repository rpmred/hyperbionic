#!/bin/sh
# Run in a new Workbench project containing probe.py, http.cjs and ../early/calls.c.
set -eu
gcc -O2 -Wall -Wextra -Werror calls.c -o "$HB_BUILD/calls"
if [ "$#" -eq 0 ]; then
    set -- npm pip http.1k http.64k go.clean go.cached go.edit go.run cpp.edit cpp.noop
fi
for name do
    python3 -I probe.py "$name"
done

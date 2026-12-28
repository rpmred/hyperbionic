#!/bin/sh
set -eu
for p in calls routes; do
    gcc -O2 -Wall -Wextra -Werror "$p.c" -o "$HB_BUILD/$p"
done
cd "$HB_BUILD"
./calls ./routes inline
./calls ./routes libc
./routes

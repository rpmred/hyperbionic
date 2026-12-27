#!/bin/zsh
# hb_sync.sh: import the committed engine of ~/hyperbionic into branch hb-upstream and merge it here
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
set -e
S=${PERF_SCRATCH}; cd $S/projects/hb_engine
H=$(git -C ~/hyperbionic rev-parse --short HEAD)
git rev-parse -q --verify hb-upstream >/dev/null || git branch hb-upstream $1
git checkout -q hb-upstream; rm -rf tawcroot/src tawcroot/include
git -C ~/hyperbionic archive HEAD vendor/tawcroot/src vendor/tawcroot/include | tar x --strip-components=1 -C .
git add -A tawcroot; git commit -qm "hyperbionic's engine at $H" || true
git checkout -q hb-review; git merge -q --no-edit hb-upstream || git diff --name-only --diff-filter=U
git log --oneline -1

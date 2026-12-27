#!/bin/sh
# rounds.sh FROM TO: alternates which version goes first
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
for r in $(seq $1 $2); do
  [ $((r % 2)) = 1 ] && o="before after" || o="after before"
  for v in $o; do ${PERF_SCRATCH}/bx/xrun.sh bench $v | grep result | sed "s/.*result/$r $v/"; done
done

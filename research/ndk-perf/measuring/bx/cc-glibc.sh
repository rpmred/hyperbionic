#!/bin/sh
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
exec /opt/homebrew/opt/llvm@21/bin/clang --target=aarch64-linux-gnu --sysroot=${PERF_SCRATCH}/bx/sysroot -B${PERF_SCRATCH}/bx/sysroot/usr/lib/gcc/aarch64-linux-gnu/14 -L${PERF_SCRATCH}/bx/sysroot/usr/lib/gcc/aarch64-linux-gnu/14 --ld-path=/opt/homebrew/opt/lld@21/bin/ld.lld -Wno-unused-command-line-argument "$@"

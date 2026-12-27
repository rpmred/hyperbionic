#!/bin/sh
# build-rt.sh SOURCE_TREE OUTPUT
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
cd "$1" && ${PERF_SCRATCH}/bx/cc-glibc.sh -shared -fPIC -O2 -Wall -Wextra -DBIONICX_GLIBC_INTERPOSE native/runtime/android-kernel.c native/runtime/dns.c native/runtime/fhs-path.c native/runtime/fhs-exec.c native/runtime/fhs-metadata.c native/runtime/identity.c native/runtime/sysv-semaphore.c native/runtime/sysv-shm.c -o "$2" -Wl,-z,now -ldl -pthread -Wl,--version-script=native/runtime/glibc-interpose.map

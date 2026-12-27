#!/bin/bash
# build_linux.sh <tree> <out>: production binary, testhost, fixtures and the sanitized tests, natively on arm64 Linux
set -e
R=$1; O=$2; T=$R/tawcroot; TS=$T/tests; CL=$R/deps/cleat; PROG=$TS/integration/programs; CC=gcc-14
rm -rf $O; mkdir -p $O/o/{pr,th,te} $O/programs
CF="-O2 -fno-strict-aliasing -fno-stack-protector -fvisibility=hidden -fno-exceptions -fno-asynchronous-unwind-tables -ffreestanding -Wall -Wextra -D_GNU_SOURCE -I$T/include -mno-outline-atomics -mgeneral-regs-only -fno-pie ${EXTRA:-}"
LF="-static -nostdlib -nostartfiles -no-pie -Wl,--build-id=none -Wl,-z,noexecstack -Wl,-z,max-page-size=16384 -Wl,-Ttext-segment=0x2000000000"
A="$T/src/arch/aarch64_stub.S $T/src/arch/aarch64_loader_jump.S"
j() { while [ $(jobs -rp | wc -l) -ge 4 ]; do wait -n; done; }
for f in $T/src/*.c $A; do j; $CC $CF -c $f -o $O/o/pr/$(basename $f).o & done
for f in $T/src/*.c $A $TS/testhost/src/*.c; do j; $CC $CF -DTAWCROOT_TESTHOST=1 -I$TS/testhost/include -c $f -o $O/o/th/$(basename $f).o & done; wait
$CC $LF $O/o/pr/*.o -o $O/tawcroot; $CC $LF $O/o/th/*.o -o $O/tawcroot-testhost
FD=""
def() { FD="$FD -DTAWCROOT_$(echo $1 | tr a-z A-Z)_BIN=\"$O/programs/$1\""; }
for f in $PROG/*_aarch64.S; do n=$(basename $f _aarch64.S); def $n; $CC -static -nostdlib -O2 -Wl,--build-id=none $f -o $O/programs/$n; done
for f in $PROG/*.c; do n=$(basename $f .c); def $n; j
 case $n in static_*) $CC -static -nostdlib -ffreestanding -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables -fno-pie -no-pie -O2 -mno-outline-atomics $f -o $O/programs/$n &;;
 dynamic_big_stack) $CC -O2 -fstack-clash-protection $f -o $O/programs/$n &;; *) $CC -O2 $f -o $O/programs/$n &;; esac; done; wait
$CC -O2 $TS/handler/androidfilter/wrap.c -o $O/programs/wrap
SAN="-fsanitize=address,undefined -fno-sanitize-recover=all"
TF="-std=c23 -O1 -g -fno-strict-aliasing -D_GNU_SOURCE $SAN -Wno-missing-braces -I$CL/include -I$CL/include/cleat -I$CL/stc/include -I$T/include -DTAWCROOT_TESTHOST_BIN=\"$O/tawcroot-testhost\" -DTAWCROOT_PROD_BIN=\"$O/tawcroot\" -DTAWCROOT_ANDROID_FILTER_WRAP=\"$O/programs/wrap\" -DTAWCROOT_TEST_TMPDIR=\"$O/tmp\" -DTAWCROOT_SRC_DIR=\"$T/src\" $FD"
i=0; for f in $CL/stc/src/*.c $CL/src/*.c $T/src/*.c $TS/{unit,hosted,handler,integration}/*.c; do i=$((i+1)); j; $CC $TF -c $f -o $O/o/te/$i-$(basename $f).o & done; wait
$CC -c $T/src/arch/aarch64_loader_jump.S -o $O/o/te/jump.o
$CC $O/o/te/*.o $SAN -lm -pthread -o $O/tests
mkdir -p $O/tmp; ls -la $O/tawcroot $O/tests

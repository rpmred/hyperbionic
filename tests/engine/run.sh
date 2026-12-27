#!/usr/bin/env bash
# Upstream's own tests of tawcroot (references/tawc/tawcroot/tests), against vendor/tawcroot.
#   build on the Mac:      tests/engine/run.sh build OUT
#   run on Linux arm64:    sudo tests/engine/run.sh run OUT [REGEX]     (needs clang, make)
# cleat/ stands in for the test framework upstream uses, with the calls these tests make.
# With ORIGINAL=1 both steps take upstream's engine instead: some tests fail with either,
# for reasons of the machine, so compare the two.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
step=$1 out=$2
engine=$repo/vendor/tawcroot
[ -z "${ORIGINAL:-}" ] || engine=$repo/references/tawc/tawcroot
case $step in
build)
  mkdir -p "$out/src/deps"
  cp -R "$repo/tests/engine/cleat" "$out/src/deps/"
  mkdir "$out/src/tawcroot"
  cp -R "$engine/src" "$engine/include" "$engine/Makefile" "$out/src/tawcroot/"
  cp -R "$repo/references/tawc/tawcroot/tests" "$out/src/tawcroot/"
  if [ -z "${ORIGINAL:-}" ]; then
    patch -s -p3 -d "$out/src/tawcroot/tests" < "$repo/tests/engine/harness.patch"
    cp "$repo/tests/engine/fast_stubs.c" "$out/src/tawcroot/tests/hosted/"
  fi
  make -s -j4 -C "$out/src" -f tawcroot/Makefile ABI=aarch64 \
    NDK_BIN="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/darwin-x86_64/bin" OUT="$out/android" \
    PROD_CC_STAMP= PROD_LD_STAMP= TESTHOST_CC_STAMP= TESTHOST_LD_STAMP= tawcroot tawcroot-testhost
  ;;
run)
  bin=$(mktemp -d /var/tmp/engine-tests.XXXXXX)
  chmod 755 "$bin"
  make -s -j3 -C "$out/src" -f tawcroot/Makefile ABI=aarch64 CC=clang READELF=readelf STRIP= \
    OUT="$bin" RUN_DIR="$bin" TEST_TMPDIR="$bin/tmp" TESTS_ARCH_CFLAGS=-Wno-everything \
    TESTS_SAN="-fsanitize=address,undefined -fno-sanitize-recover=all -fno-sanitize=alignment" \
    tests fixtures
  cp "$out/android/libtawcroot.so" "$bin/tawcroot"
  cp "$out/android/libtawcroot-testhost.so" "$bin/tawcroot-testhost"
  mkdir "$bin/tmp"
  ulimit -n 4096
  # In three parts, each with a scratch folder of its own, as an ordinary user.
  # Locals stay on the real stack: the engine has a shorter way for pointers into it.
  for part in 0 1 2; do
    mkdir "$bin/part.$part"
    chown 1000:1000 "$bin/part.$part"
    unshare -m sh -c "mount --bind $bin/part.$part $bin/tmp; cd /tmp
      PART=$part/3 exec setpriv --reuid 1000 --regid 1000 --clear-groups \
        env HOME=/tmp ASAN_OPTIONS=detect_leaks=0:detect_stack_use_after_return=0 $bin/tests '${3:-}'" > "$bin/out.$part" 2>&1 &
  done
  wait
  cat "$bin"/out.?
  if [ -z "${ORIGINAL:-}" ]; then
    names=$(printf -- '-D%s ' memcpy=t_memcpy memmove=t_memmove memset=t_memset memcmp=t_memcmp strlen=t_strlen)
    clang -O2 -ffreestanding -I"$engine/include" $names -c "$engine/src/strings.c" -o "$bin/strings.o"
    clang -O2 "$repo/tests/engine/strings.c" "$bin/strings.o" -o "$bin/strings"
    "$bin/strings"
  fi
  ;;
esac

#!/bin/bash
# build.sh <source tree> <output directory>
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
set -euo pipefail
TC=/opt/homebrew/share/android-commandlinetools/ndk/31.0.16996043/toolchains/llvm/prebuilt/darwin-x86_64/bin; T=aarch64-linux-android24; B=${PERF_SCRATCH}/droidnative-build; APP=${PERF_SCRATCH}/projects/DroidNative_DroidNativeApp
src=$1; out=$2; mkdir -p $out/talloc/include
[ -f $out/talloc/libtalloc.a ] || {
  t=$B/dl/talloc/talloc-2.5.0
  $TC/$T-clang -c -O2 -fPIC -D_GNU_SOURCE -D__STDC_WANT_LIB_EXT1__=1 -I$APP/native-host/talloc -I$t/lib/replace -I$t $t/talloc.c -o $out/talloc/talloc.o
  $TC/$T-clang -c -O2 -fPIC $APP/native-host/talloc/replace_min.c -o $out/talloc/replace_min.o
  $TC/llvm-ar rcs $out/talloc/libtalloc.a $out/talloc/talloc.o $out/talloc/replace_min.o
  cp $t/talloc.h $out/talloc/include/
}
mkdir -p $out/tree; rsync -a --exclude .git $src/ $out/tree/
export PATH=$B/bin:$PATH
CPPFLAGS="-I$out/talloc/include -DARG_MAX=131072 -DVERSION=\\\"dn-test\\\"" LDFLAGS="-L$out/talloc -Wl,-z,max-page-size=16384" make -s -C $out/tree/src -j8 proot CC=$TC/$T-clang STRIP=$TC/llvm-strip OBJCOPY=$TC/llvm-objcopy OBJDUMP=$TC/llvm-objdump PROOT_UNBUNDLE_LOADER=/nonexistent SQLITE_DIR=$B/dl/sqlite/sqlite-autoconf-3540100
$TC/llvm-strip -o $out/proot $out/tree/src/proot; cp $out/tree/src/loader/loader $out/loader; ls $out/tree/src/loader/

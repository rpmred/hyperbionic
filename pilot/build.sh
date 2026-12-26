#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sdk=${ANDROID_HOME:-"$HOME/Library/Android/sdk"}
ndk=${ANDROID_NDK_HOME:-"$sdk/ndk/28.2.13676358"}
tools="$sdk/build-tools/36.0.0"
jar="$sdk/platforms/android-37/android.jar"
llvm="$ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin"
out="$PWD/.work"
pkg="$out/apk"
abi="$pkg/lib/arm64-v8a"
mkdir -p "$out"
tawc=references/tawc
[[ $(git -C "$tawc" rev-parse HEAD) == dbbb0028b95c229b61c32f65f5d3138e68b210e1 &&
    -z $(git -C "$tawc" status --porcelain -- tawcroot) ]] || {
    echo 'Expected the reviewed tawcroot checkout (see pilot/README.md)' >&2
    exit 1
}
python3 pilot/fetch.py
rm -rf "$pkg" "$out/classes" "$out/bundle" "$out/assets"
mkdir -p "$abi" "$out/classes" "$out/bundle" "$out/assets"
tar -xzf "$out/shroot-1.2.0-android-aarch64.tar.gz" --strip-components=1 -C "$out/bundle"
cp "$out/bundle/libexec/shroot/"*.so "$abi/"
# Fresh output each time. Apple Make 3.81 lacks GNU Make 4's file stamps.
rm -rf "$out/tawc-build"
make -s -j4 -f "$tawc/tawcroot/Makefile" ABI=aarch64 NDK_BIN="$llvm" \
    OUT="$out/tawc-build" PROD_CC_STAMP= PROD_LD_STAMP= tawcroot
cp "$out/tawc-build/libtawcroot.so" "$abi/"
zig cc -target aarch64-linux-musl -static -O2 -Wall -Werror -Wl,-z,max-page-size=16384 pilot/fixture/probe.c -o "$out/libhbprobe.so"
"$llvm/llvm-strip" "$out/libhbprobe.so"
cp "$out/libhbprobe.so" "$abi/"
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 GOTOOLCHAIN=local GOPROXY=off go build -trimpath -ldflags="-s -w" -o "$out/readgo" pilot/fixture/read.go
python3 pilot/fixture.py
"$llvm/aarch64-linux-android34-clang" -shared -fPIC -O2 -Wall -Wextra -Werror -fvisibility=hidden \
    -Wl,-z,defs,-z,max-page-size=16384,-soname,libhb.so -I"$out/bundle/include" \
    pilot/src/adapter.c "$out/bundle/lib/libshroot.a" -o "$abi/libhb.so"
javac --release 11 -classpath "$jar" -d "$out/classes" pilot/src/Pilot.java
"$tools/d8" --min-api 34 --lib "$jar" --output "$pkg" "$out/classes/dev/hyperbionic/pilot/Pilot.class"
"$tools/aapt2" link -I "$jar" --manifest pilot/AndroidManifest.xml -A "$out/assets" -o "$out/base.apk"
(cd "$pkg" && zip -q "$out/base.apk" classes.dex lib/arm64-v8a/*.so)
"$tools/zipalign" -f -P 16 4 "$out/base.apk" "$out/aligned.apk"
if [[ ! -f "$out/pilot.jks" ]]; then
    keytool -genkeypair -keystore "$out/pilot.jks" -alias localpilot -keyalg RSA -keysize 3072 \
        -validity 3650 -storepass localonly -keypass localonly -dname "CN=Local offline pilot"
fi
"$tools/apksigner" sign --ks "$out/pilot.jks" --ks-pass pass:localonly --out "$out/pilot.apk" "$out/aligned.apk"
"$tools/apksigner" verify "$out/pilot.apk"
"$tools/zipalign" -c -P 16 4 "$out/pilot.apk"
shasum -a 256 "$out/pilot.apk"
python3 pilot/preflight.py "$out/pilot.apk" --readelf "$llvm/llvm-readelf"

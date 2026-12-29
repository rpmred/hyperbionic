#!/bin/sh
set -eu
: "${SERIAL:?set SERIAL to a phone running the lab worker}"
out=.build/sdk-check
mkdir -p "$out"
sdk=${ANDROID_HOME:-"$HOME/Library/Android/sdk"}
lib=.build/sdk/${HB_IMAGE_PROFILE:-full}
(cd "$lib" && shasum -a 256 -c SHA256SUMS)
unzip -p "$lib/hyperbionic.aar" classes.jar > "$out/client.jar"
javac --release 11 -cp "$out/client.jar:$sdk/platforms/android-37/android.jar" \
    -d "$out" diagnostics/sdk/*.java
"$sdk/build-tools/37.0.0/d8" --min-api 34 --lib "$sdk/platforms/android-37/android.jar" \
    --output "$out" "$out/client.jar" "$out/dev/hyperbionic/PhoneCheck.class" \
    "$out/dev/hyperbionic/lab/PublicationCheck.class"
phone() { adb -s "$SERIAL" "$@"; }
dir=$(phone shell mktemp -d /data/local/tmp/hb-check.XXXXXXXX)
case "$dir" in /data/local/tmp/hb-check.????????) ;; *) exit 1 ;; esac
trap 'phone shell rm -rf "$dir"' EXIT
phone push "$out/classes.dex" experiments/pong/server.cjs diagnostics/sdk/codex.cjs diagnostics/ultra/cli/package*.json "$dir/" >/dev/null
phone shell chmod 444 "$dir/classes.dex"
pkg=dev.hyperbionic.lab
if [ "${PREVIEW:-0}" = 1 ]; then pkg=dev.hyperbionic.preview; fi
case "${1:-}" in ""|core|codex) ;; *) exit 2 ;; esac
case "${2:-}" in ""|legacy) ;; *) exit 2 ;; esac
phone shell dalvikvm -cp "$dir/classes.dex" dev.hyperbionic.lab.PublicationCheck "$dir"
for phase in start resume; do
    phone shell dalvikvm -cp "$dir/classes.dex" dev.hyperbionic.PhoneCheck "$dir" "$pkg" "${1:-core}" "${2:-current}" "$phase"
done

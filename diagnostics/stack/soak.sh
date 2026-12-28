#!/bin/sh
# Exercise the installed private APK. Never replace a phone's engine implicitly.
set -eu
serial=${1:?usage: sh diagnostics/stack/soak.sh SERIAL NEW_DIRECTORY}
out=${2:?missing new output directory}
apk=.build/stack/fixed/hyperbionic.apk
engine=.build/stack/experiment/libtawcroot.so
mkdir "$out"
shasum -a 256 "$apk" "$engine" >"$out/local"
cut -c1-64 "$out/local" >"$out/expected.sha"
device() {
    adb -s "$serial" "$@"
}
check_package() {
    # Expand the package path in the phone shell.
    # shellcheck disable=SC2016
    device shell 'p=$(pm path dev.hyperbionic.stacktrial) && p=${p#package:} &&
        test -n "$p" && sha256sum "$p" "${p%/*}/lib/arm64/libtawcroot.so"' >"$out/installed"
    cut -c1-64 "$out/installed" >"$out/$1.sha"
    rm "$out/installed"
    cmp "$out/expected.sha" "$out/$1.sha"
}
check_package initial
for round in 1 2 3 4; do
    echo "Starting round $round"
    device shell 'dumpsys battery | grep -E "level|powered"; dumpsys power | grep mWakefulness=; getconf PAGE_SIZE' >"$out/$round.state"
    device shell am instrument -w -e suite stack.soak \
        dev.hyperbionic.stacktrial/dev.hyperbionic.lab.Runner >"$out/$round.txt"
    grep -q '^INSTRUMENTATION_CODE: -1' "$out/$round.txt"
    check_package "$round"
done
PYTHONPATH=tools python3 diagnostics/stack/report.py --soak "$out"

#!/bin/sh
# Run only on a trusted test phone and a disposable project with no credentials.
set -eu
: "${SERIAL:?set SERIAL}"
dir=$1
case "$dir" in
    /work/cli.??????) ;;
    *) exit 2 ;;
esac
d=$(mktemp -d)
device() { adb -s "$SERIAL" "$@"; }
manifest=.build/ultra/apk/assets/manifest.json
image=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$manifest")
# Resolve the installed APK on the device.
# shellcheck disable=SC2016
apk=$(device shell 'p=$(pm path dev.hyperbionic.ultra); sha256sum "${p#package:}"' | cut -c1-64)
test "$apk" = "$(shasum -a 256 .build/ultra/apk/hyperbionic.apk | cut -c1-64)"
OLLAMA_HOST=127.0.0.1:21546 OLLAMA_NO_CLOUD=1 OLLAMA_CONTEXT_LENGTH=32768 ollama serve >"$d/model.log" 2>&1 &
model=$!
python3 diagnostics/ultra/cli/relay.py >"$d/relay.log" 2>&1 &
relay=$!
cleanup() {
    if [ -f "$d/forward" ]; then device reverse --remove tcp:21547 || true; fi
    kill "$relay" "$model" 2>/dev/null || true
    rm -f "$d/model.log" "$d/relay.log" "$d/result.json" "$d/forward"
    rmdir "$d"
}
trap cleanup EXIT
sleep 2
kill -0 "$model" "$relay"
device reverse --no-rebind tcp:21547 tcp:21547 >&2
touch "$d/forward"
./hb exec --serial "$SERIAL" -- env "HB_BUILD=$dir" python3 -I -c \
    "$(cat diagnostics/ultra/agent_report.py)" --run "$image" \
    "$(cat diagnostics/ultra/agent.sh)" >"$d/result.json"
python3 diagnostics/ultra/agent_report.py --model "$d/result.json" "$d/model.log"

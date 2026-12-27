#!/bin/sh
# xrun.sh MODE VERSION: one run in the foreground, prints its log. Never clears the phone's log, which others read too.
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
P=grtest.bionicx.$2; s=$(adb shell 'date +%m-%dT%H:%M:%S.000' | tr T ' ')
adb shell am start -W -n $P/com.winlator.BenchActivity --es mode $1 >/dev/null
i=0; while [ $i -lt 110 ]; do sleep 1; adb logcat -d -T "$s" -s GRBench:I AndroidRuntime:E 2>/dev/null | grep -qE "GRBench *: done|FATAL" && break; i=$((i+1)); done
adb logcat -d -T "$s" -s GRBench:I AndroidRuntime:E WinlatorXConnector:E WinlatorXRequest:W | grep -v beginning | cut -c 34-; adb shell am force-stop $P

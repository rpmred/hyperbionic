#!/bin/bash
# grtests.sh OUT [-e key value...]: installs and runs guest-runtime's device tests on the Pixel only, prints each result
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
o=$1; shift; T=io.github.maceip.guestruntime
adb install -r -t "$(dirname "$0")/../guest-runtime"/build/outputs/apk/androidTest/debug/guest-runtime-debug-androidTest.apk | tail -1
s=$(adb shell "date +%m-%dT%H:%M:%S.000" | tr T " "); adb shell am instrument -w -r "$@" $T.test/androidx.test.runner.AndroidJUnitRunner > $o 2>&1
grep -E "^INSTRUMENTATION_STATUS: test=|STATUS_CODE" $o | paste - - | grep -v "CODE: 1$" | sed 's/INSTRUMENTATION_STATUS: test=//; s/INSTRUMENTATION_STATUS_CODE: 0/ok/; s/INSTRUMENTATION_STATUS_CODE: -2/FAILED/; s/INSTRUMENTATION_STATUS_CODE: -[34]/skipped/'
grep -E "^(java|kotlin|org|androidx|Caused)[^ ]*(Error|Exception|Failure)|^OK|^Tests run|shortMsg" $o | cut -c1-240; adb logcat -d -T "$s" -s GuestRuntimeTest:I -v raw | grep -v "^---"

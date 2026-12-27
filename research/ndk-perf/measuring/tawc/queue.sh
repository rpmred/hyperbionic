#!/bin/zsh
# Everything that waits for the phone, in holds of under two minutes each.
: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
S=${PERF_SCRATCH}; P=$S/phone; W=/data/local/tmp/gr-tawc; O=$S/tawc/results; mkdir -p $O
cp $S/tawc/after/tawcroot $S/tawc/tawcroot_after; cp $S/tawc/after2/tawcroot $S/tawc/tawcroot_after2
$P adb push $S/tawc/tawcroot_after2 $S/tawc/profile $S/tawc/probe $W/ | tail -1
for v in before:tb after:t; do
  l=$S/tawc/tests_${v%:*}; d=$W/${v#*:}; e=$S/tawc/before/tawcroot; [[ $v == after* ]] && e=$S/tawc/after2/tawcroot
  $P adb shell "mkdir -p $d/tt-rootless"
  $P adb push $l/tests $l/tawcroot-testhost $l/programs $d/ | tail -1
  $P adb push $e $d/tawcroot | tail -1
done
for v in tb t; do $P adb shell "cd $W/$v && timeout 110 ./tests; echo __exit=\$?" > $O/tests_$v.txt 2>&1; tail -4 $O/tests_$v.txt; done

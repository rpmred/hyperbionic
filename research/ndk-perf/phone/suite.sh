: "${PERF_SCRATCH:?Set PERF_SCRATCH to the benchmark workspace}"
: "${ANDROID_SERIAL:?Set ANDROID_SERIAL to the test device}"
S=${PERF_SCRATCH}
PHONE_SHARE=1 $S/phone bash -c "adb push -q $S/ph/suite/tests $S/ph/suite/tawcroot $S/ph/suite/tawcroot-testhost /data/local/tmp/gr-tawc/su/; adb shell 'cd /data/local/tmp/gr-tawc/su; chmod 755 tests tawcroot tawcroot-testhost; ulimit -n 32768; timeout 400 nice -n 10 taskset 0f ./tests > out.txt 2>&1'; adb pull -q /data/local/tmp/gr-tawc/su/out.txt $S/ph/suite.txt"
python3 -I - $S/ph/suite.txt <<'P'
import re,sys
t=open(sys.argv[1],errors="replace").read(); t=re.sub(r"\x1b\][^\x1b\a]*(\x1b\\|\a)|\x1b\[[0-9;]*[a-zA-Z]","",t)
print(re.findall(r"\d+ tests? passed.*",t)); print(sorted(set(l.strip()[:110] for l in t.splitlines() if "[FAIL]" in l or re.search(r"test_\w+\.c:\d+:",l) and "warning" not in l)))
print([l.strip()[:80] for l in t.splitlines() if "without a trap" in l])
P

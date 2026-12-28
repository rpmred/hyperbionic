# Repeated on-device runs of the private ARM64 syscall stack

28 December 2026 · [First measurements and implementation](../stack-20261228/README.md) · [Raw Pixel records](pixel/)

The private `dev.hyperbionic.stacktrial` app keeps the candidate enabled between runs. Its engine is the same one used for the first experiment. The standard lab and Workbench packages retain their own engines and data.

**All 44 jobs passed** on the Pixel 11 Pro XL. The four traces each recorded 1,033 openat and 1,024 fstat signals in the control and 4 and 0 in the candidate. All 28 rebuilds matched the original executable, all 12 Go stress runs passed and each native guard test passed. The phone reported Doze and battery power at the start of every round. The Xiaomi declined the install. Its [separate edit workload](../agent-20261228/README.md) used the installed Workbench engine.

| Worker | Reader pairs | Lower CPU | Finished sooner | Median paired CPU saved | Median paired elapsed saved |
|---|---:|---:|---:|---:|---:|
| 9724 | 32 | 19 | 16 | 6.855 ms | 0.151 ms |
| 13812 | 32 | 22 | 16 | 8.515 ms | 1.084 ms |
| 17078 | 32 | 19 | 15 | 12.754 ms | −3.388 ms |
| 19563 | 32 | 23 | 21 | 14.504 ms | 15.524 ms |
| All | 128 | 83 | 68 | 10.030 ms | 3.651 ms |

Elapsed p95 was 1,148 ms in the control and 1,157 ms in the candidate, including suspend. The trial is accumulating successful runs, with no reliable tail improvement so far. The earlier CPU results varied by method. Keep the candidate active in this app while collecting active-use, second-device, interruption and forced slot exhaustion evidence. No automatic promotion follows from a run count.

## What counts as a run

Each round starts Android instrumentation and binds a new worker. It builds a static reader, compiles the syscall recorder, then traces separate control and candidate executions to check whether the intended route ran. The timed reader executions run without tracing in two blocks of 16 pairs, with the starting order reversed between blocks. Each timed reader checks 1,024 file reads and a child process result. The control disables wrapper recognition on a disposable ELF copy. Both arms use the candidate engine.

Between blocks the worker builds and runs a Go stress executable three times, exercises a guarded stack with a static C program, enumerates Go's standard library and runs an offline npm install, native addon, child, hardlink and localhost lookup through Node. The Node test checks for collateral breakage. It does not measure the static wrapper. Each round finishes with seven cached Go builds that remove the output and require an identical executable digest after each rebuild.

The [report](../../diagnostics/stack/report.py) checks for four distinct worker PIDs, one workspace and reader digest, complete ordered results and matching APK and engine SHA-256 values before the first round and after every round. A partial disconnect log cannot qualify as a pass. The .state files are point-in-time Android power readings and the page size in bytes.

## Repeat on a phone

Set SERIAL to the selected ADB device and ANDROID_NDK_HOME to the locked NDK. Install once for a given candidate. The last line can be repeated with a fresh output directory without reinstalling.

```sh
set -eu
./hb build --offline
sh diagnostics/stack/build.sh
PYTHONPATH=tools python3 diagnostics/stack/package.py .build/stack/experiment/libtawcroot.so
adb -s "$SERIAL" install --no-incremental -r .build/stack/fixed/hyperbionic.apk
sh diagnostics/stack/soak.sh "$SERIAL" .build/stack/run-01
```

Recompute this batch with `PYTHONPATH=tools python3 diagnostics/stack/report.py --soak results/soak-20261228/pixel`.

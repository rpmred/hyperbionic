# Can static programs avoid file syscall signals on a small stack?

28 December 2026 · Pixel 11 Pro XL · stock Android 17 · [Workload survey](../hot-20261228/README.md) · [Engineering priorities](../../docs/early.md)

**Keep the private stack experimental.** The file reader avoided 2,053 of 2,057 signal deliveries for two operations. Its elapsed time improved in 31 of 64 paired runs. A larger package scan improved in 5 of 12. Neither workload demonstrates a repeatable reduction in time spent waiting for a result. Both arms run through Hyperbionic. These numbers cannot establish overhead relative to native Linux.

**Ship the image fix.** The first [standard library scan](missing.txt) failed because the archive filter for documentation removed the nested Go source packages `go/doc` and `go/doc/comment`. [The builder](../../tools/image.py) now excludes only the top-level `go/doc` and `go/test` trees. [The regression job](../../tests/workloads/go.sh) runs `CGO_ENABLED=0 go list std` and requires both missing packages plus `net/http` and `runtime`. It passed with [the standard engine](fixedbase.txt) and [the experiment](scan.txt) on the same rebuilt image. All 24 timed scans returned the same 380-package listing as the original tool.

## What changed

The [optional arm64 shim](../../vendor/tawcroot/src/shim.c) recognizes [one complete 20-instruction syscall wrapper](../../vendor/tawcroot/include/shim_section.h) by calling convention. It requires a static executable, one match and room for a stub in the mapped segment. The existing first execution uses the original file. On reuse, the engine can patch a private copy. File names, project configuration and package names play no part in selection. Go's existing exclusion from ordinary stack-writing stubs stays in effect.

The [entry code](../../vendor/tawcroot/src/arch/aarch64_stub.S) handles only openat, fstat and newfstatat. It reserves one of eight 16 KiB slots without waiting, blocks guest signals before switching stacks, invokes the existing compatibility handler and restores the guest stack before unmasking. Other calls, contention, mask setup errors and requests for a full signal context take the original syscall. The experiment has a separate shim cache version. The standard engine binary `libtawcroot.so` remained byte-identical to the pre-trial build.

## Timing on the phone

The [reader](../../tests/workloads/pure.go) checks the contents of 1,024 opens and reads across eight goroutines and re-executes itself as a child. The second workload is the shipped Linux arm64 Go tool enumerating its standard library. Each timed observation includes a fresh process. Both workloads limit parallel Go execution via `GOMAXPROCS=2`. Traces run separately.

[Paired experiment](../../diagnostics/stack/pairs.py) · [Reader data](pairs.txt) · [Package data](scan.txt)

For each pair the experiment runs two copies under the same experimental engine, alternating which runs first. The disposable control has one flag bit cleared in its ELF section table so the shim skips the wrapper. Its instructions, program headers, entry point and load permissions are unchanged. Each copy gets three warmups. Separate reader traces confirmed the two routes. The host matcher test found the wrapper in the installed Go tool. The package scan itself was untraced, so we lack a signal count for it.

All values are milliseconds. A positive paired saving means the experimental copy used less time. The median of differences can differ from the difference of medians. CPU sums user and system time of waited children. Awake time uses the monotonic clock and elapsed time uses the boot clock, including suspend.

| Workload | Metric | Control median | Experimental median | Median paired saving | Faster pairs |
|---|---|---:|---:|---:|---:|
| Reader | CPU | 72.767 | 61.261 | 13.453 | 43/64 |
| Reader | Awake | 77.300 | 79.478 | −9.525 | 31/64 |
| Reader | Elapsed | 77.302 | 79.481 | −9.527 | 31/64 |
| Package scan | CPU | 1,304.814 | 1,194.146 | 54.297 | 10/12 |
| Package scan | Awake | 1,324.949 | 1,276.460 | 13.809 | 6/12 |
| Package scan | Elapsed | 1,324.953 | 1,276.464 | −17.049 | 5/12 |

### Cross-check by replacing the engine

[Setup](setup.txt) · [A](old1.txt) · [B](new1.txt) · [B](new2.txt) · [A](old2.txt)

These four blocks used the same unchanged reader with the standard engine (A) or experimental engine (B). Each block includes 24 timed reads after three warmups, a separate trace and seven cached builds with the output removed. Every rebuild had to reproduce the original SHA-256. The [driver](../../diagnostics/stack/bench.py) records microseconds in user, system, awake and elapsed order.

| Pooled medians in ms | Standard CPU | Trial CPU | Standard awake | Trial awake | Standard elapsed | Trial elapsed |
|---|---:|---:|---:|---:|---:|---:|
| Reader | 70.192 | 73.385 | 79.335 | 76.629 | 79.350 | 76.641 |
| Cached build | 780.691 | 817.670 | 2,334.836 | 2,555.184 | 5,153.032 | 5,927.942 |

The reader CPU result reversed across methods. The unplugged phone reported Doze. Even the two standard engine blocks had very different cached build medians (5.70 s and 1.19 s elapsed). Under alternating order, the reader's four blocks of 16 pairs saved 2.7, 14.7, −16.1 and −219.3 ms of elapsed time. Power state, scheduling and frequency were uncontrolled.

Both A traces showed 1,033 openat and 1,024 fstat signals. Both B traces showed 4 and 0 respectively. The cost of the new route includes two signal mask calls. Total rt_sigprocmask entries rose from 1,343 and 1,325 to 5,422 and 5,428. Fewer signals alone cannot justify enabling this route.

### How much could the individual calls save?

A [static C test](../../diagnostics/stack/check.c) compares [two equivalent wrappers](../../diagnostics/stack/leaf.S) in the same process, with one pair of independent loads reordered in the control. [Per-thread CPU data](control.txt) covers eight alternating pairs of 2,048 operations per arm after warmup. CPU cost fell markedly over successive rounds for both arms on the first two operations.

| Median ns per operation | Control | Trial | Median paired saving |
|---|---:|---:|---:|
| fstat | 3,355.5 | 1,699 | 1,572.5 |
| openat and close | 2,694.5 | 1,872.5 | 734.5 |
| newfstatat | 1,865 | 1,211.5 | 650.5 |

At those rates 1,024 opens and stats save roughly **2.36 ms of CPU**. The larger reader difference needs an independent explanation. Repeat with stable power and scheduler counters before attributing the difference to the shim.

The C test places an inaccessible page immediately below the guest stack pointer, checks invalid descriptors and pointers, missing paths, mask preservation, an alternate signal stack and 16 concurrent threads. [Three Go stress runs](stress.txt) also exercised links, replacement during an open descriptor's lifetime, reuse, signals, garbage collection, concurrent reads and FIFO handoff. These tests do not establish worst-case stack depth, forced slot exhaustion or correctness under every signal interruption. A nonlocal exit or a fork from another thread can strand a slot. Test those cases and a physical 16 KiB-page device before promoting the experiment.

## Reproduce

Recompute the saved evidence from the repository root with `PYTHONPATH=tools python3 diagnostics/stack/report.py results/stack-20261228`. Each .sha file contains the installed APK and engine SHA-256 in that order. Setup shares the first A install and stress shares the paired install. The reader, cached builds, control, stress and failing package scan used the previous image in the private earlytrial app. The successful scans used a new private stacktrial app. Images and app UIDs match within each comparison. The following commands repeat the experiments on the repaired image. Set SERIAL to the selected device and ANDROID_NDK_HOME to the locked NDK.

```sh
set -eu
./hb build --offline
./hb verify
sh diagnostics/stack/build.sh
standard=.build/lib/arm64-v8a/libtawcroot.so
experiment=.build/stack/experiment/libtawcroot.so
install_engine() {
    PYTHONPATH=tools python3 diagnostics/stack/package.py "$1"
    adb -s "$SERIAL" install --no-incremental -r .build/stack/fixed/hyperbionic.apk
}
run_suite() {
    adb -s "$SERIAL" shell am instrument -w -e suite "$1" \
        dev.hyperbionic.stacktrial/dev.hyperbionic.lab.Runner
}
install_engine "$standard"
run_suite stack.setup
run_suite stack.test
install_engine "$experiment"
run_suite stack.test
run_suite stack.control
run_suite stack.test
install_engine "$standard"
run_suite stack.test
install_engine "$experiment"
run_suite stack.pairs
run_suite stack.stress
run_suite stack.scan
install_engine "$standard"
run_suite go.std
```

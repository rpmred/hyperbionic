# Stock Android qualification · 26 December 2026

**A newer build was qualified on 27 December.** It passed all 45 functional and diagnostic jobs and failed four of six timed cases in both runs. [Results](../results/pixel-20261227.md) · [What they mean](performance.md#is-it-under-10). What follows is for the older APK `a5155eb2…`, whose control was slower, so the percentages of the two cannot be compared.

**The final APK failed the 10% gate in the recorded run.** In the 60-pair qualification, direct execution passed compute and the eight-child command. Direct file traversal missed at p95. Linux passed compute and missed both file traversal and child launches. Keep direct execution as the default and Linux compatibility experimental. The real development workflows passed functional checks and still lack matched controls.

[Build and run](implementation.md) · [Plan and acceptance rules](../SOLUTION.md#performance-acceptance) · [Pilot comparison](../REVIEW.md) · [Issue map](../COVERAGE.md)

The [follow-up investigation](performance.md) measured launch, durable marker and Linux operation costs in a separate app. It revises the investment recommendation while preserving the original timings below.

**Device contention.** A second benchmark session later reported using the same Pixel during the final 60-pair qualification and both repeats. The exact overlap per sample is unknown. An exclusive repeat is required before attributing the p95 miss to the app alone. The older 30-pair run predates this reported window.

## Final APK · 60 pairs per workload

[Device and APK](../results/phone-20261226-185542Z/device.json) · [Direct logs](../results/phone-20261226-185542Z/direct.txt) · [Linux logs](../results/phone-20261226-185542Z/linux.txt)

Pixel 11 Pro XL, Android 17, API and target 37, 4 KiB pages, kernel 6.12.81, app UID 10618. Each row represents 60 alternating pairs after one excluded warmup pair. The [static ARM64 probe](../tests/native/probe.c) is byte-identical across the routes. Each baseline uses an [independent packaged launch](../tests/native/control.c) in the same service. The clock starts before the Binder request and ends on the response. Both sides include dispatch, command execution, wait and output checks. Managed jobs also include supervision and workspace markers. This measures a fresh command in a bound service. Installation, app startup and initial image extraction are outside these intervals.

| Route and workload | Median ms, control → managed | Overhead | p95 ms, control → managed | Overhead | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
| Direct, 256 files | 159.75 → 173.54 | +8.63% | 172.42 → 190.93 | +10.73% | Fail |
| Direct, eight children | 167.27 → 181.41 | +8.45% | 187.16 → 190.77 | +1.93% | Within cap |
| Direct, compute | 204.58 → 217.54 | +6.33% | 222.84 → 236.59 | +6.17% | Target |
| Linux, 256 files | 161.20 → 185.45 | +15.05% | 168.55 → 196.37 | +16.50% | Fail |
| Linux, eight children | 170.57 → 225.45 | +32.17% | 181.48 → 252.61 | +39.20% | Fail |
| Linux, compute | 181.72 → 182.49 | +0.42% | 240.23 → 255.67 | +6.42% | Target |

The [scorer](../tools/phone.py) compares unrounded median and nearest-rank p95 independently. Both must stay within 8% to hit the target and within 10% to pass the ceiling. Each route has a separate paired control. Results are specific to these commands on this Pixel.

The direct file p95 was 190.93 ms, 1.26 ms above its allowable time. The Linux eight-child command was slower than its paired control in all 60 pairs. Linux compute varied substantially even though all timing records reported normal thermal status. Across six consecutive groups of ten pairs, the compute control median ranged from 137.6 to 212.3 ms. Treat the +0.42% median as specific to this capture.

## Repeat on the same APK

[Direct repeat](../results/phone-20261226-185856Z/direct.txt) · [Linux repeat](../results/phone-20261226-190004Z/linux.txt)

Each route ran separately for another 60 pairs per workload because direct traversal changed classification and compute times varied. Both runs used the same installed APK, image, UID and phone. No installation or tuning occurred between runs. The direct repeat hit the 8% target on all three commands. The first run's file traversal failure still stands. Linux repeated both failures. The Linux compute median rose from +0.42% to +7.93% and p95 reached +9.58%. These results stay separate.

| Route and workload | Median ms, control → managed | Overhead | p95 ms, control → managed | Overhead | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
| Direct, 256 files | 162.22 → 173.79 | +7.13% | 178.93 → 183.71 | +2.67% | Target |
| Direct, eight children | 172.97 → 179.56 | +3.81% | 192.88 → 203.29 | +5.40% | Target |
| Direct, compute | 199.38 → 205.90 | +3.27% | 219.66 → 221.48 | +0.83% | Target |
| Linux, 256 files | 161.42 → 187.84 | +16.36% | 179.48 → 209.91 | +16.96% | Fail |
| Linux, eight children | 170.26 → 226.22 | +32.87% | 178.26 → 242.62 | +36.11% | Fail |
| Linux, compute | 205.37 → 221.66 | +7.93% | 211.24 → 231.47 | +9.58% | Within cap |

Replay both with `./hb report results/phone-20261226-185856Z results/phone-20261226-190004Z`. The direct report returns 0 and the Linux report returns 1.

## Earlier 30-pair run

[Device and APK](../results/phone-20261226-141717Z/device.json) · [Direct logs](../results/phone-20261226-141717Z/direct.txt) · [Linux logs](../results/phone-20261226-141717Z/linux.txt)

| Route and workload | Median ms, control → managed | Overhead | p95 ms, control → managed | Overhead | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
| Direct, 256 files | 155.50 → 168.68 | +8.48% | 179.26 → 181.96 | +1.50% | Within cap |
| Direct, eight children | 165.00 → 175.91 | +6.61% | 182.82 → 195.08 | +6.70% | Target |
| Direct, compute | 200.95 → 214.14 | +6.56% | 206.62 → 224.33 | +8.57% | Within cap |
| Linux, 256 files | 157.29 → 184.62 | +17.37% | 163.37 → 256.87 | +57.23% | Fail |
| Linux, eight children | 166.07 → 217.89 | +31.20% | 189.79 → 240.03 | +26.47% | Fail |
| Linux, compute | 199.22 → 217.67 | +9.26% | 214.25 → 235.68 | +10.000006% | Fail |

In the 30-pair run, the Linux compute p95 crossed the threshold by a tiny amount. Its exact classification follows the rule, and the magnitude of the excess is too small to interpret as a stable difference. A separate [earlier run](../results/phone-20261226-141226Z/linux.txt) showed +16.40% at compute p95. File traversal varied substantially across builds. The eight-child median was consistently high at +31.08% and +31.20%. The [earlier direct capture](../results/phone-20261226-141155Z/direct.txt) met 8% in all three tests. Keep captures separate.

## What worked

[Smoke](../results/phone-20261226-185542Z/smoke.txt) · [Reopen](../results/phone-20261226-185542Z/reopen.txt) · [Project builds](../results/phone-20261226-185542Z/projects.txt) · [Saved outputs](../results/phone-20261226-185542Z/saved.txt)

All 39 functional and diagnostic jobs passed on the final APK. The [example project](../results/phone-20261226-185542Z/project.example.txt) compiled with GCC and returned 42. The Linux ARM64 runtime distributions came prebuilt. The following project artifacts were compiled on the phone with the [workload recipes](../tests/workloads). The times are single observations without a speed rating.

| Input | Result on the phone | Elapsed |
| --- | --- | ---: |
| Node.js 26.15.1 | Compiled and loaded a native addon, installed an offline local npm package with scripts disabled, launched itself, checked hard-link identity and resolved localhost | 4.22 s |
| CPython 3.15.3 | Compiled a native extension, assembled and installed its wheel offline with pip, imported from site-packages in isolated mode | 8.46 s |
| CPython process pool | Committed and reopened SQLite, spawned two workers, checked eight shared bytes and unlinked the segment | 0.82 s |
| Go 1.27.5 | Built and ran a pure Go executable with 1,024 reads across eight goroutines and self-launch, then a cgo executable with a SQLite transaction. Reran both in a later invocation | 14.38 s and 3.14 s |
| SQLite 3.55.0 | Built the amalgamation, CLI and loadable extension, wrote data, recompiled the shell object, relinked and reopened the stored query | 6.18 s clean and 1.63 s incremental |

The Python wheel job warned that it could not read the termcap database and used basic terminal settings. The isolated import succeeded and returned 42.

Direct tests covered a packaged plugin, SQLite CLI, persistence, parallel reads, cancellation with a grandchild, timeout and bounded output. The Linux tests also checked a TinyCC incremental build, generated program and plugin, link counts, rename over an open file and unlink. The app detected [simulated low space and rejected publication](../results/phone-20261226-185542Z/faults.txt). A [deliberate private worker termination](../results/phone-20261226-185542Z/crash.txt) left a test marker that the [next worker quarantined](../results/phone-20261226-185542Z/recovery.txt).

### Where the Linux overhead appeared

The [in-process diagnostic](../results/phone-20261226-185542Z/profile.txt) timed operations after each parent started. In this single observation, forking eight children that exited immediately took about the same time on both routes. Launching a new executable in each child and walking the file tree were both much slower through Linux. The [earlier paired phase study](../REVIEW.md#cost-inside-a-running-process) also found large costs in those two operations. These measurements guide investigation and carry no pass or fail rating.

| Operation | Direct | Linux |
| --- | ---: | ---: |
| Eight forks with immediate exit | 10.75 ms | 10.97 ms |
| One fork and self-exec | 1.17 ms | 9.32 ms |
| Eight forks with self-exec | 10.07 ms | 41.78 ms |
| Eight traversals of 256 files | 36.16 ms | 115.24 ms |

## Which build the evidence covers

- Replay the final qualification using `./hb report results/phone-20261226-185542Z`. The report returns 1 for valid measurements over the cap. The capture contains all 39 expected functional and diagnostic jobs and 360 scored pairs, with separate setup and warmup records. The expected job lists, app identity, build hash, image digest and device fingerprint were checked.
- The earlier 30-pair run used APK `11295d05…`. Replay the entire capture with `./hb report results/phone-20261226-141717Z`. Expected exit code is 1. Live collection checked job order against that APK. New captures retain the expected job list for later replay.
- APK `90b7774b…` added the generic project entry point. Its [example](../results/phone-20261226-142032Z/project.example.txt) compiled with GCC and returned 42. The [separate phase diagnostics](../results/phone-20261226-141502Z/profile.txt) belong to an earlier build.
- The final local build normalizes compiler and sysroot prefixes. Relative to the example APK, the three changed native files differ only in their 20-byte GNU build IDs. The manifest hashes and signature metadata changed accordingly. The installed [final APK](../results/phone-20261226-185542Z/device.json) matched the locally signed build by SHA-256. The same app installation retained its existing data during the upgrade.

The working tree and a separate fresh source export without the comparison repositories produced identical manifests and unsigned aligned APKs offline. The Gradle cache and verified inputs were available. All 11 checks passed in both directories, including validation of six packaged Android artifacts and 40 Linux ELF objects. Independent research keys produce separate signatures.

| Artifact | SHA-256 |
| --- | --- |
| Unsigned aligned APK | `99f1aa393e5cfacf244e455001537a6382f9a71576a0aad6d505e3b72c2efebc` |
| Local signed APK | `a5155eb26821e3d226ff6473c83edfdb34669294631989885c33d67f6475f381` |

## Remaining acceptance work

1. Test physical 16 KiB and older supported phones separately. ELF alignment alone is insufficient.
2. Keep the compatibility route outside the performance-qualified set. Measure the time spent on direct job markers, supervision and file operations independently before changing durability behavior. Use the existing [phase breakdown](../REVIEW.md#cost-inside-a-running-process) to isolate path handling and exec costs. Retain a change only if link, descriptor, mutation and child-lifetime tests still pass and the affected workloads meet the cap.
3. Establish matched controls for real project builds, installs and restart. Include cold setup, warm caches, sustained runs, energy and memory. Measure source portability separately. No claim is made for compiling the complete Node, CPython or Go toolchains from source for Android.
4. Verify reboot recovery, concurrent SQLite writers, interrupted updates, export and restore of both workspace directories, and cleanup under resource pressure. Localhost is the only resolver check. External DNS, connectivity changes and broad package compatibility remain open.

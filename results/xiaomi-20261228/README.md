# Xiaomi 15T Pro · full APK tests on 28 December 2026 UTC

**All 45 functional and diagnostic jobs passed. Three of six timing cases cleared the 10% ceiling on both runs.** Linux file traversal and child launches missed both times. Direct file traversal missed on the first run. Compute met 8% on both routes.

The Xiaomi 15T Pro (2506BPN68G) ran Android 17, API 37, 4 KiB pages, app UID 10468. The APK built offline from `a3402e6`, passed the build verification and matched SHA-256 `b7a8f1784b4479bf090abafff5110a1e9c45b6c612951b9c55d4f9d9eabe4187` on the device before and after the runs. Instrumentation measured elapsed time on the phone. The file transfer was complete before these runs. [Device and test list](../phone-20261228-020423Z/device.json)

## What built and ran

The Node.js test compiled a native addon with GCC. Packaged Linux ARM64 Node.js 26.15.1 loaded it, installed a local npm package offline with scripts disabled, launched itself and checked link identity and localhost. Go 1.27.5 built and ran pure Go and cgo programs. Both [ran again in a later invocation](../phone-20261228-020423Z/saved.txt). Python built and imported a wheel, used a process pool and verified shared memory. The Python wheel step reported a terminal database warning. SQLite, Autotools, CMake, Meson and Git [passed their checks](../phone-20261228-020423Z/tools.txt).

The [first invocation](../phone-20261228-020339Z/projects.txt) ran projects in a newly installed Linux image. The [full qualification](../phone-20261228-020423Z/projects.txt) ran the same projects with caches retained. Each cell below is one observation in milliseconds, rounded. The [Linux reference](../linux-arm64-20261228/README.md) used the same project files, executable bytes and manifests under Apple Virtualization with two CPUs and 8 GiB. Cross-machine differences cannot isolate compatibility costs.

| Project | Xiaomi first | Linux first | Xiaomi repeat | Linux repeat |
|---|---:|---:|---:|---:|
| Node addon, local package and child | 9,572* | 170 | 506 | 118 |
| Python wheel | 1,801 | 644 | 608 | 199 |
| Python pool | 240 | 64 | 177 | 48 |
| Pure Go | 6,494 | 2,306 | 159 | 18 |
| Go with cgo and SQLite | 1,789 | 379 | 147 | 17 |
| SQLite clean | 4,689 | 1,788 | 4,681 | 1,822 |
| SQLite incremental | 1,119 | 414 | 1,115 | 413 |
| Hard links | 170 | 23 | 267 | 25 |

\* The first Android job paid for extracting the Linux image. Linux extraction occurred before the timer. Compare Node using the repeat column only. The Go repeat reused the build cache. Neither Go run compiled the Go compiler. Node itself is being built in a separate Pixel experiment.

## In-app paired overhead

For each route, compare 60 alternating pairs with one excluded warmup per case. The first run used [direct](../phone-20261228-020423Z/direct.txt) then [Linux](../phone-20261228-020423Z/linux.txt). The repeat used [Linux](../phone-20261228-020621Z/linux.txt) then [direct](../phone-20261228-020647Z/direct.txt). Thermal status was zero for all timed samples. Each pair of percentages gives median / nearest-rank p95. Both must pass independently on each run. The final column shows the largest required reduction across the two runs for each statistic, in milliseconds, holding its measured control fixed.

| Route and case | First overhead | Repeat overhead | Cut to reach 10% (median / p95) |
|---|---:|---:|---:|
| Direct, 256 files | 10.36% / 19.08% | 8.14% / 9.09% | 0.025 / 0.729 |
| Direct, eight children | 1.93% / 9.59% | 1.72% / 2.21% | 0 / 0 |
| Direct, compute | 1.60% / 3.34% | 1.95% / 5.54% | 0 / 0 |
| Linux, 256 files | 34.36% / 31.57% | 37.31% / 32.44% | 1.938 / 1.888 |
| Linux, eight children | 41.99% / 38.29% | 44.69% / 46.95% | 3.912 / 4.763 |
| Linux, compute | 5.56% / 6.62% | 5.38% / 6.98% | 0 / 0 |

## Where to spend effort

1. **Keep incremental build state.** The same pure Go recipe went from 6.49 s to 0.16 s. Preserve the workspace and toolchain cache across launches. Measure no-change, one-file edit and clean builds separately, then test invalidation when a toolchain or dependency changes. This improves the edit loop without changing the clean-build score.
2. **Measure fresh executable startup.** Linux exceeded the paired native time by more than 10% in 59/60 and 60/60 child samples. The second median needs 3.912 ms back to pass, about 489 µs per child if the whole saving comes from eight children. Vary child count across 0, 1, 2, 4 and 8. Split fork-only, executable validation, mapping and initialization. Test reuse of validated immutable ELF metadata only if the measured cost warrants it. Preserve real exec, descriptor, signal and replacement semantics. The existing persistent engine already amortizes the top-level setup.
3. **Separate launch cost from file cost.** Sweep 0, 16, 64, 256 and 1,024 entries. The 1.938 ms median gap at 256 files amounts to 7.6 µs per entry if entirely proportional. In the [single internal profile](../phone-20261228-020423Z/profile.txt), eight walks inside a running process took 14.57 ms through Linux and 15.22 ms direct. Repeat that test before investing in more path caching. Measure journal waits after idle separately from back-to-back requests. Keep recovery and file identity checks enabled.

Use [the scorer](../../tools/phone.py) on each directory separately. The projects and repeated direct runs return 0. The full qualification and repeated Linux runs return 1 for valid measurements above the limit.

```sh
./hb report results/phone-20261228-020339Z
./hb report results/phone-20261228-020423Z
./hb report results/phone-20261228-020621Z
./hb report results/phone-20261228-020647Z
```

[Preliminary probe](probe-20261228-012826Z/device.json) used a smaller image during the transfer. It is excluded from all numbers above.

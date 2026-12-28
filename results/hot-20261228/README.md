# Where Linux workloads spend time on stock Android

28 December 2026 · [Recompute and repeat](../../diagnostics/hot/README.md) · [Compatibility work](../../docs/early.md)

**Two things dwarf the measured syscall opportunities.** The Pixel spent 294 seconds suspended during a 572-second production bundle. The Xiaomi took 5.78 seconds to build Go with an empty build cache and 0.33 seconds after editing one file with build state intact. The first is a measurement of lost availability. The second compares different amounts of compiler work. Neither measures Hyperbionic overhead.

## Follow-up for coding agents

[Agent workload priorities and measurements](../agent-20261228/README.md) cover Git, offline npm ci, a failing Node test, an incremental TypeScript fix and a clean rebuild on Xiaomi. Repeat the commands that follow an edit before prioritizing full runtime builds. [Four Pixel rounds](../soak-20261228/README.md) exercise the private stack proposed below.

## Work in priority order

1. **Track useful execution time across Android sleep and restarts.** Retain elapsed, awake, CPU and scheduler counters per attempt alongside the existing job identity and output hashes. Compare a background build and a user-active build on the same phone, holding the engine, power source, cache and inputs fixed. Verify across suspend and process death separately. This trial observed suspend. It did not kill and restore a running compiler. Avoid a blanket wake lock.
2. **Preserve build state across attempts.** Retain the workspace, dependency tree and tool caches under a stable identity. Verify edited output against a clean rebuild after changes to source, headers, flags and toolchain. Leave dependency invalidation with the build tool. This benefits compilers and agent jobs without requiring a persistent application process.
3. **Test a safe fast path for callers with very small stacks.** Start with file opens and metadata. Compare the same static binaries on the same phone and check both program output and CPU. Include concurrent descriptor reuse, interrupted calls, nested signals and stack guards. The [shim](../../vendor/tawcroot/src/shim.c) deliberately skips Go executables because their stacks can be too small for the handler. Keep that guard until a separate stack or bounded alternative is safe. Count the cost of switching stacks. The experiment below gives this change only about 7 ms of CPU to work with on a relink.
4. **Measure remaining copies and lookups before adding caches.** Count guest bytes validated, paths translated, identity hits and misses per operation on a larger locked package tree. For networking, isolate socket writes, allocation and framing under externally driven load. The server already shows substantial time in a native write function without corresponding signal deliveries. Keep paging speculative until file-backed faults and storage waits explain a material share.

## Production JavaScript build on the Pixel

[Raw run](webpack.txt) · [Exact Webpack configuration](../node-pixel-20261227/monaco.sh) · [Earlier syscall traces](../early-pixel-20261228/README.md)

The Linux Node v26.15.1 executable built on the phone ran Webpack 5.101.3 on Monaco 0.52.2 with minification on, parallel minification off and caching disabled. The job checked the Node hash, compiled 1,195 modules, produced 204 assets with zero warnings and parsed the three JavaScript bundles. The app SHA-256 remained `6c0f525d9893c9554e4a93d8f271bac0923805baed54792a288b1379e150bcd4`.

| One profiled process tree | Seconds |
|---|---:|
| Elapsed including suspend | 571.71 |
| Device suspended, from the difference between boottime and monotonic clocks | 294.47 |
| Awake elapsed | 277.24 |
| User + system CPU across the process tree | 127.62 + 7.03 |
| Leader running / runnable but waiting for CPU | 82.47 / 23.24 |

The unplugged phone reported Doze. **51.5% of elapsed time passed in suspend.** The leader's scheduler counters overlap the process totals. Other thread work, blocking, sampling gaps and scheduler delay prevent interpreting the remaining time as compatibility overhead. Peak RSS reached 2,036,080 KiB, with 904,488 minor and 115 major faults. Fault counts alone cannot identify storage latency or the bytes copied. The external Python observer used 2.15 seconds of CPU.

V8 recorded 19,869 samples at a requested 5 ms interval. Exclusive top frames were Terser **60.9%**, garbage collection **15.5%**, Acorn **7.6%** and Webpack **6.6%**. These are sample shares on the profiled isolate. They cannot be applied to suspended time or summed as CPU across all threads. The earlier trace found just 175 residual signals for a matching bundle. Optimizing another metadata call has little evidence behind it for this build.

## Xiaomi timings

[Forward](hot4a.jsonl) · [Reverse](hot4b.jsonl) · [Forward repeat](hot4c.jsonl) · [Separate profiles](hot4d.jsonl)

Three untraced observations each, in milliseconds. Each column has its own median. CPU includes threads and waited children and can exceed elapsed time. RSS is the peak reported by wait4 in MiB, not a simultaneous sum. There is too little data for a tail estimate.

| Workload | Wall | Range | CPU | System CPU | Peak MiB |
|---|---:|---:|---:|---:|---:|
| npm local install | 324 | 307–330 | 542 | 130 | 96 |
| pip native wheel install | 423 | 414–429 | 401 | 53 | 53 |
| HTTP 1 KiB, whole job | 643 | 614–683 | 1,302 | 328 | 83 |
| HTTP 64 KiB, whole job | 444 | 414–450 | 976 | 286 | 101 |
| Go, empty build cache | 5,781 | 5,745–5,783 | 11,950 | 2,340 | 275 |
| Go, cached packages, output removed | 274 | 268–306 | 357 | 165 | 67 |
| Go, one source edit | 327 | 284–331 | 408 | 164 | 65 |
| Go, 1,024 file reads and self-exec | 23.6 | 17.1–24.5 | 33.8 | 29.8 | 21 |
| CMake/Ninja C++ edit | 3,684 | 3,635–3,693 | 3,595 | 205 | 269 |
| Same project, no change | 6.9 | 4.8–7.6 | 6.3 | 3.3 | 21 |

**Encrypted HTTP.** A separate client issued eight concurrent keep-alive streams to a Linux Node listener on loopback. Each POST received an AES-256-GCM frame with a fresh secret known only to the server. After 32 warmups, 4,096 × 1 KiB achieved **8,594 requests/s** and 1,024 × 64 KiB achieved **3,998 requests/s**. Rates exclude startup and warmup. The client checked every status, frame length, IV uniqueness and ciphertext difference. The server decrypted and checked 44 and 13 frames respectively per run. Server CPU from process start through shutdown was 622 and 453 ms. Key generation, encryption and framing took 97 and 81 ms of accumulated elapsed time including warmup. A separate 1 KiB server profile had 122 idle samples and 72 in `writev` out of 436, with 19 in `randomFillSync` and 18 in `update`. This includes the effects of scheduling a client on the same device. No external network or TLS was involved.

**Go 1.27.5.** The action graph attributed 10.76 CPU seconds to compilation, including 4.44 to the runtime package, and 191 ms to linking. The cached build linked for 174 ms. The edit built for 29 ms and linked for 172 ms. These are compiler-reported tool times from separate runs and exclude driver work. A private empty GOCACHE leaves the kernel page cache intact. The cached binary matched byte for byte. The edit changed the executable hash and preserved the verified child result and all 1,024 file reads. The read workload uses eight goroutines on the same small file and launches one child.

**C++20.** An edit to the executable rebuilt and relinked it, left the C library object untouched and changed the result from 42 to 44. GCC reported 3.25 CPU seconds in optimization and generation, 1.24 in parsing and 0.48 in deferred language work. Phase reporting itself raised observed system CPU to 1.50 seconds. Use these phases to locate work only. A pilot combining phase reporting with syscall tracing was stopped and excluded.

**Package managers.** npm installed one local dependency offline with lifecycle scripts disabled. The lock and loaded module were checked. Its leading named V8 frame was `internalModuleStat` with 32 of 234 samples. Python 3.15.3 pip installed one prebuilt wheel into a fresh target and imported the native extension from there. Of 706 ms under cProfile, 107 ms of self time went to `_referenced_modules` and 49 ms to `marshal.loads`, grouping by function name. These exercise startup and local installation. Neither tests registry access, a large dependency graph or a coding agent login.

## Do signals scale with requests?

On the Xiaomi, [two whole-process traces](hot6.jsonl) ran the same encrypted HTTP workload. The only intentional change was the number of exchanges after warmup. These totals include both client and server.

| POSTs including 32 warmups | read entries | writev entries | writev signals | All SIGSYS |
|---:|---:|---:|---:|---:|
| 96 | 253 | 192 | 0 | 99 |
| 4,128 | 8,398 | 8,256 | 0 | 98 |

**43× the traffic produced essentially the same number of signals.** The socket writes grew by exactly two per round trip. In these runs, repeatedly paying the signal cost on each body cannot explain steady-state throughput. The profile alone would have been ambiguous because a sample at a native write can include time blocked.

## How much could avoiding the file signals save?

The [paired Xiaomi test](hot5.jsonl) confirmed 16 inline openat, 16 fstat and 32 newfstatat signal deliveries against zero for those calls through libc. Then it ran untraced on one thread. Each row has eight pairs of 4,096 calls per arm after warmup, reversing order. Values are median nanoseconds of thread CPU. The final column takes the median of within-pair differences.

| Operation | Inline | libc | Difference |
|---|---:|---:|---:|
| openat + close | 4,123 | 2,474.5 | 1,640.5 |
| fstat | 1,450.5 | 381 | 1,069.5 |
| newfstatat hit | 2,448 | 928 | 1,518.5 |
| newfstatat miss | 2,324 | 789 | 1,534.5 |

The [Go reads](hot4e.jsonl) delivered 1,033 openat and 1,024 fstat signals. Applying those differences gives **2.79 ms** of CPU against a median 33.82 ms. The [cached relink](hot4f.jsonl) delivered 1,248 openat, 155 fstat and 3,107 newfstatat signals. Using all hits or all misses gives **6.93 or 6.98 ms** against 357.4 ms. This models replacing all three routes at the cost of the libc control. It uses warm short names, a different binary and a single thread. Real path distributions, stack switching, concurrency and CPU frequency can change the result. These estimates are neither measured gains nor hard upper bounds.

## Which patterns persist on the revised engine?

[Xiaomi traces](hot4e.jsonl) · [Xiaomi Go relink](hot4f.jsonl) · [Pixel traces](residual.txt) · [Pixel HTTP](server.txt)

| Workload | Xiaomi total SIGSYS | Pixel total SIGSYS | File signals, Xiaomi / Pixel |
|---|---:|---:|---|
| npm local install | 4,541 | 84 | statx 4,468 / 1 |
| HTTP, 96 exchanges | 96 | 97 | statx 16 / 0 |
| pip wheel install | 10 | 10 | openat, newfstatat, fstat and statx all zero |
| C++ edit | 26 | 26 | Same four all zero |
| Go reads + child | 2,538 | 2,587 | openat 1,033 / 1,033 and fstat 1,024 / 1,024 |
| Go relink | 6,050 | 6,067 | openat 1,248 / 1,248 and newfstatat 3,107 / 3,084 |

The phone-built Node also passed both encrypted HTTP cases on the Pixel. A single measured interval took 927 ms for 4,096 × 1 KiB and 373 ms for 1,024 × 64 KiB. The first job took 33.94 seconds end to end including 12.32 seconds suspended. The client timer starts after warmup and uses a monotonic clock. The data cannot localize all that delay to launch. The 96-exchange trace produced 192 writev entries and zero writev signals.

The Pixel npm run had 4,466 statx entries with one signal. The other entries may still involve compatibility code. Similarly, 4,885 newfstatat entries on pip and 5,260 readlinkat entries on the C++ edit produced zero signals for those operations. Raw entries include any reissued calls and engine work. Trace timing is deliberately excluded. The same file-heavy Go pattern appears on both devices.

## Scope and provenance

Both phones ran stock Android 17 on arm64 with 4 KiB pages. The USB-connected Xiaomi 2506BPN68G was charging. It declined installation of the revised trial, so its measurements use the already installed Workbench with bundled Node. The Pixel 11 Pro XL ran the revised engine in the isolated early trial with phone-built Node. The two environments have different hardware, power state, image and binaries. This is a survey of recurring work, with no matched native baseline or cross-phone speedup claim. Rust, Chromium, remote package installation and agent CLIs are outside this run.

| Component | SHA-256 |
|---|---|
| Xiaomi installed engine | `c3818c74527edf8aaebf7750961864fda691ffaeccca76dd422316a8797897ea` |
| Pixel installed engine in all three trials | `ed359aabee927678e3a66c92c077bfb0cf2f48735d50bcbbf21f4d416036bfab` |
| Pixel Webpack APK | `9730dd95ee022212028f69506bc734a81ac2668e63d75eedb73b5cab0978c13d` |
| Pixel trace APK | `dc986796242ee3e6140f55885cab360710ad3982b849bd852c0edc6221053937` |
| Pixel server APK | `2e5691f95e3ca0d36472a520fa3dbfa9f6e0167b069456200ed3e3cfa25c37e8` |

The Pixel manifests evolved as jobs were added. They retain the same root image and engine from `ea49859`. Each Workbench status includes its image, project revision, exit and log length. The test scripts use the existing guest toolchain and fixtures. The production engine is unchanged.

# Pixel preview checks on 2026-12-28

Pixel 11 Pro XL, Android 17 (API 37), ARM64, 4096-byte pages. These are local research builds of `dev.hyperbionic.preview`. See the [reproduction guide](../../docs/compatibility.md) and [upgrade rules](../../docs/preview.md).

## Offline package migration

Starting with [alpha.1](stock.json), we [installed the Wayland tools](installed.txt), [added the protocol definitions and deleted all 11 cached archives](wayland.txt). We saved the final inventory and six checksum samples in /work. The [first compact build](compact-initial.json) and then the [full build](full.json) both preserved the 11 receipts and all 154 listed paths. Six checksums matched each time, including the base hello binary as a control. The scanner ran and the guest compiled and ran a Wayland client and server. See the [first migration](compact-upgrade.txt) and [second migration](full-upgrade.txt). This exercise covers those packages only. Changing an ABI can still break restored software.

The [final compact build](compact.json) added the Android GPU probe with the same Linux image and engine as the first compact build. It omits the Rust toolchain and LLVM 19. The APK fell from 557,949,886 to 411,231,166 bytes (26.3%). Image file contents fell from 1,557,753,510 to 1,154,594,338 bytes. These figures exclude retained generations. Both builds use the same Android package. Returning to a previously installed image digest reopens that generation's data.

## File dispatch

The [initial compact](compact-all.jsonl) and [full](full-all.jsonl) runs used the same seeds. On each, 30,100 queries returned identical results and errors through normal dispatch and forced general handling. The digests matched across images. For the first 100 queries on each, the recorder observed 476 quick answers and 59 in-process general answers under normal dispatch versus zero quick and 523 general under the control. These counts include setup. The [concurrent test](full-race.json) also passed with four readers and 100 symlink replacements.

The [full comparison](full-bench.jsonl) used 21 randomized pairs per workload on the same 512-file fixture. Each run checked the expected output. We excluded warmup and collected scheduling samples separately. Ratios divide general by normal median wall time. Intervals use 4,000 paired bootstrap resamples.

| Workload | General ms | Normal ms | Ratio | 95% interval |
|---|---:|---:|---:|---:|
| Git diff, one changed file | 9.804 | 6.457 | 1.52 | 1.24–1.79 |
| ripgrep search | 21.419 | 20.765 | 1.03 | 0.73–1.75 |
| Node load 512 modules | 181.864 | 177.151 | 1.03 | 0.75–1.31 |

Git showed a clear elapsed-time benefit from the existing quick handlers in this run. For ripgrep the CPU medians fell from 16.020 to 10.123 ms (ratio interval 1.04–2.05), but elapsed time remained inconclusive for both ripgrep and Node. All three elapsed intervals included 1 in the [11-pair compact run](compact-bench.jsonl). The separate full Node sample observed three CPU changes for normal and six for general. One sample per mode cannot justify CPU pinning. Neither comparison measures overhead against native Linux or a speedup over alpha.1.

The [cached npm trace](npm.json) recorded 5,624 quick statx answers, one general answer and four trap fallbacks. For openat the corresponding counts were 1,776, 11 and 195. These counts cover instrumented sites. Investigate the openat fallbacks before adding more statx special cases. Tracing inserts extra syscalls and is excluded from all timings.

## Workloads and Android integration

- [Full smoke run](full-smoke.jsonl) from `sh diagnostics/preview/check.sh smoke` covered a native addon, web tooling, npm and Go. Node 26.15.1 then listened on loopback and encrypted 849,379,336 bytes across 12,899 HTTP requests including warmups and validation. The [server](../../experiments/pong/server.cjs) used a fresh AES-256-GCM key per request and decrypted the first three for verification. The [client](../../experiments/pong/test.cjs) never receives the keys. This is one functional run.
- [Guest bridge](bridge.json) and [tools](versions.txt) checked capability discovery, denied administrative endpoints and invalid inputs. Battery and thermal responses are in the migration logs. The Pixel was locked and notifications were disabled. Visible output, sharing, the document picker, clipboard consent and notification delivery remain unverified.
- [Final compact](gpu-compact.json) and [full](gpu-full.json) each passed the shared-memory Wayland check and the offscreen GLES texture round trip. All 163,840 pixels matched through ANGLE on PowerVR. The paired test exercises a single surface. General Linux desktop support and GPU acceleration for Linux applications remain open.

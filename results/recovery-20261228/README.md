# Recovery during encrypted Node traffic

On the Pixel 11 Pro XL I ran the [three-stage plan](../../experiments/detached/recovery.json) in a separately installed copy of the developer Workbench. The test APK used package `dev.hyperbionic.resumetest` and SHA-256 `28f51d889fb5a5b10f79767d9bfdfbd86fc97b97f89683a5dde7ca4b7da3bb7b`. It shared the signed source image with the running build and had separate storage and a separate UID. The test used the first recovery implementation. Later changes to direct-child retries, execution budgets and handling a scheduler stop have only had build and host checks.

The compiler built a C executable. After the Node client had validated encrypted replies, I sent SIGKILL to the test instrumentation PID under its own UID. No host command restarted the worker or triggered a scheduler run. Android's pending one-shot job then launched the recovery service.

| Field | [Before kill](before.json) | [After kill](after.json) | [Last cached observation](observed.json) |
| --- | ---: | ---: | ---: |
| Android worker PID | 30533 | 30758 | 30758 |
| Node client PID | 30710 | 30776 | 30776 |
| Attempt | 1 | 2 | 2 |
| Committed stages | 1 | 1 | 1 |
| Active stage | traffic | traffic | traffic |
| Log end, bytes | 79 | 343 | 452 |

The same job start time, image, request hash and imported revision appear throughout. Attempt 2 started 2.562 seconds after attempt 1 started. This interval includes part of the original execution. It does not measure typical scheduling latency. The second attempt's supervisor reported over ten seconds of activity before USB disconnected. After reconnecting over Wi-Fi, I retrieved the [final status](final.json), [stage events](events.jsonl) and [full log](log.txt). Attempt 2 finished all three stages. The client verified 12,899 encrypted responses and the executed artifact matched its original hash. Device reboot recovery remains unverified.

The host regression in [test_work.py](../../tests/test_work.py) kills the controller and its process group after real encrypted replies, then runs the controller again on the same job. It checks a single compilation, two HTTP starts, a complete second series of 12,899 encrypted responses and a matching digest after executing the compiled artifact. This tests the checkpoint protocol separately from Android scheduling.

## Node source on Pixel

The separate [node2 job](node2.json) used the earlier Workbench in its own session. It completed without a worker replacement. The [stage events](node2-events.jsonl) record 24.189 s for preparation, 9,841.116 s for the build and 65.206 s for the Webpack stage. The Android worker reported 11,213.84 s total elapsed time. The guest timer summed to 9,930.511 s. The two clocks cover different intervals and can account differently for sleep.

The [guest metrics](node2-metrics.jsonl) contain the JSON lines from the build log, including 23 Ninja slices, the linked Node v26.15.1 executable and Webpack 5.101.3 running Monaco 0.52.2. The Node executable SHA-256 and the emitted app.js SHA-256 both match the [two-CPU Linux run](../linux-arm64-20261228/source.jsonl). Webpack reported 1,195 modules, 204 assets and zero warnings. This comparison checks functional agreement across machines. It cannot isolate runtime overhead.

## Local action log

A later build of the separate Pixel test package used APK SHA-256 `e7b8868d62fda6d750631a6a274a0f00a853167bfed56eb0a658007f3e723135`. The [live log](fence1-inflight.jsonl) shows the compile intent, the result that refers to it, and an outstanding traffic intent. The [command output](fence1-log.txt) shows Node validating encrypted replies. I killed the [worker](fence1-before.json) at that point. [The observer](fence1-after.json) reported pending recovery. Android deferred its scheduled checks with a background restriction while the phone was unplugged at 4% charge. This is separate from the earlier successful recovery above.

The [write counts](write-counts.txt) compare controller metadata for 1, 16 and 256 commands against commit `df72b2f`. Each host run used a fresh job, a 64-character revision and a plan of `/usr/bin/true` stages named step000 onward. Counts sum bytes passed to atomic file replacement and, for the new append-only history, the final event file length. Sync counts include file and directory calls to Python's `os.fsync`. The 256-command run went from 12,783,728 to 458,725 bytes and 2,052 to 1,541 sync calls. This measures controller writes only. It excludes Java, actual flash traffic, filesystem amplification and command outputs.

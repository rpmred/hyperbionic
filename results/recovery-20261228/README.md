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

The same job start time, image, request hash and imported revision appear throughout. Attempt 2 started 2.562 seconds after attempt 1 started. This interval includes part of the original execution. It does not measure typical scheduling latency. The second attempt's supervisor reported over ten seconds of activity before USB disconnected. The phone's final status, artifact check and reboot recovery are unverified.

The host regression in [test_work.py](../../tests/test_work.py) kills the controller and its process group after real encrypted replies, then runs the controller again on the same job. It checks a single compilation, two HTTP starts, a complete second series of 12,899 encrypted responses and a matching digest after executing the compiled artifact. This tests the checkpoint protocol separately from Android scheduling.

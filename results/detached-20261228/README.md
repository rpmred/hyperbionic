# Detached work on physical Android devices

[Run a plan](../../experiments/detached/README.md) with the developer Workbench. All tests used Android 17, 4 KiB pages and the same imported [Node TCP workload](../../experiments/pong). A single local supervisor launched every stage. None of the traffic depended on ADB forwarding. The client in this test intentionally waits ten seconds between batches. These runs test orchestration, not throughput.

## Xiaomi 15T Pro

* The installed Workbench APK matched SHA-256 `614820328602366b62e71c040d9875f12e6b7d5d032127ac441e8c8885964676`. The [plan](short.json) used a 720-second deadline.
* [Before disconnection](pre.json), job wireless1 was preparing. I disconnected the specific Tailscale ADB transport for [80 seconds](transport.txt). ADB could not find the device at either end of the gap. After reconnecting, [the same worker](post.json) was 95 seconds in, running the second stage with 572 bytes of output. [The preparation stage](events.jsonl) finished 25 seconds into the run, during the outage.
* I disconnected the transport again during `follow`. [The observer](observer.txt) detected the missing device, reconnected automatically and continued writing. The streamed output and a separate read of the saved [device log](full.txt) matched byte for byte. [Their SHA-256 values](hashes.txt) match. The serial is redacted in the transport captures.
* The phone served 72 encrypted responses across 24 batches, rejected oversized requests, compiled and ran a C program, and [finished all three stages](final.json) in 269.22 seconds. The [export digest](export.txt) matched the locally retrieved executable and the hash in the final log.
* A [pending cancellation](cancelled.json) skipped the submitted command. A separate [1,048,586-byte log](roll.json) rotated its first segment. Reading from offset 1,048,576 returned the expected final ten bytes. I stopped the Xiaomi worker afterward.

## Pixel 11 Pro XL

The Workbench APK SHA-256 was `9d4ea2b154c5bdea50fb0b128c3eb006bfed834ac623292a1659877ad2b08167`. It used the separate source image. Its app data is independent of the original lab build. USB remained connected for that original job. The observer detached for more than a minute. Compare [preparation](before.jsonl), [serving](after.json) and [the same job after identical resubmission](retried.json). The PID, start time and revision did not reset. A conflicting submission returned code 42.

The [three stages](pixel-events.jsonl) took [644.50 seconds](pixel.json) in a single job. Serving alone lasted 618.95 seconds. The [full log](pixel-log.txt) records 183 successful requests and the same C binary digest as on Xiaomi. The [reattached observer](progress.txt) started at byte 4000 and delivered the remaining 860 bytes exactly.

## Source build diagnosis

The original lab's [Node source job](project.node-source.txt) on the [Pixel](device.json) failed during compilation of Ada, with no deadline, signal or cleanup error. The file names refer to that original job. A [separate compilation](ada.sh) in the two-CPU Linux VM used the generated Ninja command with temporary output paths. [GCC 14.2 reproduced the same error at -O1 and succeeded at -O2](ada.txt). This comparison shares VM resources with the baseline and should not be used for timing. The [new recipe](../../experiments/detached/node/prepare.sh) changes only the Ada object in Workbench's generated build files. Original lab storage was preserved.

[Pixel Workbench compiled the object successfully](ada-pixel.txt) after verifying and unpacking the source archive. The Linux VM also received [the same Ada flag change](vm-command.txt) for subsequent Ninja invocations. Its original experiment image and the source archive are unchanged. The Pixel started a new [on-device build and Webpack plan](../../experiments/detached/node.json) as job `node1` with a 24-hour limit. [This snapshot](node1.json) records work in progress. Linking and Webpack still require separate verification.

The [initial build log](node1-start.txt) recorded the first 352 completed steps and progress in the subsequent Ninja invocation. The phone advanced without a host submitting another command.

# Hyperbionic Android library check · 29 December 2026

Xiaomi 2506BPN68G running Android 17, API 37, ARM64 with 4 KiB pages. The [full library](full.sha256) supplied the Java client. The phone retained its existing lab worker and Linux image `bc397ad1…`. The [new preview](full-preview.json) was built locally and was not installed on this phone.

## What ran

[Device output](xiaomi.txt) came from `sh diagnostics/sdk/check.sh codex legacy` with SERIAL set to the Xiaomi. ADB copied a temporary DEX and fixtures, launched two shell clients under Android Runtime and collected output. Both clients used the installed worker's shell discovery bridge. All queue operations, HTTP requests, package installation and Codex calls ran on the device. No port forward, host model or second application was involved. The isolated sdk_check session was stopped. Its workspace remains on disk.

1. Process 15388 imported a source snapshot and submitted two commands as a plan. That client exited. Process 15422 rediscovered the worker and the job using the saved ID. Node wrote 42, the shell read it back, and the new client verified the exported file hash and contents. The worker stayed up.
2. A separate command checked the working directory and passed a literal environment value containing spaces, an ampersand and shell syntax.
3. The [existing Node server](../../experiments/pong/server.cjs) listened on loopback. Java posted 1 KiB, 64 KiB and 1 MiB. The server decrypted and checked all three. The client checked HTTP status, frame lengths, distinct IVs and changed payloads, then cancelled the server and observed cancellation.
4. The client observed a deliberate failure with exit code 23 and stderr. It resized a PTY, sent input, read the expected output and checked clean exit.
5. npm installed pinned Codex 0.180.0. The CLI ran an edit through a [scripted local Responses endpoint](../../diagnostics/sdk/codex.cjs). Its tool result had to reach the endpoint. The original test failed before the edit and passed independently afterward with identical test source. This test disables the CLI sandbox in a trusted fixture. It evaluates tool execution without model inference.

## Original run and follow-up

The installed worker returned HTTP 500 for an identical job submission because Android threw a plain FileSystemException for a nonempty destination. We extracted and corrected [job publication](../../app/src/dev/hyperbionic/lab/JobPublication.java). The new implementation ran directly on the Xiaomi filesystem. Eight concurrent submissions created one job and recognized seven replays. A changed request or deadline conflicted. An incomplete job was rejected. The legacy flag skips only the HTTP replay test on the old worker. The new worker still needs its end-to-end HTTP replay check.

The [library entry point](../../app/src/dev/hyperbionic/Hyperbionic.java) and the existing app's command dialog compiled. Shell discovery in this test does not exercise same-UID startup through an activity. The dialog, a separate app integration, system reboot and a killed worker were outside this run. See the [API guide](../../docs/android-sdk.md) for reproduction and limits.

The [in-place lab upgrade](upgrade.md) later exercised the current worker over HTTP and ran a command from the launcher on this Xiaomi.

## Local packaging

Both the full and [compact library](compact.sha256) builds passed 47 host tests. Their Java bytecode matched. The full preview was 557,966,270 bytes and the [compact preview](compact-preview.json) was 411,247,550 bytes. The digests identify local build outputs. The AARs are unsigned. The APKs use a local research key.

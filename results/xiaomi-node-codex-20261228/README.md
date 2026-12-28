# A TCP server and a coding agent on the Xiaomi 15T Pro

The [Android 17 device](device.json) ran packaged Linux ARM64 Node.js 26.15.1 in a dedicated developer APK. The regular research APK remained installed and supplied the signed filesystem. Its own manifest still requests no permissions. The [workbench](../../experiments/workbench/AndroidManifest.xml) is debuggable, requests Internet access and runs trusted projects under a separate Android UID. The Pixel source build is a separate experiment.

## Encrypted HTTP round trips

The [server](../../experiments/pong/server.cjs) listened on IPv4 loopback. Each POST to `/ping` generated a new 32-byte random secret encoded as a hex string. Node's built-in crypto module encrypted the request body with AES-256-GCM. The response contained a 12-byte nonce, the ciphertext and a 16-byte authentication tag. The key stayed on the server. This is a workload test. The sender has no way to recover the plaintext from the response.

The [Mac client](external.jsonl) sent the same 1,000-byte binary payload three times through ADB to port 19753. It received three distinct 1,028-byte responses with HTTP 200. The [server](listen.txt) decrypted and compared all three before replying. No network-facing listener was exposed on Wi-Fi. No transfer over ADB contributes to the table.

In each timed run, a separate [Node client](../../experiments/pong/test.cjs) spawned the server, checked repeated and empty bodies, verified oversized input rejection, then used HTTP/1.1 keep-alive. Each client checked status, length, content type, nonce uniqueness and ciphertext differing from the input. The first three responses were verified by decryption before the timed series. Each series excludes 16 warmups. Each run served 12,899 successful requests including warmups and checks, encrypting 849,379,336 bytes. All three phone runs started and ended at thermal status 0.

Each entry gives the median of three run-level measurements. The two numbers in each latency cell are p50 and p95 in milliseconds. Latency includes generating the secret, encryption, TCP transfer in both directions and client checks. The eight-client case uses eight concurrent request loops in one client process.

| Body | Concurrent | Requests per run | Xiaomi req/s | Xiaomi ms | Linux req/s | Linux ms |
|---|---:|---:|---:|---:|---:|---:|
| 1 KiB | 1 | 4096 | 2320 | 0.285 / 0.964 | 13682 | 0.058 / 0.141 |
| 64 KiB | 1 | 2048 | 1218 | 0.750 / 1.422 | 6657 | 0.130 / 0.276 |
| 1 MiB | 1 | 256 | 279 | 3.282 / 6.096 | 926 | 0.908 / 1.950 |
| 1 KiB | 8 | 4096 | 6766 | 0.962 / 2.602 | 24405 | 0.213 / 0.836 |
| 64 KiB | 8 | 2048 | 4796 | 1.303 / 3.498 | 18281 | 0.303 / 0.950 |
| 1 MiB | 8 | 256 | 525 | 12.708 / 29.536 | 1445 | 4.770 / 10.725 |

[Phone 1](pong1.txt) · [Phone 2](pong2.txt) · [Phone 3](pong3.txt) · [Linux](linux.jsonl)

The median time from spawning the server to receiving its listening notification was 48.13 ms on Xiaomi and 13.95 ms in a separate two-CPU, 8 GiB Apple Virtualization Linux VM with the same Node executable. Xiaomi peak server RSS ranged from 148 to 219 MiB. The server started once per run. Even eliminating the entire 48 ms would save less than 1% of the roughly six-second job. Concentrate on steady-state throughput and tail latency. The VM runs on different silicon with a different OS and CPU budget. These numbers cannot establish the 8% same-device overhead target. Neither this test nor the old eight-exit probe measures compounding through multiple generations.

## Codex

* [npm ci](install.txt) fetched the pinned Linux ARM64 package and launcher on the phone over HTTPS, checked the lockfile integrity hashes and started Codex CLI 0.180.0. Installation and version check took 65.2 s. The guest needed the npm registry's IPv4 address added to its hosts file.
* [The first command](codex.json) failed under Codex's workspace-write policy. Bubblewrap could not establish app-server socket mount isolation. The test stopped the retrying job and recorded clean process group teardown.
* In the dedicated test UID with Codex's inner sandbox disabled, the CLI read the failing JavaScript exercise, edited [unique.cjs](unique.cjs) and ran the test on the phone. Independent assertions covered a frozen input, ordering and empty input. The job took 47.2 s including model and transport time. The [command events](codex.json) retain the first sandbox failure and the successful commands, with model deliberation and session identifiers omitted. The CLI warned that it used fallback model metadata.
* The [export digest](export.txt) matched the edited file. After stopping and starting the worker, [Codex launched and the tests passed again](reopen.txt). Repeating the same job ID returned the identical stored result.

Model inference used Qwen3.8 27B in Ollama on the Mac through a temporary ADB reverse connection. No account credentials were transferred. This proves an on-phone CLI, tool execution, file edit and validation against a live model. Standard Codex sandboxing, hosted sign-in, autonomous offline inference and interactive terminal handling remain unverified or blocked. Restrict this mode to disposable trusted exercises. A command in this mode can access the entire workbench UID and the network.

See the [reproduction guide](../../experiments/README.md).

After formatting the Python controller I rebuilt and reinstalled Workbench. The installed SHA-256 matched `5329ff4075a545b2b300baa7fea520e8d53b01f322831f0a84b366705af2b9b0`. The [repeat HTTP test](finalpong.txt) and [persisted CLI, tests and file digest](finalcheck.txt) passed. This last smoke run is separate from the three-run comparison. The worker and temporary port mappings were stopped.

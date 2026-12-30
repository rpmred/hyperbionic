# The next milestone on stock Android

**Import a trusted source tree once. Build it on the phone, disconnect the client, reconnect, edit one file, rebuild and export a verified result.** Keep the app installed throughout. Prove this with a small C project and Go, then repeat with the Node.js source build and a Webpack bundle. Defer Chromium until the workflow is repeatable and the storage and memory requirements are measured.

[Running jobs](implementation.md) · [Xiaomi measurements](../results/xiaomi-20261228/README.md) · [Linux reference](../results/linux-arm64-20261228/README.md) · [Acceptance rules](../SOLUTION.md#performance-acceptance)

## New workload evidence

[The Xiaomi HTTP and Codex runs](../results/xiaomi-node-codex-20261228/README.md) exercise a persistent Node server and an actual CLI edit. The [developer workbench](../experiments/README.md) supplies a separate development-only path for import, job tracking, cancellation and export. The first priorities are normal CLI sandbox support and DNS, followed by profiling sustained request handling against a matched phone control. Separate model wait time from local tool latency. Keep the eight-exit measurement as a diagnostic. At 48 ms once per six-second HTTP job, even removing server startup entirely saves less than 1%.

The [Linux reference](../results/linux-arm64-20261228/README.md) now includes the Node link and Webpack run with the single Ada flag change. The [Pixel recovery test](../results/recovery-20261228/README.md) shows Android restarting encrypted Node traffic with the prior stage committed. The recovered test completed with a matching artifact hash. A separate [Pixel build](../results/recovery-20261228/README.md#node-source-on-pixel) linked Node and ran Webpack. Reboot recovery remains open.

## Work that can start independently

| Group | Start with | What counts as done |
|---|---|---|
| A · Finish the Node proof | Preserve the completed Pixel build. Repeat after a restart and an incremental edit. Keep the two-CPU Linux reference separate. | Record the new binary's SHA-256, path, version, architecture and V8 version. Confirm that Webpack runs that same hash and produces valid editor and worker bundles. Preserve the first failure if a stage breaks. |
| B · Workspaces and dependencies | Split the signed toolchain image from mutable project inputs and outputs. Give each trusted project a persistent directory, toolchain digest, cache directory and storage budget. Start with offline locked dependency archives. | Import two projects without repackaging. Change one without resetting the other. Reject bad hashes and escaping paths. Interrupt import under low space, keep the old tree usable, export a result and verify its bytes outside the app. |
| C · Long-running jobs | Give each submission a persistent job ID, one owner, queryable state, a bounded log with offsets, and cancellation for the process group. Keep short jobs on their current contract. | Run a command longer than ten minutes without slicing it. Disconnect the client for a full minute and reconnect to the same job. Repeated submission of the same request must not launch another compiler. Cancellation leaves no descendants. Worker loss must expose a pending recovery or an explicit interruption. Verify the resumed artifact and attempt history. |
| D · Measure the two recurring misses | Build separate diagnostic binaries for launch and file operations. Keep identical inputs, checks and output expectations on each route. | On each phone, isolate the fixed cost and the cost per child or file. Publish raw measurements and the maximum plausible saving before choosing an optimization. |
| E · Batch the file calls | Follow the [file-batch plan](../research/file-batch-plan.md): instrument one 256-file walk, then prototype engine-side metadata answers validated by one `statx` per directory. | Split measured; prototype behind a flag; 1,104 VM engine tests pass; exclusive-phone 60-pair run at or under the 10% gate, or the entry stays open with the split published. |

A and D can use separate phones. Do not benchmark a phone during a build or file transfer. B and C can be developed independently once they agree on workspace ID, image digest, input revision, lease owner and output location. Keep the existing single-writer lease until concurrency has explicit tests.

## Join the pieces

1. **B + C → a usable local command runner.** Support import, run, follow, cancel, list, reopen and export. Start with a private app interface and a developer CLI. Pass argument arrays, working directory and environment explicitly. Keep the research service private. Add interactive terminal input, resize, EOF and interrupt as a second step. Test a real REPL and command cancellation. The [Android client](android-sdk.md) now uses the general worker. Named test jobs and fixture assertions live in the [benchmark service](../app/src/dev/hyperbionic/lab/BenchmarkService.java).
2. **B + C → recovery and reuse.** Store the complete command and input identity. Only restart an interrupted build after validating its workspace and checking that the previous worker is gone. Resume incrementally through the build system. A generic process cannot continue at its last instruction after death. Keep uncertain workspaces quarantined and provide a read-only inspection/export path. Exercise process death, restart, reboot, invalidated toolchains, changed headers and full storage. Separate client disconnection from device reboot. Test foreground/background behavior on both phones.
3. **A + B + C → a repeatable demonstration.** On a clean install, import the pinned Node source, build with the same options, then run the new binary after restarting the app. Build and load an addon, spawn a child and build Monaco using that path. Verify all hashes and exported artifacts. Repeat with a one-file change. Keep prebuilt Node off the test command path. The current script uses GCC `-O1` and disables Temporal and LIEF. Label that configuration explicitly.
4. **D + the demonstration → release decision.** Measure first import, first build, no-change build, one-file edit, restart and export separately. Record peak storage, memory, CPU time, thermal status and elapsed time. Confirm on an older supported phone and a physical 16 KiB phone before broadening compatibility claims. Both phones tested so far use 4 KiB pages.

For C, update the [project validator](../tools/projects.py), [native request limit](../linux/adapter.c), [instrumentation wait](../app/src/dev/hyperbionic/lab/Runner.java) and [supervisor](../host/job.c) together. The fixture limits are 600 s per project, 720 s for a response and 16 KiB per output stream. The separate workbench can request up to 24 h on the Linux route. The [detached tests](../results/detached-20261228/README.md) cover a wireless disconnect and a separate long job on the Pixel. Android worker loss and device reboot remain separate recovery cases. The Node driver interrupts Ninja after 450 s. A link step longer than the slice could fail to finish before the driver stops on zero progress. Preserve that detection and add an explicit overall deadline to the long-job contract.

Projects run under one Android UID. This plan assumes trusted code, offline inputs and the Linux ARM64 ABI. A project folder is an organizational boundary. Running untrusted code or granting package networking needs a separate isolation and permission review.

## Spend the performance budget selectively

The two [full Xiaomi runs](../results/xiaomi-20261228/README.md) supply the following reductions in milliseconds. Each cell takes the larger shortfall across the two runs for each statistic. Compute already passed. Never add savings from separate percentiles.

| Workload | Cut to reach 8% median / p95 | Cut to reach 10% median / p95 |
|---|---:|---:|
| Linux, eight child launches | 4.138 / 5.021 | 3.912 / 4.763 |
| Linux, 256 files | 2.080 / 2.056 | 1.938 / 1.888 |
| Direct, 256 files | 0.165 / 0.890 | 0.025 / 0.729 |
| Direct, eight child launches | 0 / 0.205 | 0 / 0 |

**First, preserve useful work.** Pure Go fell from 6.494 s to 0.159 s on a repeated build. SQLite took 4.689 s for a clean build and 1.119 s for the narrower incremental recipe. These different tasks show the value of retaining build state. Verify clean and edited results against independent clean builds. Keep invalidation in the build tool. Do not score a cached invocation against a clean control.

**Next, distinguish fixed cost from repeated work.** Run each series with one excluded warmup and 60 alternating pairs, reversing route order on a repeat. Measure both after an idle gap of at least one second and in a burst. The [journal](../app/src/dev/hyperbionic/lab/Journal.java) can avoid a sync inside the worker's 250 ms window. Record actual sync counts. Check the zero-work intercept and the slope over increasing counts against the full command, including tails. Use the same binary on both sides for each measurement.

- **Children.** Compare 0, 1, 2, 4 and 8 sequential fork/exit, self-exec and different-executable children. Test static and dynamic programs separately. On the second Xiaomi run, removing 3.912 ms from eight children requires about 489 µs per child if the whole saving is per child. Time fork, image checks, mapping, first guest instruction and wait. The [persistent engine](../host/job.c) already avoids repeating some setup. Consider reusing immutable ELF load metadata only if the measured share can justify it. Check replacement, file descriptors, signals, process identity, cancellation and exit status. A preforked worker changes process semantics and requires a separately scored opt-in API.
- **Files.** Sweep 0, 16, 64, 256 and 1,024 entries on shallow and deep paths. Separate enumeration, metadata, open, read and close. A fully proportional fix would need about 7.6 µs per entry at the median. Count [existing fast path](../vendor/tawcroot/src/fastcall.c) hits, fallbacks and repeated validation first. The single in-process profile did not show a slower Linux walk. If the gap is fixed, investigate startup and journal waits before caching more metadata. Test concurrent rename, symlink replacement, descriptor reuse, hard links and permission changes.
- **Stop rule.** If the measured cost of a candidate is smaller than the shortfall, that change alone cannot close it. Keep only changes that improve an affected real workflow and preserve semantics. Requalify with diagnostics removed. Use ABI, immutability and operation type as selection criteria. No executable-name checks or language-specific runtime patches.

The Linux VM provides an absolute time reference. Same-phone native controls decide the Android overhead score. Keep unmatched projects marked unverified for overhead even after their functional tests pass.

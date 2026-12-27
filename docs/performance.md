# Where the Android time goes

## Is it under 10%?

**On a phone: no.** On 27 December a build with nearly all of this branch ran the 60-pair qualification on the Pixel, twice per route. Compute passed. File walks and eight child programs failed on both routes, in both runs.

| In the app on the Pixel | Median ms, native → managed, first run | Overhead | Repeat | Within 10% |
| --- | ---: | ---: | ---: | --- |
| Direct, 256 files | 8.45 → 10.77 | +27.4% | +24.1% | No |
| Direct, eight children | 13.09 → 14.87 | +13.5% | +16.1% | No |
| Direct, compute | 123.80 → 126.03 | +1.8% | +0.9% | Yes |
| Linux, 256 files | 9.29 → 12.97 | +39.6% | +37.8% | No |
| Linux, eight children | 12.00 → 22.71 | +89.4% | +96.5% | No |
| Linux, compute | 123.32 → 126.93 | +2.9% | +1.3% | Yes |

[All numbers and logs](../results/pixel-20261227.md). About 2 ms of every managed job was the wait for its record to reach storage. Since then only the first of several jobs waits for that. This change has run in the app but **has not been timed**. It should bring the direct jobs near the limit. It cannot bring the Linux children there.

**Real builds on a phone: not known.** They run and give the right results, but a stock phone cannot run the same Linux programs without the engine, so there is nothing to compare them with.

**In a Linux VM: yes for real builds, no for commands that do almost nothing but start programs.** The table compares the changed engine with a plain `chroot` into the same files, which is the same work without an engine. Each row has 20 alternating pairs. Both numbers must be within 10%.

| Job | Median ms, native → engine | Overhead | p95 ms, native → engine | Overhead | Within 10% |
| --- | ---: | ---: | ---: | ---: | --- |
| `configure` of GNU hello | 3,690 → 3,957 | +7.2% | 4,145 → 4,212 | +1.6% | Yes |
| cJSON with CMake and Ninja | 1,879 → 1,939 | +3.2% | 1,923 → 1,958 | +1.8% | Yes |
| zlib, configure and make | 2,520 → 2,559 | +1.6% | 2,810 → 2,759 | -1.8% | Yes |
| Lua with make | 2,604 → 2,636 | +1.2% | 2,984 → 2,861 | -4.1% | Yes |
| Four large C files with gcc | 858 → 860 | +0.2% | 884 → 867 | -1.9% | Yes |
| Go program with an empty cache, first series | 3,348 → 3,414 | +2.0% | 3,416 → 3,894 | +14.0% | No |
| The same, repeated alone | 3,073 → 3,122 | +1.6% | 3,116 → 3,147 | +1.0% | Yes |
| Copy 2,404 files, `git add`, commit | 283 → 303 | +6.8% | 289 → 306 | +6.1% | Yes |
| Python importing five large modules | 30.5 → 32.1 | +5.4% | 31.3 → 34.0 | +8.7% | Yes |
| `git status` on that repository | 2.0 → 2.9 | +41.3% | 2.2 → 3.2 | +42.6% | No |
| 200 `mkdir` from a shell loop | 34.3 → 42.8 | +24.7% | 39.3 → 48.2 | +22.7% | No |
| 200 `true` from a shell loop | 19.1 → 23.7 | +24.3% | 19.7 → 24.6 | +24.8% | No |

[Raw samples and commands](../results/vm-20261226-engine). The first Go series had two slow engine samples next to a slow native one, so I repeated it alone. Both are shown. `configure` starts hundreds of small programs and is the real build closest to the limit.

The VM runs on an Apple laptop with Linux 6.8, 4 KiB pages and ext4. It says how much work the engine adds. It does not say how a phone's kernel, storage and slower cores weigh that work, and it leaves out the Android app's own share: starting the job, the job record and supervision.

**What the earlier percentages hid.** Every job used to pay 50 to 150 ms for copying the app process, on both sides of the comparison. Against a control without that copy, the same two Linux jobs were about 340% over, not 15% to 39%. The app and its control now both start jobs without copying it. Phone percentages for tiny jobs will therefore look worse than the old ones even though each job finishes sooner.

### What changed

| Cost before | Now |
| --- | --- |
| Job start copied the whole app process, 50 to 150 ms | Started without the copy, as in the [experiment below](#1-starting-a-process-from-the-android-worker-is-expensive) |
| Three syncs per job for a marker file, about 8 ms at the median | One sync for the first of several jobs, in a [checksummed record](../app/src/dev/hyperbionic/lab/Journal.java) |
| Each path, open and stat stopped the program and walked the path again | Most need no stop and no walk. [How](engine.md) |
| Each program start rebuilt the engine's state | The state is handed on |
| One emulated hard link per Git object | Git renames instead |

### What is still over

A program that does nothing costs about 23 µs more to start than its native 95 µs. `git status` on a small repository takes 2.9 ms instead of 2.0. A job made only of such commands stays 25% to 40% over. This is the cost of loading the engine again in every new program, and I found no further large piece to remove.

## The investigation of 26 December, before these changes

**Decision for the next investment.** Fund the launcher and workspace work first. Keep the 8% target and 10% hard ceiling for both median and p95. The Pixel can finish individual jobs much sooner than the first measurements suggested. It also exposed a much bigger relative gap on short jobs. A general Linux implementation within that gap is unproven.

[Reproduce the experiments](../diagnostics/README.md) · [Unmodified lab qualification](qualification.md) · [Engineering plan](../SOLUTION.md)

**Shared-device caveat.** Another local benchmarking session reported use of this same phone from about 18:55 to 19:16 UTC on 26 December. That window covers the final lab qualification, both repeats and the diagnostics below. Its exact sample times were unavailable. Treat these numbers as observations under possible contention, never as an idle-device guarantee. Timing a sync call locates the wait. It does not establish whether the competing process caused it. No samples were deleted. The device disconnected before an exclusive repeat.

## Why the first percentages were misleading

The [initial 60-pair qualification](qualification.md#final-apk--60-pairs-per-workload) timed one fresh command in a bound service. Even the direct control took 160 ms to walk 256 tiny files. Both sides paid for starting a child from an Android app process. A large shared cost makes the percentage difference look small. The original measurements remain valid for that implementation. They should not set the budget for a faster launcher.

On the same physical Pixel 11 Pro XL, Android 17, 4 KiB pages, I installed a separate diagnostic APK under its own ordinary UID. The existing lab APK and its private data stayed in place. All timed commands ran on the phone. The control and managed paths execute the same static ARM64 probe. The Linux path uses the same pinned TAWC component. All results below are wall time unless stated otherwise.

### 1. Starting a process from the Android worker is expensive

[AOSP Bionic's spawn implementation](https://android.googlesource.com/platform/bionic/+/master/libc/bionic/spawn.cpp) selects fork for launches with file actions unless the caller requests the public `POSIX_SPAWN_USEVFORK` flag. Both of our launch paths have file actions. The [experiment](../diagnostics/stamps.c) changed that flag inside Bionic's spawn interface, preserving the original actions, signal settings and process groups for each path. The exact vendor libc revision and the breakdown of time inside the kernel and runtime are unverified.

[Within-run comparison](../results/phone-20261226-190731Z/spawncost.txt), 32 samples per cell, one excluded warmup per cell, eight cases rotated in balanced order. Each number is the median for a fresh command in ms. The exit case loads the probe and immediately returns status 42.

| Job | Control, default → flag | Managed direct, default → flag | Linux, default → flag |
| --- | ---: | ---: | ---: |
| Exit | 51.68 → 4.78 | 65.69 → 13.66 | 69.69 → 23.03 |
| Walk 256 files | 58.63 → 12.47 | 69.48 → 23.80 | 98.29 → 52.81 |
| Eight children | 69.38 → 16.66 | 79.13 → 27.41 | 115.46 → 72.20 |

On direct walks, the calling thread used 21.87 ms of CPU in spawn with default settings and 0.21 ms with the flag. In two separate [default](../results/phone-20261226-190556Z/detail.txt) and [flagged](../results/phone-20261226-190724Z/vdetail.txt) diagnostics, median spawn entry to the first timestamp in direct child main was 135.72 and 1.21 ms. These separate captures illustrate the range. Use the interleaved comparison above for attribution. Spawn can return before the child executes its first instruction in main, so timing only the call misses much of the delay.

**Budget implication.** Keep the faster control. At 11.30 ms for a walk, the entire 10% allowance is just 1.13 ms. Comparing a faster managed path against the old 160 ms control would hide most of the remaining work.

### 2. Crash recovery dominates short direct jobs and some long outliers

The [workspace implementation](../app/src/dev/hyperbionic/lab/Workspace.java) writes and syncs a temporary marker, renames it and syncs the directory. At completion it unlinks the marker and syncs the directory again. The baseline has no marker. The [full image experiment](../results/phone-20261226-190849Z/device.json) used the same Linux image as the lab and the alternate spawn mode on both sides. All 39 functional and diagnostic jobs passed, including child cancellation, forced timeout, crash quarantine, and the Node, Python, Go and SQLite fixtures.

| Fresh command | Median control → managed (ms) | p95 control → managed (ms) | Median / p95 overhead | Repeat median / p95 overhead |
| --- | ---: | ---: | ---: | ---: |
| Direct walk | 11.30 → 21.17 | 16.43 → 30.53 | +87.33% / +85.83% | +130.29% / +60.31% |
| Direct children | 15.73 → 27.10 | 22.82 → 37.30 | +72.33% / +63.41% | +81.08% / +46.57% |
| Direct compute | 111.14 → 122.25 | 128.78 → 254.00 | +9.995% / +97.24% | +30.44% / +7.93% |
| Linux walk | 12.36 → 54.34 | 17.98 → 73.91 | +339.55% / +311.12% | +400.45% / +317.30% |
| Linux children | 16.76 → 74.72 | 26.95 → 93.92 | +345.77% / +248.45% | +352.41% / +319.50% |
| Linux compute | 99.53 → 100.44 | 131.88 → 138.07 | +0.92% / +4.69% | +21.82% / +628.49% |

[Direct](../results/phone-20261226-190849Z/direct.txt) · [Linux](../results/phone-20261226-190849Z/linux.txt) · [Direct repeat](../results/phone-20261226-191124Z/direct.txt) · [Linux repeat](../results/phone-20261226-191146Z/linux.txt). Each series has its own alternating 60 pairs. Compare within each series. None passed consistently. This diagnostic build records extra timestamps. Production acceptance will require an uninstrumented build.

- Direct walk marker handling took 9.05 ms at the median, including 7.54 ms in sync calls. Direct child jobs spent 9.67 ms on markers, including 8.12 ms syncing. The median time allowed for **all** additional work was 1.13 and 1.57 ms respectively. Individual stage medians need not sum to the median total.
- Direct compute pairs 32–35 spent 348, 140, 1,003 and 482 ms syncing the marker. In the 254 ms observation that set p95, 140 ms was sync time. Linux repeat pair 34 spent 879 of 946 ms syncing. These stalls occurred in clusters. The recorded thermal status stayed normal. The traces identify where the worker waited. They cannot identify which storage subsystem or concurrent activity caused the delay.
- A [separate disposable control](../results/phone-20261226-191227Z/scratch.txt) kept direct supervision and omitted the marker only for fixed read-only commands. Across 60 balanced blocks, the walk median fell from 18.61 to 8.86 ms against a 9.30 ms control. Its p95 was 20.95 vs 19.53 ms. The eight-child p95 still missed at 38.61 vs 32.37 ms. Removing recovery for arbitrary projects is unsafe. This experiment measures the cost that can be avoided where no persistent state is at risk.

### 3. Grouping recovery writes helps a real group, with limits

[Batch experiment](../results/phone-20261226-191028Z/batch.txt). All four paths process one service request, launch a fresh executable for every walk and verify every output. Each row has 32 balanced observations. The grouped worker records one active job covering the whole group. It only returns success after the final check. An interrupted group would require inspection as a whole. It cannot provide per-command durable acknowledgements.

| Walks per request | Control | Direct marker per walk | Direct marker per group | Linux marker per group |
| --- | ---: | ---: | ---: | ---: |
| 4 | 27.62 ms | 55.44 ms | 36.23 ms | 136.45 ms |
| 16 | 105.88 ms | 225.69 ms | 124.14 ms | 677.13 ms |

At 16 walks, direct marker time fell from 108.44 to 8.54 ms. Total median fell 45%, yet grouped direct overhead was still 17.25% at the median and 19.42% at p95. The 16-walk p95 was 160.84 vs 134.69 ms. Keep this as a distinct workflow. A group cannot qualify a single command.

### 4. Linux has additional costs inside the running process

The [same binary](../diagnostics/detail.c) measured these phases after startup. File tests rotated order across 32 paired runs using four-byte files. All figures are median ms for the indicated count from the [default launch experiment](../results/phone-20261226-190556Z/detail.txt). The [alternate launch experiment](../results/phone-20261226-190724Z/vdetail.txt) also shows large gaps in metadata, opens and child launches.

| Operation | Direct | Linux |
| --- | ---: | ---: |
| List 256 names | 0.219 | 0.226 |
| 256 metadata checks relative to a directory descriptor | 0.265 | 3.116 |
| 256 opens and closes relative to that descriptor | 0.574 | 3.461 |
| 256 opens, four-byte reads and closes | 0.962 | 3.926 |
| 256 metadata checks on one open descriptor | 0.110 | 1.674 |
| 256 positional reads from one open descriptor | 0.134 | 0.119 |
| Eight forks with immediate exit | 4.774 | 9.103 |
| Eight forks with a fresh executable | 9.422 | 35.503 |

The large gaps were in name lookup, metadata and launching another image. Listing entries and reading already-open bytes were close in this sample. File metadata remained expensive even with an open descriptor. Using the working directory instead of a directory descriptor improved Linux stat from 3.116 to 2.686 ms and open/close from 3.461 to 2.963 ms. That is insufficient by itself.

The code gives specific places to investigate. [Directory-relative resolution](../vendor/tawcroot/src/syscalls_fs.c#L132) recovers a guest path from a descriptor. [Path walking](../vendor/tawcroot/src/path_walk.c#L301) handles links and mount identities. [Metadata handling](../vendor/tawcroot/src/syscalls_stat.c#L226) includes link and identity adjustments. [Child execution](../vendor/tawcroot/src/exec_handler.c#L422) checks the target, transfers execution state and starts a fresh image. These are engineering hypotheses. The measurements isolate operations. Attribution to individual internal functions still requires instrumentation.

## The storage investment has a measured limit

The [storage-only trial](../results/phone-20261226-191323Z/storage.txt) compared the real marker sequence against two writes to an already allocated file. The alternative wrote one 4 KiB page before and one after a simulated job, with a data sync after each. No child was launched. There were 300 paired observations after one warmup, with alternating order and a 500 ms pause between pairs. Times exclude the pause, initial allocation and readback checks.

| Two transitions | Median | p95 | Maximum | Observations over 10 ms |
| --- | ---: | ---: | ---: | ---: |
| Current marker | 8.155 ms | 14.284 ms | 82.623 ms | 71/300 |
| Two preallocated pages | 1.513 ms | 5.184 ms | 15.412 ms | 1/300 |

The pages were faster in 293 pairs. Order mattered. When the pages ran first their median was 2.66 ms, compared with 0.70 ms when they followed the marker. Adjacent writes may share device work. The isolated test did not reproduce the second-long stalls seen in the complete runs. Their deeper storage or scheduler cause remains unknown.

At the first flagged walk's baseline the median allowance was 1.13 ms and the p95 allowance was 1.64 ms. This isolated prototype exceeds both amounts on its own. Percentiles from separate tests cannot be added to predict an end-to-end result. The [prototype](../diagnostics/Storage.java) has no torn-write recovery or durable commit protocol. The separate `slots` experiment compiled, but the phone disconnected before a live-command capture.

## A specific Linux candidate

A separate local investigation in ndk-perf-base (revision `8e42773`) supplied a directory-prefix patch. It remembers previously resolved directory prefixes and checks their identity before reuse. I confirmed it applied to a clean copy of all five affected files and cross-compiled for ARM64 with the locked NDK. The experimental binary SHA-256 starts with `8d693b9dbc12`. The shipped component remains `fbbedc218b09`. The other session maintains that patch separately.

Test this candidate first on deep, repeated directory lookups. The reported shell improvement on Git has no app-UID validation here. Require isolated comparisons of shallow walks, a deep source tree, and parallel Git status, with a matching direct control. Exercise directory replacement, inode reuse when birth time is unavailable, link transitions, renamed descriptors, view changes and concurrent mutation. Run upstream tests before adoption. The patch addresses one source of lookup cost and offers no demonstrated solution for fresh child execution.

## Investment plan and stop rules

These are proposed engineering time boxes for one engineer, with independent test devices available. They estimate investigation effort. There is no defensible delivery date for universal 10% compatibility.

| Priority | Investment | Deliverable and decision |
| --- | --- | --- |
| 1 | 3–5 days on the launcher and controls | Integrate the Bionic flag behind a build option for trusted packaged entries. Use it on both control and managed paths. Check every file action, descriptor inheritance, signal mask, process group, cancellation during launch, timeouts, missing executable, repeated failures and concurrent app threads. A blocked spawn delays return to the supervisor. Prove a bounded failure path, otherwise keep the old launch implementation for that condition. Require repeatable absolute latency gains and no correctness regression. Keep percentage qualification independent. |
| 2 | 5–8 days on durable job boundaries | Finish the live two-page comparison. Build a versioned recovery record with generations, integrity checks and conservative quarantine if either the latest state or cleanup is uncertain. Persist initial file and directory before use. Inject partial writes, sync errors, low space, process death and restart at every transition. Preserve the old marker for migration. Stop if ordinary isolated jobs still miss either required time threshold or any corruption is admitted. Never disable sync globally. |
| 3 | 3–5 days on separate execution contracts | For trusted immutable inputs with no persistent outputs, test a disposable work directory with no durable per-command state. Prove that stale outputs cannot be reused. For callers that genuinely submit a complete workflow, expose an explicit group with one final acknowledgment and whole-group recovery. Keep existing single-job semantics and publish both scorecards. Avoid spending more time increasing artificial batch sizes. |
| 4 | 5–10 days on Linux feasibility | Instrument guest path translation, metadata adjustment, executable validation, state transfer and image mapping in a separate build. Count operations and time per phase. Test one change at a time, starting with redundant work within a single lookup or exec. Preserve rename, directory-descriptor reuse, link identity, write visibility, permission checks, process identity and signal behavior. Stop if the remaining unavoidable cost exceeds the measured budget. Keep Linux opt-in for functionality. |
| 5 | 5–8 days for a first cross-device decision | Repeat with production builds and equivalent native controls on this Pixel, an older supported phone and a physical 16 KiB phone. Include cold and warm runs, idle and controlled private-storage load, charging state, foreground state, CPU time, memory, energy and thermals. Score real install, build, child execution and reopen separately. Publish failures. No claim for a workflow without a matched control. |

**Start with exclusive device access.** Reserve the phone for one benchmark harness at a time. Repeat the unchanged lab and the full diagnostic comparison in a quiet window. Repeat under a documented, bounded storage load in private test data. Report both conditions separately. Keep the test order, full raw logs and power state. Recheck that the launcher and marker effects persist before production changes.

**Fund priorities 1 and 2 first, about 8–13 engineer-days.** Start with the short direct commands because the same host costs affect Linux too. For a flagged Linux child command, a 16.76 ms control permits 18.44 ms total. The measured 74.72 ms must drop by about 56.3 ms, or 75%. Even eliminating the entire marker would leave most of this gap. For Linux traversal, 54.34 ms must fall to 13.60 ms. These are large reductions in the complete workflow. A universal 10% commitment would be premature.

Use two acceptance tests for each change. First check absolute elapsed time against the previous implementation. Then compare with the fastest equivalent native control under the same conditions. Both the median and nearest-rank p95 must meet the cap on every required workload and repeat. Keep diagnostic timings separate from release qualification. Preserve failures and do not pool unstable runs.

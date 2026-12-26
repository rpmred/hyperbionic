# Hyperbionic runtime decision · 26 December 2026

[Integrated APK and usage](docs/implementation.md) · [Measured support and limits](docs/qualification.md)

**The [engineering plan](SOLUTION.md) selects direct execution as the default.** TAWC is the one Linux compatibility component worth retaining for this project. The additional [phase measurements](#cost-inside-a-running-process) show why routing all software through it would miss the budget. Shroot contributed design and regression evidence. Neither engine meets the full performance budget.

[Phone pilot and reproduction](pilot/README.md) · [Raw evidence](results/) · [Architecture](SOLUTION.md) · [Original 121 issues](COVERAGE.md)

## What ran on the phone

The same signed, non-debuggable APK ran both engines on a physical Pixel 11 Pro XL, Android 17, API and target 37, kernel 6.12.81, 4 KiB pages. The app ran as UID 10593 with no requested permissions. ADB drove self-instrumentation. No root, special VM, guest CPU emulation, runtime source patches or desktop timings. This is a headless pilot with trusted inputs.

Both engines ran the same Debian glibc 2.41 `hello`, completed 1,024 verified reads across eight goroutines in a static Go 1.26.3 binary, and used Debian TinyCC to compile and run a C program on the phone. A second instrumentation invocation verified the saved program **before recompiling**. Both returned the expected child status 42, missing executable status 127 and cancellation after a readiness marker. See [TAWC setup](results/tawc-first.txt) and [Shroot setup](results/shroot-first.txt). These are functional results. Neither compiler performance nor general compatibility follows from them.

### Fresh command times

Each cell gives direct → candidate in milliseconds and the elapsed-time overhead. The 8% target and 10% maximum apply independently to the median and p95 of each workflow. Values below are rounded for display.

| Engine and capture | Command | Median | p95 | Decision |
| --- | --- | ---: | ---: | --- |
| [TAWC, 30 pairs](results/tawc-cold.txt) | 256 files | 109.94 → 122.94 (+11.82%) | 123.26 → 145.17 (+17.78%) | Fail |
| | 8 child launches | 114.49 → 138.54 (+21.01%) | 124.19 → 152.18 (+22.53%) | Fail |
| | Compute | 170.93 → 170.57 (−0.21%) | 194.63 → 197.08 (+1.26%) | Target |
| [TAWC repeat, 60 pairs](results/tawc-repeat.txt) | 256 files | 105.91 → 113.61 (+7.27%) | 128.54 → 141.78 (+10.30%) | Fail |
| | 8 child launches | 106.09 → 138.44 (+30.49%) | 155.37 → 181.70 (+16.95%) | Fail |
| | Compute | 181.89 → 188.93 (+3.87%) | 197.24 → 200.32 (+1.56%) | Target |
| [Shroot, 30 pairs](results/shroot-cold.txt) | 256 files | 110.17 → 344.14 (+212.36%) | 146.86 → 470.86 (+220.62%) | Fail |
| | 8 child launches | 139.50 → 375.61 (+169.24%) | 162.61 → 436.66 (+168.53%) | Fail |
| | Compute | 158.80 → 295.27 (+85.93%) | 195.97 → 342.48 (+74.76%) | Fail |

The [earlier Shroot-only APK](results/cold.txt) also failed every case in 30 pairs. Its median overheads were +238.36%, +177.56% and +101.63% respectively. The table uses the dual-engine APK. Each series has its own direct controls. Baselines varied between runs, so compare within a row. A 0.21% difference gives no convincing evidence of a speedup.

**Measurement boundary.** [The probe](pilot/fixture/probe.c) is one byte-identical static Linux ARM64 musl ELF. Direct execution uses the APK's native library directory. Each candidate uses its own private filesystem with the same inputs. File traversal lists 256 entries and checks metadata and four bytes per file. The child case performs eight sequential fork, exec and wait cycles. Compute runs 25 million integer iterations and checks the final value.

[The harness](pilot/src/Pilot.java) times log setup, launch, wait, teardown and output verification. Each command starts a fresh process against an existing workspace. One excluded warmup pair precedes each series. Order alternates every pair. Provisioning, app startup and initial file creation are outside the timer. The compute result includes startup and cannot isolate CPU throughput. Direct controls also include appreciable fixed costs. A future in-process or persistent-worker path needs its own equivalent control.

[The scorer](pilot/report.py) checks completion, expected outputs, restart, pair order, sample count and thermal status. It compares percentile ratios, using nearest-rank p95. All measured rows reported thermal status 0. With 30 observations, p95 is the second slowest. The file result is sensitive to variation and still fails under the agreed rule. No energy, memory, full builds, warm sessions, device reboot, 16 KiB hardware, or second phone were measured.

## Cost inside a running process

**Decision tested.** Would keeping a parent process alive remove enough overhead to make TAWC the default? The work inside the parent was already substantially over budget. The diagnostic APK used the same target, app UID, device and byte-identical TAWC component as the earlier trial. Its [new static probe](pilot/diagnostics/profile.c) ran on both sides. One excluded warmup and 60 alternating pairs used a fixed phase order. Thermal status was 0 throughout. The control accessed an app-private directory directly. TAWC used its Linux workspace.

| Phase | Direct median | TAWC median | Median change | Direct p95 → TAWC p95 | Slower pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 forks with immediate exit and wait | 5.78 ms | 10.02 ms | +73.4% | 10.84 → 16.35 ms | 54/60 |
| 1 fork, self-exec and wait | 1.16 ms | 4.71 ms | +305.6% | 2.45 → 7.17 ms | 59/60 |
| 8 forks with self-exec and wait | 8.10 ms | 37.10 ms | +358.3% | 14.29 → 50.87 ms | 60/60 |
| 8 passes over 256 files, checking metadata and content | 32.42 ms | 114.67 ms | +253.8% | 37.31 → 120.79 ms | 60/60 |
| All four phases within the parent | 46.55 ms | 168.29 ms | +261.5% | 56.03 → 181.69 ms | 60/60 |
| Full diagnostic command including outer launch and verification | 179.80 ms | 304.75 ms | +69.5% | 193.35 → 322.13 ms | 60/60 |

These are medians of the corresponding samples. The sum row uses per-run sums. The outside portion of the command took a median 132.60 ms direct and 137.56 ms under TAWC. It includes all uninstrumented work and cannot be assigned solely to startup. This large common cost explains how a short command's percentage can look much better than repeated work. Timings inside the parent use CLOCK_MONOTONIC. They exclude the outer launch but include nested children and any scheduling delays. There was no persistent service across pairs. These are diagnostic results, separate from the [fresh command](#fresh-command-times) acceptance tests.

**Build and persistence.** The [build run](results/diagnostic-build.txt) checked shared inode identity and link count, compiled two C objects with Debian TinyCC, linked and ran the program, changed one source, rebuilt only that object and relinked. The expected exit changed from 41 to 42. A separate dynamically linked guest loaded a generated shared library by name and called an exported function returning 57. The [next app invocation](results/diagnostic-phases.txt) rechecked the hard links, program and plugin before timing. These checks cover one controlled fixture. They do not measure equivalent native build performance, package installation, reboot durability or arbitrary extensions.

**Single-repository feasibility.** I exported just `tawcroot/src`, `tawcroot/include` and `tawcroot/Makefile` from the pinned TAWC commit into a fresh directory, 100 files total. The NDK production target built without the app, compositor, other reference repositories or test library. The stripped 182,392-byte executable matched both measured APKs byte for byte. The full upstream test build separately depends on [cleat](references/tawc/deps/deps.list#L34). This verifies source separability. The integrated repository now contains this subset under [vendor/tawcroot](vendor/tawcroot).

[Reproduction instructions](pilot/diagnostics/README.md) · [Phase analyzer](pilot/diagnostics/analyze.py) · [Raw records](results/diagnostic-phases.txt)

## Shroot code review

**Strong enough for a controlled pilot. Poor fit for the default command path.** This is a sampled review of the production client, launch and storage paths, selected tests and release checks. It is not a full audit.

| Finding | Evidence and consequence |
| --- | --- |
| Sound client contract | [Public header](.work/shroot/include/shroot.h#L18) and [ownership rules](.work/shroot/embedding.md#L178) separate backend errno, exit code and signal. The [client](.work/shroot/src/client.c#L116) takes ownership of a specific child and obtains a pidfd before authorizing storage mutation. It validates protocol messages and rejects closing a live job. Keep these distinctions in the host API. |
| Careful persistence | [Publication](.work/shroot/src/image_publish.c#L121) stages data, syncs and renames without replacement. A parent sync failure leaves the published destination available for inspection. Reuse this recovery rule when installing an image. |
| High priority · misleading import failure | Two real imports without a worker TMPDIR reported a read-only filesystem at the same archive entry, then returned −35, a deadlock error. [First](results/import-no-tmpdir.txt) and [repeat](results/import-no-tmpdir-repeat.txt). An app-private TMPDIR worked on both subsequent pilot variants. Keep the explicit path and preserve the original diagnostic. |
| High priority · lifecycle responsibility | [Cancellation](.work/shroot/src/client.c#L215) sends SIGTERM. The caller still owns waiting, timeouts and final close. Some [IPC invariant failures](.work/shroot/src/ipc_io_job.c#L18) abort the worker. Use a separate process, a single reaper and a bounded escalation policy. Test stalled descendants, worker death and recovery before general use. |
| Integration and maintenance | [Context open](.work/shroot/src/client.c#L29) checks the image executable. It cannot certify the entire helper set. Pin and audit the bundle. Large, dense modules such as [supervisor execution](.work/shroot/src/supervisor_execution.c) raise the cost of a long-lived fork. The project requires Linux 5.15+ and explicitly excludes hostile-code isolation in its [README](.work/shroot/README.md). |
| Meaningful test discipline with a device gap | [Client tests](.work/shroot/tests/test_client.c) and [integration tests](.work/shroot/tests/test_client_integration.c) exercise protocol errors, argv, descriptors and cancellation. [Upstream CI](https://github.com/mekhontsev/shroot/actions/runs/48213408462) passed its client, Linux ARM and packaging jobs. The [Android jobs](.work/shroot/.github/workflows/ci.yml#L121) build and inspect packages. I ran the upstream production bundle audit locally and verified the release digest. I did not rerun the full upstream test suite. |

**Import diagnosis to test upstream.** [Image extraction](.work/shroot/src/image_layer.c#L427) logs the entry failure before ending the batch. [Batch cleanup](.work/shroot/src/inode_durability.c#L27) can replace an existing error with EDEADLK if SQLite has already returned to autocommit or another invariant fails. The [SQLite translation](.work/shroot/src/storage_database.c#L249) maps READONLY to EROFS. This is a plausible masking path. The exact branch and reason for the original failure remain untraced. Reproduce with missing, unwritable and valid temp directories, instrument rollback state, and preserve the first error while reporting cleanup failures separately. Verify cancellation followed by a clean retry. No vendor patch or upstream report was submitted.

## What to take from each alternative

### TAWC

The most relevant component is the freestanding [tawcroot](references/tawc/tawcroot/README.md), independent of the compositor. Upstream targets [SDK 36](references/tawc/app/build.gradle.kts#L114). We cross-built the production ARM64 component unchanged and ran it in our target-37 app. Its [fixed dispatch table](references/tawc/tawcroot/src/dispatch.c) and [path walker](references/tawc/tawcroot/src/path_walk.c) let the calling thread handle selected operations. [Shared IPC](references/tawc/tawcroot/src/ipc_broker.c) has a separate owner per filesystem. This separation is the useful design idea. Ordinary file access does not require consulting a central database for each operation.

The [exec handler](references/tawc/tawcroot/src/exec_handler.c#L634) and [loader](references/tawc/tawcroot/src/loader_exec.c#L207) perform extra work on child launch. That is a profiling hypothesis. The timings alone cannot tell how much it costs. Source quality is promising, with [focused integration tests](references/tawc/tawcroot/tests/integration/) and [documented deviations](references/tawc/notes/tawcroot/status.md). Signal-stack limits, reentrancy, a finite reserved descriptor table, blocking calls, lowered resource limits and incomplete shared-memory directory behavior deserve specific regressions. Use trusted code only.

### BionicX

Borrow the [recursive ELF dependency check](references/bionicx/tools/resolve-elf-deps.py) and [version audit](references/bionicx/tools/check-glibc-symbol-floor.py) concepts. The latter scans numeric major/minor tags across the version dump. Our [packaged-fixture check](pilot/preflight.py) matches required version nodes to actual providers, including nonnumeric names. It verified seven ARM64 objects. It does not prove individual symbol binding.

The [shared memory code](references/bionicx/native/runtime/sysv-shm.c#L22) shows explicit quotas and descriptor ownership. Test client death, name collisions, lifetime and process-shared locks before promising compatibility. Avoid its [application-specific filesystem behavior](references/bionicx/native/runtime/fhs-path.c#L10). The project documents a [patched glibc and unsupported lock cases](references/bionicx/docs/COMPATIBILITY.md#L55) and [targets 28](references/bionicx/android/app/build.gradle#L9). It is a useful reference for packaging and scope limits. We did not adopt its runtime.

### Android on Linux Runtime

The [device doctor](references/android-on-linux/runtime/alr/src/cli/doctor.c) checks whether observations reflect an app process. The [wrapper inventory](references/android-on-linux/runtime/alr/src/preload/wrappers.def) describes how shell-only tests passed despite missing process entry points. Adopt an independently specified operations list and test direct exec, spawn, shell and static callers separately. Our pilot already records the app identity and exercises direct child exec. Spawn and shell coverage remain open.

The [preload layer](references/android-on-linux/runtime/alr/src/preload/alr_preload.c) and [event supervisor](references/android-on-linux/runtime/alr/src/supervisor/alr_supervisor.c#L419) separate common library operations from exceptional events. A libc hook alone cannot cover a static caller. The app deliberately [targets SDK 28](references/android-on-linux/app/build.gradle.kts#L52). Its [published phone comparison](references/android-on-linux/runtime/alr/README.md#L68) reports 36 ms vs 33 ms for Git status, using different Git versions for the native and guest programs, seven runs and no p95. That cannot qualify this APK.

## Prescription

The [single-repository implementation plan](SOLUTION.md) is authoritative for implementation order, source selection, interfaces and acceptance. The measurements above are the evidence for those decisions.

## Source checkouts

For reference, the upstream license files are [Shroot](.work/shroot/LICENSE), [TAWC and its component terms](references/tawc/README.md#L60), [BionicX](references/bionicx/LICENSE) and [Android on Linux](references/android-on-linux/LICENSE).

| Project | Reviewed commit | Local scope |
| --- | --- | --- |
| [Shroot v1.2.0](https://github.com/mekhontsev/shroot/tree/c18a372060fcc5bfe87d530a9276cadf0a0688b5) | c18a372060fc | [.work/shroot](.work/shroot/) and matching upstream production Android release |
| [TAWC](https://github.com/wmww/tawc/tree/dbbb0028b95c229b61c32f65f5d3138e68b210e1) | dbbb0028b95c | [references/tawc](references/tawc/), production tawcroot built and exercised |
| [BionicX](https://github.com/taowen/bionicx/tree/7bc2dd9f27640e9de525e3599e653600af125d34) | 7bc2dd9f2764 | [references/bionicx](references/bionicx/), source only, graphics submodules omitted |
| [Android on Linux](https://github.com/Meapri/android-on-linux/tree/bf2c883b3776acc09e6636ffa5d59177290181df) | bf2c883b3776 | [references/android-on-linux](references/android-on-linux/), source only. This is the ALR project from the earlier comparison, interpreted as “AndroidLinux”. |

All four source trees were left unchanged. The installed APK matched the measured build by SHA-256. Signature and packaging alignment checks passed. Five local tooling tests passed, including rejection of altered probe bytes, missing dependencies, missing version nodes and incomplete phone logs. No third-party desktop APK was installed. The locally signed `dev.hyperbionic.pilot` remains installed with its private test data.

| Artifact | SHA-256 |
| --- | --- |
| Extra diagnostic APK | `9703c2e20ea54687fddaa85d0fd923ea0aae549862f1a496a7a96e33f36fafa8` |
| Isolated and packaged tawcroot | `fbbedc218b0983efc64ffbebe16f15df68877bd681a815fe95485e06bc45e5eb` |
| Measured dual-engine APK | `10bdfcf21cb4379cb79045c5913b84d6bb489db9eebf6d54fa328a66fec27af8` |
| Earlier Shroot-only APK with TMPDIR | `9d10fbe2023ded03dbcfa759cf6f020314b288b318189d65cbad37b9783ccbd0` |
| Baseline rootfs TAR | `6366c8b61fb989948e0d1a47950058345cbab91ac4c15bc97bd3d144bab08030` |
| Baseline direct and guest probe | `5c18d1f440976cc54848474a678482b590991f8214c226dc56bf3e098d2d781f` |

# Hyperbionic engineering implementation plan

**Decision record · 26 December 2026 · Personal research · Integrated research APK built · Linux performance gate failed**

[Build and run](docs/implementation.md) · [Integrated results](docs/qualification.md) · [Original pilot](REVIEW.md) · [121-issue map](COVERAGE.md) · [Original brief](What%20breaks%20when%20you%20compile%20for%20Android%20Node%2C%20Python%2C%20Go.md) · [Project research](RESEARCH.md)

## Decision

Build **one repository, one Android host, one job API and one optional Linux compatibility component**. Run compatible ARM64 artifacts directly. For trusted programs that require a Linux environment, use the standalone `tawcroot` component behind the same API. Select once for the whole process tree. Keep the platform independent of programming language.

**Go for a capability-scoped platform. No-go for a universal ≤10% Linux compatibility promise.** The 8% target and 10% hard ceiling apply to every required workflow. Neither tested Linux engine clears them. If all 121 issues must disappear transparently at that speed, the evidence does not support starting that project. The deliverable here is a measured support matrix, explicit failures and a reusable platform for the combinations that pass.

Target stock ARM64 Android, target SDK 37, ordinary app identity, no special grants. Use minimum API 34 for the first integrated APK to match the tested pilot. Earlier API 31 support was a proposal and remains untested. No root, privileged VM, CPU translation, remote execution, target downgrade, runtime-specific patches or application-name rules. Narrow OS emulation is allowed within the shared budget. Licensing has zero weight in selection, trials and component reuse.

### Evidence that set the design

| Decision | Decisive evidence |
| --- | --- |
| Keep the common path direct | On a physical Pixel 11 Pro XL, TAWC's 60-pair repeat cost +3.87% median on compute, +30.49% on an eight-child command and +10.30% at p95 for a file walk. Shroot failed all three. [Fresh commands](REVIEW.md#fresh-command-times) |
| Keep Linux compatibility optional | Inside a running parent, eight self-execs took 37.10 vs 8.10 ms. Eight file walks took 114.67 vs 32.42 ms. Both were slower in 60/60 pairs. Keeping the parent alive cannot by itself recover the budget. [Phase breakdown](REVIEW.md#cost-inside-a-running-process) |
| Retain Linux functionality for research | The phone built two C objects, relinked after one changed, loaded a generated plugin and verified both outputs and hard links on the next app invocation. These are correctness results for that fixture. Equivalent direct build timing is unavailable. |
| Own a small source subset | A clean export of the TAWC production component built byte-identically to both measured APKs. The rest of the upstream application is unnecessary for this target. [Reproduction](pilot/diagnostics/README.md) |

## One repository

The integrated build uses this tree. The original brief, plan and evidence stay together. Keys, caches, downloaded binaries and reference checkouts stay outside version control.

```text
hyperbionic/
  hb                       single build, test and reporting entry point
  inputs.lock              toolchains, artifacts, source revisions and digests
  app/                     Android application, private service and workspace lifecycle
  host/                    C job API, JNI and process supervision
  sdk/                     NDK toolchain overlay, feature probes, optional POSIX support
  linux/                   Hyperbionic launch adapter
  vendor/tawcroot/         pinned production source subset and provenance
  tools/                   ELF verification, manifests, fixture packaging, result validation
  tests/                   contract, fault, workload and phone instrumentation tests
  projects/                trusted project manifests and sources
  pilot/ and research/     comparison harness and reference checkout notes
  docs/ and results/       usage, qualification and raw phone evidence
```

**Build contract.** Use a checked-in Gradle wrapper for the Android app, NDK CMake for the host and SDK, and an isolated Make target for the freestanding Linux executable. One root `hb` command drives them. Pin the pilot’s NDK 28.2.13676358, Android SDK 37 and build-tools 36.0.0 initially. Record JDK, compiler and fixture versions. `hb fetch` verifies locked artifacts. After provisioning, `hb build --offline` produces one signed research APK, dependency manifest and symbols. `hb verify` checks packaging and contracts. `hb qualify --serial DEVICE` collects physical-phone evidence. These commands are implemented in [hb](hb). The [existing pilot](pilot/README.md) has its own reproduction commands.

**Ownership rule.** App code calls the host. The host chooses direct execution or launches the Linux adapter as a separate executable. The SDK supplies build-time support to direct clients. No guest libc enters the Android process. The normal build has no dependency on `references/`, `.work/`, the comparison harness, an upstream Git remote or Shroot helpers.

### What enters the repository

| Source | Import or implement | Leave outside the runtime |
| --- | --- | --- |
| [TAWC](https://github.com/wmww/tawc/tree/dbbb0028b95c229b61c32f65f5d3138e68b210e1/tawcroot) | Snapshot only `src/`, `include/` and `Makefile` under `vendor/tawcroot/`. Retain its ELF loader, path handling, link store and IPC broker as one coherent unit. | Desktop UI, compositor, package installer, debug broker and alternate engines. |
| [Shroot](https://github.com/mekhontsev/shroot/tree/c18a372060fcc5bfe87d530a9276cadf0a0688b5) | Implement its job ownership, separate result fields, staged publication and recovery rules in the host. Port applicable regression cases. | Its supervisor, SQLite inode store, helper bundle and client library stay in the comparison harness. They depend on each other and would duplicate TAWC’s owners. |
| [BionicX](https://github.com/taowen/bionicx/tree/7bc2dd9f27640e9de525e3599e653600af125d34) | Extend the [pilot ELF verifier](pilot/preflight.py) with recursive dependency, interpreter and provider-specific version checks. Use its bounded shared-memory design for quota tests. | Patched glibc, legacy execution model, application profiles and a second IPC registry. |
| [Android on Linux](https://github.com/Meapri/android-on-linux/tree/bf2c883b3776acc09e6636ffa5d59177290181df/runtime/alr) | Adopt the app-identity diagnostic and independent operation inventory. Verify required behavior through each entry point. | Legacy targeting, global preload wrapper and another supervisor. |

Record the source URL, exact commit, selected paths, notices, file hashes and local changes in the vendor manifest. Keep local adaptations in `linux/`. For a necessary core fix, retain a small documented patch and a failing regression fixture. Refresh the snapshot in one reviewable change, compare binaries, rerun behavior and timing gates, then accept or revert. The upstream test runner requires [cleat](https://github.com/wmww/tawc/blob/dbbb0028b95c229b61c32f65f5d3138e68b210e1/deps/deps.list#L34). Keep that dependency in optional upstream verification. Own the platform’s acceptance tests in-tree.

## Execution and data contracts

### Route a job once

The build produces a manifest for each trusted artifact set. It records hashes, architecture, ABI, interpreter, dependencies, plugins, child executables, minimum API, page alignment, required operations and workspace format. ELF inspection cannot infer direct syscalls, plugin discovery or every child. Require explicit declarations and behavioral tests for those. Compare this manifest to measured device capabilities before launch.

| Request | Action |
| --- | --- |
| Android-compatible source | Build against the stock [NDK toolchain](https://developer.android.com/ndk/guides/other_build_systems). Keep build-machine generators separate. Supply only missing, tested interfaces through the overlay. Package the resulting worker and its dependencies. |
| Packaged Android executable or verified self-contained ARM64 program | Launch directly if the full tree needs only available host behavior. Verify executable identity and plugin ABI. A static ELF alone is insufficient proof. |
| Linux interpreter, distribution libraries, Linux paths, emulated links or guest-generated executable required | Start one TAWC workspace for the complete tree. Keep children, plugins and data in the same ABI and filesystem view. Allow explicit research runs for unqualified workflows and label them as such. |
| Unknown ABI, unresolved symbol, undeclared helper, missing mandatory capability or incompatible mixed tree | Reject before mutation with the offending object, operation and reason. Never retry under a different engine after side effects. |

Direct clients use native Bionic whenever its behavior satisfies the contract. The SDK exposes separate host and target compiler settings, CMake and pkg-config configuration, and a generated feature header. Test declaration, link and behavior independently. Preserve Android macros. Never add a stub that claims success, change package source, mix libc-owned objects or claim a missing kernel operation has been supplied by a header. Android’s [execution restrictions](https://developer.android.com/about/versions/10/behavior-changes-10) still apply to the direct route.

### Job, storage and service ownership

- **Host.** A non-exported [Android service in a private process](https://developer.android.com/guide/components/processes-and-threads) owns job state under the app UID. The service resolves job IDs before calling the [versioned C interface](host/include/hyperbionic.h) with the route, library and workspace paths, argv, environment and timeout. The host owns the capture pipes. Expose start, poll, cancel, wait and close. A single reaper owns each child. Return launch error, exit status, signal, cancellation and cleanup status separately. Drain bounded stdout and stderr independently. No shell interpolation.
- **Lifecycle.** Validate → acquire workspace lease → start → supervise → reap → release. Cancellation requests termination, waits a bounded grace period, then escalates against the owned job. Verify descendant cleanup before reuse. Quarantine an uncertain workspace on timeout or service death. On restart, reconcile incomplete jobs and preserve diagnostics. A private process contains crashes and shares app authority. Only trusted code is in scope.
- **Workspace.** Keep direct data separate from Linux workspace generations. Each Linux generation owns `rootfs/` **and its sibling** `tawcroot/`. [Hard-link contents live in the latter](https://github.com/wmww/tawc/blob/dbbb0028b95c229b61c32f65f5d3138e68b210e1/notes/tawcroot/link-emulation.md). Never bind one writable project into two generations. Quiesce jobs, settle pending journal entries, and preserve both directories in export and restore. Stage, validate, sync and publish without replacement. Switch the active generation atomically. Retain the previous generation until verification. Reconcile uncertain post-rename outcomes before retry. Never discard newer project writes during rollback.
- **Services.** Supply an explicit private temporary directory, environment, time-zone and trust data. Resolve DNS and granted network visibility through supported host APIs where applicable. Keep configuration out of per-file and per-child JNI calls. The Linux broker owns guest IPC names. Require exclusive create, unlink, late close, quota and process-death tests. No cross-route shared namespace in the first version.

## Implementation order

Each row ends in a complete, verifiable deliverable. The first three rows establish a single usable platform. The final two determine which workloads can be claimed.

| Order | Work and deliverable | Acceptance or stop rule |
| --- | --- | --- |
| 1 · Reproducible repository | Create the target tree, lock inputs, import the verified TAWC subset, archive the comparison harness and move fixture tooling into the test build. | Build offline after fetch with every reference checkout absent. Verify the isolated TAWC hash against the [measured artifact](REVIEW.md#source-checkouts) on the pinned toolchain. Inspect the APK for unexpected libraries, helpers and permissions. |
| 2 · Direct execution | Deliver the app service, C contract, SDK probes, manifest validator and direct packaged worker. Implement the diagnostic operation inventory independently of exported symbols. | Run a packaged process tree, real plugin, SQLite transaction, parallel file reads and cancellation. Reject wrong ABI, missing dependency, invalid version and invalid workspace before launch. Compare host overhead against bare direct launch. |
| 3 · Linux development loop | Wire the one Linux adapter into that host. Add atomic install, workspace reopen and data recovery. Migrate the verified C build, link and plugin fixtures. | Require clean and incremental build, generated program, plugin and hard-link identity after app restart and reboot. Inject failed import, low storage, interrupted publication, worker death and cancellation with grandchildren. Keep unsupported combinations disabled. |
| 4 · Address measured cost | Separate timings for directory-relative resolution, metadata, open/read, child setup, image loading and wait. Test reducing repeated immutable lookups and redundant per-exec preparation. Keep mutable paths authoritative. | Validate rename, symlink, descriptor reuse, concurrent writers, signals and exec identity before timing. If a change breaks semantics or fails to improve the affected workflow, discard it. If Linux-only work remains over 10%, record the failure. No invisible fallback or second engine. |
| 5 · Qualify real projects | Run the matrix below and publish one report keyed by artifact, phone, route and workload. Include failures, exclusions and raw records. | A faster synthetic test never closes a failed real workflow. A mandatory failure blocks a claim of full support even if the scoped platform remains useful. |

### Required workload matrix

| Unmodified input | Completion evidence |
| --- | --- |
| Node.js 26.15.1 | Build, load a native addon, execute a child via self identity, exercise DNS and an offline package install with verified link behavior. |
| CPython 3.15.3 | Build, import a native wheel, commit and reopen SQLite data, launch a process pool and verify shared state and cleanup. |
| Go 1.27.5 | Build and run pure and cgo programs, perform concurrent reads, commit SQLite data, self-launch and rerun generated output. The earlier Go 1.26.3 probe is a separate control. |
| Independent C project | Use upstream SQLite with its CLI and a loadable extension. Verify a clean build, one-file rebuild, query results, concurrent access and output persistence. Keep the TinyCC fixture as the short regression test. |

For every input, report Android source portability, Linux binary execution and on-phone build-and-run separately. Record the first unsupported stage, including upstream build graph errors or missing packages. The [issue map](COVERAGE.md) assigns all 121 original IDs to work or explicit limits. Close an ID only with a reproducible test and scope, or a documented exclusion. Keep test names and package recipes out of runtime policy.

## Follow-up investment decision

[New Pixel experiments](docs/performance.md) show that the original launch cost obscured the relative overhead of recovery and Linux compatibility. Repeat the measurements with exclusive device access because another benchmark session overlapped the final runs. Fund the Bionic launch experiment and crash-safe workspace work first. Budget 8–13 engineer-days for those investigations. The measured two-page file design is a cost prototype. Keep recovery enabled for persistent jobs. The Linux route remains experimental.

## Performance acceptance

**Overhead = 100 × (candidate elapsed / matched native elapsed − 1).** Apply it separately to median and nearest-rank p95 using unrounded times. Both must be ≤8% for target, both ≤10% for acceptance. Any breach fails that workflow. Missing controls, incorrect results, lost records, incomplete cleanup and incomparable work cannot pass.

1. Use physical stock phones under the app UID. Start with the tested Android 17 Pixel, then a physical [16 KiB device](https://developer.android.com/guide/practices/page-sizes) and an older stock device within the selected minimum. Verify actual page size, APK and guest ELF alignment. Record fingerprint, target, UID, artifact hashes and thermal state.
2. Compare the direct host to bare packaged execution of the same workload. Compare the Linux route to identical runnable bytes where possible. Otherwise require a demonstrated equivalent native control with the same inputs, outputs, build options, cache state and concurrency. Where none exists, publish absolute time and mark performance unverified.
3. Alternate order, exclude a declared warmup and retain at least 30 valid pairs per condition. Report cold app startup, fresh commands, steady sessions and sustained work separately. Include all required setup, teardown and verification for each user-facing workflow. Log failures and repeat unstable series separately. Track memory, CPU, energy and thermals.
4. Gate offline install, file traversal, command trees, clean build, incremental build and restart independently. Diagnostic counters belong in a separate build. Never divide by unrelated startup work, average away a breach or redefine a workflow to meet the cap.

**Since then.** The launcher, the job record and the Linux engine were changed, and the image gained the tools to build ordinary projects. In a Linux VM real builds are now within the cap. On the Pixel all 45 jobs passed, compute met the target, and file walks and child launches failed on both routes. [Measurements and what is still over](docs/performance.md#is-it-under-10).

**Status on 26 December.** The final APK passed all 39 functional and diagnostic jobs on one physical Pixel. In the 60-pair qualification, direct file traversal exceeded the 10% ceiling at p95. Linux file traversal and child launches exceeded the ceiling at both median and p95. Direct child launches and both compute cases passed. A separate 60-pair repeat met the 8% target on all three direct cases. Linux file traversal and child launches failed again. The [qualification report](docs/qualification.md) separates builds, repetitions and correctness checks. Multi-device evidence, matched project controls, reboot recovery and full platform coverage remain open.

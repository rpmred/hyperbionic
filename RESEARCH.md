# Hyperbionic · what already runs on stock Android

[Integrated APK and usage](docs/implementation.md) · [Measured support and limits](docs/qualification.md)

26 December 2026 · [Revised plan](SOLUTION.md) · [121-issue inventory](COVERAGE.md)

## Research before the pilot

**Update.** The [source review and physical Pixel tests](REVIEW.md) supersede the original candidate order. Shroot failed all three timing probes. TAWC passed compute and missed the file and process limits. Neither engine qualifies.

**Do not start by writing a replacement libc.** Termux has already built much of the missing library support and still maintains runtime patches. The closest existing implementation of the broader goal is [Shroot](https://github.com/mekhontsev/shroot) embedded by [MagicDesk](https://github.com/mekhontsev/magicdesk). It runs ARM64 machine code on the phone CPU. It also implements selected Linux filesystem, process and syscall behavior in userspace. That distinction determines whether the design qualifies.

**Pilot selection.** Shroot was the first engine tested. The [engineering plan](SOLUTION.md) selects the direct route by default and retains TAWC for Linux-only functionality under the same [8% target and 10% maximum](SOLUTION.md#performance-acceptance).

| Investigation | Finding | Confidence and remaining gap |
| --- | --- | --- |
| Compile unmodified source against a common Android SDK | Feasible for projects already compatible with Android, or missing only functions the SDK can supply. Termux still changes how all three example runtimes are built. | High confidence in the limitation. No evidence that one linker or flag set eliminates upstream platform choices. |
| Run existing Linux ARM64 binaries | Real projects run glibc and musl programs under app identities. Shroot and TAWC supply Linux behavior below libc. BionicX and ALR rely on legacy targeting for their documented approach. | Strong evidence for selected software. No general glibc ABI inside Android's system loader and no guarantee for arbitrary static binaries, JITs or native extensions. |
| Compile and run on the phone | VSCodroid documents the C/C++ loop for its Android toolchain. Shroot reports compiling and running distribution code. Building and installing a signed Android APK is another workflow. | Good evidence that useful loops exist. No independently verified release APK simultaneously building and running the brief's three exact versions under a regular Android 17 app identity. |

## The closest projects

### 1. Shroot and MagicDesk

**Why this matters.** The [MagicDesk build](https://github.com/mekhontsev/magicdesk/blob/main/app/build.gradle) targets API 37 and the [submodule declaration](https://github.com/mekhontsev/magicdesk/blob/main/.gitmodules) identifies Shroot as its runtime. Its [Linux User mode](https://github.com/mekhontsev/magicdesk/blob/main/docs/shroot.md) operates in the application's own Android identity. The optional privileged desktop and Shell paths are separate. [Linux Capsules](https://github.com/mekhontsev/magicdesk/blob/main/docs/linux-applications.md) demonstrate an independent APK with its own UID, a runtime and an imported distribution backup. This is a credible product model for persistent workspaces.

**What it actually does.** [Shroot's architecture](https://github.com/mekhontsev/shroot/blob/main/architecture.md) combines an ELF loader, supervisor and persistent filesystem metadata. Its optional fast path changes selected ARM64 syscall sites in memory. It retains a tracing path for other cases. Stock binaries on disk can be used without runtime-specific source patches. It still reproduces some kernel behavior, and the host's Android permissions continue to apply. This is a more substantial compatibility mechanism than a linker. Shroot explicitly excludes hostile-code isolation.

**Integration cost.** The [C header](https://github.com/mekhontsev/shroot/blob/main/include/shroot.h) exposes management, launch, I/O and stop operations. The [embedding guide](https://github.com/mekhontsev/shroot/blob/main/embedding.md) requires matching executable helpers and storage in addition to the client library. The [version file](https://github.com/mekhontsev/shroot/blob/main/VERSION) read 1.2.0 during review. The runtime declares a [Linux 5.15 minimum](https://github.com/mekhontsev/shroot/blob/main/kernel-compatibility.md). A project version, an APK version and a tested commit are separate identifiers.

**Evidence by execution identity**

- The [distribution matrix](https://github.com/mekhontsev/shroot/blob/main/tests/validation-matrix.md) identifies a Nubia NX809J, Android 16, kernel 6.12.23, 4 KiB pages. It reports Debian and other User-mode runs of selected Linux Test Project cases and stock Go checks. Its default for other tables is Shell unless marked otherwise. Guest UID 1000 alone proves nothing about the Android identity.
- The [app-identity harness](https://github.com/mekhontsev/shroot/blob/main/tests/host-execution.md) distinguishes the Android process running the test from the driver. Some fixtures use debug-only services. The [standalone test report](https://github.com/mekhontsev/shroot/blob/main/tests/README.md) describes an Alpine GCC build of Shroot that then launched Debian under Termux. That is a functioning build and execution chain with a different outer identity.
- [MagicDesk issue 22](https://github.com/mekhontsev/magicdesk/issues/22) documents a real failure with concurrent Go reads on a Galaxy S23 Ultra under Shell. The reporter verified the fix in 2.2.5. [Issue 26](https://github.com/mekhontsev/magicdesk/issues/26) records a multiworker nginx failure fixed in the shared event implementation and independently retested in 2.2.8. [Shroot issue 6](https://github.com/mekhontsev/shroot/issues/6) documents a persistence regression across device reboot and a confirmed fix. These make strong regression tests for Hyperbionic.

### 2. Other ways to run Linux binaries

| Project | Evidence | Implication |
| --- | --- | --- |
| [TAWC](https://github.com/wmww/tawc) · [target 36](https://github.com/wmww/tawc/blob/main/app/build.gradle.kts) | Runs ARM64 distro programs with in-process handling of selected Linux operations. The project states it provides no independent security boundary. [Issue 44](https://github.com/wmww/tawc/issues/44) reports a CLI that starts but cannot launch a child. A maintainer later reported success on main, pending release confirmation. | Useful independent comparison for process creation. Also reproduces some OS behavior. |
| [DroidNative](https://github.com/DroidNative/DroidNativeApp/blob/main/docs/architecture.md) · [build flavors](https://github.com/DroidNative/DroidNativeApp/blob/main/app/build.gradle.kts) | API 37 Play flavor and API 28 F-Droid flavor. Uses a PRoot fork for native ARM64 Linux processes. [Reported hardware](https://github.com/DroidNative/DroidNativeApp) includes Android 13 and 15 devices. | Confirms current-target packaging exists. A flavor name does not prove Play approval or that every device test used that flavor. Filesystem tracing has a cost. |
| [BionicX](https://github.com/taowen/bionicx) · [target 28](https://github.com/taowen/bionicx/blob/main/android/app/build.gradle) | Reports WPS editing a document on a rooted Android 14 test phone under the app UID. Its [compatibility notes](https://github.com/taowen/bionicx/blob/main/docs/COMPATIBILITY.md) describe a modified glibc after unmodified startup failed. | Good evidence for targeted desktop workloads. Legacy targeting and the initial provisioning method make this a poor baseline for a new app. |
| [AndroLinux Runtime](https://github.com/Meapri/android-on-linux) | Documents stock Ubuntu ARM64 packages, a native execution engine and a deliberate target-28 dependency. | Useful counterexample to treating “no root” as proof of support for current target SDKs. |
| [Bionilux](https://github.com/theonuverse/bionilux) and [termux-glibc-compat](https://github.com/huntergdavis/termux-glibc-compat) | Termux-hosted approaches using a matching glibc environment, focused path/library support or a service for missing IPC. | Study their small compatibility units. Neither establishes a standalone target-37 solution for arbitrary Linux programs. |
| [Appine](https://github.com/mthli/appine) | Implements a userspace kernel plus ARM64-to-ARM64 translation and an interpreter. | Excluded. Same instruction set does not establish direct native execution. Its published VM comparisons are excluded from phone performance estimates. |

### 3. Native source builds and phone compilation

**Termux is the control for extending Bionic.** Compare [mainline target 28](https://github.com/termux/termux-app/blob/master/gradle.properties) with [Play source target 37](https://github.com/termux-play-store/termux-apps/blob/main/gradle.properties). Its [Play maintenance history](https://github.com/termux-play-store/.github/blob/main/profile/README.md) records execution-path, shared-memory and Go adaptations. [libandroid-support](https://github.com/termux/termux-packages/blob/master/packages/libandroid-support/build.sh) already supplies useful locale, multibyte and math support. Check ABI compatibility and behavior on the phone when evaluating reuse.

| Brief cases | What the actual build recipes show |
| --- | --- |
| N1–N3, N20 | The [Node recipe](https://github.com/termux-play-store/termux-packages/blob/main/packages/nodejs/build.sh) needs matching patched headers for addons. Upstream [host compiler](https://github.com/nodejs/node/pull/65772), [CPU detection](https://github.com/nodejs/node/pull/65773) and [V8](https://github.com/nodejs/node/pull/65774) PRs were open and unmerged when checked. Fixes to a build graph cannot be provided by an extra libc symbol. |
| Y1–Y8, Y11, Y27–Y31 | The [Python recipe](https://github.com/termux-play-store/termux-packages/blob/main/packages/python/build.sh) combines common libraries, configuration and source changes. The [official Android instructions](https://docs.python.org/3.15/using/android.html) support embedding and Android wheels. Neither makes a manylinux wheel an Android extension. |
| G14–G15, G20–G21, G28 | The [Go recipe](https://github.com/termux-play-store/termux-packages/blob/main/packages/golang/build.sh) includes adjustments for resolver configuration, process APIs, futexes and netlink. Calls made outside libc are the strongest reason a libc-only SDK cannot solve the full problem. |

**Two different build outputs matter.** [VSCodroid's target-36 app](https://github.com/rmyndharis/VSCodroid/blob/main/android/app/build.gradle.kts) documents [building and running C/C++ in its terminal](https://github.com/rmyndharis/VSCodroid/blob/main/docs/USER_GUIDE.md). It also describes limitations when an extension starts a process outside that terminal and when programs discover their own path. [Vexel](https://github.com/CrimsonCurious/vexel) documents building and signing Android APKs on the phone with optional native libraries. The APK route adds installation and user consent. It cannot deliver arbitrary interactive shell execution.

## What the real phone measurements say

I recalculated elapsed-time medians from Shroot's published [file samples](https://github.com/mekhontsev/shroot/blob/main/tests/benchmarks/alpine-compact-alias-2026-10-26.json) and [process and compiler samples](https://github.com/mekhontsev/shroot/blob/main/tests/benchmarks/alpine-unrestricted-exec-sqlite-2026-10-26.json). I excluded the designated warmup and retained every measured round. All included samples reported success. Results below are third-party Android measurements.

| Workload | Rounds per mode | Native chroot | PRoot | Shroot | Shroot / native time |
| --- | ---: | ---: | ---: | ---: | ---: |
| SQLite CLI and shared library build | 3 | 37.87 s | 38.02 s | 39.74 s | 1.05× |
| 16,384 metadata lookups | 5 | 8.11 ms | 510.31 ms | 41.46 ms | 5.11× |
| 16,384 opens and closes | 5 | 18.32 ms | 877.82 ms | 133.61 ms | 7.29× |
| 16,384 create/close/rename/unlink cycles | 5 | 251.12 ms | 2,959.39 ms | 828.75 ms | 3.30× |
| 128 process launches and waits | 7 | 131.37 ms | 718.45 ms | 1,100.13 ms | 8.37× |

The [methodology](https://github.com/mekhontsev/shroot/blob/main/tests/performance.md) identifies a single Android 16 Nubia. Native chroot ran as root, PRoot under Termux and Shroot under Android Shell. CPU settings differed between test series. These figures cannot certify speed under an ordinary APK or predict a Pixel result. They identify what to test. A long build can be inexpensive while a command tree pays repeatedly for metadata and process creation. No single slowdown multiplier covers the product.

### Implications for the 10% cap

The SQLite build took 4.94% longer in that study. The 128-launch test took about 969 ms extra. A long build can hide launch costs that dominate short interactive commands. Neither result qualifies a release.

As a sensitivity check, if a fraction `f` of native elapsed time takes `r` times as long and everything else is unchanged, total overhead is `f × (r − 1)`. At the reported 8.37× launch ratio, launches could account for only about **1.36% of original elapsed time** before consuming the entire 10% allowance. At 7.29× for opens and closes, the corresponding share is **1.59%**. These are isolated scenarios. Concurrent work and overlapping measurements cannot be added as independent costs. Measure the complete workflow on the target device.

## What to build and what to reject

The [single-repository plan](SOLUTION.md#one-repository) now owns source selection and [workload qualification](SOLUTION.md#required-workload-matrix). These comparisons describe the initial research. See the [Pixel results](REVIEW.md) for measurements under the app UID.

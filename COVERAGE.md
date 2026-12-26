# Native ARM64 review of all 121 issues

[Integrated APK and usage](docs/implementation.md) · [Measured support and limits](docs/qualification.md)

[Solution plan](SOLUTION.md) · [Comparative research](RESEARCH.md) · [Source inventory](What%20breaks%20when%20you%20compile%20for%20Android%20Node%2C%20Python%2C%20Go.md)

This map records the direct Android SDK baseline. For Linux binaries, evaluate selective OS emulation separately using the [workflow performance gates](SOLUTION.md#performance-acceptance). Each ID has one primary owner. **SDK** covers generic build, packaging and library work. **App** covers integration and policy. **Upstream** indicates a project, package or toolchain dependency the SDK cannot fix transparently. **Limit** denotes incompatible or unproven semantics. All rows require validation. No runtime-specific patches, CPU emulation or privileged VM access are assumed.

## Implementation ownership

The [single-repository plan](SOLUTION.md#implementation-order) defines the build and execution routes. The table below assigns one engineering owner per original ID, including tests for cases the platform cannot fix. The later tables classify what is possible through the direct SDK. An assignment means responsibility for evidence, not a promise of support.

| Repository owner | IDs | Required evidence |
| --- | --- | --- |
| `sdk/` | P1, P4–P13, N1–N7, N20, Y1–Y8, Y30–Y31, G1–G8 | Host generator and target compilation, versioned symbol probes, toolchain constraints, transitive link checks. |
| `tools/` | P16–P21, N21–N23, Y25–Y29 | APK artifact inventory, dependency closure, real imports and rejected incompatible ABI. P21 is outside private deployment. |
| `host/` | P14–P15, P33–P37, N8, N19, N24, Y14, Y16, Y20, Y23–Y24, G9–G13, G23, G28 | Execution identity, process lifetime, cancellation, descriptor use, logs and restart. |
| `linux/` | P2–P3, P22–P27, N9–N10, N15–N16, Y11, Y15, Y17, G20–G21 | Synchronization, unsupported operations, path identity, concurrent mutation, worker death and link-store recovery. |
| `app/` | P28–P32, N11–N14, Y10, Y18–Y19, G14–G19 | Real device, resource visibility, trust data, permission denial, network change and resolver behavior. |
| `tests/workloads/` | N17–N18, Y9, Y12–Y13, Y21–Y22, Y32, G22, G24–G27 | Document upstream feature selections, runtime-specific limitations, bindings, database behavior and excluded targets. |

[Phone evidence](REVIEW.md#cost-inside-a-running-process) establishes an initial Linux C fixture for P14–P15, P18 and P25. A generated executable, plugin and linked file worked in that workspace. The [integrated project logs](results/phone-20261226-185542Z/projects.txt) add Linux evidence for N8 and N15 (self-launch and link identity), Y11 (spawn pool and shared memory), G27 (cgo SQLite) and G28 (build and run). The Android and Linux results have distinct scopes. Neither a working example nor an installed package closes an entire issue. Reboot recovery remains open.

## Platform

| IDs | Owner | Action or unresolved requirement |
| --- | --- | --- |
| P1 | SDK | Probe each library's symbols before omitting redundant linker inputs. |
| P2 | Limit | Cancellation and robust mutex semantics require correct runtime and threading support. |
| P3 | SDK | Test scoped shared memory names, ownership, unlink and descriptor transfer. Kernel IPC and queues remain separate limitations. |
| P4–P6 | SDK | Supply portable headers and implementations selectively. Probe resolver behavior. Missing loader namespaces, contexts and incompatible types must fail explicitly. |
| P7–P8 | SDK | Probe actual page size, API annotations and symbol availability. |
| P9–P10 | Upstream | Test C++ standard and library support. Invalid template usage may require source changes. |
| P11–P12 | SDK | Offer ICU and a compatible external Fortran toolchain where available. Neither guarantees source compatibility. |
| P13 | SDK | Build at the minimum API and test the final transitive dependencies. |
| P14–P15 | Limit | A compiler output in writable app storage has no general supported exec path. No linker workaround. |
| P16–P20 | SDK | Test release asset names, read-only packaging, explicit library dependencies, public APIs and 16 KiB alignment. |
| P21 | App | Private local install is in scope. Store distribution is excluded from qualification. |
| P22–P24 | Limit | Direct syscalls bypass library code. Unavailable kernel calls remain unavailable. |
| P25 | Limit | A copy lacks hard-link semantics. Test workloads that require shared inode identity. |
| P26–P27 | App | Supply supported diagnostics, paths and resources. Hardcoded absolute paths and restricted procfs data remain unresolved. |
| P28–P29 | App | Test LAN permission, revocation and same-profile connectivity. |
| P30–P31 | Limit | Host packet and interface restrictions persist. Android APIs expose only permitted data. |
| P32 | App | Verify libc DNS and Android network selection across network switches. |
| P33–P37 | App | Measure total memory, process lifetime, background eligibility, descriptor ownership and exit diagnostics. |

## Node

| IDs | Owner | Action or unresolved requirement |
| --- | --- | --- |
| N1 | SDK | Separate host and target generators. |
| N2–N3 | Upstream | Verify upstream zlib and V8 source inclusion. Missing build graph inputs block an unmodified build. |
| N4 | SDK | Supply a consistent Rust target toolchain and verify feature availability. |
| N5–N6 | Upstream | Assembly selection and 32-bit simulator behavior belong to the upstream build. ARM32 is outside the initial target. |
| N7 | SDK | Probe atomic linkage and test runtime correctness. |
| N8–N10 | Limit | Embedded executable identity, child credential changes and absent runtime APIs cannot be restored by a new library alone. |
| N11–N14 | App | Test parallelism, cache paths, DNS and localhost. Report dependencies that ignore supplied configuration. |
| N15–N16 | Limit | Require actual hard-link and clone tests. Copies only satisfy workloads permitting copies. |
| N17–N18 | Upstream | Compiled-out WASI features and V8 bounds checks require upstream support. |
| N19 | App | Collect logs and stream output separately. |
| N20–N23 | SDK | Provide target variables, Android ABI validation, native build tooling and dependency checks. No implicit glibc addon compatibility. |
| N24 | Limit | A loadable addon does not imply its downloaded helper can execute. |

## Python

| IDs | Owner | Action or unresolved requirement |
| --- | --- | --- |
| Y1–Y2 | SDK | Use a real installed toolchain supported by the selected upstream build. Verify metadata and version constraints. |
| Y3–Y8 | SDK | Separate build/host triples, matching generators and target dependency discovery. Test shared library exports and actual imports. |
| Y9 | Upstream | JIT availability depends on the selected upstream release. |
| Y10 | App | Test the release app on physical target devices. |
| Y11 | Limit | Validate actual multiprocessing and synchronization. Shared memory alone cannot provide process semantics. |
| Y12–Y13 | Upstream | Test optional dependencies and package tooling. Platform-disabled modules remain unavailable. |
| Y14–Y17 | Limit | Executable identity, credential APIs, fork safety and hard links cannot be supplied transparently. |
| Y18–Y20 | App | Provision trust and zone data, test negative TLS checks and output capture. |
| Y21–Y22 | Upstream | Library lookup and locale selection may ignore generic services. Verify actual behavior. |
| Y23–Y24 | App | Supply temporary storage and measure thread stack limits. |
| Y25–Y26 | SDK | Verify packaged extension naming, dependency resolution and real imports. A custom language importer is outside scope. |
| Y27–Y29 | Upstream | Require matching Android wheels or successful unmodified source builds. Track availability per version. |
| Y30–Y31 | SDK | Validate Rust linker and Fortran compiler compatibility using actual extensions. |
| Y32 | Limit | No initial 32-bit coverage. |

## Go

| IDs | Owner | Action or unresolved requirement |
| --- | --- | --- |
| G1–G2 | SDK | Validate the Android toolchain's default executable format. |
| G3–G4 | Upstream | Unsupported archive and sanitizer modes remain toolchain constraints. |
| G5–G8 | SDK | Check Android target, NDK compiler, dynamic dependencies and SONAME. |
| G9–G13 | App | Test runtime coexistence, startup state, signals, cleanup and crash diagnostics. Separate workers cannot promise same-process coexistence. |
| G14 | Limit | Restricted netlink data cannot be recovered through a libc extension. |
| G15–G19 | Upstream | Verify actual resolver path, time zone, CA roots, directories and user lookup. Runtime-private defaults may ignore the host. |
| G20–G21 | Limit | Direct syscall assumptions and legacy 32-bit kernel behavior remain outside the SDK. |
| G22 | Upstream | Atomic instruction selection belongs to the compiler and runtime. |
| G23 | App | Measure total process memory and runtime allocation separately. |
| G24–G26 | Upstream | Tooling dependencies, reverse binding limitations and private symbol use require compatible upstream tools. |
| G27 | SDK | Verify C dependency linkage with a real SQLite transaction. |
| G28 | Limit | On-device compilation and successful execution are separate gates. |

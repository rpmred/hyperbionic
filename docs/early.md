# When to make compatibility decisions

Decide each question at the earliest point where its answer is reliable. A byte in the signed archive is stable. A path opened by a compiler can change between calls, even if its contents came from that archive.

[Agent workflow priorities and timings](../results/agent-20261228/README.md) · [Runtime profiles on Xiaomi and Pixel](../results/hot-20261228/README.md) · [Pixel experiments and reproduction](../results/early-pixel-20261228/README.md) · [Engine](engine.md) · [Workspace milestones](next-steps.md)

## Work in order of dependency

| Priority | Work and current evidence | Next acceptance check |
|---|---|---|
| P0 | **Syscall handling.** Benchmark the workload first. The Pixel intercepted 7,187 `statx` calls during Webpack and none during a SQLite compile. The revised build had zero such signals with the same bundle hash. The estimated saving is only 13–23 ms of CPU. | The C++ edit delivered 26 signals on each phone. The [private stack trial](../results/stack-20261228/README.md) removed 2,053 file syscall signals per reader run but improved elapsed time in only 31 of 64 pairs. The [four-round follow-up](../results/soak-20261228/README.md) passed 44 jobs with 68 elapsed wins in 128 pairs. Keep it enabled in the trial app. Repeat on stable power with scheduler counters and forced stack exhaustion. |
| P0 | **Filesystem.** An image digest identifies a complete archive index, including case collisions, symlinks, modes, sizes and ELF providers. The manifest consumes it. The live tree remains writable. | Establish a read-only generation or a complete mutation boundary before reusing positive or negative archive answers on device. Exercise rename over a link, chmod, replacement, mounts, concurrent writers, interrupted installs and version rollback. |
| P0 | **Data movement.** Identity hits in both path resolvers reuse the caller's bytes. The loader also borrows read-only plans. The image builder maps files to inspect their headers. The Pixel cache test checks untouched buffers, corruption and invalidation. | Count identity hits and bytes avoided in real builds, then isolate untraced CPU time. Preserve checked guest access and compare errors on invalid buffers. |
| P1 | **Executable preparation.** Image construction emits checked load plans for 15 shipped tools at both page sizes. The engine consumes them across processes. The table is independent of the project's language. | Extend to installed dependencies once versioning exists. Measure lookup misses, code size and cold launch cost. Verify a physical 16 KiB phone. |
| P1 | **Predictive paging.** An opt-in probe samples file mappings on two starts and asks for at most 1 MiB on subsequent runs. Warm trials saw zero major faults in either arm. | Collect cold and memory-pressure trials, including library mappings, total bytes read, faults, RSS and tail latency. Reject extra reads without a repeatable gain. |
| P1 | **Image layout.** The verified 146-object dependency set and its parents come first in the archive. Every archived member survived a byte and metadata comparison. | Compare installation, cold launches and storage reads on fresh generations. Measure actual storage locality before relying on physical placement. |

The three P0 efforts can proceed independently. The executable and layout work share the dependency inventory. Persistent profiles and installed-package resolution depend on reliable file identity. Adaptive specialization stays at P2 until these paths have measured frequency, cost and fallback rates. A warm service remains optional.

## Boundaries for the implementation

### Image construction and installation

`tools/elf.py` follows the declared ELF roots, interpreter and provider dependencies. `tools/image.py` indexes the tar members as they are written, including entries kept apart on a case-insensitive build host. The versioned `.build/layout.json` is a host artifact. A content digest protects reuse of the generated index and archive, and `./hb verify` reconstructs them from the APK and the locked input tree. A missing path in this snapshot answers a question about the archive alone.

The Android installer still extracts the entire archive. Neither file adjacency on flash nor fewer runtime page faults follow from tar order. In the future, give each installed dependency generation a digest, stage it completely, publish it through a single atomic switch, and keep the previous generation available to active processes. Revalidate path permissions, mounts, binds and the current guest root in the active view. Project directories, caches and temporary files remain dynamic.

`tools/prepare.py` bounds engine size with a selected set of image inputs. An image builder can supply other image-relative paths after the tree and output directory arguments to `tools/prepare.py`. The host emitter calls the same ELF parser as the runtime and emits C field initializers independent of the host structure layout. The engine's locked binary digest covers the generated table. A live header's entry point selects candidates. The page size, ELF header and **every program header byte** must match before the loader uses an immutable record. The result describes only segment geometry, flags and offsets. Matching headers do not authenticate file contents. File opening, execute and mount checks, interpreter bytes, relocated addresses, mappings and dynamic linking still use live state. Short reads, unknown programs, unsupported page sizes, patched loaders and changed headers can all take the existing parser. The usual first-use code patcher still discovers syscall sites.

### First use and individual operations

The arm64 shim recognizes a specific glibc variadic syscall wrapper. Its branch preserves the original syscall instruction and stack for every other syscall number. A changed wrapper stays on the original route. The shim cache format advances so an old copy cannot mask the change.

For `statx`, Hyperbionic still has to translate paths, hide reserved descriptors, synthesize ownership and handle emulated hardlinks. The fast path checks the current file each time. It keeps checked copies to guest memory, uses the existing older-kernel fallback and defers ambiguous cases to the normal handler. No descriptor number is treated as a permanent file identity. A call that avoids a signal can still enter the full handler in process.

A path-cache identity hit validates the entry checksum against the caller's key, including generation, flags and name dependencies. It never gives a caller a pointer into the shared table. A nonidentity hit still copies the translation and checks the resulting bytes. The existing external-mutation limitation in [the engine notes](engine.md) still applies.

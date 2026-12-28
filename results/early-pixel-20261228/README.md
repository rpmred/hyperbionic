# Compatibility work on the Pixel, 28 December 2026

[Work by priority](../../docs/early.md) · [Test code](../../diagnostics/early) · [Original build script](../node-pixel-20261227/monaco.sh)

## Which calls are worth changing?

On a physical Pixel 11 Pro XL running Android 17 with 4 KiB pages, the signal recorder followed the workload and its descendants. It counts Linux arm64 syscall entries and delivered `SIGSYS` separately. Entries include the original intercepted call, any reissue made by the engine, retries and the engine's own work. They are unsuitable as counts of application API calls.

The [original trace](before.txt) and [job status](before.json) come from the already installed Workbench. A GCC compile of Node's SQLite source with `-O1 -c` made zero `statx` entries. Its 2,015 `readlinkat` entries caused zero signal deliveries for that syscall. The resulting object had SHA-256 `24448cb3e2cb4f92fedcf0dbd685e116421dc7fd66db4f63af0428bd7801e7b5`. Counting entries alone would have overstated the opportunity to remove signals.

The JavaScript build uses the same phone-built Linux Node v26.15.1 executable, Webpack 5.101.3 and Monaco 0.52.2. Both scripts check the executing binary and parse the three main bundles as JavaScript. The baseline uses stdin and a separate output directory. The isolated test app uses the original file and its own output directory. Compare artifact identity and call counts across these two environments. The package, rootfs generations, cache state, power state and instrumentation preclude attributing a wall-time difference to the changes.

## What changed on device?

| Traced operation | Original | [Revised engine](after.txt) |
|---|---:|---:|
| Node `fstatSync(1)` × 16, `statx` entries | 32 | 16 |
| Same control, `statx` signals | 16 | 0 |
| Webpack, `statx` entries including traps | 14,374 | 6,498 |
| Webpack, `statx` signals | 7,187 | 0 |
| Webpack, all `SIGSYS` deliveries | 7,367 | 175 |
| Webpack, `openat` signals | 121 | 114 |

Subtracting the trapped entries leaves 7,187 versus 6,498. The scripts do not give identical syscall streams. We cannot assign the extra 689 entries to an optimization. Zero `statx` signals means the shim avoided signal delivery in this run. The kernel still performed metadata operations and some calls may have used the general in-process handler.

The initial build and both revised builds processed 1,195 modules with 204 assets and zero warnings. They produced `app.js` SHA-256 `6c0f525d9893c9554e4a93d8f271bac0923805baed54792a288b1379e150bcd4`. Webpack on the revised engine reported 347,327 ms and 1,936,400 KiB peak RSS without tracing. Android reported Doze during the run. There is no matched untraced baseline here.

### How much CPU could that save?

[Paired cost experiment](cost.txt) on the revised engine, in microseconds per call. The same guest thread alternates a normal inline Linux syscall that takes the signal route and glibc's variadic call. Before timing, the recorder verifies six signal deliveries for six inline calls alongside three libc calls. Each timed arm uses 4,096 calls. Eight pairs per case remain after warmup. The last column takes the median of paired differences.

| Operation | Signal | libc | CPU saved |
|---|---:|---:|---:|
| Open descriptor | 2.564 | 0.723 | 1.841 |
| Existing package manifest | 3.419 | 0.690 | 2.645 |
| Missing filename | 4.177 | 0.879 | 3.179 |

Applying the smallest and largest median differences to 7,187 calls gives **13–23 ms of CPU** as an order-of-magnitude estimate. These repeat a few warm names. They do not model every path, power state, cache miss or thread. The experiment cannot establish a build speedup. With only 114 residual `openat` signals, another signal shortcut has limited reach here. Profile CPU samples during parsing, bundling and minification, with process CPU, scheduler delay and page faults alongside wall time, before choosing the next major optimization.

The [19-case smoke suite](smoke.txt) also passed. The test APK was installed alongside the original apps under `dev.hyperbionic.earlytrial`. Installed engine SHA-256 matched the standard build in both diagnostic packages.

| Artifact | SHA-256 |
|---|---|
| Baseline engine on the Pixel | `c3818c74527edf8aaebf7750961864fda691ffaeccca76dd422316a8797897ea` |
| Revised engine | `ed359aabee927678e3a66c92c077bfb0cf2f48735d50bcbbf21f4d416036bfab` |
| Standard lab APK | `5d5ae2fd2ac89ae7efc75e86bd0946b25bb4b0bdf27dfbb4be6d5b637656de8a` |
| Build-trace APK | `b49c2480351742c71fc6053e1201c43391ec785150e9b5763f9f1dc8af876543` |
| Cost and smoke APK | `df0cfe2e071c9aa72ca6fb24668f5f0da227df32a92c8bb9df1e22fbff8ac621` |

## What did the other experiments show?

- **Loader.** [The first implementation](copy.txt) copied a complete 16-slot image structure on every hit. It won only 4 of 32 comparisons using the engine's Android memory routines. [The in-place version](borrow.txt) won 32 of 32. The columns are program, modeled page bytes, normal parser ns and validated plan ns. Each pair times 50,000 iterations per arm with process CPU time, in both orders. Eight binaries and two page sizes give 32 pairs. Median per-arm values were 95.9 and 44.0 ns for the final comparison. The Node executable in this experiment is the bundled one. The benchmark excludes file reads, mapping, execution, linker work and Android scheduling. It models 16 KiB geometry on 4 KiB hardware. CPU frequencies were uncontrolled and the phone was receiving the test APK during these microbenchmarks. The engine is 300,472 bytes with plans and 228,552 bytes when built from these sources without the table. The 71,920-byte cost warrants a bounded set of candidates.
- **Cache.** [A private table test](cache.txt) compiled the actual lookup code with the NDK. It checked the no-copy case, the legacy owned copy, small buffers, invalid checksums, generation invalidation, stale insertion, a translated result and a changed view. This verifies behavior. Bytes saved per compiler invocation remain unmeasured.
- **Build-host memory.** [Four fresh macOS Python processes](host-geometry.txt) checked ELF geometry on the same 146 Linux objects totaling 411,536,085 bytes. The old full reads peaked near 296 MB RSS. Read-only mapping peaked near 33 MB. Columns give the platform, method, file count, CPU ns and process peak RSS in bytes on Darwin. The test isolates geometry checking and excludes dependency extraction, signing and guest execution. The standard APK SHA-256 stayed identical across the change.
- **Paging.** [Two training launches](pages.jsonl) of the built Node loading Webpack had 5,438 file pages present in common at the sampling point. Presence can include fault-around. Each advised launch requested one contiguous 1 MiB range. The 16 subsequent warm trials alternated in ABBA groups. Major faults totaled zero per arm. Unadvised times ranged from 45 to 535 ms with a 154 ms median. Advised times ranged from 96 to 476 ms with a 146 ms median. These data do not establish a speedup. No cache eviction or forced memory pressure was used. The runtime has no automatic prefetch enabled.
- **Archive.** [Comparison](archive.json) of the standard lab images found no changes in file hashes, names, link targets, modes, sizes, owners, types or timestamps among 36,967 members. The last of 146 required objects ends at byte 411,656,808 instead of 993,840,232 of the decompressed tar. The compressed image grew 7,121 bytes. Installation still consumes the full stream. The build index records 462 dependency edges. It makes no claim about the physical order of allocated blocks.

## Reproduction

Run from the repo root. Preserve the prior standard image before rebuilding. `./hb build --offline` needs the locked inputs, macOS build toolchain and a host C compiler. `ANDROID_NDK_HOME` selects the pinned NDK for the standalone probes.

```sh
./hb build --offline
./hb verify
python3 diagnostics/early/archive.py "$OLD_IMAGE" .build/assets/rootfs.tar.gz .build/layout.json
for method in copy map map copy; do
    PYTHONPATH=tools python3 diagnostics/early/geometry.py .build "$method"
done
sh diagnostics/early/bench.sh .build/plans-probe
sh diagnostics/early/cache.sh .build/cache-probe
PYTHONPATH=tools python3 diagnostics/early/report.py results/early-pixel-20261228
```

On the original Workbench workspace with the completed Node source build and installed Monaco project, import `diagnostics/early` as a fresh project. Run `sh measure.sh` and `python3 -I pages.py` as separate jobs. The baseline requires the exact project paths in the script and an available `HB_BUILD` directory. Run `sh run.sh` inside each generated standalone probe project. The job records alongside the logs identify the original image, revisions, completion status and log sizes. The Workbench CLI belongs to the workspace experiment.

The trial packager expects a directory with `node` and `dependencies.tar.gz` from that workspace and rejects either if its digest differs. It adds these fixtures and diagnostic sources to an isolated lab image. It uses the standard Android lab harness and engine. No guest program changes are required.

```sh
PYTHONPATH=tools python3 diagnostics/early/trial.py "$TRIAL_FILES"
adb -s "$SERIAL" install --no-incremental .build/earlytrial/hyperbionic.apk
runner=dev.hyperbionic.earlytrial/dev.hyperbionic.lab.Runner
adb -s "$SERIAL" shell am instrument -w -e suite early "$runner"
adb -s "$SERIAL" shell am instrument -w -e suite cost "$runner"
adb -s "$SERIAL" shell am instrument -w -e suite smoke "$runner"
```

Run the suites in that order. The first compiles the helper programs and installs the private dependency tree. An initial diagnostic manifest asked for 660 seconds and the host rejected it with `EINVAL` before launch. The corrected jobs use the existing 600-second limit. In the retained trials, the timing jobs were added to the diagnostic manifest after the build jobs. Their engine, image and build job definitions are identical.

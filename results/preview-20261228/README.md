# First developer preview on the Pixel

28 December 2026 · Pixel 11 Pro XL · stock ARM64 Android 17 · API 37 · 4 KiB pages · Wi-Fi ADB

The local [alpha](../../docs/preview.md) passed a real image upgrade, an offline package reinstall, native addon and wheel builds, incremental Go and TypeScript tests and a loopback encrypted HTTP workload. Two builds using the local research key produced the same APK. The installed bytes matched. See [APK, image, input and engine hashes](builds.json).

## Four decisions

1. **Keep the user's build state across image changes.** Built a version-code-1 control from `25e05df` with the preview package name. [Seeded](seed.txt) a project with an 86-package ESLint lock, a cached Go test and linked files. Stopped the worker and upgraded in place to version code 2 with a different Linux image and the same tool inventory. [Afterward](after.txt), npm installed offline with the lock unchanged, ESLint ran, and Go returned a cache hit. The intentional edit to 41 failed with the expected diagnostic and restoring 42 passed. File contents, symlink target, hard-link identity and link count survived. The copy costs extra disk space on image changes. A host test covers a changed tool inventory and refusal of unfinished work.
2. **Limit directory learning to three components and keep the fallback.** With 256 directories, two threads, normal ignore processing and one match, intercepted `statx` counts were 25, 28, 38 [before](baseline-search.jsonl) and 25, 29, 31 [after](alpha-search.jsonl). No convincing ripgrep gain. Cached npm showed a repeatable reduction, detailed below. A [separate check](paths.json) exercised file descriptor reuse, hard links and renames, then four readers racing 100 symlink replacements. All readers saw the new target after each synchronized switch.
3. **Pass ordinary process controls to the kernel.** Go's cached test delivered 408 `prctl` signals before and zero afterward. Only the option requiring compatibility handling stays intercepted. Directory reads still produced 440 `getdents64` signals versus 432 before, and `rt_sigaction` remained at 794. The engine retains reserved-descriptor filtering and signal handling. Total intercepted calls in those runs went from 9,677 to 9,283. The [private stack experiment](../../docs/early.md) stays out.
4. **Use packaged inputs and existing incremental builds.** The bundled node-gyp built a native module with the download address set to a closed loopback port and no explicit header directory. Node loaded it and returned 42. A Python extension built, installed and imported. A three-package pnpm workspace built in 2.00 s, rechecked unchanged in 167 ms and rebuilt a leaf in 655 ms. The test rejected a stale lock, verified the unrelated output stayed untouched and compared the incremental outputs with a forced rebuild. No resident compiler or speculative paging was added. These measurements do not establish the benefit or idle cost of a resident service.

## Split the npm result from the search result

The [96-package local registry](../../diagnostics/ultra/loops.py) tests resolution, download, a retry, offline reinstall and loading all packages. Each trace follows one cached reinstall and its descendants. The one-level control was rebuilt with just the directory-learning change removed from the alpha engine. Its image hash matches the alpha. Both controls and the alpha were installed successively on the same phone.

| Delivered signals or kernel entries | [Baseline](baseline-traces.jsonl) | [Alpha](alpha-traces.jsonl) | [One-level control](one-level-traces.jsonl) |
| --- | ---: | ---: | ---: |
| statx signals | 81 | 1, 2 | 80, 80 |
| openat signals | 194 | 196, 195 | 194, 194 |
| prctl signals | 20 | 0, 0 | 0, 0 |
| fstatat entries | 1,590 | 1,749, 1,770 | 1,570, 1,587 |
| All signals counted by the recorder | 368 | 274, 273 | 347, 350 |

The change reduces signal delivery at the cost of more ordinary metadata probes. Cache readers also load only the header and occupied words of each entry. The effect of that shorter copy was not independently timed. The [recorder](../../diagnostics/early/calls.c) counts SIGSYS and kernel entries including work by handlers. Counts do not measure elapsed time.

## Real workloads and scope

The [HTTP run](pong.jsonl) started a Node child, listened on a TCP port and returned 12,899 encrypted responses covering 849,379,336 bytes. The [client](../../experiments/pong/test.cjs) checked response framing, unique IVs and oversized request rejection. The [server](../../experiments/pong/server.cjs) verified three encryptions internally. The client never received the keys. A [repeat after reinstall](repeat.jsonl) also passed the native, web, registry and Go checks and returned the same request and byte totals.

Separate untraced observations are available for the [baseline](baseline-timings.jsonl), [alpha](alpha-timings.jsonl) and [one-level control](one-level-timings.jsonl). The [field definitions](../ultra-20261228/README.md#reproduction-and-limits) include elapsed and awake microseconds. The cached npm stage took 1.10 s, 1.42 s and 1.12 s respectively. The alpha spent about 461 ms suspended during that stage. Device sleep and wake state varied during collection. The samples are insufficient to establish a wall-time improvement, Android overhead against native execution or percentile qualification.

Use the [preview guide](../../docs/preview.md). With the preview active, run `sh diagnostics/preview/check.sh trace` and repeat `sh diagnostics/preview/check.sh search` three times. Trace and timing runs are separate. The baseline and one-level packages were local controls. Only the alpha is the candidate.

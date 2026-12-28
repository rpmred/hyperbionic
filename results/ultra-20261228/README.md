# What an agent waits for on a preinstalled Linux image

28 December 2026 · [Build and use Ultra](../../docs/ultra.md) · [Earlier questions](../agent-20261228/README.md) · [Encrypted Node HTTP and compiler profiles](../hot-20261228/README.md)

**A fresh public npm install of Codex 0.180.0 ran on the Pixel, fixed a failing JavaScript test and passed independent checks.** The most consequential compatibility problem we found during setup was DNS. [Linux curl failed](initial-curl.txt) while Android could resolve the same registry. The new glibc provider delegates to Android. [Checks on the phone](resolve.txt) cover localhost in each address family, a negative result, concurrent requests, disabling the bridge, Node lookup and verified curl HTTPS. No registry address was added to the image.

## Where the time went

| Coding session | Elapsed | Five local model HTTP responses, summed | Shell exits | Shell output |
|---|---:|---:|---|---:|
| [Pixel 11 Pro XL, Ultra](pixel-agent.json) | 51.50 s | 37.62 s | 1, 0, 0, 0 | 1,665 bytes |
| [Xiaomi 2506BPN68G, earlier Workbench](agent.json) | 59.05 s | 56.12 s | 1, 0, 0 | 5,236 bytes |

Both phones ran the Linux CLI, Node, shell commands and tests. Ollama ran Qwen 3.8 27B on the Mac through a temporary ADB reverse mapping. The initial failure is intentional. The checks verify that the original test stayed unchanged, passes after the edit, and five additional inputs distinguish prereleases from hyphens in build metadata. The two output hashes differ. The Xiaomi emitted an explicit file-change event. The Pixel changed the file without emitting one. Our first Pixel reporter rejected that case after the checks passed. The retained rerun verifies the changed source directly. Logs retain only counts, hashes, durations and event types.

The [Pixel installation](cli.txt) took 15 seconds according to npm with an empty private cache, a pinned lock and lifecycle scripts disabled. Xiaomi already had the same CLI installed in Workbench. Its older engine starts with `c3818c74`. The two measurements use different packages and timing envelopes. Pixel times the guest shell script. Xiaomi times the Workbench job. Server times come from the five successful Responses API requests in each isolated Ollama log. They include serving and streaming, can overlap client activity and exclude some transport. Subtraction cannot isolate Hyperbionic overhead. The sessions did not test a cloud login or an on-phone model.

## Repeated workflows on Pixel

Three sequential rounds of eight workflows completed 144 measured steps with the expected exit codes. Each command must also pass its fixture's checks. The table gives median elapsed milliseconds per command on Android 17 with 4 KiB pages. The [first](pass1.jsonl), [second](pass2.jsonl) and [third](pass3.jsonl) rounds share the installed image and home. Projects use fresh directories. The phone was in normal use with other work possible, including a separate lab process. These are exploratory timings. A same-phone native control and far more samples would be needed to evaluate median and p95 overhead.

| Workflow | Measured operations in ms | What was verified |
|---|---|---|
| Inspect and patch | Git status 154, ripgrep 174, Git grep 319, rejected patch 4, valid patch 5, diff 33 | 12,042 Go tree files plus two tracked fixtures, 250 ignored files and an untracked file. Both search tools found the same match. A partially read old descriptor kept its old bytes after replacement. |
| TypeScript and pnpm | Frozen install 1,099, clean build 2,223, unchanged 116, leaf edit 753, shared edit 1,047, passing Node test 285 | Three workspace packages. A leaf edit preserved the unrelated artifact. A shared change fixed the test. Forced rebuild hashes agreed. A stale lock failed and a repair installed the new link. |
| Local services | File watch and HTTP 515, SQLite HTTP exercise 1,051, recovery check 14 | An atomic replacement changed a running Node endpoint from 42 to 43. A SQLite WAL writer and four concurrent clients saw the correct state across 32 reads. A second writer hit the lock. Terminating the uncommitted writer left 42 and a clean integrity check. These timings include startup and teardown. |
| npm recovery | Resolve 3,566, first install 1,413, retry 1,169, cached reinstall 1,336 | 96 tiny packages from a local HTTP registry. After shutting it down, the harness killed the install process group during postinstall and explicitly retried offline. The lifecycle completed, the lock stayed identical and all 96 modules loaded. This tests retryability. It does not resume a process or prove Android reboot recovery. |
| Python | uv environment 177, failing selection 1,252, edit 441, repeat 443 | System packages visible in a fresh virtual environment. The selected pytest case changed from failing to passing. A second failing case stayed deselected. SQLite migration, rollback and reopen also passed. |
| Native dependencies | node-gyp build 1,708, load 59, pip wheel 2,352, uv install 476, import 74 | A Node-API addon and a CPython extension built with GCC. The wheel used a local PEP 517 backend. Both returned 42. |
| Rust | Clean build 2,482, unchanged 102, dependency edit 768, cargo test 1,783 | Two local crates, offline, two build slots. The executable result changed from 41 to 42. Cargo's test command ran on the fixture without additional Rust assertions. |
| Go | Edit 541, cached repeat 213, invalidated 1,003 | A focused test used a local module replacement. It failed, passed on the edit, explicitly reported a cache hit, then failed after a second dependency edit. |

The first Go test took **19.95 s, 0.34 s and 2.60 s** across the rounds. The first populated the shared build cache and used 35.37 CPU seconds including children. The next two used 0.33 and 2.16 CPU seconds. The phone can also stop executing altogether. In the [pilot](pilot.jsonl) the first Go test took 162.27 s including 84.82 s suspended. Conditions and images differed. This variation is why we separate suspend and keep the first fill visible.

A separate [ESLint run](eslint.json) fetched 86 locked packages from the public registry in 2.32 s and reinstalled offline in 1.56 s. Linting 256 generated modules took 782 ms initially and 361 ms with the content cache. A new unused variable failed lint in 391 ms. Fixing it passed in 711 ms. This is a small rule set and one observation.

## Where compatibility work remains

[Separate traces](traces.jsonl) used the existing [ARM64 recorder](../../diagnostics/early/calls.c) on each command and its descendants. Counts include kernel entries made by the compatibility handler itself. A delivered SIGSYS indicates a signal interception. These counts cannot determine the time spent there or distinguish every in-process handler from a direct kernel call.

| Command | Kernel entries | Delivered SIGSYS | Of these, statx |
|---|---:|---:|---:|
| Ripgrep search | 103,781 | 1,407 | 1,378 |
| Git status | 27,605 | 121 | 0 |
| Cached Go test | 72,183 | 2,060 | 0 |
| Cached npm ci | 30,997 | 371 | 79 |
| TypeScript unchanged / leaf edit | 1,449 / 5,811 | 31 / 32 | 0 / 0 |
| Pytest repeat | 5,285 | 5 | 0 |
| Cargo dependency edit | 30,376 | 301 | 33 |
| node-gyp build | 17,633 | 198 | 1 |
| uv wheel installation | 3,337 | 351 | 0 |
| SQLite recovery check | 315 | 6 | 0 |

**The strongest metadata lead is parallel directory traversal.** We held 256 small files and one search match constant, varied the child directory count and repeated each combination three times. With two threads and normal ignore processing, one directory produced 1, 0, 0 statx signals and 16 produced 0, 0, 1. At 256 directories we observed **30, 24, 13**. One thread with normal ignore processing saw zero throughout. Disabling ignore processing also produced zero with either thread count. This [36-search control](directories.jsonl) narrows the behavior to a combination of parallel search, directory structure and ignore checks. The larger checkout has a different layout, Git metadata and ignore rules. Its exact fallback reason remains open. Turning off ignore rules changes search semantics and was only a diagnostic control.

### Engineering order

1. **Keep installed tools, project outputs and caches reusable.** A first Go test consumed 35.37 CPU seconds. The next fresh fixture using the same home consumed 0.33 CPU seconds. Preserve valid compiler and package state across restarts with explicit invalidation on input or tool changes. Ultra currently changes the entire root when the image changes. An image upgrade can therefore lose access to otherwise useful state. Put a stable workspace and versioned cache outside that root before relying on upgrades.
2. **Measure path resolution under concurrent readers.** Count which [statx guards](../../vendor/tawcroot/src/fastcall.c) fall back, including failed parent resolution, view changes and link checks. Repeat with the same search results, concurrent renames and symlinks. Cached npm also delivered 195 openat signals but only 79 statx signals despite 5,710 statx entries. Separate file creation, extraction and lifecycle CPU before attributing the 1.34 s cached reinstall to metadata.
3. **Target directory reads on small stacks separately.** The cached Go test delivered 440 getdents64, 794 rt_sigaction and 423 prctl signals. The [directory reader](../../vendor/tawcroot/src/syscalls_fd.c) already avoids filtering batches it can return unchanged. Test reaching that path safely through the private stack. Preserve filtering of reserved descriptors. The [signal handler](../../vendor/tawcroot/src/syscalls_control.c) maintains guest signal state, so those high counts alone do not justify bypassing it. Compare CPU and elapsed against the same phone with the optimization disabled.
4. **Do not prioritize another compiler statx shortcut.** The two TypeScript traces differ by one signal despite substantial differences in elapsed and CPU time. The [earlier compiler profile](../agent-20261228/README.md) measured repeated parsing and binding. Compare process reuse against the idle memory and invalidation cost before shipping a resident service. File faults on native builds warrant a separate cold versus warm study. No measured gain here supports speculative paging yet.

These results address the frequent developer workflows from the earlier list. They do not establish deployment frequency, a universal checkpoint, a full database server workload or production qualification. Building PostgreSQL or Node from source remains a separate periodic compatibility exercise.

## Reproduction and limits

Use [the Ultra build instructions](../../docs/ultra.md). The [initial](installed.sha) and [updated](final.sha) records give on-device SHA-256 values for the APK followed by the extracted engine. Both builds used the same private stack engine. The initial Linux image was `78e84483c1d5ea48d2c816df543542bba20434cb3ae4d039f00e3de4a79f8248`. The updated image was `8db34d67851a67ec91ecfd20f8ef928f357367175d9b5b8eaa36d1530c4d2794`. Two builds with this Mac's research signing key matched the installed updated APK. See [tool versions](tools.txt).

```sh
python3 diagnostics/ultra/report.py results/ultra-20261228
export SERIAL='your-device-serial'
dir=$(mktemp -d)
for i in 1 2 3; do
    sh diagnostics/ultra/capture.sh "$dir/pass$i" || exit 1
    cat "$dir/pass$i/"*.json >"$dir/pass$i.jsonl"
    ./hb exec --serial "$SERIAL" -- python3 -I -c "$(cat diagnostics/ultra/directories.py)" \
        "$(cat diagnostics/early/calls.c)" >>"$dir/directories.jsonl"
done
sh diagnostics/ultra/trace.sh registry web python golang rust native checkout storage >"$dir/traces.jsonl"
./hb exec --serial "$SERIAL" -- python3 -I -c "$(cat diagnostics/ultra/resolve.py)"
sh diagnostics/ultra/lint.sh >"$dir/eslint.json"
```

The [fixture](../../diagnostics/ultra/loops.py) reports one row per selected command. Fields are stage, elapsed microseconds including suspend, monotonic microseconds excluding suspend, child user and system microseconds, minor and major faults, voluntary and involuntary context switches, combined output bytes and exit code. CPU totals can exceed elapsed time. The clocks bracket subprocess execution and output collection. Time spent in ADB, extraction and fixture preparation is excluded. No signal trace contributes to a timing. The large Git fixture can also trigger background maintenance. The checkout uses real tree contents but a new Git history.

### Real coding session

Use a disposable test phone with no credentials or sensitive data in the app. Codex runs with its own sandbox disabled inside the Android application UID. The device has network access. The prompt asks for local work and disables web search. This is not network isolation. The test makes the local model endpoint temporarily reachable on the phone, potentially by other apps. Have Ollama and `qwen3.8:27b` available locally. Leave ports 21546 and 21547 free.

```sh
p=diagnostics/ultra/cli
./hb exec --serial "$SERIAL" -- sh -ec "$(cat "$p/install.sh")" hb \
    "$(cat "$p/package.json")" "$(cat "$p/package-lock.json")" >"$dir/install.txt"
sh "$p/session.sh" "$(tail -1 "$dir/install.txt")" >"$dir/pixel-agent.json"
```

The [exercise](../../diagnostics/ultra/agent.sh) runs in a fresh directory. The [summarizer](../../diagnostics/ultra/agent_report.py) omits model output and session identifiers. Model behavior can vary. The Xiaomi capture used the existing [Workbench setup](../../diagnostics/hot/README.md#repeat-with-an-existing-workbench) and its installed CLI project. It ran the same prompt and independent assertions. Its temporary model, relay and reverse mapping were also removed after use. No new Xiaomi APK was installed in this study.

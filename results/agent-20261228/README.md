# What an agent waits for after editing a file

28 December 2026 · Xiaomi 2506BPN68G · [Earlier workload survey](../hot-20261228/README.md) · [Pixel stack trial](../soak-20261228/README.md)

**An incremental TypeScript build plus the focused test and Git checks took 579 ms median.** A new TypeScript process with nothing to build still took 373 ms. The repeated cost deserves attention before tuning a full toolchain build.

## Follow-up

[The Ultra trials](../ultra-20261228/README.md) revisit the missing measurements below with a real coding agent, a larger checkout, multi-package TypeScript, npm recovery, Go, Rust, Python, HTTP and database tests. The original table records what was still open at the time of this first survey.

## Workload priorities

These are engineering priorities for a product that ships Node, Go and Python. We have no fleet frequency data. Rank by how often a developer waits, what the wait costs and how much the platform can change. Count a dependency install once per environment change and an edit check once per iteration. A broken install or incorrect result takes precedence over a latency win.

| Priority | Workflow | Current evidence | Missing measurement |
|---|---|---|---|
| P0 | Real agent interaction | Scripted Linux commands below | Have a coding CLI find a failing test, inspect files, patch and rerun. Record tool invocations, bytes, errors and retries. Separate model and network waits from device execution. |
| P0 | Inspect and patch a checkout | Git status, grep, diff checks across 1,933 files | Large monorepo, ignored and untracked trees, ripgrep, atomic replacements, partial reads, failed patch and retry. |
| P0 | Edit and verify JavaScript or TypeScript | One typed source file and a Node test here. The earlier Webpack build exercised a large production bundle. | A multi-package app with imports, lint, focused tests and dev server reload. Compare a leaf edit, shared API change, lockfile change and no change. Verify the served result after each edit. |
| P0 | Provision dependencies | Offline npm ci with one compiler archive, earlier pip wheel and npm module | Large frozen lockfile, registry downloads, cache hits, lifecycle scripts, native addons and interrupted install recovery. |
| P0 | Python and Go edit loops | Earlier Python multiprocessing, native module import and Go build/edit | Virtual environment plus pytest selection, Go module resolution and go test with targeted invalidation. Check stale results and reuse after process death. |
| P1 | Local services and storage | Node encrypted loopback exchanges and SQLite smoke tests | File watches, hot reload, SQLite migrations, a running database, HTTP integration tests, concurrent readers and cancellation. |
| P1 | Native dependencies | Earlier CMake/Ninja incremental edit | A real Python wheel build, node-gyp addon and Rust crate graph with concurrent compiler processes, file locks and cache reuse. |
| Periodic compatibility tests | Compile Node or PostgreSQL from source | Earlier Node build | Run on toolchain or engine changes to find missing Linux behavior. Keep the much more frequent use of a shipped runtime or database separate. |

For every workflow, distinguish process CPU, awake time and suspend. Track exact outputs, peak memory, faults and scheduler waits before assigning time to the compatibility layer. Measure a proposed optimization against the same phone, engine inputs, workload and power conditions. The priority list is a hypothesis until actual agent sessions supply frequencies.

## Xiaomi measurements

Five untraced runs, each with a fresh project directory and the same Workbench home. Each column is a median in milliseconds. CPU sums child user and system time. A separate [trace](edittrace.jsonl) counts SIGSYS across each command's process tree.

| Command | Elapsed | CPU | System CPU | Signals |
|---|---:|---:|---:|---:|
| Initial Git status | 23.9 | 24.5 | 21.7 | 11 |
| Git grep | 35.9 | 62.7 | 50.8 | 8 |
| Offline npm ci | 1,110.0 | 1,330.2 | 664.5 | 4,930 |
| First TypeScript build | 960.6 | 2,404.9 | 238.7 | — |
| Expected failing Node test | 135.6 | 172.1 | 70.1 | — |
| Incremental TypeScript build | 407.7 | 961.4 | 138.8 | 198 |
| Passing Node test | 131.7 | 167.0 | 52.8 | 265 |
| No change, new compiler process | 372.8 | 908.9 | 132.1 | 198 |
| Git diff --check | 12.0 | 12.6 | 11.7 | — |
| Final Git status | 24.4 | 21.8 | 16.2 | — |
| Clean rebuild of the fix | 873.6 | 2,286.6 | 226.3 | — |

The 578.8 ms figure is the median of each run's sum of incremental build, passing test, diff check and final status. It excludes editing, install, setup and diagnostics. The [fixture](../../diagnostics/agent/edit.py) makes a local Git repository with the shipped npm tree, a small TypeScript function and a regression test. The 1,933 tracked files exercise Git. TypeScript compiles **one application source file** plus its standard libraries. A scripted change fixes rejection of a prerelease while accepting hyphens in build metadata. Every run required the intended assertion to fail before the edit, pass afterwards, only one source file to change and the clean rebuild to match the incremental output byte for byte.

[Compiler diagnostics](editphases.txt) from three additional unchanged builds reported median parse time of 150 ms, bind time of 60 ms and read time of 10 ms within a 260 ms compiler total. A comment edit gave 160, 60 and 10 ms within 290 ms. The compiler saw 51,126 library lines. Its timer excludes some process costs. Parsing and binding recur even with incremental state. A useful comparison is an existing watch process against a new compiler per edit, including idle memory cost, invalidation and restart. These measurements provide no evidence that the kernel can eliminate parsing.

Both the incremental and unchanged compiler traces delivered 168 statx signals each. The npm install delivered 4,731. This Xiaomi used the **older** Workbench engine `c3818c74527edf8aaebf7750961864fda691ffaeccca76dd422316a8797897ea`. The current statx shim and the Pixel's experimental private stack were absent. This is a workload profile, with no native comparison, paid model call or registry access. Signal counts cannot establish how much time an engine change would save.

## Repeat

Recompute with `PYTHONPATH=tools python3 diagnostics/hot/report.py --edits results/agent-20261228`. The report checks status, byte counts, job IDs, input revision, result hashes, expected failure and command order. Reproduce in a ready Workbench with the [same client used in the earlier survey](../../diagnostics/hot/README.md#repeat-with-an-existing-workbench). The TypeScript tarball must be present in the host npm cache. The test verifies its digest and npm checks the lockfile. Use fresh job IDs in a new workspace to avoid replay of prior results.

```sh
set -eu
dir=$(mktemp -d)
mkdir "$dir/src"
cp diagnostics/agent/edit.py diagnostics/agent/*.json diagnostics/agent/version.* diagnostics/early/calls.c "$dir/src/"
(cd "$dir/src" && npm pack https://registry.npmjs.org/typescript/-/typescript-5.9.3.tgz --offline --ignore-scripts)
work() {
    (cd "$WORKBENCH" && ./hb work --serial "$SERIAL" "$@")
}
work import editloop1228b "$dir/src"
for id in edit1 edit2 edit3 edit4 edit5 edittrace; do
    set --
    if [ "$id" = edittrace ]; then set -- trace; fi
    work --id "$id" --timeout 600 run editloop1228b python3 -I edit.py "$@"
    work wait "$id" >"$dir/$id.json"
    work log "$id" >"$dir/$id.jsonl"
done
work --id editphases --timeout 600 run editloop1228b sh -ec "$(cat diagnostics/agent/phases.sh)"
work wait editphases >"$dir/editphases.json"
work log editphases >"$dir/editphases.txt"
PYTHONPATH=tools python3 diagnostics/hot/report.py --edits "$dir"
```

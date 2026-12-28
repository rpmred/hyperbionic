# Profiling the same Linux work on Android

[Measurements and priorities](../../results/hot-20261228/README.md) · [Earlier image and trial](../../results/early-pixel-20261228/README.md#reproduction)

From the repository root, recompute the recorded results without devices.

```sh
PYTHONPATH=tools python3 diagnostics/hot/report.py results/hot-20261228
```

This checks the two Android job formats, stage completion, log lengths, workload order, selected outputs, paired control and image consistency. Keep raw logs with their job statuses. The file names identify the capture groups.

## Repeat with the isolated Android trial

Use the locked build inputs and the two verified Pixel artifacts described in the earlier trial. Set `SERIAL` explicitly. The diagnostic package updates only the private early trial. Run the initial setup once for a fresh image to extract the project and create its build script.

```sh
./hb build --offline
PYTHONPATH=tools python3 diagnostics/early/trial.py "$TRIAL_FILES"
PYTHONPATH=tools python3 diagnostics/hot/package.py
adb -s "$SERIAL" install -r --no-incremental .build/hot/apk/hyperbionic.apk
runner=dev.hyperbionic.earlytrial/dev.hyperbionic.lab.Runner
trial() {
    adb -s "$SERIAL" shell am instrument -w -e suite "$1" "$runner"
}
trial early.build > setup.txt
trial hot.webpack > webpack.txt
trial hot.residual > residual.txt
trial hot.server > server.txt
```

Every log should end with zero failures and instrumentation code -1. The setup job itself runs Webpack. The profiled job reruns it using the same installed source-built Node. The residual suite compiles the recorder and traces npm, pip, the C++ edit, Go execution and Go relinking. The server suite runs encrypted HTTP with both body sizes followed by a short trace. Extra suites `hot.timed`, `hot.reverse`, `hot.profiles` and `hot.scale` expose the timing, profiling and HTTP count experiments through the same app. The trial uses its own Node and filesystem. Keep its raw observations separate from Workbench.

## Repeat with an existing Workbench

The Xiaomi had the private Workbench installed. The CLI used here lives at the separate workspace experiment commit `0bf58d72107102d46cbc85974d793a934497b139`. Set `WORKBENCH` to that checkout and `SERIAL` to the phone. Use a fresh Workbench session for each repetition so a job ID cannot return a previous result. The following captures the same file format in a new host directory.

```sh
set -eu
dir=$(mktemp -d)
session="hot$(date +%s)"
work() {
    (cd "$WORKBENCH" && ./hb work --serial "$SERIAL" --session "$session" "$@")
}
capture() {
    id=$1
    shift
    work --id "$id" --timeout 1200 run "$@"
    work wait "$id" > "$dir/$id.json"
    work log "$id" > "$dir/$id.jsonl"
}
mkdir "$dir/matrix" "$dir/routes"
cp diagnostics/hot/probe.py diagnostics/hot/http.cjs diagnostics/hot/run.sh diagnostics/early/calls.c "$dir/matrix/"
cp diagnostics/hot/routes.c diagnostics/hot/routes.sh diagnostics/early/calls.c "$dir/routes/"
work start
work import matrix "$dir/matrix"
work import routes "$dir/routes"
capture hot4a matrix sh run.sh
capture hot4b matrix sh run.sh cpp.noop cpp.edit go.run go.edit go.cached go.clean http.64k http.1k pip npm
capture hot4c matrix sh run.sh
capture hot4d matrix sh run.sh npm.cpu pip.cpu http.cpu go.clean.cpu go.cached.cpu go.edit.cpu cpp.cpu
capture hot4e matrix sh run.sh npm.trace pip.trace http.trace go.trace cpp.trace
capture hot4f matrix sh run.sh go.relink.trace
capture hot5 routes sh routes.sh
capture hot6 matrix sh run.sh http.trace http.full.trace
work stop
PYTHONPATH=tools:diagnostics/hot python3 -c 'import sys; from pathlib import Path; from report import xiaomi; xiaomi(Path(sys.argv[1]))' "$dir"
```

Run jobs serially. After a lost connection, query the existing ID in the same session and collect its log. The host can disconnect. The phone must still get CPU time. The saved HTTP scaling run used a later project revision that also retained writev counts and request totals. The current probe includes those fields for every HTTP trace.

## Reading the counters

- Timing starts at process creation and ends when the guest parent observes exit. Fixture generation, cache priming, compiler setup, result verification outside the child and Android job setup are excluded. HTTP also reports a steady request interval inside that process tree.
- `wall` uses CLOCK_BOOTTIME, `awake` uses CLOCK_MONOTONIC, and `observer` uses the Python parent's process clock. All times are milliseconds unless a field says otherwise. The difference between the first two approximates suspend time. Short runs include clock-read noise.
- `user`, `sys`, peak `rss` in KiB, minor and major faults and voluntary and involuntary context switches come from wait4. `leader`, runnable `queue` and `slices` come from the leader's schedstat. The first Pixel Webpack run polled it every 25 ms when scheduled. Subsequent runs use waitid with WNOWAIT and sample once before reaping.
- Keep ordinary timings, profiles and syscall tracing separate. V8 groups exclusive samples by package and function. cProfile aggregates self time by name. Go action graph CPU uses CmdUser plus CmdSys. GCC reports its own rounded phase times. Each method adds overhead.
- The [recorder](../early/calls.c) follows descendants. Entries include repeats and the engine's own calls. Delivered SIGSYS indicates a signal route. Zero signals still allows in-process compatibility handling. A trace includes startup and teardown. Use `hot.scale` to vary only the request count.
- The route control uses a dynamically linked arm64 program with inline Linux syscalls in one arm and libc functions in the other. It separately verifies both signal counts before recording CPU on the same thread. See [the control](routes.c) for flags and assertions.

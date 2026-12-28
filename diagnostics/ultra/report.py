"""Recompute the Ultra device results. Validate each round before computing medians."""

import json
import sys
from pathlib import Path
from statistics import median

STEPS = {
    "eslint": "eslint.fetch eslint.offline eslint.clean eslint.reuse eslint.reject eslint.edit",
    "storage": "db.http db.busy db.recover",
    "python": "uv.venv pytest.red pytest.edit pytest.repeat db.migrate db.rollback db.reopen",
    "rust": "cargo.clean cargo.noop cargo.edit cargo.test",
    "golang": "go.red go.edit go.reuse go.invalidate",
    "checkout": "git.files git.status rg.search git.search patch.reject patch.apply git.diff",
    "web": "pnpm.lock pnpm.frozen ts.clean ts.noop ts.leaf js.syntax node.red ts.shared node.green ts.force pnpm.stale pnpm.repair watch.http",
    "registry": "npm.resolve npm.cold npm.retry npm.cached npm.check",
    "native": "gyp.build gyp.load wheel.build wheel.install wheel.import",
}
NEGATIVE = {
    "eslint.reject",
    "pytest.red",
    "go.red",
    "go.invalidate",
    "patch.reject",
    "node.red",
    "pnpm.stale",
}


def validate(name, data):
    rows = data["measurements"]
    if data["workload"] != name or [r[0] for r in rows] != STEPS[name].split():
        raise ValueError(f"wrong job or missing steps in {name}")
    for row in rows:
        stage, wall, awake, user, system, *counts, status = row
        if not (
            len(counts) == 5
            and min(*counts, user, system) >= 0
            and wall >= awake > 0
            and user + system > 0
            and status == (5 if stage == "db.busy" else int(stage in NEGATIVE))
        ):
            raise ValueError(f"invalid {stage}")
    return rows


def read_round(path, expected):
    by_stage = {}
    seen = set()
    for line in path.read_text().splitlines():
        data = json.loads(line)
        name = data["workload"]
        if name in seen:
            raise ValueError(f"duplicate {name}")
        seen.add(name)
        for stage, wall, awake, user, system, _, major, *_other in validate(name, data):
            by_stage[stage] = (wall, awake, user + system, system, wall - awake, major)
    if seen != expected:
        raise ValueError(f"unexpected workloads in {path}")
    return by_stage


def print_rows(rounds):
    print("ms: elapsed awake CPU system suspended; major faults")
    for stage in rounds[0]:
        columns = zip(*(r[stage] for r in rounds), strict=True)
        *times, faults = map(median, columns)
        print(stage, *[round(t / 1000, 1) for t in times], faults)


def agent_summary(path):
    agent = json.loads(path.read_bytes())
    commands = [event for event in agent["events"] if event["kind"] == "shell"]
    edits = [event for event in agent["events"] if event["kind"] == "edit"]
    if not (
        agent["independentChecks"]
        and agent["seconds"] > 0
        and len(bytes.fromhex(agent["outputSHA256"])) == 32
        and len(bytes.fromhex(agent["image"])) == 32
        and agent["responsesSeconds"]
        and min(agent["responsesSeconds"]) > 0
        and commands
        and commands[-1]["exit"] == 0
        and all(
            event["status"] == "completed" and event["paths"] == ["stable.cjs"]
            for event in edits
        )
    ):
        raise ValueError("unverified agent edit")
    print(
        path.name,
        "command exits",
        [c["exit"] for c in commands],
        "output bytes",
        sum(c["outputBytes"] for c in commands),
        "elapsed seconds",
        round(agent["seconds"], 3),
        "server seconds",
        round(sum(agent["responsesSeconds"]), 3),
    )


def trace_report(path):
    required = {
        "npm.cached",
        "git.status",
        "rg.search",
        "ts.leaf",
        "ts.noop",
        "pytest.repeat",
        "go.reuse",
        "cargo.edit",
        "gyp.build",
        "wheel.install",
        "db.recover",
    }
    print("stage tasks entries SIGSYS openat getdents64 rt_sigaction prctl statx")
    for line in path.read_text().splitlines():
        record = json.loads(line)
        for stage, trace in record["traces"].items():
            signals = trace["sigsys"]
            entries = trace["entries"]
            if not (
                stage in STEPS[record["workload"]].split()
                and trace["exit"] == 0
                and trace["tasks"] >= 1
                and entries
                and all(0 < n <= entries.get(k, 0) for k, n in signals.items())
            ):
                raise ValueError(f"invalid trace for {stage}")
            required.remove(stage)
            print(
                stage,
                trace["tasks"],
                sum(entries.values()),
                sum(signals.values()),
                *(signals.get(str(k), 0) for k in (56, 61, 134, 167, 291)),
            )
    if required:
        raise ValueError(f"missing traces {required}")


def directory_report(path):
    counts = {}
    for line in path.read_text().splitlines():
        row = json.loads(line)
        trace = row["trace"]
        key = (row["directories"], row["threads"], tuple(row["flags"]))
        n = trace["sigsys"].get("291", 0)
        if trace["exit"] or not 0 <= n <= trace["entries"]["291"]:
            raise ValueError(f"invalid search {key}")
        counts.setdefault(key, []).append(n)
    if len(counts) != 12:
        raise ValueError("incomplete search controls")
    for size in (1, 16, 256):
        for threads in (1, 2):
            for mode in ((), ("--no-ignore",)):
                group = counts[size, threads, mode]
                if len(group) != 3:
                    raise ValueError("missing search repeat")
                print("statx signals", size, threads, mode, group)


def report(folder):
    engines = set()
    for filename in ["installed.sha", "final.sha"]:
        apk, engine = (folder / filename).read_text().splitlines()
        if not all(len(bytes.fromhex(value)) == 32 for value in (apk, engine)):
            raise ValueError("incomplete package identities")
        engines.add(engine)
    if len(engines) != 1:
        raise ValueError("engine changed")
    offline = set(STEPS) - {"eslint"}
    print("Initial image. Single observation")
    print_rows([read_round(folder / "pilot.jsonl", offline - {"storage"})])
    print("Updated image. Three rounds, median of each column")
    print_rows([read_round(folder / f"pass{i}.jsonl", offline) for i in (1, 2, 3)])
    print("Public registry. Single observation")
    print_rows([read_round(folder / "eslint.json", {"eslint"})])
    trace_report(folder / "traces.jsonl")
    directory_report(folder / "directories.jsonl")
    agent_summary(folder / "agent.json")
    agent_summary(folder / "pixel-agent.json")


if __name__ == "__main__":
    report(Path(sys.argv[1]))

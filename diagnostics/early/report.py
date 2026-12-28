"""Validate the matched build artifacts before interpreting any syscall counts."""

import json
import statistics
import sys
from pathlib import Path

from phone import parse, require

NODE = "5d3771437eada9a26009423fa81132b679d5d85caf8127f96cc2e3fe7ca0dd79"
BUNDLE = "6c0f525d9893c9554e4a93d8f271bac0923805baed54792a288b1379e150bcd4"
SQLITE = "24448cb3e2cb4f92fedcf0dbd685e116421dc7fd66db4f63af0428bd7801e7b5"


def check_build(data):
    require(data["sha256"] == NODE and data["appHash"] == BUNDLE, "artifact drift")
    require(data["modules"] == 1195 and data["warnings"] == 0, "changed build")
    return [data[k] for k in ("version", "webpack", "monaco", "assets", "sizes")]


def calls(name, row):
    require(row["exit"] == 0 and row["tasks"] > 0, "trace failed")
    traps = row["sigsys"].get("291", 0)
    entries = row["entries"].get("291", 0)
    require(entries >= traps, "incomplete trace")
    print(
        f"{name:18s} {entries:6d} statx entries, {traps:5d} statx traps, {sum(row['sigsys'].values()):5d} total traps"
    )
    return entries, traps


def trace(folder):
    status = json.loads((folder / "before.json").read_text())
    require(
        status["state"] == "done"
        and status["exit"] == status["signal"] == status["cleanup"] == 0,
        "baseline interrupted",
    )
    data = (folder / "before.txt").read_bytes()
    require(
        json.loads(status["stdout"]) == {"bytes": len(data), "truncated": False},
        "incomplete log",
    )
    control, sql, obj, build, ok, trace = data.decode().splitlines()
    require(ok == "webpack=ok" and obj.split()[0] == SQLITE, "baseline output")
    reference = check_build(json.loads(build))
    require(
        calls("control before", json.loads(control)) == (32, 16),
        "missing positive control",
    )
    calls("SQLite before", json.loads(sql))
    old, old_traps = calls("Webpack before", json.loads(trace))
    require(old_traps > 0, "no baseline traps")
    head, rows = parse((folder / "after.txt").read_text())
    require(
        head["suite"] == "early"
        and [r["case"] for r in rows]
        == ["early." + x for x in ["compile", "statx", "control", "build", "trace"]],
        "wrong suite",
    )
    for row in rows:
        require(
            row["route"] == 2
            and row["exit"]
            == row["signal"]
            == row["stdoutTruncated"]
            == row["stderrTruncated"]
            == 0,
            "guest failed",
        )
    require(rows[1]["out"] == "statx=ok", "statx semantics")
    require(
        calls("control after", json.loads(rows[2]["out"])) == (16, 0),
        "control regression",
    )
    for row in rows[3:]:
        require(
            row["out"].splitlines()[0] == "webpack=ok"
            and check_build(json.loads(row["err"])) == reference,
            "different output",
        )
    new, new_traps = calls("Webpack after", json.loads(rows[4]["out"].splitlines()[1]))
    require(new - new_traps > 0 and new_traps < old_traps, "no reduction")
    print(f"statx signal reduction {100 * (old_traps - new_traps) / old_traps:.2f}%")
    print(f"statx entries excluding traps {old - old_traps} -> {new - new_traps}")


def costs(folder):
    head, rows = parse((folder / "cost.txt").read_text())
    require(
        head["suite"] == "cost"
        and [r["case"] for r in rows] == ["early.routes", "early.cost"],
        "wrong cost jobs",
    )
    probe = json.loads(rows[0]["out"])
    # Per operation one initial reference and one inline call trap.
    # The third uses libc and should avoid SIGSYS.
    require(calls("cost routes", probe) == (15, 6), "cost route mix changed")
    observations = [tuple(map(int, s.split())) for s in rows[1]["out"].splitlines()]
    require(
        len(observations) == 24
        and all(len(r) == 3 and min(r[1:]) > 0 for r in observations),
        "incomplete cost samples",
    )
    for idx, label in enumerate(["fd", "found", "missing"]):
        group = [(a, b) for op, a, b in observations if op == idx]
        require(len(group) == 8, "wrong sample count")
        print(
            label,
            "CPU ns median trap / libc",
            *[statistics.median(c) for c in zip(*group, strict=True)],
            "paired median saved",
            statistics.median(a - b for a, b in group),
        )


def other(folder):
    for name in ("copy", "borrow"):
        rows = [
            line.split() for line in (folder / (name + ".txt")).read_text().splitlines()
        ]
        require(
            len(rows) == 32 and all(len(r) == 4 for r in rows), "missing plan evidence"
        )
        pairs = [(float(r[2]), float(r[3])) for r in rows]
        print(
            name,
            "median ns parse / plan",
            *[round(statistics.median(x), 2) for x in zip(*pairs, strict=True)],
            "wins",
            sum(a > b for a, b in pairs),
        )
    samples = [
        json.loads(line) for line in (folder / "pages.jsonl").read_text().splitlines()
    ]
    require(len(samples) == 19 and samples[2]["overlap"] > 0, "missing paging data")
    require(
        [r["advised"] for r in samples[3:]] == [False, True, True, False] * 4,
        "wrong order",
    )
    for use in (False, True):
        group = [r for r in samples[3:] if r["advised"] == use]
        times = [r["ns"] / 1e6 for r in group]
        print(
            "WILLNEED",
            use,
            "min / median / max ms",
            min(times),
            statistics.median(times),
            max(times),
            "major faults",
            sum(r["major"] for r in group),
        )
    layout = json.loads((folder / "archive.json").read_bytes())
    require(layout["changed"] == [], "archive drift")
    print("tar end offset", layout["before"]["last"], "->", layout["after"]["last"])


if __name__ == "__main__":
    path = Path(sys.argv[1])
    other(path)
    trace(path)
    costs(path)

"""Recompute diagnostic tables. Only full suites with matched controls get a budget decision."""

from collections import defaultdict
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys

from cost import APP, N, jobs, phone
from phone import require, parse, performance, summary


def phases(row):
    t = [0, *row["stamps"], row["ns"]]
    require(len(t) == 10 and sorted(t) == t, "invalid timestamps")
    request, prep, begin, setup, spawn, wait, cleanup, end, reply = [
        b - a for a, b in zip(t, t[1:])
    ]
    values = dict(
        total=t[-1],
        markers=begin + end,
        spawn=spawn,
        wait=wait,
        service=request + prep + reply,
        other=setup + cleanup,
        spawnCPU=row["spawnThreadCpu"],
    )
    if "beginSync" in row:
        sync = row["beginSync"] + row["endSync"]
        require(0 <= sync <= begin + end, "invalid sync interval")
        values["sync"] = sync
    return values


def split(rows, suite):
    spec, plans = jobs()
    require(
        [r["case"] for r in rows] == plans[suite], "unbalanced or incomplete experiment"
    )
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        if suite == "storage":
            require(
                r["thermal"] == 0
                and r["index"] == i
                and r["fileFirst"] is (i % 2 == 0)
                and r["out"] == "verified"
                and 0 < r["sync"] <= r["marker"]
                and 0 < r["dataSync"] <= r["pages"]
                and r["marker"] + r["pages"] <= r["ns"],
                "invalid sync trial",
            )
            groups["storage"].append(
                {k: r[k] for k in ("marker", "sync", "pages", "dataSync")}
            )
            continue
        key = r["case"]
        job = spec[key]
        require(
            r["thermal"] == 0 and r["route"] == job["route"] and not r["err"],
            "invalid diagnostic run",
        )
        if "count" in job:
            require(
                r["out"] == f"verified={job['count']}"
                and 0 <= r["sync"] <= r["marker"],
                "incomplete batch",
            )
            groups[key].append(dict(total=r["ns"], markers=r["marker"], sync=r["sync"]))
            continue
        require(
            r["exit"] == job.get("exit", 0)
            and not any(
                r[k]
                for k in (
                    "cancel",
                    "timeout",
                    "signal",
                    "stdoutTruncated",
                    "stderrTruncated",
                )
            ),
            "failed command",
        )
        spans = phases(r)
        if ".detail" in key:
            start, end, *times = map(int, r["out"].split())
            require(
                len(times) == 10 and min(times) > 0 and sum(times) <= end - start,
                "bad inner phase",
            )
            origin = r["origin"]
            launch = origin + r["stamps"][3]
            reap = origin + r["stamps"][5]
            require(launch <= start <= end <= reap, "clocks inconsistent")
            spans.update(entry=start - launch, work=end - start, tail=reap - end)
            spans.update(
                zip(
                    (
                        "list",
                        "stat",
                        "open",
                        "read",
                        "fstat",
                        "pread",
                        "cwdstat",
                        "cwdopen",
                        "fork",
                        "exec",
                    ),
                    times,
                )
            )
            groups[key.split(".")[0]].append(spans)
        else:
            require(r["out"] == job["expect"], "wrong output")
            if not key.endswith(".setup"):
                groups[key].append(spans)
    expected = {"storage": 300, "scratch": 60, "slots": 60}.get(suite, N)
    require(
        groups and all(len(series) == expected + 1 for series in groups.values()),
        "missing samples",
    )
    return {key: series[1:] for key, series in groups.items()}


def show(key, series):
    def stats(field):
        return summary([r[field] / 1e6 for r in series])

    print(
        f"{key:18} n={len(series)}",
        " ".join(f"{k}={stats(k)[0]:.3f}/{stats(k)[1]:.3f}" for k in series[0]),
    )


def report(path):
    # Reuse the production identity, order, success and complete-capture checks.
    with redirect_stdout(io.StringIO()):
        status = phone.report(path, package=APP)
    info = json.loads((path / "device.json").read_text())
    print(path, info["apk"], "median/p95 ms")
    for suite, count in info["commands"]:
        head, rows = parse((path / (suite + ".txt")).read_text())
        if count:
            for op, data in performance(head, rows).items():
                print(
                    suite,
                    op,
                    data["status"],
                    "overhead %",
                    *[round(v, 3) for v in data["overhead_pct"]],
                )
                for lane in ["baseline", suite]:
                    key = lane + "." + op
                    show(
                        key,
                        [
                            phases(r)
                            for r in rows
                            if r["pair"] >= 0 and r["case"] == key
                        ],
                    )
        elif suite in jobs()[1]:
            for key, series in split(rows, suite).items():
                show(key, series)
        else:
            print(suite, len(rows), "functional checks")
    return status


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Supply one or more diagnostic capture directories")
    try:
        sys.exit(max(report(Path(p)) for p in sys.argv[1:]))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)

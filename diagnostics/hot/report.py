"""Recompute the workload summary with PYTHONPATH=tools. Reject incomplete runs."""

import json
import sys
from pathlib import Path
from statistics import median

from phone import parse, require

TIMED = [
    "npm",
    "pip",
    "http.1k",
    "http.64k",
    "go.clean",
    "go.cached",
    "go.edit",
    "go.run",
    "cpp.edit",
    "cpp.noop",
]
PROFILES = [
    "npm.cpu",
    "pip.cpu",
    "http.cpu",
    "go.clean.cpu",
    "go.cached.cpu",
    "go.edit.cpu",
    "cpp.cpu",
]
TRACES = ["npm.trace", "pip.trace", "http.trace", "go.trace", "cpp.trace"]
RESIDUAL = ["npm.trace", "pip.trace", "cpp.trace", "go.trace", "go.relink.trace"]


def workbench_log(folder, job, suffix):
    status = json.loads((folder / f"{job}.json").read_bytes())
    raw = (folder / f"{job}.{suffix}").read_bytes()
    stage = status["progress"]
    require(
        status["id"] == job
        and status["state"] == "done"
        and status["exit"]
        == status["error"]
        == status["cleanup"]
        == status["signal"]
        == 0
        and stage["completed"] == stage["stages"] == 1,
        f"failed job {job}",
    )
    require(
        json.loads(status["stdout"]) == {"bytes": len(raw), "truncated": False}
        and stage["logStart"] == 0
        and stage["logEnd"] == len(raw),
        f"partial log {job}",
    )
    return status["image"], stage["revision"], raw


def workbench(folder, job):
    image, revision, raw = workbench_log(folder, job, "jsonl")
    return image, revision, [json.loads(line) for line in raw.splitlines()]


def cases(rows, expected):
    require([r["case"] for r in rows] == expected, "missing or reordered workload")
    for row in rows:
        name = row["case"]
        if name.endswith(".trace"):
            require(
                "wall" not in row and row["tasks"] > 0 and row["entries"]["221"] > 0,
                name,
            )
        else:
            require(row["user"] + row["sys"] > 0 and row["wall"] > 0, name)
        if name in ("http.cpu", "npm.cpu"):
            require(row["ticks"] >= sum(n for _, n in row["self"]) > 0, name)
        elif name == "pip.cpu":
            require(row["profileMS"] > 0 and row["top"], name)
        elif name == "cpp.cpu":
            require(
                row["phases"]["parsing"] > 0 and row["phases"]["opt and generate"] > 0,
                name,
            )
        elif name.startswith("go.") and name.endswith(".cpu"):
            require(row["toolCPU"]["link"] > 0 and row["packages"] > 0, name)
        if name in ("http.cpu", "http.1k", "http.64k"):
            size, count = (65536, 1024) if name == "http.64k" else (1024, 4096)
            require(
                row["size"] == size
                and row["count"] == count
                and row["ms"] > 0
                and row["served"] == count + 32
                and row["bytes"] == size * (count + 32)
                and row["verified"] == 3 + (count + 31) // 100,
                name,
            )
        elif not name.startswith("http."):
            want = {
                "pip": "wheel=42",
                "npm": "hb-local",
                "cpp": "main=42" if name == "cpp.noop" else "main=44",
                "go": "go=1.27.5 reads=1024 child=42",
            }
            require(row["verified"] == want[name.split(".")[0]], name)
    return {r["case"]: r for r in rows}


def routes(rows):
    inline, libc, *pairs = rows
    for key, n in {"56": 16, "79": 32, "80": 16}.items():
        require(
            inline["exit"] == libc["exit"] == 0
            and inline["sigsys"].get(key) == n
            and not libc["sigsys"].get(key),
            "unconfirmed syscall routes",
        )
    ops = ("openat+close", "fstat", "newfstatat", "missing")
    require(
        [r[0] for r in pairs] == [op for op in ops for _ in range(8)], "missing pair"
    )
    result = {}
    for op in ops:
        samples = [(a, b, a - b) for name, a, b in pairs if name == op]
        result[op] = list(map(median, zip(*samples)))
    return result


def xiaomi(folder):
    groups = []
    jobs = [TIMED, TIMED[::-1], TIMED, PROFILES, TRACES, ["go.relink.trace"]]
    image, revision, tests = workbench(folder, "hot5")
    for suffix, expected in zip("abcdef", jobs, strict=True):
        img, rev, rows = workbench(folder, "hot4" + suffix)
        if not groups:
            matrix = rev
        require(
            img == image and rev == matrix and rev != revision,
            "mixed workload or image",
        )
        groups.append(cases(rows, expected))
    scale_image, _, scaling = workbench(folder, "hot6")
    require(scale_image == image, "wrong image for HTTP scaling")
    cases(scaling, ["http.trace", "http.full.trace"])
    require([r["served"] for r in scaling] == [96, 4128], "wrong request counts")
    for row in scaling:
        print(
            "HTTP requests, writev entries, writev and total signals",
            row["served"],
            row["entries"]["66"],
            row["traps"].get("66", 0),
            sum(row["traps"].values()),
        )
    costs = routes(tests)
    print("case  wall ms (range)  total CPU ms  system ms  peak KiB  major faults")
    for name in TIMED:
        rows = [g[name] for g in groups[:3]]
        walls = [r["wall"] for r in rows]
        print(
            name,
            round(median(walls), 2),
            (min(walls), max(walls)),
            round(median(r["user"] + r["sys"] for r in rows), 2),
            *(median(r[k] for r in rows) for k in ("sys", "rss", "maj")),
        )
        if name.startswith("http"):
            print(
                "  req/s",
                round(median(r["count"] * 1000 / r["ms"] for r in rows)),
                "server CPU ms",
                median(r["serverUser"] + r["serverSys"] for r in rows),
            )
    print("paired ns [inline, libc, difference]", costs)
    traces = groups[4] | groups[5]
    for case in ("go.trace", "go.relink.trace"):
        t = traces[case]["traps"]
        fixed = costs["openat+close"][2] * t["56"] + costs["fstat"][2] * t["80"]
        print(
            case,
            "illustrative CPU ms",
            [
                round((fixed + costs[op][2] * t.get("79", 0)) / 1e6, 3)
                for op in ("newfstatat", "missing")
            ],
        )
    return traces


def pixel(folder):
    header, (job,) = parse((folder / "webpack.txt").read_text())
    row = json.loads(job["out"])
    require(
        header["suite"] == job["case"] == "hot.webpack"
        and row["case"] == "webpack"
        and row["ticks"] > 0
        and row["modules"] == 1195
        and row["hash"]
        == "6c0f525d9893c9554e4a93d8f271bac0923805baed54792a288b1379e150bcd4",
        "bad bundle",
    )
    print("webpack suspended seconds", round((row["wall"] - row["awake"]) / 1000, 3))
    print(
        "webpack self %",
        {key: round(100 * n / row["ticks"], 2) for key, n in row["self"]},
    )
    other, records = parse((folder / "residual.txt").read_text())
    require(
        header["image"] == other["image"]
        and header["fingerprint"] == other["fingerprint"]
        and other["suite"] == "hot.residual"
        and [j["case"] for j in records]
        == ["early.compile", *["hot." + s for s in RESIDUAL]],
        "wrong trace suite",
    )
    traces = cases([json.loads(j["out"]) for j in records[1:]], RESIDUAL)
    server, records = parse((folder / "server.txt").read_text())
    server_cases = ["http.1k", "http.64k", "http.trace"]
    require(
        server["image"] == header["image"]
        and server["fingerprint"] == header["fingerprint"]
        and server["suite"] == "hot.server"
        and [j["case"] for j in records]
        == ["early.compile", *["hot." + s for s in server_cases]],
        "wrong server suite",
    )
    runs = cases([json.loads(j["out"]) for j in records[1:]], server_cases)
    require(runs["http.trace"]["served"] == 96, "short server trace incomplete")
    traces["http.trace"] = runs["http.trace"]
    return traces


def main(folder):
    for phone, runs in (("Xiaomi", xiaomi(folder)), ("Pixel", pixel(folder))):
        print(phone, "SIGSYS total, openat, newfstatat, fstat, statx")
        for name, row in runs.items():
            t = row["traps"]
            print(
                name, sum(t.values()), *(t.get(k, 0) for k in ("56", "79", "80", "291"))
            )


EDIT_STEPS = [
    "status",
    "search",
    "install",
    "build",
    "red",
    "incremental",
    "green",
    "noop",
    "diff",
    "changed",
    "rebuild",
]
TRACED_STEPS = {"status", "search", "install", "incremental", "green", "noop"}


def edits(folder):
    identity = None
    samples = []
    for job in ("edit1", "edit2", "edit3", "edit4", "edit5", "edittrace"):
        image, revision, rows = workbench(folder, job)
        result = rows.pop()
        require(
            result["files"] >= 1000
            and result["original"] != result["fixed"]
            and result["matches"] >= 2,
            "invalid edit",
        )
        if identity is None:
            identity = (image, revision, result)
        require(identity == (image, revision, result), "mixed edit runs")
        require([r["step"] for r in rows] == EDIT_STEPS, "missing edit step")
        for r in rows:
            step = r["step"]
            if job == "edittrace" and step in TRACED_STEPS:
                trace = r["trace"]
                require(
                    trace["exit"] == 0
                    and trace["entries"]["221"] > 0
                    and "wall" not in r,
                    "bad edit trace",
                )
                traps = trace["sigsys"]
                print(step, "SIGSYS", sum(traps.values()), "statx", traps.get("291", 0))
            else:
                require(
                    r["code"] == int(step == "red")
                    and r["wall"] >= r["awake"] > 0
                    and r["user"] + r["system"] > 0,
                    "bad edit timing",
                )
        if job != "edittrace":
            samples.append({r["step"]: r for r in rows})
    image, revision, raw = workbench_log(folder, "editphases", "txt")
    require((image, revision) == identity[:2], "different compiler input")
    phases = {}
    for line in raw.decode().splitlines():
        if line.startswith(("unchanged ", "comment ")):
            phases[line] = current = {}
        elif line.startswith(
            ("Parse time:", "Bind time:", "Total time:", "I/O Read time:")
        ):
            label, seconds = line.split(":")
            current[label] = float(seconds.strip().removesuffix("s"))
    for kind in ("unchanged", "comment"):
        runs = [phases[f"{kind} {i}"] for i in (1, 2, 3)]
        for label in ("Parse time", "Bind time", "I/O Read time", "Total time"):
            print(kind, label, median(p[label] for p in runs))
    print("median ms, elapsed / awake / CPU / system CPU")
    for step in [*EDIT_STEPS, "edit-check"]:
        names = (
            ["incremental", "green", "diff", "changed"]
            if step == "edit-check"
            else [step]
        )

        def totals(run, names=names):
            wall, awake, user, system = [
                sum(run[name][field] for name in names)
                for field in ("wall", "awake", "user", "system")
            ]
            return wall, awake, user + system, system

        print(
            step,
            [
                round(median(col) / 1000, 3)
                for col in zip(*map(totals, samples), strict=True)
            ],
        )


if __name__ == "__main__":
    if sys.argv[1] == "--edits":
        edits(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

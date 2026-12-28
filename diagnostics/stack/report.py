"""Reject partial trials and report CPU separately from awake and elapsed time."""

import json
import sys
from pathlib import Path
from statistics import median

from phone import PREFIX, parse, require

FILES = ("old1", "new1", "new2", "old2")


def records(folder, name, expected):
    head, jobs = parse((folder / f"{name}.txt").read_text())
    require([j["case"] for j in jobs] == expected, "missing or reordered jobs")
    require(
        all(
            j["route"] == 2
            and not j["exit"]
            and not j["cancel"]
            and not j["timeout"]
            and not j["signal"]
            and not j["stdoutTruncated"]
            for j in jobs
        ),
        "failed or clipped job",
    )
    return head, jobs


def load(folder, name, expected):
    head, jobs = records(folder, name, expected)
    return (head["image"], head["fingerprint"], head["uid"]), [j["out"] for j in jobs]


def timings(row, mode, ident, count):
    require(
        row["hash"] == ident
        and row["mode"] == mode
        and len(row["start"]) == 3
        and len(row["times"]) == count,
        "inconsistent binary or sample count",
    )
    for u, s, awake, wall in row["start"] + row["times"]:
        require(u >= 0 and s >= 0 and u + s > 0 and wall >= awake > 0, "invalid sample")
    return [(u + s, awake, wall) for u, s, awake, wall in row["times"]]


def signals(traps):
    return [traps.get(k, 0) for k in ("56", "80")]


def medians(rows):
    return [round(median(col) / 1000, 3) for col in zip(*rows, strict=True)]


def compare(rows, count):
    require(
        len(rows) == count
        and all(
            len(p) == 2 and all(len(a) == 3 and min(a) > 0 and a[2] >= a[1] for a in p)
            for p in rows
        ),
        "bad paired sample",
    )
    a, b = zip(*rows, strict=True)
    deltas = [[x - y for x, y in zip(l, r, strict=True)] for l, r in rows]
    print(
        "control",
        medians(a),
        "subject",
        medians(b),
        "median paired saving",
        medians(deltas),
    )
    print("wins", [sum(d[k] > 0 for d in deltas) for k in range(3)])
    if count > 16:
        for i in range(0, len(rows), 16):
            print("block", i // 16 + 1, medians(deltas[i : i + 16]))


def engine_hash(folder, name):
    apk, engine = (folder / f"{name}.sha").read_text().splitlines()
    require(len(apk) == len(engine) == 64 and apk != engine, "invalid hashes")
    return engine


def library(folder, env):
    lines = (folder / "missing.txt").read_text().splitlines()
    head, job = [json.loads(s[len(PREFIX) :]) for s in lines if s.startswith(PREFIX)]
    require(
        (head["image"], head["fingerprint"], head["uid"]) == env
        and lines[-2:]
        == ["INSTRUMENTATION_RESULT: failures=1", "INSTRUMENTATION_CODE: 0"]
        and job["case"] == "stack.stdlib"
        and job["exit"] == 1
        and job["error"] == job["cleanup"] == job["timeout"] == job["signal"] == 0
        and all(
            f"package {p} is not in std" in job["err"]
            for p in ("go/doc", "go/doc/comment")
        ),
        "unexpected pre-fix failure",
    )
    fixed, (ok, _, raw) = load(
        folder, "scan", ["go.std", "early.compile", "stack.stdlib"]
    )
    baseline, (again,) = load(folder, "fixedbase", ["go.std"])
    require(
        fixed == baseline
        and fixed[0] != env[0]
        and fixed[1] == env[1]
        and ok == again == "go std=ok",
        "inconsistent repaired image",
    )
    scan = json.loads(raw)["stdlib"]
    require(
        scan["packages"] >= 250 and len(scan["hash"]) == len(scan["tool"]) == 64,
        "incomplete package scan",
    )
    print("packages", scan["packages"], "listing", scan["hash"])
    compare(scan["pairs"], 12)


def check_guard(guard, cost):
    require(
        guard.startswith("guard=ok\nguard=ok\n")
        and json.loads(guard.splitlines()[-1])["exit"] == 0,
        "guard failure",
    )
    *raw, ok = cost.splitlines()
    require(ok == "guard=ok" and len(raw) == 24, "incomplete cost probe")
    for op in (80, 56, 79):
        samples = [(a, b, a - b) for nr, a, b in map(json.loads, raw) if nr == op]
        require(len(samples) == 8, "wrong pair count")
        print("CPU ns", op, [median(col) for col in zip(*samples, strict=True)])


def paired(ident, prep, groups):
    (control, old), (subject, new) = json.loads(prep)["prepare"]
    require(
        control != subject == ident
        and signals(old)[0] >= 1024
        and signals(old)[1] >= 1024
        and max(signals(new)) < 32,
        "unconfirmed paired routes",
    )
    print("paired signals", signals(old), signals(new))
    blocks = [json.loads(g)[str(i % 2)] for i, g in enumerate(groups)]
    require(all(len(b) == 16 for b in blocks), "incomplete block")
    return [p for block in blocks for p in block]


def check_stress(stress):
    require(
        stress.splitlines()
        == ["links rename errors reuse signals=8 reads=2048 fifo=ok"] * 3,
        "stress failure",
    )


def report(folder):
    env, (setup,) = load(folder, "setup", ["stack.setup"])
    ident = json.loads(setup)["hash"]
    engines = {}
    print("milliseconds, CPU / awake / elapsed")
    sets = {}
    for name in FILES:
        phone, (_, read, trace, link) = load(
            folder, name, ["early.compile", "stack.read", "stack.trace", "stack.link"]
        )
        require(phone == env, "different Android workspace")
        trace = json.loads(trace)
        require(trace["hash"] == ident and trace["tasks"] > 1, "bad trace")
        engine = engine_hash(folder, name)
        arm = name[:-1]
        require(engines.setdefault(arm, engine) == engine, "engine changed")
        counts = signals(trace["traps"])
        require(
            min(counts) >= 1024 if arm == "old" else max(counts) < 32,
            "unexpected reader route",
        )
        print(
            name,
            "openat and fstat signals",
            counts,
            "mask entries",
            trace["entries"]["135"],
        )
        for mode, raw, count in (("read", read, 24), ("link", link, 7)):
            values = timings(json.loads(raw), mode, ident, count)
            sets.setdefault((arm, mode), []).extend(values)
            print(name, mode, medians(values))
    require(engines["old"] != engines["new"], "same engine")
    for name in ("control", "pairs", "missing", "scan", "fixedbase"):
        arm = "old" if name == "fixedbase" else "new"
        require(engine_hash(folder, name) == engines[arm], "wrong engine")
    for key, rows in sets.items():
        print(key, medians(rows))
    phone, (_, guard, cost) = load(
        folder, "control", ["early.compile", "stack.guard", "stack.cost"]
    )
    require(phone == env, "different guard workspace")
    check_guard(guard, cost)
    phone, (_, prep, *groups) = load(
        folder, "pairs", ["early.compile", "stack.prepare"] + ["stack.0", "stack.1"] * 2
    )
    require(phone == env, "different paired workspace")
    compare(paired(ident, prep, groups), 64)
    phone, (stress,) = load(folder, "stress", ["stack.stress"])
    require(phone == env, "different stress workspace")
    check_stress(stress)
    library(folder, env)


def soak(folder):
    expected = (folder / "expected.sha").read_text().splitlines()
    require(
        len(expected) == 2 and all(len(bytes.fromhex(h)) == 32 for h in expected),
        "missing APK or engine identity",
    )
    for name in ("initial", "1", "2", "3", "4"):
        require(
            (folder / f"{name}.sha").read_text().splitlines() == expected,
            "installed APK or engine changed",
        )
    identity = None
    workers, readers, links = set(), [], []
    for name in ("1", "2", "3", "4"):
        head, jobs = records(
            folder,
            name,
            [
                "stack.setup",
                "early.compile",
                "stack.prepare",
                "stack.0",
                "stack.stress",
                "stack.guard",
                "stack.cost",
                "go.std",
                "node",
                "stack.1",
                "stack.link",
            ],
        )
        setup, _, prep, first, stress, guard, cost, std, node, second, link = [
            job["out"] for job in jobs
        ]
        warmup = json.loads(setup)
        ident = warmup["hash"]
        require(
            warmup["mode"] == "setup" and len(warmup["start"]) == 3, "missing warmup"
        )
        key = (head["image"], head["fingerprint"], head["uid"], ident)
        if identity is None:
            identity = key
        require(head["suite"] == "stack.soak" and key == identity, "mixed trial")
        pids = {j["pid"] for j in jobs}
        require(len(pids) == 1 and not workers.intersection(pids), "unexpected worker")
        workers.update(pids)
        print(head["model"], "round", name, "worker", jobs[0]["pid"])
        check_guard(guard, cost)
        check_stress(stress)
        require(
            std == "go std=ok"
            and node == "node=26.15.1 addon+package=42 child=42 link=ok localhost=ok",
            "failed package check",
        )
        pairs = paired(ident, prep, [first, second])
        readers.extend(pairs)
        link_times = timings(json.loads(link), "link", ident, 7)
        links.extend(link_times)
        print("relink medians", medians(link_times))
        compare(pairs, 32)
    print("four rounds, milliseconds, CPU / awake / elapsed")
    print("relinks", len(links), medians(links))
    compare(readers, 128)
    # Nearest rank, including any time the device spent asleep.
    rank = (95 * len(readers) + 99) // 100
    print(
        "elapsed p95, control and subject",
        [sorted(pair[i][2] for pair in readers)[rank - 1] / 1000 for i in (0, 1)],
    )


if __name__ == "__main__":
    if sys.argv[1] == "--soak":
        soak(Path(sys.argv[2]))
    else:
        report(Path(sys.argv[1]))

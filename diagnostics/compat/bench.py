"""Paired phone workload comparison. Run scheduler sampling in a separate pass."""

import hashlib
import itertools
import json
import os
import random
import resource
import statistics
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path


def sample_process(pid):
    # /proc may be restricted by Android. Missing observations are never zero time.
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        cpu = int(fields[36])  # field 39, tail starts with field 3
    except (OSError, ValueError, IndexError):
        cpu = None
    try:
        queued = int(Path(f"/proc/{pid}/schedstat").read_text().split()[1])
    except (OSError, ValueError, IndexError):
        queued = None
    return cpu, queued


def run(cmd, mode, trace=False):
    env = dict(os.environ, HB_PATH_MODE=mode, LC_ALL="C", GIT_OPTIONAL_LOCKS="0")
    cpus = []
    queued = []
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    awake = time.monotonic_ns()
    with sp.Popen(cmd, stdout=sp.PIPE, env=env) as child:
        if trace:
            while child.poll() is None:
                cpu, delay = sample_process(child.pid)
                if cpu is not None:
                    cpus.append(cpu)
                if delay is not None:
                    queued.append(delay)
                time.sleep(0.002)
        output = child.communicate()[0]
        if child.returncode:
            raise RuntimeError((cmd, child.returncode))
    active = time.monotonic_ns() - awake
    wall = time.clock_gettime_ns(time.CLOCK_BOOTTIME) - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    row = {
        "mode": mode,
        "sha256": hashlib.sha256(output).hexdigest(),
        "voluntary": after.ru_nvcsw - before.ru_nvcsw,
        "involuntary": after.ru_nivcsw - before.ru_nivcsw,
    }
    if trace:
        row.update(
            samples=len(cpus),
            cpus=sorted(set(cpus)),
            observedChanges=sum(a != b for a, b in itertools.pairwise(cpus))
            if cpus
            else None,
            lastRunQueueNs=max(queued, default=None),
        )
    else:
        row.update(
            wallUs=wall // 1000,
            awakeUs=active // 1000,
            cpuUs=round(
                (after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime)
                * 1e6
            ),
        )
    return row


def summarize(rows, key, seed):
    pairs = []
    for pair in rows:
        values = {r["mode"]: r[key] for r in pair}
        if len(values) != 2 or len({r["sha256"] for r in pair}) != 1:
            raise ValueError("unmatched workload pair")
        pairs.append((values["general"], values["normal"]))
    rng = random.Random(seed)

    def ratio(seq):
        a, b = zip(*seq)
        return statistics.median(a) / statistics.median(b)

    ratios = sorted(ratio(rng.choices(pairs, k=len(pairs))) for _ in range(4000))
    return {
        "general": statistics.median(p[0] for p in pairs),
        "normal": statistics.median(p[1] for p in pairs),
        "ratio": ratio(pairs),
        "ci95": [ratios[100], ratios[3899]],
    }


def main(rounds, seed):
    if rounds < 5:
        raise ValueError("at least five paired rounds")
    rng = random.Random(seed)
    with tempfile.TemporaryDirectory(dir="/work") as d:
        os.chdir(d)
        try:
            sp.run(["git", "init", "-q"], check=True)
            for i in range(512):
                p = Path(f"src/group{i % 64}/file{i}.js")
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"module.exports={i}\n")
            sp.run(["git", "add", "src"], check=True)
            Path("src/group0/file0.js").write_text("module.exports=512\n")
            cases = {
                "git.diff": ["git", "diff", "--name-only"],
                "rg.search": ["rg", "-j", "2", "-l", "^module.exports=512$", "src"],
                "node.load": [
                    "node",
                    "-e",
                    "let n=0;for(let i=0;i<512;i++)n+=require('./src/group'+i%64+'/file'+i+'.js');console.log(n)",
                ],
            }
            outputs = {
                "git.diff": b"src/group0/file0.js\n",
                "rg.search": b"src/group0/file0.js\n",
                "node.load": b"131328\n",
            }
            for name, cmd in cases.items():
                reference = hashlib.sha256(outputs[name]).hexdigest()
                rows = []
                for i in range(rounds + 2):
                    order = ["general", "normal"]
                    rng.shuffle(order)
                    pair = [run(cmd, m, i == rounds + 1) for m in order]
                    if any(row["sha256"] != reference for row in pair):
                        raise ValueError(f"{name} produced incorrect output")
                    if 0 < i <= rounds:
                        rows.append(pair)
                summary = {
                    key: summarize(rows, key, seed)
                    for key in ["wallUs", "awakeUs", "cpuUs"]
                }
                print(
                    json.dumps(
                        {
                            "workload": name,
                            "seed": seed,
                            "pairs": rows,
                            "schedule": pair,
                            "summary": summary,
                        }
                    ),
                    flush=True,
                )
        finally:
            os.chdir("/work")


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))

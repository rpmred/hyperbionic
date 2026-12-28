"""Run inside the private guest. No changes to the workload binary."""

import hashlib
import json
import os
import resource
import subprocess as sp
import sys
import time
from pathlib import Path

root = Path("/work/stack")
root.mkdir(exist_ok=True)
os.chdir(root)
os.environ.update(CGO_ENABLED="0", GOCACHE="/work/profile-go", GOMAXPROCS="2")
expected = "go=1.27.5 reads=1024 child=42"
build = ["go", "build", "-p", "2", "-o", "reader", "pure.go"]
reader = ["./reader"]


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest():
    return hashlib.sha256(Path("reader").read_bytes()).hexdigest()


def test():
    check(sp.check_output(reader, text=True).strip() == expected, "reader failed")


def timed(argv):
    u = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    awake = time.monotonic_ns()
    result = sp.check_output(argv, text=True)
    elapsed = time.monotonic_ns() - awake
    wall = time.clock_gettime_ns(time.CLOCK_BOOTTIME) - start
    v = resource.getrusage(resource.RUSAGE_CHILDREN)
    if argv == reader:
        check(result.strip() == expected, "reader output")
    return [
        round(1e6 * (v.ru_utime - u.ru_utime)),
        round(1e6 * (v.ru_stime - u.ru_stime)),
        elapsed // 1000,
        wall // 1000,
    ]


def run(mode):
    if mode == "setup":
        Path("pure.go").write_bytes(Path("/work/tests/pure.go").read_bytes())
        sp.run(build, check=True)
    ident = digest()
    row = {"mode": mode, "hash": ident}
    if mode == "trace":
        lines = sp.check_output(["/tmp/calls", *reader], text=True).splitlines()
        check(lines[0] == expected, "bad reader")
        trace = json.loads(lines[-1])
        check(trace["exit"] == 0 and trace["tasks"] > 1, "bad trace")
        row.update(
            tasks=trace["tasks"], traps=trace["sigsys"], entries=trace["entries"]
        )
    else:
        row["start"] = [timed(reader) for _ in range(3)]
        if mode == "read":
            row["times"] = [timed(reader) for _ in range(24)]
        if mode == "link":
            row["times"] = []
            for _ in range(7):
                Path("reader").unlink()
                row["times"].append(timed(build))
                check(digest() == ident, "link changed binary")
            test()
    return row


print(json.dumps(run(sys.argv[1]), separators=(",", ":")))

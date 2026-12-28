"""Sample startup mappings, then compare bounded WILLNEED hints on the same command."""

import json
import os
import resource
import subprocess as sp
import sys
import time
from pathlib import Path

PAGE = os.sysconf("SC_PAGE_SIZE")
BUDGET = 1024 * 1024
NODE = "/work/projects/node-source/node-v26.15.1/out/Release/node"
COMMAND = [NODE, "-e", "const w=require('webpack'); if(!w.version)process.exit(1)"]


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, PAGE


def sample(pid, key):
    """Only present bits for mappings of the exact open file. No frame numbers."""
    offsets = set()
    with open(f"/proc/{pid}/pagemap", "rb", buffering=0) as table:
        for line in Path(f"/proc/{pid}/maps").read_text().splitlines():
            region, _, off, dev, ino, *_ = line.split()
            if (
                int(ino) != key[1]
                or os.makedev(*(int(x, 16) for x in dev.split(":"))) != key[0]
            ):
                continue
            start, end = [int(x, 16) for x in region.split("-")]
            n = (end - start) // PAGE
            bits = os.pread(table.fileno(), n * 8, start // PAGE * 8)
            if len(bits) != n * 8:
                raise ValueError("short pagemap")
            offsets.update(
                int(off, 16) + i * PAGE for i in range(n) if bits[8 * i + 7] & 128
            )
    return offsets


def ranges(offsets, size):
    runs = []
    for off in sorted(offsets):
        if off < 0 or off % PAGE or off >= size:
            raise ValueError(off)
        if runs and off == sum(runs[-1]):
            runs[-1][1] += PAGE
        else:
            runs.append([off, PAGE])
    # Favor long contiguous runs. Cap both bytes and number of kernel calls.
    remaining = BUDGET
    for start, length in sorted(runs, key=lambda x: -x[1])[:16]:
        if not remaining:
            return
        amount = min(length, remaining, size - start)
        yield start, amount
        remaining -= amount


def usage():
    return resource.getrusage(resource.RUSAGE_CHILDREN)


def run(command, key, hints=None, learn=False):
    before = usage()
    present = set()
    start = time.monotonic_ns()
    if hints:
        with open(command[0], "rb") as f:
            if identity(os.fstat(f.fileno())) != key:
                raise ValueError("stale profile")
            for off, length in hints:
                os.posix_fadvise(f.fileno(), off, length, os.POSIX_FADV_WILLNEED)
    with sp.Popen(command) as child:
        if learn:
            time.sleep(0.055)
            present = sample(child.pid, key)
        if child.wait():
            raise ValueError("child failed")
    elapsed = time.monotonic_ns() - start
    after = usage()
    if identity(os.stat(command[0])) != key:
        raise ValueError("executable changed")
    print(
        json.dumps(
            {
                "sample": len(present),
                "advised": bool(hints),
                "ns": elapsed,
                "minor": after.ru_minflt - before.ru_minflt,
                "major": after.ru_majflt - before.ru_majflt,
            }
        ),
        flush=True,
    )
    return present


def main():
    command = sys.argv[1:] or COMMAND
    os.chdir("/work/projects/monaco")
    key = identity(os.stat(command[0]))
    common = run(command, key, learn=True) & run(command, key, learn=True)
    hints = list(ranges(common, key[2]))
    if not hints:
        raise ValueError("no repeatable pages")
    print(
        json.dumps({"page": PAGE, "overlap": len(common), "hints": hints}), flush=True
    )
    for use in (False, True, True, False) * 4:
        run(command, key, hints if use else None)


if __name__ == "__main__":
    main()

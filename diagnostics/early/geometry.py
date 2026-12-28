"""Measure build-host memory use for the same ELF geometry checks."""

import json
import mmap
import resource
import sys
import time
from pathlib import Path

from elf import geometry


def measure(directory, method):
    names = json.loads((directory / "layout.json").read_bytes())["programs"]
    start = time.process_time_ns()
    for name in names:
        path = directory / "linux" / name
        if method == "copy":
            geometry(path.read_bytes(), name)
        elif method == "map":
            with (
                path.open("rb") as f,
                mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data,
            ):
                geometry(data, name)
        else:
            raise ValueError(method)
    print(
        sys.platform,
        method,
        len(names),
        time.process_time_ns() - start,
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )


if __name__ == "__main__":
    measure(Path(sys.argv[1]), sys.argv[2])

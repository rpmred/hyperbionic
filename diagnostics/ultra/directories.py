"""Hold file count fixed. Vary directory count, parallelism and ignore processing."""

import json
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path


def sample(count):
    base = Path(f"tree{count:03}")
    for i in range(256):
        path = base / f"d{i % count:03}" / f"f{i:03}"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("answer\n" if not i else "other\n")
    for threads in ("1", "2"):
        for mode in [[], ["--no-ignore"]]:
            cmd = ["rg", "--threads", threads, *mode, "-l", "^answer$", str(base)]
            output = sp.check_output(["./calls", *cmd], text=True)
            match, last = output.splitlines()
            assert match == str(base / "d000/f000")
            trace = json.loads(last)
            assert trace["exit"] == 0
            print(
                json.dumps(
                    {
                        "directories": count,
                        "threads": int(threads),
                        "flags": mode,
                        "trace": trace,
                    }
                )
            )


with tempfile.TemporaryDirectory(dir="/work") as folder:
    os.chdir(folder)
    try:
        sp.run(
            ["gcc", "-O2", "-x", "c", "-", "-o", "calls"],
            input=sys.argv[1],
            text=True,
            check=True,
        )
        for n in (1, 16, 256):
            sample(n)
    finally:
        os.chdir("/work")

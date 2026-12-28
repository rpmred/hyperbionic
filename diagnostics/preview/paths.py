"""Check stable results across concurrent directory renames and symlink changes."""

import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor


with tempfile.TemporaryDirectory(dir="/work") as d:
    root = Path(d)
    program = root / "statx"
    sp.run(
        ["gcc", "-O2", "-x", "c", "-", "-o", str(program)],
        input=sys.argv[1],
        text=True,
        check=True,
    )
    assert sp.check_output([program], text=True) == "statx=ok\n"
    for i, name in enumerate(("left", "right")):
        path = root / name / "src/sub/file"
        path.parent.mkdir(parents=True)
        path.write_text("A" if not i else "BBBB")
    link = root / "current"
    link.symlink_to("left")
    file = link / "src/sub/file"
    workers = 4
    rounds = 100
    step = threading.Barrier(workers + 1, timeout=30)

    def reader():
        for i in range(rounds):
            step.wait()
            # Either version is valid while the writer switches the link.
            for _ in range(8):
                assert file.stat().st_size in (1, 4)
                assert file.read_text() in ("A", "BBBB")
            step.wait()
            # Once the switch is visible no stale directory is allowed.
            expected = "A" if i % 2 else "BBBB"
            assert file.stat().st_size == len(expected)
            assert file.read_text() == expected
            step.wait()

    with ThreadPoolExecutor(workers) as pool:
        tasks = [pool.submit(reader) for _ in range(workers)]
        for i in range(rounds):
            tmp = root / "next"
            tmp.symlink_to("left" if i % 2 else "right")
            step.wait()
            tmp.replace(link)
            step.wait()
            step.wait()
        for task in tasks:
            task.result()
    print(json.dumps({"statx": "ok", "readers": workers, "switches": rounds}))

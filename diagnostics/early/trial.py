"""Package an isolated test lab using the two files from the Pixel workload.
Run from the repo root with PYTHONPATH=tools and the argument directory
containing node and dependencies.tar.gz. This never updates the working lab.
"""

import gzip
import json
import shutil
import sys
import tarfile
from pathlib import Path

import build
from inputs import ROOT, digest

APP = "dev.hyperbionic.earlytrial"
HERE = Path(__file__).parent
NODE = "/work/projects/node-source/node-v26.15.1/out/Release/node"
MONACO = "/work/projects/monaco"


def package(source):
    if (
        digest(source / "node")
        != "5d3771437eada9a26009423fa81132b679d5d85caf8127f96cc2e3fe7ca0dd79"
    ):
        raise ValueError("unexpected Pixel build")
    if (
        digest(source / "dependencies.tar.gz")
        != "d3e0b225932a8520df5c6da90d74725fc1e2e2e6484f1359c447dd362425fb02"
    ):
        raise ValueError("unexpected project")
    trial = build.OUT / "earlytrial"
    assets = trial / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    lib = trial / "lib"
    if not lib.exists():
        lib.symlink_to(build.OUT / "lib")
    manifest = json.loads((build.ASSETS / "manifest.json").read_bytes())
    original = ROOT / "results/node-pixel-20261227/monaco.sh"
    image = assets / "rootfs.tar.gz"
    # Add a tar prefix without changing the order of the original launch set.
    with gzip.GzipFile(image, "wb", compresslevel=1, mtime=0) as out:
        for path, dest, mode in [
            (source / "node", NODE, 0o755),
            (source / "dependencies.tar.gz", MONACO + "/dependencies.tar.gz", 0o644),
            (original, MONACO + "/monaco.sh", 0o644),
            (HERE / "calls.c", "/work/calls.c", 0o644),
            (HERE / "statx.c", "/work/statx.c", 0o644),
        ]:
            info = tarfile.TarInfo(dest[1:])
            info.size = path.stat().st_size
            info.mode = mode
            manifest["size"] += info.size
            out.write(info.tobuf())
            with path.open("rb") as f:
                shutil.copyfileobj(f, out, 1024 * 1024)
            out.write(bytes(-info.size % 512))
        with gzip.open(build.ASSETS / image.name) as f:
            shutil.copyfileobj(f, out, 1024 * 1024)
    manifest["image"] = digest(image)

    def job(name, script, match):
        manifest["jobs"][name] = {
            "abi": "linux",
            "route": 2,
            "argv": ["/bin/sh", "-ec", script],
            "env": manifest["jobs"]["linux.setup"]["env"],
            "timeout": 600000,
            "match": match,
        }

    job(
        "early.compile",
        "for p in calls statx; do gcc -O2 -Wall -Wextra -Werror /work/$p.c -o /tmp/$p; done",
        "",
    )
    job("early.statx", "/tmp/statx", "statx=ok")
    job(
        "early.control",
        f"""/tmp/calls {NODE} -e 'for(let i=0;i<16;i++)require("fs").fstatSync(1)'""",
        r'\{"exit":0,.*',
    )
    job("early.build", f"sh {MONACO}/monaco.sh", "webpack=ok")
    job(
        "early.trace",
        f"cd {MONACO}; exec /tmp/calls {NODE} --max-old-space-size=2304 build.cjs {NODE}",
        r'webpack=ok\n\{"exit":0,.*',
    )
    job(
        "early.routes",
        f"cd {MONACO}; gcc -O2 -Wall -Wextra -Werror -x c - -o /tmp/cost <<'EOF'\n"
        + (HERE / "cost.c").read_text()
        + "EOF\n/tmp/calls /tmp/cost control",
        r'\{"exit":0,.*',
    )
    job("early.cost", f"cd {MONACO}; exec /tmp/cost", r"(?s)[0-9 \n]+")
    manifest["suites"]["cost"] = ["early.routes", "early.cost"]
    manifest["suites"]["early"] = [
        "early." + x for x in ["compile", "statx", "control", "build", "trace"]
    ]
    (assets / "manifest.json").write_text(json.dumps(manifest))
    build.package(trial, app=APP)


if __name__ == "__main__":
    package(Path(sys.argv[1]))

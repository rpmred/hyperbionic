"""Regenerate the isolated trial with one specified Android arm64 engine."""

import json
import shutil
import sys
from pathlib import Path

import build
from inputs import digest

here = Path(__file__).parent
trial = build.ASSETS
target = build.OUT / "stack/fixed"
SOAK = [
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
]


def package(engine):
    manifest = json.loads((trial / "manifest.json").read_bytes())
    lib = target / "lib/arm64-v8a"
    lib.mkdir(parents=True, exist_ok=True)
    assets = target / "assets"
    assets.mkdir(exist_ok=True)
    image = assets / "rootfs.tar.gz"
    if not image.exists():
        image.symlink_to(trial / "rootfs.tar.gz")
    if digest(image) != manifest["image"]:
        raise ValueError("unexpected image")
    for name, value in manifest["libraries"].items():
        source = engine if name == "libtawcroot.so" else build.lib / name
        if name != "libtawcroot.so" and digest(source) != value:
            raise ValueError(name)
        shutil.copyfile(source, lib / name)
        manifest["libraries"][name] = digest(lib / name)
    jobs = manifest["jobs"]
    recorder = (here.parent / "early/calls.c").read_text()
    jobs["early.compile"] = {
        "abi": "linux",
        "env": jobs["linux.setup"]["env"],
        "route": 2,
        "timeout": 600000,
        "expect": "",
        "argv": [
            "/bin/sh",
            "-ec",
            "mkdir -p /work/stack\ngcc -O2 -Wall -Wextra -Werror -x c - -o /tmp/calls <<'END'\n"
            + recorder
            + "END\n",
        ],
    }
    manifest["suites"]["stack.scan"] = ["go.std", "early.compile", "stack.stdlib"]

    for mode in ["setup", "read", "link", "trace"]:
        jobs["stack." + mode] = dict(
            jobs["early.compile"],
            argv=[
                "/opt/python/bin/python3",
                "-I",
                "-c",
                (here / "bench.py").read_text(),
                mode,
            ],
            match=r'\{"mode":"' + mode + '",.*\\}',
        )
    for name in ["prepare", "0", "1", "stdlib"]:
        jobs["stack." + name] = dict(
            jobs["early.compile"],
            argv=[
                "/opt/python/bin/python3",
                "-I",
                "-c",
                (here / "pairs.py").read_text(),
                name,
            ],
            match=r'\{"' + name + '":.*\\}',
        )
    manifest["suites"]["stack.pairs"] = ["early.compile", "stack.prepare"] + [
        "stack.0",
        "stack.1",
    ] * 2
    stress = (
        "mkdir -p /work/stack; cd /work/stack\n"
        "cat >stress.go <<'END'\n" + (here / "stress.go").read_text() + "END\n"
        "CGO_ENABLED=0 GOCACHE=/work/profile-go go build -p 2 -o stress stress.go\n"
        "./stress && ./stress && ./stress"
    )
    jobs["stack.stress"] = dict(
        jobs["early.compile"],
        argv=["/bin/sh", "-ec", stress],
        match=r"(links rename errors reuse signals=8 reads=2048 fifo=ok\n?){3}",
    )
    script = "mkdir -p /work/stack; cd /work/stack\n"
    for filename in ["check.c", "leaf.S"]:
        script += f"cat >{filename} <<'END'\n" + (here / filename).read_text() + "END\n"
    script += "gcc -O2 -Wall -Wextra -Werror -static -pthread -Wl,-z,separate-code,-z,max-page-size=65536 check.c leaf.S -o check\n./check warm\n/tmp/calls ./check trace"
    jobs["stack.guard"] = dict(
        jobs["early.compile"],
        argv=["/bin/sh", "-ec", script],
        match=r'(?s)guard=ok\nguard=ok\n\{"exit":0,.*',
    )
    jobs["stack.cost"] = dict(
        jobs["early.compile"],
        argv=["/bin/sh", "-ec", "cd /work/stack; exec ./check"],
        match=r"(?s).*guard=ok",
    )
    manifest["suites"]["stack.control"] = ["early.compile", "stack.guard", "stack.cost"]
    manifest["suites"]["stack.test"] = [
        "early.compile",
        "stack.read",
        "stack.trace",
        "stack.link",
    ]
    manifest["suites"]["stack.soak"] = SOAK
    (assets / "manifest.json").write_text(json.dumps(manifest))
    build.package(target, app="dev.hyperbionic.stacktrial")


if __name__ == "__main__":
    package(Path(sys.argv[1]))

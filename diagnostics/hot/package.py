"""Add guest measurement jobs to the isolated early trial, retaining its exact image."""

import json
import re
from pathlib import Path

import build
from inputs import digest
from report import PROFILES, RESIDUAL, TIMED

HERE = Path(__file__).parent
APP = "dev.hyperbionic.earlytrial"
NODE = "/work/projects/node-source/node-v26.15.1/out/Release/node"


def package():
    source = build.OUT / "earlytrial/assets"
    target = build.OUT / "hot/apk"
    assets = target / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for link, original in [
        (target / "lib", build.OUT / "lib"),
        (assets / "rootfs.tar.gz", source / "rootfs.tar.gz"),
    ]:
        if not link.exists():
            link.symlink_to(original)
    m = json.loads((source / "manifest.json").read_bytes())
    if digest(assets / "rootfs.tar.gz") != m["image"] or any(
        digest(target / "lib/arm64-v8a" / k) != v for k, v in m["libraries"].items()
    ):
        raise ValueError("trial assets or engine changed")
    env = m["jobs"]["linux.setup"]["env"] + [f"HOT_NODE={NODE}"]

    def add(name, args, match):
        m["jobs"]["hot." + name] = {
            "abi": "linux",
            "route": 2,
            "env": env,
            "argv": args,
            "match": match,
            "timeout": 600000,
        }

    # Python -c has no __file__. Stage the HTTP helper beside the virtual
    # script path in the private trial generation for the forked Node server.
    script = '__file__ = "/work/hot/probe.py"\n' + (HERE / "probe.py").read_text()
    helper = (HERE / "http.cjs").read_text()
    stage = (
        "from pathlib import Path\n"
        "Path('/work/hot').mkdir(exist_ok=True)\n"
        f"Path('/work/hot/http.cjs').write_text({helper!r})\n"
    )
    for name in [
        "webpack",
        *RESIDUAL,
        *TIMED,
        *PROFILES,
        "http.trace",
        "http.full.trace",
    ]:
        code = stage + script if name.startswith("http.") else script
        add(
            name,
            ["/opt/python/bin/python3", "-I", "-c", code, name],
            r'\{"case":"' + re.escape(name) + r'",.*\}',
        )
    for suite, cases in [
        ("residual", RESIDUAL),
        ("timed", TIMED),
        ("reverse", TIMED[::-1]),
        ("profiles", PROFILES),
        ("scale", ["http.trace", "http.full.trace"]),
        ("server", ["http.1k", "http.64k", "http.trace"]),
    ]:
        setup = ["early.compile"] if any(c.endswith(".trace") for c in cases) else []
        m["suites"]["hot." + suite] = setup + ["hot." + c for c in cases]
    (assets / "manifest.json").write_text(json.dumps(m))
    build.package(target, app=APP)


if __name__ == "__main__":
    package()

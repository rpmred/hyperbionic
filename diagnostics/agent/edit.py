"""One reproducible edit inside a disposable Workbench build directory."""

import hashlib
import json
import os
import resource
import shutil
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path


def check(ok, error):
    if not ok:
        raise ValueError(error)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def measure(name, *cmd, expected=0):
    if sys.argv[1:] == ["trace"] and name in {
        "status",
        "search",
        "install",
        "incremental",
        "green",
        "noop",
    }:
        result = sp.check_output(
            [Path(os.environ["HB_BUILD"]) / "calls", *cmd], text=True
        )
        *output, last = result.splitlines()
        trace = json.loads(last)
        check(trace["exit"] == 0, name)
        print(json.dumps({"step": name, "trace": trace}), flush=True)
        return "\n".join(output) + ("\n" if output else "")
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    awake = time.monotonic_ns()
    run = sp.run(cmd, check=False, stdout=sp.PIPE, stderr=sp.STDOUT, text=True)
    active = time.monotonic_ns() - awake
    wall = time.clock_gettime_ns(time.CLOCK_BOOTTIME) - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    check(run.returncode == expected, f"{name}: {run.returncode} {run.stdout[-800:]}")
    print(
        json.dumps(
            {
                "step": name,
                "code": expected,
                "awake": active // 1000,
                "wall": wall // 1000,
                "user": round(1e6 * (after.ru_utime - before.ru_utime)),
                "system": round(1e6 * (after.ru_stime - before.ru_stime)),
                "minor": after.ru_minflt - before.ru_minflt,
                "major": after.ru_majflt - before.ru_majflt,
            }
        ),
        flush=True,
    )
    return run.stdout


def edit(source):
    archive = "typescript-5.9.3.tgz"
    check(
        digest(source / archive)
        == "10e108c9cf7d5f2879053dff18515fb405abf2ccef63eaaf017d9c571687a1d3",
        "compiler input",
    )
    for f in [
        archive,
        "package.json",
        "package-lock.json",
        "tsconfig.json",
        "version.ts",
        "version.test.cjs",
    ]:
        shutil.copyfile(source / f, f)
    shutil.copytree("/opt/node/lib/node_modules/npm", "cli", symlinks=True)
    Path(".gitignore").write_text("/dist/\n/node_modules/\n/*.tgz\n")
    sp.run(["git", "init", "-q"], check=True)
    sp.run(
        [
            "git",
            "add",
            "-f",
            "cli",
            ".gitignore",
            "tsconfig.json",
            "version.ts",
            "version.test.cjs",
            "package.json",
            "package-lock.json",
        ],
        check=True,
    )
    sp.run(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "Fixture",
        ],
        check=True,
    )
    tracked = len(sp.check_output(["git", "ls-files", "-z"]).split(b"\0")) - 1
    check(tracked >= 1000, "incomplete checkout")
    check(measure("status", "git", "status", "--porcelain") == "", "dirty checkout")
    hits = measure("search", "git", "grep", "--threads=2", "-n", "-F", "isStable")
    check(
        "version.ts:" in hits and "version.test.cjs:" in hits, "missing source or test"
    )
    measure(
        "install",
        "npm",
        "ci",
        "--offline",
        "--no-fund",
        "--no-audit",
        "--ignore-scripts",
    )
    tsc = ["node", "node_modules/typescript/bin/tsc", "--pretty", "false"]
    test = ["node", "--test", "--test-reporter=tap", "version.test.cjs"]
    measure("build", *tsc)
    before = digest("dist/version.js")
    failed = measure("red", *test, expected=1)
    check(
        "1.2.3-alpha.1" in failed
        and "ERR_ASSERTION" in failed
        and "# fail 1" in failed,
        "unexpected failure",
    )
    path = Path("version.ts")
    replacement = 'version.length > 0 && !version.split("+")[0].includes("-")'
    path.write_text(path.read_text().replace("version.length > 0", replacement))
    measure("incremental", *tsc)
    fixed = digest("dist/version.js")
    check(fixed != before, "stale build")
    passed = measure("green", *test)
    check("# pass 1" in passed and "# fail 0" in passed, "missing pass")
    measure("noop", *tsc)
    check(digest("dist/version.js") == fixed, "noop changed output")
    check(measure("diff", "git", "diff", "--check") == "", "diff errors")
    check(
        measure("changed", "git", "status", "--porcelain") == " M version.ts\n",
        "unexpected changes",
    )
    shutil.rmtree("dist")
    measure("rebuild", *tsc)
    check(digest("dist/version.js") == fixed, "clean rebuild differs")
    print(
        json.dumps(
            {
                "files": tracked,
                "original": before,
                "fixed": fixed,
                "matches": len(hits.splitlines()),
            }
        )
    )


if __name__ == "__main__":
    source = Path.cwd()
    check(sys.argv[1:] in ([], ["trace"]), "unexpected mode")
    if sys.argv[1:]:
        sp.run(
            [
                "gcc",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "calls.c",
                "-o",
                Path(os.environ["HB_BUILD"]) / "calls",
            ],
            check=True,
        )
    with tempfile.TemporaryDirectory(dir=os.environ["HB_BUILD"]) as work:
        os.chdir(work)
        try:
            edit(source)
        finally:
            os.chdir(source)

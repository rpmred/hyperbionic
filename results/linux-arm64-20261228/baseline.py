"""Run inside the extracted ARM64 APK filesystem, with the APK manifest as input."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def emit(**data):
    print(json.dumps(data), flush=True)


def measure(name, iteration):
    job = manifest["jobs"][name]
    assert job["abi"] == "linux" and job["route"] == 2
    env = dict(item.split("=", 1) for item in job["env"])
    start = time.monotonic_ns()
    run = subprocess.run(
        job["argv"],
        cwd="/",
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=job.get("timeout", 30000) / 1000,
    )
    ns = time.monotonic_ns() - start
    out = run.stdout.decode().strip()
    err = run.stderr.decode().strip()
    valid = run.returncode == 0 and out == job["expect"]
    emit(job=name, iteration=iteration, ns=ns, stdout=out, stderr=err,
         exit=run.returncode, valid=valid)
    if not valid:
        raise SystemExit(f"{name} failed at iteration {iteration}")
    return err


if __name__ == "__main__":
    manifest = json.loads(Path(sys.argv[1]).read_text())
    os.sched_setaffinity(0, {0, 1})
    cpus = sorted(os.sched_getaffinity(0))
    assert cpus == [0, 1] and os.uname().machine == "aarch64"
    emit(image=manifest["image"], kernel=os.uname().release, cpus=cpus,
         page_size=os.sysconf("SC_PAGE_SIZE"), arch=os.uname().machine)
    if sys.argv[2] == "projects":
        for i in range(2):
            for name in manifest["suites"]["projects"]:
                measure(name, i)
        for name in manifest["suites"]["saved"]:
            measure(name, 0)
        measure("linux.setup", 0)
        for name in ("linux.walk", "linux.tree", "linux.cpu"):
            for i in range(-1, 60):
                measure(name, i)
    elif sys.argv[2] == "source":
        for i in range(1, 201):
            metrics = json.loads(measure("project.node-source", i).splitlines()[-1])
            if metrics["phase"] == "linked":
                break
            if metrics["phase"] != "progress" or not metrics["steps"]:
                raise SystemExit("Build made no progress")
        else:
            raise SystemExit("Session limit reached")
        bundle = json.loads(measure("project.monaco", 1).splitlines()[-1])
        if bundle["sha256"] != metrics["sha256"] or bundle["modules"] <= 300:
            raise SystemExit("Webpack binary or module count mismatch")
    else:
        raise SystemExit("Expected projects or source")

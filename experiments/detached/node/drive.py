"""Run the pinned Node experiment inside the guest, including its link checks."""

import json
import os
import subprocess
import sys
from pathlib import Path

BUILD = Path(os.environ.get("HB_BUILD", "."))
LOG = Path("/work/projects/node-source/compile.log")


def measure(recipe, expected):
    with subprocess.Popen(
        ["sh", recipe], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    ) as child:
        last = None
        while True:
            try:
                out, err = child.communicate(timeout=10)
                break
            except subprocess.TimeoutExpired:
                if recipe != "build.sh" or not LOG.is_file():
                    continue
                with LOG.open("rb") as stream:
                    stream.seek(max(0, LOG.stat().st_size - 1024))
                    tail = stream.read().splitlines()
                if tail and tail[-1] != last:
                    last = tail[-1]
                    print(last.decode(errors="replace")[:240], flush=True)
    if child.returncode or out.strip() != expected:
        raise RuntimeError(f"{recipe} exited {child.returncode}: {err[-2000:]}")
    metrics = json.loads(err.splitlines()[-1])
    print(json.dumps(metrics), flush=True)
    return metrics


def compile_node():
    while True:
        stats = measure("build.sh", "stage=ok")
        if stats["phase"] == "linked":
            (BUILD / "linked.json").write_text(json.dumps(stats))
            return
        if stats["phase"] != "progress" or stats["steps"] <= 0:
            raise RuntimeError("Node build stalled")


def bundle():
    linked = json.loads((BUILD / "linked.json").read_text())
    result = measure("monaco.sh", "webpack=ok")
    if result["sha256"] != linked["sha256"] or result["modules"] <= 300:
        raise RuntimeError("unexpected binary or incomplete bundle")


if __name__ == "__main__":
    {"compile": compile_node, "bundle": bundle}[sys.argv[1]]()

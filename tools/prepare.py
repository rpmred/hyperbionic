"""Generate read-only load plans from the locked image without running guest code."""

import subprocess as sp
import sys
from pathlib import Path

from inputs import ROOT

# Limit the extra rodata per engine. No mutable project inputs.
ENTRIES = (
    "bin/sh",
    "usr/bin/gcc",
    "usr/bin/g++",
    "usr/bin/as",
    "usr/bin/ld",
    "usr/bin/make",
    "usr/bin/ninja",
    "usr/bin/git",
    "opt/node/bin/node",
    "opt/python/bin/python3",
    "opt/go/bin/go",
    "usr/libexec/gcc/aarch64-linux-gnu/14/cc1",
    "usr/libexec/gcc/aarch64-linux-gnu/14/cc1plus",
    "usr/libexec/gcc/aarch64-linux-gnu/14/collect2",
    "lib/ld-linux-aarch64.so.1",
)


def generate(tree, out, entries=ENTRIES):
    tree = tree.resolve(strict=True)
    files = [(tree / name).resolve(strict=True) for name in entries]
    if not files or not all(
        path.is_relative_to(tree) and path.is_file() for path in files
    ):
        raise ValueError("load plans require regular files inside the image")
    engine = ROOT / "vendor/tawcroot"
    out.mkdir(exist_ok=True, parents=True)
    emitter = out / "prepare"
    sp.run(
        [
            "cc",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-O2",
            "-I",
            engine / "include",
            ROOT / "tools/prepare.c",
            engine / "src/loader_elf.c",
            "-o",
            emitter,
        ],
        check=True,
    )
    header = sp.check_output([emitter, *files])
    (out / "prepared.h").write_bytes(header)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:] or ENTRIES)

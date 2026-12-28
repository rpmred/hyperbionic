"""Check the real ELF wrapper, the installed source tree and paired phone data."""

import contextlib
import importlib.util
import io
import shutil
import struct
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from image import TREE
from inputs import ROOT

DATA = ROOT / "results/stack-20261228"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / f"diagnostics/stack/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pairs = load("pairs")
report = load("report")


class StackCalls(unittest.TestCase):
    def test_installed_sources(self):
        go = TREE / "opt/go"
        for path in ["src/go/doc/doc.go", "src/go/doc/comment/doc.go"]:
            self.assertTrue((go / path).is_file(), path)
        for path in ["doc", "test"]:
            self.assertFalse((go / path).exists(), path)

    def test_real_wrapper(self):
        original = (TREE / "opt/go/bin/go").read_bytes()
        copy = pairs.control(original)
        self.assertNotEqual(original, copy)
        with self.assertRaises(ValueError):
            pairs.control(copy)
        with self.assertRaises(ValueError):
            pairs.control(original[:128])
        offset = struct.unpack_from("<Q", original, 40)[0]
        size, count = struct.unpack_from("<HH", original, 58)
        (section,) = [
            i
            for i in range(offset, offset + size * count, size)
            if original[i + 8] != copy[i + 8]
        ]
        copy[section + 8] |= 4
        self.assertEqual(copy, original)
        begin, length = struct.unpack_from("<QQ", original, section + 24)
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "wrapper"
            sp.run(
                [
                    "cc",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-std=c11",
                    "-DTAWC_STACK_CALLS",
                    "-I",
                    ROOT / "vendor/tawcroot/include",
                    ROOT / "tests/engine/stack_wrapper.c",
                    "-o",
                    exe,
                ],
                check=True,
            )
            sp.run([exe], input=original[begin : begin + length], check=True)

    def test_evidence(self):
        with contextlib.redirect_stdout(io.StringIO()):
            report.report(DATA)
            with self.assertRaisesRegex(ValueError, "paired sample"):
                report.compare([[[1, 2, 3], [1, 2, 3]]], 12)
            with tempfile.TemporaryDirectory() as work:
                tmp = Path(work)
                shutil.copytree(DATA, tmp, dirs_exist_ok=True)
                shutil.copyfile(tmp / "old1.sha", tmp / "scan.sha")
                with self.assertRaisesRegex(ValueError, "wrong engine"):
                    report.report(tmp)
                shutil.copyfile(DATA / "scan.sha", tmp / "scan.sha")
                text = (tmp / "pairs.txt").read_text()
                (tmp / "pairs.txt").write_text(
                    text.replace("2e07fcabc211db59", "0123456789abcdef")
                )
                with self.assertRaisesRegex(ValueError, "unconfirmed paired routes"):
                    report.report(tmp)

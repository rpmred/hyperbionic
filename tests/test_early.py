"""Archive resolution, executable preparation, and bounded startup hints."""

import importlib.util
import json
import subprocess as sp
import tarfile
import tempfile
import unittest
from pathlib import Path

import elf
import layout
import prepare
from build import OUT, TREE
from inputs import ROOT

EARLY = ROOT / "diagnostics/early"


class Archive(unittest.TestCase):
    def setUp(self):
        self.idx = {
            "bin": ["l", 0o777, "usr/bin"],
            "usr": ["d", 0o755],
            "usr/bin": ["d", 0o755],
            "usr/bin/sh": ["l", 0o777, "../bin/dash"],
            "usr/bin/dash": ["f", 0o755, 9],
            "shell": ["l", 0o777, "/bin/sh"],
            "cycle": ["l", 0o777, "cycle"],
        }

    def test_links_and_errors(self):
        for path in ("/shell", "/bin/sh", "/../usr//bin/./sh"):
            self.assertEqual(layout.resolve(self.idx, path), "usr/bin/dash")
        with self.assertRaises(NotADirectoryError):
            layout.resolve(self.idx, "/shell/")
        with self.assertRaises(NotADirectoryError):
            layout.resolve(self.idx, "/shell/..")
        for path in ("/cycle", "bin/sh", "/bin/\x00"):
            with self.assertRaises(ValueError):
                layout.resolve(self.idx, path)
        with self.assertRaises(FileNotFoundError):
            layout.resolve(self.idx, "/bin/new")
        self.idx["usr/bin/new"] = ["f", 0o755, 1]
        self.assertEqual(layout.resolve(self.idx, "/bin/new"), "usr/bin/new")

    def test_launch_order_and_modes(self):
        items = list(layout.order(reversed(list(self.idx.items())), ["usr/bin/dash"]))
        self.assertEqual([x[0] for x in items[:3]], ["usr", "usr/bin", "usr/bin/dash"])
        self.assertEqual(dict(items), self.idx)
        entry = tarfile.TarInfo("usr")
        entry.type = tarfile.DIRTYPE
        entry.mode = 0o40755
        self.assertEqual(layout.describe(entry), self.idx["usr"])
        entry.type = tarfile.LNKTYPE
        with self.assertRaises(ValueError):
            layout.describe(entry)

    def test_manifest_size_and_providers(self):
        snapshot = json.loads((OUT / "layout.json").read_bytes())
        manifest = json.loads((OUT / "assets/manifest.json").read_bytes())
        self.assertEqual(snapshot["image"], manifest["image"])
        self.assertEqual(snapshot["version"], 1)
        self.assertEqual(
            manifest["size"],
            sum(e[2] for e in snapshot["files"].values() if e[0] == "f"),
        )
        deps = snapshot["programs"]
        for path, obj in deps.items():
            self.assertEqual(layout.resolve(snapshot["files"], "/" + path), path)
            self.assertLessEqual(set(obj["needed"]), obj["providers"].keys())
            self.assertLessEqual(set(obj["providers"].values()), deps.keys())


class Preparation(unittest.TestCase):
    def test_differential(self):
        engine = ROOT / "vendor/tawcroot"
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            prepare.generate(TREE, out)
            self.assertEqual(
                (out / "prepared.h").read_bytes(),
                (OUT / "tawc/prepared.h").read_bytes(),
            )
            program = out / "plans"
            sp.run(
                [
                    "cc",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-O2",
                    "-std=c11",
                    "-I",
                    out,
                    "-I",
                    engine / "include",
                    EARLY / "plans.c",
                    EARLY / "loop.c",
                    engine / "src/loader_elf.c",
                    "-o",
                    program,
                ],
                check=True,
            )
            data = sp.check_output(
                [program, *(TREE / p for p in prepare.ENTRIES)], text=True
            )
            self.assertNotIn("miss", data)
            self.assertEqual(len(data.splitlines()), 4 * len(prepare.ENTRIES))

    def test_other_image_and_boundary(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            tree = out / "image"
            tree.mkdir()
            (tree / "program").write_bytes((TREE / "usr/bin/hello").read_bytes())
            (tree / "alias").symlink_to("program")
            prepare.generate(tree, out, ["alias"])
            self.assertEqual((out / "prepared.h").read_text().count("expected[]"), 1)
            (tree / "escape").symlink_to(TREE / "usr/bin/hello")
            for names in (["escape"], ["."], [], ["../prepared.h"]):
                with self.assertRaises(ValueError):
                    prepare.generate(tree, out, names)
            (tree / "empty").touch()
            with self.assertRaisesRegex(ValueError, "empty ELF"):
                elf.inspect(tree / "empty", "unused")

    def test_page_budget(self):
        spec = importlib.util.spec_from_file_location("pages", EARLY / "pages.py")
        pages = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pages)
        for size in (4096, 16384):
            pages.PAGE = size
            offsets = set(range(0, 2000 * size, 2 * size)) | set(
                range(3000 * size, 4000 * size, size)
            )
            self.assertEqual(
                list(pages.ranges(offsets, 4000 * size)), [(3000 * size, pages.BUDGET)]
            )
            self.assertEqual(list(pages.ranges([0, size], size + 1)), [(0, size + 1)])
            self.assertEqual(
                len(list(pages.ranges(range(0, 100 * size, size * 2), 100 * size))), 16
            )
            for off in (-size, 1, size):
                with self.assertRaises(ValueError):
                    list(pages.ranges([off], size))

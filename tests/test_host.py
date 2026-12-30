"""Static checks, negative fixture tests and evidence-scoring regressions."""

import copy
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

import json
import preload
from projects import projects
from build import catalog, route, lib, TREE, ndk
from elf import geometry, linux
from inputs import ROOT
from phone import report, parse, performance, compare, summary

READER = ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"


class Routing(unittest.TestCase):
    def setUp(self):
        self.jobs, self.suites = catalog()

    def test_inventory(self):
        expected_suites = (
            {"host", "guest", "projects", "smoke", "reopen", "saved"}
            if preload.PROFILE == "minimal"
            else {"host", "guest", "projects", "tools", "smoke", "reopen", "saved"}
        )
        self.assertTrue(expected_suites <= self.suites.keys())
        for suite, items in self.suites.items():
            self.assertTrue(
                items
                and set(items)
                <= set(self.jobs)
                | {"faults.storage", "faults.crash", "faults.recover"},
                suite,
            )
        self.assertEqual(route(self.jobs["direct.tree"]), 1)
        self.assertEqual(route(self.jobs["linux.tree"]), 2)
        self.assertEqual(route(self.jobs["baseline.tree"]), 0)
        expected_projects = (
            {"python.pool", "links.make"}
            if preload.PROFILE == "minimal"
            else {
                "node",
                "python.wheel",
                "python.pool",
                "go.std",
                "go.pure",
                "go.cgo",
                "sqlite.clean",
                "sqlite.incremental",
            }
        )
        self.assertTrue(expected_projects <= set(self.suites["projects"]))

    def test_reject_undeclared_artifacts(self):
        for changes in (
            dict(abi="x86"),
            dict(abi="linux"),
            dict(generated=True),
            dict(argv=["libtawcroot.so"]),
            dict(plugins=["absent.so"]),
            dict(argv=["../libnative.so"]),
            dict(requires_linux=True),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                route({**self.jobs["direct.plugin"], **changes})

    def test_reject_bad_linux_paths(self):
        for path in ("/usr/../bin/hello", "bin/hello", "/work/missing"):
            with self.assertRaises((ValueError, FileNotFoundError)):
                route(dict(abi="linux", argv=[path]))
        with self.assertRaises(ValueError):
            route(dict(abi="linux", argv=["/etc/example"], generated=True))


class ProjectInputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "sample"
        (self.project / "src").mkdir(parents=True)
        self.valid = dict(
            abi="linux", argv=["/bin/sh"], requires=["/bin/sh"], expect="ok"
        )

    def read(self, **changes):
        (self.project / "project.json").write_text(
            json.dumps({**self.valid, **changes})
        )
        return list(projects(self.root))

    def test_project_contract(self):
        self.assertEqual(self.read(), [("sample", self.project / "src", self.valid)])
        for changes in (
            dict(abi="arm64"),
            dict(argv=["/bin/other"]),
            dict(timeout=True),
            dict(timeout=0),
            dict(requires=["/bin/sh", "/../foreign"]),
            dict(requires=["/bin/sh", "//other"]),
            dict(argv=["/bin/sh", "@DATA@"]),
            dict(route=1),
            dict(expect=None),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.read(**changes)

    def test_no_external_source_links(self):
        (self.project / "src" / "link").symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "source"):
            self.read()


class Packaging(unittest.TestCase):
    def test_go_stdlib_packaging(self):
        go = TREE / "opt/go"
        if preload.PROFILE == "minimal":
            self.assertFalse(go.exists())
            return
        for path in ("src/go/doc/doc.go", "src/go/doc/comment/doc.go"):
            self.assertTrue((go / path).is_file(), path)
        for path in ("doc", "test"):
            self.assertFalse((go / path).exists(), path)

    def test_invalid_load_and_architecture(self):
        original = (lib / "libprobe.so").read_bytes()
        geometry(original, "probe")
        for broken in (
            original[:20],
            original[:18] + b"xx" + original[20:],
            original[:500],
        ):
            with self.assertRaises(ValueError):
                geometry(broken, "broken")

    def test_missing_and_newer_symbols(self):
        original = (TREE / "usr/bin/hello").read_bytes()
        for before, after in [
            (b"libc.so.6", b"lost.so.6"),
            (b"GLIBC_2.38", b"GLIBC_9.99"),
        ]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.assertIn(before, original)
                (root / "app").write_bytes(original.replace(before, after))
                deps = root / "usr/lib/aarch64-linux-gnu"
                deps.mkdir(parents=True)
                for name in ("libc.so.6", "ld-linux-aarch64.so.1"):
                    (deps / name).write_bytes(
                        (TREE / "usr/lib/aarch64-linux-gnu" / name).read_bytes()
                    )
                with self.assertRaisesRegex(ValueError, "unresolved lost|GLIBC_9.99"):
                    linux(root, ["/app"], READER)


class JobRecord(unittest.TestCase):
    def test_every_interruption(self):
        with tempfile.TemporaryDirectory() as temp:
            sources = [
                ROOT / "app/src/dev/hyperbionic/lab/Journal.java",
                ROOT / "tests/host/JournalTest.java",
            ]
            sp.run(["javac", "-Werror", "-d", temp, *sources], check=True)
            out = sp.run(
                ["java", "-cp", temp, "dev.hyperbionic.lab.JournalTest", temp],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
        self.assertEqual(out, "journal=ok\n")


class Evidence(unittest.TestCase):
    def setUp(self):
        self.head, self.rows = parse(
            (
                Path(__file__).resolve().parents[1]
                / "results/phone-20261226-141155Z/direct.txt"
            ).read_text()
        )

    def test_incomplete_or_mixed_directory(self):
        capture = Path(__file__).resolve().parents[1] / "results/phone-20261226-141155Z"
        info = json.loads((capture / "device.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "device.json").write_text(json.dumps(info))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(root)
            (root / "direct.txt").write_bytes((capture / "direct.txt").read_bytes())
            info["image"] = "0" * 64
            (root / "device.json").write_text(json.dumps(info))
            with self.assertRaisesRegex(ValueError, "provenance"):
                report(root)

    def test_boundaries(self):
        self.assertEqual(summary(range(1, 31)), (15.5, 29))
        self.assertEqual(compare((100, 100), (108, 108)), "TARGET")
        self.assertEqual(compare((100, 100), (109, 110)), "WITHIN CAP")
        self.assertEqual(compare((100, 100), (105, 110.001)), "FAIL")
        self.assertEqual(compare((100, 100), (111, 105)), "FAIL")

    def test_complete_pairs(self):
        result = performance(self.head, self.rows)
        self.assertEqual(set(result), {"walk", "tree", "cpu"})
        self.assertAlmostEqual(result["tree"]["overhead_pct"][0], 5.83, places=2)
        for incomplete in (self.rows[:-1], self.rows[1:], self.rows[::-1]):
            with self.assertRaises(ValueError):
                performance(self.head, incomplete)

    def test_never_score_invalid_output(self):
        for key, bad in (
            ("exit", 127),
            ("thermal", 3),
            ("out", "wrong"),
            ("route", 3),
            ("cancel", 1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                rows = copy.deepcopy(self.rows)
                rows[-1][key] = bad
                performance(self.head, rows)
        with self.assertRaises(ValueError):
            parse("INSTRUMENTATION_CODE: 0")

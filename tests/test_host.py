"""Static checks, negative fixture tests and evidence-scoring regressions."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from build import catalog, route, lib, TREE, ndk
from elf import geometry, linux
from phone import parse, performance, compare, summary

READER=ndk/"toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-readelf"


class Routing(unittest.TestCase):
    def setUp(self):
        self.jobs,self.suites=catalog()

    def test_inventory(self):
        self.assertTrue({"host","guest","projects","smoke","reopen","saved"}<=self.suites.keys())
        for suite,items in self.suites.items():
            self.assertTrue(items and set(items)<=set(self.jobs)|{"faults.storage","faults.crash","faults.recover"},suite)
        self.assertEqual(route(self.jobs["direct.tree"]),1)
        self.assertEqual(route(self.jobs["linux.tree"]),2)
        self.assertEqual(route(self.jobs["baseline.tree"]),0)
        self.assertTrue({"node","python.wheel","python.pool","go.pure","go.cgo","sqlite.clean",
                         "sqlite.incremental"}<=set(self.suites["projects"]))

    def test_reject_undeclared_artifacts(self):
        for changes in (dict(abi="x86"),dict(abi="linux"),dict(generated=True),
                        dict(argv=["libtawcroot.so"]),dict(plugins=["absent.so"]),
                        dict(argv=["../libnative.so"]),dict(requires_linux=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                route({**self.jobs["direct.plugin"],**changes})

    def test_reject_bad_linux_paths(self):
        for path in ("/usr/../bin/hello","bin/hello","/work/missing"):
            with self.assertRaises((ValueError,FileNotFoundError)):
                route(dict(abi="linux",argv=[path]))
        with self.assertRaises(ValueError):
            route(dict(abi="linux",argv=["/etc/example"],generated=True))


class Packaging(unittest.TestCase):
    def test_invalid_load_and_architecture(self):
        original=(lib/"libprobe.so").read_bytes()
        geometry(original,"probe")
        for broken in (original[:20],original[:18]+b"xx"+original[20:],original[:500]):
            with self.assertRaises(ValueError): geometry(broken,"broken")

    def test_missing_and_newer_symbols(self):
        original=(TREE/"usr/bin/hello").read_bytes()
        for before,after in [(b"libc.so.6",b"lost.so.6"),(b"GLIBC_2.38",b"GLIBC_9.99")]:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                self.assertIn(before,original)
                (root/"app").write_bytes(original.replace(before,after))
                deps=root/"usr/lib/aarch64-linux-gnu"
                deps.mkdir(parents=True)
                for name in ("libc.so.6","ld-linux-aarch64.so.1"):
                    (deps/name).write_bytes((TREE/"usr/lib/aarch64-linux-gnu"/name).read_bytes())
                with self.assertRaisesRegex(ValueError,"unresolved lost|GLIBC_9.99"):
                    linux(root,["/app"],READER)


class Evidence(unittest.TestCase):
    def setUp(self):
        self.head,self.rows=parse((Path(__file__).resolve().parents[1]/
            "results/phone-20261226-141155Z/direct.txt").read_text())

    def test_boundaries(self):
        self.assertEqual(summary(range(1,31)),(15.5,29))
        self.assertEqual(compare((100,100),(108,108)),"TARGET")
        self.assertEqual(compare((100,100),(109,110)),"WITHIN CAP")
        self.assertEqual(compare((100,100),(105,110.001)),"FAIL")
        self.assertEqual(compare((100,100),(111,105)),"FAIL")

    def test_complete_pairs(self):
        result=performance(self.head,self.rows)
        self.assertEqual(set(result),{"walk","tree","cpu"})
        self.assertAlmostEqual(result["tree"]["overhead_pct"][0],5.83,places=2)
        for incomplete in (self.rows[:-1],self.rows[1:],self.rows[::-1]):
            with self.assertRaises(ValueError): performance(self.head,incomplete)

    def test_never_score_invalid_output(self):
        for key,bad in (("exit",127),("thermal",3),("out","wrong"),("route",3),("cancel",1)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                rows=copy.deepcopy(self.rows)
                rows[-1][key]=bad
                performance(self.head,rows)
        with self.assertRaises(ValueError):parse("INSTRUMENTATION_CODE: 0")

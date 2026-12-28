"""Unified non-debuggable WorkService host unit and CLI tests."""

import hashlib
import json
import subprocess as sp
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

import preload
import work
from build import TREE
from inputs import ROOT


class PreloadedTools(unittest.TestCase):
    def test_preloaded_tools_inventory(self):
        manifest = json.loads((TREE / "usr/share/hyperbionic/tools.json").read_bytes())
        self.assertEqual(preload.describe(TREE), manifest)
        for cmd in ("bash", "git", "rg", "curl", "openssl", "sqlite3", "gcc", "node", "npm", "pnpm", "tsc", "python3", "pytest", "uv", "go", "rustc", "cargo"):
            self.assertIn(cmd, manifest["commands"], cmd)
        self.assertTrue((TREE / "etc/ssl/certs/ca-certificates.crt").is_file())
        self.assertEqual((TREE / "etc/nsswitch.conf").read_text(), "hosts: files dns\n")


class JavaWorkStore(unittest.TestCase):
    def test_canonical_log_segments_and_version_pruning(self):
        with tempfile.TemporaryDirectory() as temp:
            sources = [
                ROOT / "app/src/dev/hyperbionic/lab/CanonicalJson.java",
                ROOT / "app/src/dev/hyperbionic/lab/SegmentedLog.java",
                ROOT / "app/src/dev/hyperbionic/lab/ActionLog.java",
                ROOT / "app/src/dev/hyperbionic/lab/ProjectStore.java",
                ROOT / "tests/host/WorkStoreTest.java",
            ]
            sp.run(["javac", "--release", "11", "-Werror", "-d", temp, *sources], check=True)
            out = sp.run(
                ["java", "-cp", temp, "dev.hyperbionic.lab.WorkStoreTest", temp],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            self.assertEqual(out, "workstore=ok\n")
            # Cross-language check: Python's CRC32 verifier must accept Java-written ActionLog lines.
            events = (Path(temp) / "actjob/events").read_bytes()
            lines = events.splitlines()
            self.assertEqual(len(lines), 3)
            for pos, line in enumerate(lines):
                row = json.loads(line)
                checksum = row.pop("crc32")
                encoded = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
                self.assertEqual(row["position"], pos)
                self.assertEqual(zlib.crc32(encoded), checksum)


class WorkCli(unittest.TestCase):
    def test_archive_determinism_and_guards(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            src.mkdir()
            (src / "a.txt").write_text("hello")
            req = {"action": "import", "project": "demo"}
            first = work.archive(req, src)
            second = work.archive(req, src)
            self.assertEqual(first, second)
            with zipfile.ZipFile(Path(td) / "out.zip", "w"):
                pass
            (src / "badlink").symlink_to(td)
            with self.assertRaisesRegex(ValueError, "symlink"):
                work.archive(req, src)
        for bad in ("..", "-rf", "/tmp/x", "a;b", ""):
            with self.assertRaises(ValueError):
                work.identifier(bad)

    def test_parse_bundle(self):
        raw = (
            "Result: Bundle[{dnsPort=42311, foreground=true, "
            "image=0123456789abcdef, pid=9876, port=42312, running=true, "
            "token=deadbeef0123456789}]"
        )
        parsed = work.parse_bundle(raw)
        self.assertEqual(parsed["port"], 42312)
        self.assertEqual(parsed["dnsPort"], 42311)
        self.assertIs(parsed["foreground"], True)
        self.assertIs(parsed["running"], True)
        self.assertEqual(parsed["token"], "deadbeef0123456789")
        self.assertEqual(work.parse_bundle("Result: null"), {})

    def test_observe_retries_transport_and_stops_on_http_error(self):
        c = work.Client("10.0.0.230:34999", reconnect=5)
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 2:
                raise work.TransportError("adb dropped")
            return {"state": "done"}

        with patch("work.time.sleep"), patch("work.sp.run"):
            res = c.observe("job1", flaky)
        self.assertEqual(res, {"state": "done"})
        self.assertEqual(calls["n"], 2)

        def conflict():
            raise work.HttpError(409, "conflict")

        with self.assertRaises(work.HttpError):
            c.observe("job1", conflict)

    def test_no_debuggable_workbench_remains(self):
        self.assertFalse((ROOT / "experiments/workbench/AndroidManifest.xml").exists())
        self.assertFalse((ROOT / "experiments/workbench/controller.py").exists())
        manifest = (ROOT / "app/AndroidManifest.xml").read_text()
        self.assertIn('android:debuggable="false"', manifest)
        self.assertNotIn('android:debuggable="true"', manifest)

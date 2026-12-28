"""Developer workbench transfer and workspace tests using temporary directories."""

import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import work
from inputs import ROOT


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


controller = load(ROOT / "experiments/workbench/controller.py")
report = load(ROOT / "experiments/pong/report.py")


class Transfer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.job = self.root / "job"
        self.job.mkdir()
        self.request = {"project": "demo", "action": "import"}
        self.current = self.root / "spaces/demo/current"
        self.enterContext(patch.object(controller, "ROOT", self.root))

    def submit(self, data, digest=None):
        (self.job / "request.zip").write_bytes(data)
        (self.job / "sha").write_text(digest or hashlib.sha256(data).hexdigest())
        return controller.execute(self.job)

    def test_interrupted_or_invalid_import_keeps_previous_tree(self):
        file = self.source / "hello"
        file.write_text("before")
        data = work.archive(self.request, self.source)
        self.assertEqual(data, work.archive(self.request, self.source))
        self.assertEqual(self.submit(data), 0)
        file.write_text("after")
        update = work.archive(self.request, self.source)
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.submit(update, "0" * 64)
        with (
            patch.object(controller.shutil, "copyfileobj", side_effect=OSError("full")),
            self.assertRaisesRegex(OSError, "full"),
        ):
            self.submit(update)
        self.assertEqual((self.current / "src/hello").read_text(), "before")
        self.assertEqual(self.submit(update), 0)
        self.assertEqual((self.current / "src/hello").read_text(), "after")

    def test_unsafe_input(self):
        for bad in ["..", "-rf", "/tmp/file", "$(echo)", "x;y"]:
            with self.assertRaises(ValueError):
                work.identifier(bad)
        (self.source / "escape").symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "symlink"):
            work.archive(self.request, self.source)
        for bad in ("src/../../file", "/etc/passwd"):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as archive:
                archive.writestr("request.json", json.dumps(self.request))
                archive.writestr(bad, "payload")
            with self.assertRaisesRegex(ValueError, "unsafe path"):
                self.submit(data.getvalue())
        self.assertFalse(self.current.exists())

    def test_command_log_and_artifact(self):
        (self.source / "a").write_text("one")
        self.submit(work.archive(self.request, self.source))
        cmd = ["sh", "-ec", 'cat a > "$HB_BUILD/output"; head -c 1025 /dev/zero']
        with patch.object(controller, "LIMIT", 1024):
            self.assertEqual(
                self.submit(
                    work.archive({"project": "demo", "action": "run", "argv": cmd})
                ),
                0,
            )
        self.assertEqual((self.job / "log").stat().st_size, 1024)
        req = {"project": "demo", "action": "export", "file": "output"}
        self.assertEqual(self.submit(work.archive(req)), 0)
        self.assertEqual((self.job / "artifact").read_text(), "one")
        with self.assertRaisesRegex(ValueError, "invalid artifact"):
            self.submit(work.archive(dict(req, file="../current/src/a")))


class HttpResults(unittest.TestCase):
    def test_evidence(self):
        folder = ROOT / "results/xiaomi-node-codex-20261228"
        report.external(folder)
        final = (folder / "finalpong.txt").read_text().splitlines()
        self.assertEqual(json.loads(final[1])["state"], "done")
        report.parse([json.loads(r) for r in final[2:]])
        phone, linux = report.captures(folder)
        for runs in (phone, linux):
            bad = runs[0]
            bad[-1]["requests"] -= 1
            with self.assertRaises(AssertionError):
                report.parse(bad)
        meta = json.loads((folder / "device.json").read_text())
        for path, sha in meta["inputs"].items():
            self.assertEqual(
                hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), sha
            )
        digest = hashlib.sha256((folder / "unique.cjs").read_bytes()).hexdigest()
        self.assertIn(digest, (folder / "reopen.txt").read_text())
        self.assertEqual(
            digest,
            json.loads((folder / "export.txt").read_text().splitlines()[1])[
                "stdout"
            ].strip(),
        )

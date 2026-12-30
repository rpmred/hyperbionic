"""Preloaded tool inventory and historical Ultra workflow report checks."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import preload
from build import TREE
from inputs import ROOT

DATA = ROOT / "results/ultra-20261228"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / f"diagnostics/ultra/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Developer(unittest.TestCase):
    def test_inventory(self):
        manifest = json.loads((TREE / "usr/share/hyperbionic/tools.json").read_bytes())
        self.assertEqual(preload.describe(TREE), manifest)
        for cmd in ("rustc", "cargo", "uv", "pytest", "rg", "pnpm", "tsc", "curl", "openssl"):
            if preload.PROFILE == "minimal" and cmd in ("rustc", "cargo", "uv", "pytest", "pnpm", "tsc"):
                self.assertNotIn(cmd, manifest["commands"])
                self.assertFalse((TREE / "usr/bin" / cmd).exists())
                continue
            if preload.PROFILE == "compact" and cmd in ("cargo", "rustc"):
                self.assertNotIn(cmd, manifest["commands"])
                self.assertFalse((TREE / "usr/bin" / cmd).exists())
                continue
            self.assertIn(cmd, manifest["commands"])
        self.assertTrue((TREE / "etc/ssl/certs/ca-certificates.crt").is_file())
        if preload.PROFILE == "minimal":
            self.assertFalse((TREE / "opt/pnpm").exists())
        else:
            self.assertTrue((TREE / "opt/pnpm/bin/pnpm.cjs").is_file())

    def test_external_command(self):
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(preload, "COMMANDS", ("bad",)),
            patch.object(preload, "MINIMAL_COMMANDS", ("bad",)),
        ):
            tree = Path(work)
            (tree / "usr/bin").mkdir(parents=True)
            (tree / "usr/bin/bad").symlink_to(ROOT / "hb")
            with self.assertRaisesRegex(ValueError, "invalid tool"):
                preload.describe(tree)

    def test_dns_config_and_no_legacy_nss(self):
        self.assertEqual((TREE / "etc/nsswitch.conf").read_text(), "hosts: files dns\n")
        self.assertFalse((TREE / "usr/lib/aarch64-linux-gnu/libnss_hb.so.2").exists())
        self.assertNotIn("npmjs", (TREE / "etc/hosts").read_text())

    def test_phone_records(self):
        report = load("report")
        with contextlib.redirect_stdout(io.StringIO()):
            report.report(DATA)
        record = json.loads((DATA / "pass1.jsonl").read_text().splitlines()[0])
        self.assertEqual(record["workload"], "checkout")
        record["measurements"][4][-1] = 0
        with self.assertRaisesRegex(ValueError, "patch.reject"):
            report.validate("checkout", record)
        record["measurements"].pop()
        with self.assertRaisesRegex(ValueError, "missing steps"):
            report.validate("checkout", record)

    def test_shell_edits(self):
        report = load("agent_report")
        event = json.dumps(
            {
                "type": "item.completed",
                "item": {
                    "type": "command_execution",
                    "exit_code": 0,
                    "aggregated_output": "hi",
                },
            }
        )
        data = f"codex\n{event}\n{'0' * 64}  stable.cjs\nvalidated\n".encode()
        result = report.summarize(data, "a" * 64, 1000)
        self.assertEqual(
            result["events"], [{"kind": "shell", "exit": 0, "outputBytes": 2}]
        )
        with self.assertRaises(ValueError):
            report.summarize(data[:-5], "a" * 64, 1000)
        with self.assertRaises(ValueError):
            report.add_model(result, "")

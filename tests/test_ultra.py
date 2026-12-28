"""Developer command transport and on-image tool inventory."""

import base64
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import preload
import ultra
from build import TREE
from inputs import ROOT
from phone import PREFIX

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
        self.assertIn("rustc", manifest["commands"])
        self.assertIn("uv", manifest["commands"])
        self.assertIn("pytest", manifest["commands"])
        self.assertIn("rg", manifest["commands"])
        self.assertIn("pnpm", manifest["commands"])
        self.assertIn("tsc", manifest["commands"])
        self.assertTrue((TREE / "etc/ssl/certs/ca-certificates.crt").is_file())
        self.assertTrue((TREE / "opt/pnpm/bin/pnpm.cjs").is_file())

    def test_external_command(self):
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(preload, "COMMANDS", ("bad",)),
        ):
            tree = Path(work)
            (tree / "usr/bin").mkdir(parents=True)
            (tree / "usr/bin/bad").symlink_to(ROOT / "hb")
            with self.assertRaisesRegex(ValueError, "invalid tool"):
                preload.describe(tree)

    def test_arguments(self):
        args = ["printf", "%s", "a b", "$HOME", "';", "@DATA@", "", "é"]
        self.assertEqual(json.loads(base64.urlsafe_b64decode(ultra.encode(args))), args)
        for bad in ([], ["x"] * 61, ["a\0b"], ["x" * 48001]):
            with self.assertRaises(ValueError):
                ultra.encode(bad)

    def test_command_exit(self):
        result = {
            "case": "ultra.exec",
            "route": 2,
            "out": " hi\n",
            "err": "",
            "ok": False,
            "error": 0,
            "signal": 0,
            "cancel": 0,
            "timeout": 0,
            "cleanup": 0,
            "stdoutTruncated": 0,
            "stderrTruncated": 0,
            "exit": 7,
        }
        output = io.StringIO()
        text = PREFIX + '{"suite":"ultra.exec"}\n' + PREFIX + json.dumps(result)
        with (
            patch("ultra.sp.check_output", return_value=text),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(ultra.execute("device", ["false"]), 7)
        self.assertEqual(output.getvalue(), " hi\n")
        with (
            patch("ultra.sp.check_output", return_value="INSTRUMENTATION_FAILED"),
            self.assertRaises(RuntimeError),
        ):
            ultra.execute("device", ["true"])

    def test_resolver_and_policy(self):
        manifest = json.loads((TREE.parent / "assets/manifest.json").read_bytes())
        self.assertNotIn("ultra.exec", manifest["jobs"])
        self.assertFalse(
            any(
                "HB_RESOLVER=" in item
                for job in manifest["jobs"].values()
                for item in job["env"]
            )
        )
        self.assertEqual((TREE / "etc/nsswitch.conf").read_text(), "hosts: files hb\n")
        self.assertTrue((TREE / "usr/lib/aarch64-linux-gnu/libnss_hb.so.2").is_file())
        self.assertNotIn("npmjs", (TREE / "etc/hosts").read_text())

    def test_phone_records(self):
        report = load("report")
        with contextlib.redirect_stdout(io.StringIO()):
            report.report(DATA)
        self.assertEqual(
            (DATA / "final.sha").read_text().splitlines()[1], ultra.PREVIEW
        )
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

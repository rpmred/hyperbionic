"""Regressions for workload attribution and evidence validation."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from inputs import ROOT

DATA = ROOT / "results/hot-20261228"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / f"diagnostics/hot/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


probe = load("probe")
report = load("report")


class Hotspots(unittest.TestCase):
    def test_v8_self_samples(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "cpu.json"
            nodes = [
                {
                    "id": 1,
                    "callFrame": {
                        "url": "file:///node_modules/a/node_modules/@scope/b/build.js",
                        "functionName": "run",
                    },
                },
                {"id": 2, "callFrame": {"url": "", "functionName": "(idle)"}},
            ]
            data = {"nodes": nodes, "samples": [2, 1, 1], "timeDeltas": [10, 20, 30]}
            path.write_text(json.dumps(data))
            self.assertEqual(probe.v8(path)["self"], [("@scope/b", 2), ("(idle)", 1)])
            data["samples"].pop()
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                probe.v8(path)

    def test_go_costs(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "actions.json"
            task = {
                "Mode": "build",
                "Package": "example",
                "CmdUser": 1000000,
                "CmdSys": 250000,
            }
            path.write_text(json.dumps([task, task, {"Mode": "cached"}]))
            self.assertEqual(probe.tool_costs(path)["toolCPU"], {"build": 2.5})
            path.write_text(json.dumps([{"Failed": True}]))
            with self.assertRaises(ValueError):
                probe.tool_costs(path)

    def test_reject_incomplete_jobs(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            status = json.loads((DATA / "hot4a.json").read_bytes())
            raw = (DATA / "hot4a.jsonl").read_bytes()
            (folder / "hot4a.json").write_text(json.dumps(status))
            (folder / "hot4a.jsonl").write_bytes(raw[:-1])
            with self.assertRaisesRegex(ValueError, "partial log"):
                report.workbench(folder, "hot4a")
            (folder / "hot4a.jsonl").write_bytes(raw)
            status["cleanup"] = 1
            (folder / "hot4a.json").write_text(json.dumps(status))
            with self.assertRaisesRegex(ValueError, "failed job"):
                report.workbench(folder, "hot4a")

    def test_reject_mixed_samples_and_wrong_routes(self):
        _, _, rows = report.workbench(DATA, "hot4a")
        with self.assertRaises(ValueError):
            report.cases(rows, report.TIMED[::-1])
        rows[2]["served"] -= 1
        with self.assertRaises(ValueError):
            report.cases(rows, report.TIMED)
        _, _, control = report.workbench(DATA, "hot5")
        control[1]["sigsys"]["80"] = 16
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            report.routes(control)

    def test_incomplete_profile_and_unknown_workload(self):
        _, _, rows = report.workbench(DATA, "hot4d")
        rows[0]["ticks"] = 0
        with self.assertRaises(ValueError):
            report.cases(rows, report.PROFILES)
        with self.assertRaisesRegex(ValueError, "unknown workload"):
            probe.main("go.unknown")
        self.assertEqual(
            probe.CASES,
            set(
                report.PROFILES
                + report.TRACES
                + report.TIMED
                + report.RESIDUAL
                + ["webpack", "http.full.trace"]
            ),
        )

    def test_records(self):
        with contextlib.redirect_stdout(io.StringIO()):
            report.main(DATA)

    def test_edit_loop(self):
        data = ROOT / "results/agent-20261228"
        with (
            contextlib.redirect_stdout(io.StringIO()),
            tempfile.TemporaryDirectory() as work,
        ):
            folder = Path(work)
            for path in data.glob("edit*"):
                (folder / path.name).write_bytes(path.read_bytes())
            report.edits(folder)
            log = folder / "edit1.jsonl"
            text = log.read_text()
            self.assertIn('"code": 1,', text)
            log.write_text(text.replace('"code": 1,', '"code": 0,'))
            with self.assertRaisesRegex(ValueError, "bad edit timing"):
                report.edits(folder)
            log.write_text(text)
            log = folder / "edittrace.jsonl"
            log.write_bytes(log.read_bytes()[:-1])
            with self.assertRaisesRegex(ValueError, "partial log"):
                report.edits(folder)

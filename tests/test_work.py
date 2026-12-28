"""Developer workbench transfer and workspace tests using temporary directories."""

import hashlib
import importlib.util
import io
import json
import os
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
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
        with patch.object(controller, "CHUNK", 256):
            self.assertEqual(
                self.submit(
                    work.archive({"project": "demo", "action": "run", "argv": cmd})
                ),
                0,
            )
        info = json.loads((self.job / "progress").read_text())
        self.assertEqual((info["logStart"], info["logEnd"]), (256, 1025))
        self.assertFalse((self.job / "log.0").exists())
        self.assertEqual((self.job / "log.1024").stat().st_size, 1)
        req = {"project": "demo", "action": "export", "file": "output"}
        self.assertEqual(self.submit(work.archive(req)), 0)
        self.assertEqual((self.job / "artifact").read_text(), "one")
        with self.assertRaisesRegex(ValueError, "invalid artifact"):
            self.submit(work.archive(dict(req, file="../current/src/a")))

    def test_plan_fail_fast_and_silent_heartbeat(self):
        (self.source / "a").write_text("one")
        self.submit(work.archive(self.request, self.source))
        plan = [
            {"name": "one", "argv": ["sh", "-ec", "printf 'ok'"]},
            {
                "name": "two",
                "argv": ["sh", "-ec", "exec 1>&- 2>&-; sleep 0.15; exit 23"],
            },
            {"name": "three", "argv": ["touch", "should-not-run"]},
        ]
        snapshots = []
        original = controller.publish

        def observe(job, info):
            snapshots.append(info.copy())
            original(job, info)

        with (
            patch.object(controller, "HEARTBEAT", 0.025),
            patch.object(controller, "publish", observe),
        ):
            rc = self.submit(
                work.archive({"project": "demo", "action": "plan", "stages": plan})
            )
        self.assertEqual(rc, 23)
        self.assertFalse((self.current / "src/should-not-run").exists())
        events = [
            json.loads(line) for line in (self.job / "events").read_text().splitlines()
        ]
        self.assertEqual([e["exit"] for e in events], [0, 23])
        self.assertEqual(events[-1]["completed"], 1)
        self.assertGreater(
            len(
                {p["elapsedMs"] for p in snapshots if p["pid"] and p["stage"] == "two"}
            ),
            1,
        )
        self.assertEqual((self.job / "log.0").read_bytes(), b"ok")

    def test_recover_after_stage_commit_and_before_heartbeat(self):
        (self.source / "file").touch()
        self.submit(work.archive(self.request, self.source))
        data = work.archive(
            {
                "action": "plan",
                "project": "demo",
                "stages": [
                    {
                        "name": name,
                        "argv": ["sh", "-ec", f"echo {name} >> count; printf {name}"],
                    }
                    for name in ("compile", "link")
                ],
            }
        )
        original = controller.publish

        def crash(job, info):
            if info["completed"]:
                raise InterruptedError()
            original(job, info)

        with (
            patch.object(controller, "publish", crash),
            self.assertRaises(InterruptedError),
        ):
            self.submit(data)
        (self.job / "progress").write_bytes(bytes(258))
        self.assertEqual(controller.execute(self.job, 2), 0)
        self.assertEqual(controller.execute(self.job, 3), 0)
        self.assertEqual((self.current / "src/count").read_text(), "compile\nlink\n")
        self.assertEqual((self.job / "log.0").read_bytes(), b"compilelink")
        events = [json.loads(e) for e in (self.job / "events").read_text().splitlines()]
        self.assertEqual([e.get("exit") for e in events], [0, None, 0])
        self.assertTrue(events[1]["mayRepeatEffects"])
        self.assertEqual(events[1]["stage"], "link")
        with self.assertRaisesRegex(ValueError, "identity"):
            self.submit(
                work.archive({"action": "run", "project": "demo", "argv": ["echo"]})
            )

    def test_recover_unmodified_command_without_committed_result(self):
        (self.source / "file").touch()
        self.submit(work.archive(self.request, self.source))
        data = work.archive(
            {
                "action": "run",
                "project": "demo",
                "argv": ["sh", "-ec", "echo once >> count; printf abc"],
            }
        )
        original = controller.commit

        def crash(job, filename, content):
            if filename == "events":
                raise InterruptedError()
            original(job, filename, content)

        with (
            patch.object(controller, "commit", crash),
            self.assertRaises(InterruptedError),
        ):
            self.submit(data)
        self.assertEqual(controller.execute(self.job, 2), 0)
        self.assertEqual((self.current / "src/count").read_text(), "once\nonce\n")
        self.assertEqual((self.job / "log.0").read_bytes(), b"abcabc")
        self.assertEqual(
            json.loads((self.job / "progress").read_text())["completed"], 1
        )

    def test_killed_child_does_not_commit_a_failure(self):
        (self.source / "file").touch()
        self.submit(work.archive(self.request, self.source))
        data = work.archive(
            {
                "action": "run",
                "project": "demo",
                "argv": [
                    "sh",
                    "-ec",
                    "test -e marker || { touch marker; kill -9 $$; }",
                ],
            }
        )
        self.assertEqual(self.submit(data), 137)
        self.assertFalse((self.job / "events").exists())
        self.assertEqual(controller.execute(self.job, 2), 0)
        self.assertEqual(
            json.loads((self.job / "progress").read_text())["completed"], 1
        )

    def test_recovery_honors_cancel_failure_and_revision(self):
        (self.source / "file").touch()
        self.submit(work.archive(self.request, self.source))
        data = work.archive(
            {
                "action": "run",
                "project": "demo",
                "argv": ["sh", "-ec", "echo once >> count; exit 23"],
            }
        )
        (self.job / "cancel").touch()
        self.assertEqual(self.submit(data), 130)
        self.assertFalse((self.current / "src/count").exists())
        (self.job / "cancel").unlink()
        self.assertEqual(controller.execute(self.job, 2), 23)
        self.assertEqual(controller.execute(self.job, 3), 23)
        self.assertEqual((self.current / "src/count").read_text(), "once\n")
        (self.current / "revision").write_text("different")
        with self.assertRaisesRegex(ValueError, "revision"):
            controller.execute(self.job, 4)

    @unittest.skipUnless(
        all(shutil.which(x) for x in ("node", "gcc", "sha256sum")),
        "requires Node, GCC and SHA-256",
    )
    def test_controller_death_during_encrypted_traffic(self):
        # Functional fault test only. Android scheduling is tested on the phone.
        self.submit(work.archive(self.request, ROOT / "experiments/pong"))
        plan = json.loads((ROOT / "experiments/detached/recovery.json").read_text())
        data = work.archive({"action": "plan", "project": "demo", "stages": plan})
        (self.job / "request.zip").write_bytes(data)
        (self.job / "sha").write_text(hashlib.sha256(data).hexdigest())
        script = """
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import controller
controller.ROOT = Path(sys.argv[2])
sys.exit(controller.execute(controller.ROOT / 'job', int(sys.argv[3])))
"""
        command = [
            sys.executable,
            "-I",
            "-c",
            script,
            str(ROOT / "experiments/workbench"),
            str(self.root),
        ]
        log = self.job / "log.0"
        with sp.Popen(command + ["1"], start_new_session=True) as worker:
            try:
                deadline = time.monotonic() + 30
                while not (log.exists() and b'"validationMs"' in log.read_bytes()):
                    self.assertIsNone(
                        worker.poll(), log.read_bytes() if log.exists() else None
                    )
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.02)
            finally:
                if worker.poll() is None:
                    os.killpg(worker.pid, signal.SIGKILL)
        self.assertEqual(worker.returncode, -signal.SIGKILL)
        sp.run(command + ["2"], check=True, timeout=90)
        events = [json.loads(e) for e in (self.job / "events").read_text().splitlines()]
        self.assertEqual(
            [(e["stage"], e["attempt"], e.get("exit")) for e in events],
            [
                ("compile", 1, 0),
                ("traffic", 2, None),
                ("traffic", 2, 0),
                ("verify", 2, 0),
            ],
        )
        lines = log.read_text().splitlines()
        self.assertEqual(lines.count("built"), 1)
        self.assertEqual(lines[1], lines[-1])
        self.assertEqual(json.loads(lines[-2])["requests"], 12899)
        self.assertEqual(sum('"validationMs"' in line for line in lines), 2)

    def test_invalid_last_stage_prevents_first_stage(self):
        (self.source / "a").touch()
        self.submit(work.archive(self.request, self.source))
        plan = [
            {"name": "first", "argv": ["touch", "marker"]},
            {"name": "second", "argv": []},
        ]
        with self.assertRaises(ValueError):
            self.submit(
                work.archive({"project": "demo", "action": "plan", "stages": plan})
            )
        self.assertFalse((self.current / "src/marker").exists())


class Observer(unittest.TestCase):
    def test_wait_reconnects_without_resubmitting(self):
        client = work.Client("device")
        failure = sp.CalledProcessError(1, "adb")
        with (
            patch.object(
                client,
                "status",
                side_effect=[{"state": "running"}, failure, {"state": "done"}],
            ) as read,
            patch.object(client, "submit") as submit,
            patch.object(work.time, "sleep"),
        ):
            self.assertEqual(client.wait("same"), {"state": "done"})
            self.assertEqual(
                [call.args for call in read.call_args_list], [("same",)] * 3
            )
            submit.assert_not_called()

    def test_reboot_torn_heartbeat_preserves_claim(self):
        client = work.Client("device")
        with tempfile.TemporaryDirectory() as root:
            client.cache = Path(root)
            for data in (bytes(258), b'{"stage":', b"[]", b""):
                raw = (
                    b'{"id":"prior","state":"running","workerPid":42}\n' + data + b"\n"
                )
                with (
                    patch.object(client, "shell", return_value=raw),
                    patch.object(client, "worker", return_value="interrupted"),
                ):
                    state = client.status("prior")
                self.assertEqual(state["state"], "interrupted")
                self.assertIn("progressError", state)
                self.assertNotIn("progress", state)

    def test_status_distinguishes_unreachable_device_from_missing_job(self):
        c = work.Client("test", session="fresh")
        self.assertNotEqual(c.cache, work.Client("test").cache)
        self.assertNotEqual(c.cache, work.Client("other", session="fresh").cache)
        self.assertIn("files/s-fresh", c.prefix)
        for name in ("..", "bad;name", "a" * 33):
            with self.assertRaises(ValueError):
                work.Client("test", session=name)
        with tempfile.TemporaryDirectory() as root:
            c.cache = Path(root)
            raw = b'{"state":"done","stdout":"private","stderr":"private"}\n{"completed":3}\n'
            with patch.object(
                c,
                "shell",
                side_effect=[
                    raw,
                    sp.TimeoutExpired("adb", 1),
                    sp.CalledProcessError(44, "adb"),
                ],
            ):
                self.assertEqual(c.snapshot("ok")["state"], "done")
                stale = c.snapshot("ok")
                self.assertEqual(stale["state"], "disconnected")
                self.assertEqual(stale["lastKnown"]["state"], "done")
                self.assertGreater(stale["lastKnown"]["observedMs"], 0)
                self.assertEqual(stale["lastKnown"]["progress"]["completed"], 3)
                self.assertNotIn("private", json.dumps(stale))
                with self.assertRaises(sp.CalledProcessError):
                    c.snapshot("ok")

    def test_multiple_outages_and_timeout_do_not_replay_commands(self):
        c = work.Client("test")
        failure = sp.CalledProcessError(1, "adb")
        with (
            patch.object(
                c,
                "status",
                side_effect=[failure] * 8
                + [{"state": "running"}, failure, {"state": "done"}],
            ),
            patch.object(c, "submit") as submit,
            patch.object(work.time, "sleep") as pause,
        ):
            self.assertEqual(c.wait("job")["state"], "done")
            self.assertEqual(
                [x.args[0] for x in pause.call_args_list],
                [2, 4, 8, 16, 30, 30, 30, 30, 2, 2],
            )
            c.reconnect = 0
            with self.assertRaises(SystemExit):
                c.observe("job", lambda: (_ for _ in ()).throw(failure))
            submit.assert_not_called()

    def test_pending_recovery_is_not_terminal(self):
        c = work.Client("test")
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(
                c,
                "shell",
                side_effect=[b'{"state":"running"}\n{}\n'] * 2
                + [b'{"state":"done"}\n{}\n'],
            ),
            patch.object(c, "worker", side_effect=["pending", "recovering 23"]),
            patch.object(work.time, "sleep") as pause,
        ):
            c.cache = Path(root)
            self.assertEqual(c.wait("job")["state"], "done")
            self.assertEqual(pause.call_count, 2)

    def test_worker_loss_distinct_from_adb_loss(self):
        client = work.Client("device")
        with (
            patch.object(
                client, "shell", return_value=b'{"state":"running","workerPid":9}\n{}\n'
            ),
            patch.object(client, "worker", return_value="ready 10"),
        ):
            self.assertEqual(client.status("x")["state"], "interrupted")

    def test_resume_absolute_offset_and_rotation(self):
        client = work.Client("device")
        with tempfile.TemporaryDirectory() as root:
            job = Path(root) / "job"
            job.mkdir()
            for start, content in [(8, b"abcd"), (12, b"1234"), (16, b"XY")]:
                (job / f"log.{start}").write_bytes(content)

            def shell(script, timeout):
                return sp.check_output(["sh", "-ec", script], timeout=timeout, cwd=root)

            with patch.object(client, "shell", shell):
                self.assertEqual(client.log("job", 0), (8, b"abcd1234XY"))
                self.assertEqual(client.log("job", 11), (11, b"d1234XY"))
                self.assertEqual(client.log("job", 18), (18, b""))


class NodePlan(unittest.TestCase):
    def test_linux_build_and_bundle_same_binary(self):
        path = ROOT / "results/linux-arm64-20261228/source.jsonl"
        header, *builds, bundle = map(json.loads, path.read_text().splitlines())
        self.assertEqual(header["cpus"], [0, 1])
        self.assertEqual(header["arch"], "aarch64")
        self.assertTrue(all(b["valid"] and b["exit"] == 0 for b in [*builds, bundle]))
        self.assertEqual([b["iteration"] for b in builds], list(range(1, 16)))
        self.assertEqual(sum(b["ns"] for b in builds), 6098722390517)
        node = json.loads(builds[-1]["stderr"])
        stats = json.loads(bundle["stderr"])
        self.assertEqual(node["phase"], "linked")
        self.assertEqual(node["sha256"], stats["sha256"])
        self.assertEqual(
            (stats["modules"], stats["assets"], stats["warnings"]), (1195, 204, 0)
        )

    def test_build_continue_then_validate_bundle(self):
        driver = load(ROOT / "experiments/detached/node/drive.py")
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(driver, "BUILD", Path(tmp)),
        ):
            steps = [
                {"phase": "progress", "steps": 2},
                {"phase": "linked", "sha256": "linked"},
                {"modules": 301, "sha256": "linked"},
                {"modules": 301, "sha256": "different"},
                {"phase": "progress", "steps": 0},
            ]
            with patch.object(driver, "measure", side_effect=steps):
                driver.compile_node()
                driver.bundle()
                with self.assertRaisesRegex(RuntimeError, "unexpected binary"):
                    driver.bundle()
                with self.assertRaisesRegex(RuntimeError, "stalled"):
                    driver.compile_node()

    def test_plan_rejects_nonzero_exit(self):
        driver = load(ROOT / "experiments/detached/node/drive.py")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fail.sh"
            path.write_text("echo stage=ok; echo failed >&2; exit 23")
            with self.assertRaisesRegex(RuntimeError, "exited 23"):
                driver.measure(str(path), "stage=ok")


class DetachedResults(unittest.TestCase):
    def test_scheduler_reclaims_the_same_job(self):
        folder = ROOT / "results/recovery-20261228"
        before, after, seen = (
            json.loads((folder / f"{name}.json").read_text())
            for name in ("before", "after", "observed")
        )
        self.assertEqual(before["id"], after["id"])
        self.assertNotEqual(before["workerPid"], after["workerPid"])
        self.assertEqual(after["workerPid"], seen["workerPid"])
        self.assertNotEqual(before["progress"]["pid"], after["progress"]["pid"])
        self.assertEqual([x["attempt"] for x in (before, after, seen)], [1, 2, 2])
        for record in (before, after, seen):
            self.assertEqual(record["startedMs"], before["startedMs"])
            self.assertEqual(record["image"], before["image"])
            progress = record["progress"]
            self.assertEqual(progress["request"], before["progress"]["request"])
            self.assertEqual(progress["revision"], before["progress"]["revision"])
            self.assertEqual((progress["completed"], progress["stage"]), (1, "traffic"))
        self.assertGreater(seen["progress"]["logEnd"], after["progress"]["logEnd"])

    def test_disconnect_and_recovery(self):
        folder = ROOT / "results/detached-20261228"

        def read(name):
            return json.loads((folder / name).read_text())

        before, after, final = (
            read(p) for p in ("pre.json", "post.json", "final.json")
        )
        for key in ("workerPid", "startedMs", "id", "image"):
            self.assertEqual(len({record[key] for record in (before, after, final)}), 1)
        self.assertEqual(before["progress"]["stage"], "prepare")
        self.assertEqual(after["progress"]["stage"], "serve")
        self.assertGreater(
            after["progress"]["elapsedMs"] - before["progress"]["elapsedMs"], 60000
        )
        self.assertEqual(final["state"], "done")
        self.assertEqual(final["progress"]["completed"], 3)
        events = [
            json.loads(line)
            for line in (folder / "events.jsonl").read_text().splitlines()
        ]
        self.assertEqual([e["stage"] for e in events], ["prepare", "serve", "build"])
        self.assertEqual([e["exit"] for e in events], [0, 0, 0])
        data = (folder / "full.txt").read_bytes()
        checks = [
            line.split()[0] for line in (folder / "hashes.txt").read_text().splitlines()
        ]
        self.assertEqual([hashlib.sha256(data).hexdigest()] * 2, checks[:2])
        self.assertEqual(len(data), final["progress"]["logEnd"])
        self.assertEqual(json.loads(data.splitlines()[-2])["requests"], 72)
        self.assertEqual(data.splitlines()[-1].decode().split()[0], checks[2])
        self.assertEqual(read("cancelled.json")["state"], "cancelled")
        self.assertEqual(read("roll.json")["progress"]["logStart"], 262144)

    def test_long_job(self):
        folder = ROOT / "results/detached-20261228"
        status = json.loads((folder / "pixel.json").read_text())
        retried = json.loads((folder / "retried.json").read_text())
        for key in ("workerPid", "startedMs", "id", "image"):
            self.assertEqual(status[key], retried[key])
        self.assertEqual(status["state"], "done")
        self.assertGreater(status["ns"], 600 * 10**9)
        events = [
            json.loads(line)
            for line in (folder / "pixel-events.jsonl").read_text().splitlines()
        ]
        self.assertEqual([e["exit"] for e in events], [0, 0, 0])
        self.assertGreater(events[1]["elapsedMs"] - events[0]["elapsedMs"], 600000)
        data = (folder / "pixel-log.txt").read_bytes()
        self.assertEqual(len(data), status["progress"]["logEnd"])
        self.assertEqual(json.loads(data.splitlines()[-2])["requests"], 183)
        self.assertEqual(
            data.splitlines()[-1], (folder / "full.txt").read_bytes().splitlines()[-1]
        )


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

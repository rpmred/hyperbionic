"""Upgrade an idle image and exercise preview-specific CLI behavior."""

import json
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

import preload
import preview
import work
from build import TREE
from inputs import ROOT


class Preview(unittest.TestCase):
    def test_workspace_upgrade(self):
        src = ROOT / "app/src/dev/hyperbionic/lab"
        with tempfile.TemporaryDirectory() as temp:
            sp.run(
                [
                    "javac",
                    "--release",
                    "11",
                    "-Werror",
                    "-d",
                    temp,
                    src / "WorkspaceUpgrade.java",
                    src / "PackageUpgrade.java",
                    src / "CanonicalJson.java",
                    src / "Journal.java",
                    src / "ProjectDefaults.java",
                    ROOT / "tests/host/UpgradeTest.java",
                    ROOT / "tests/host/PackageUpgradeTest.java",
                ],
                check=True,
            )
            sp.run(
                ["java", "-ea", "-cp", temp, "dev.hyperbionic.lab.UpgradeTest", temp],
                check=True,
            )

            sp.run(
                ["java", "-ea", "-cp", temp, "dev.hyperbionic.lab.PackageUpgradeTest", temp],
                check=True,
            )

    def test_header_seed(self):
        if preload.PROFILE == "minimal":
            self.assertFalse((TREE / "usr/share/hyperbionic/node-gyp").exists())
            return
        (seed,) = (TREE / "usr/share/hyperbionic/node-gyp").iterdir()
        node = TREE / "opt/node"
        gyp = node / "lib/node_modules/npm/node_modules/node-gyp/package.json"
        self.assertRegex(seed.name, r"^\d+\.\d+\.\d+$")
        self.assertTrue(
            (seed / "include/node/node.h").samefile(node / "include/node/node.h")
        )
        self.assertEqual(
            int((seed / "installVersion").read_text()),
            json.loads(gyp.read_text())["installVersion"],
        )

    def test_install_requires_stopped_service(self):
        for state in ({"running": True}, {"error": "unavailable"}, {}):
            with (
                patch("sys.argv", ["work", "--serial", "test", "--preview", "install"]),
                patch.object(preview, "check_install"),
                patch.object(work.Client, "_content_call", return_value=state),
                patch(
                    "work.sp.check_output", return_value=f"package:{preview.PACKAGE}\n"
                ),
                patch("work.sp.check_call") as install,
                self.assertRaisesRegex(SystemExit, "Stop the preview"),
            ):
                work.main()
            install.assert_not_called()

    def test_wrong_version_and_debuggable_rejected(self):
        good = f"package: name='{preview.PACKAGE}' versionCode='{preview.CODE}' versionName='{preview.VERSION}'"
        for metadata in [
            good.replace(preview.VERSION, "old"),
            good + "\napplication-debuggable",
        ]:
            with (
                patch("preview.sp.check_output", return_value=metadata),
                self.assertRaises(ValueError),
            ):
                preview.check_metadata(preview.APK)

    def test_polling(self):
        client = work.Client("test", None, "", pkg=preview.PACKAGE)
        done = {"state": "done"}
        with (
            patch.object(
                client, "observe", side_effect=[{"state": "running"}] * 7 + [done]
            ),
            patch("work.time.sleep") as sleep,
        ):
            self.assertEqual(client.wait("job"), done)
            self.assertEqual(
                [x.args[0] for x in sleep.call_args_list],
                [0.1, 0.2, 0.4, 0.8, 1.6, 2, 2],
            )

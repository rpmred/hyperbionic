import subprocess as sp
import tempfile
import unittest
import xml.etree.ElementTree as ET

from inputs import ROOT


class AndroidLibrary(unittest.TestCase):
    def test_client_and_queue(self):
        src = ROOT / "app/src/dev/hyperbionic"
        with tempfile.TemporaryDirectory() as temp:
            sp.run(
                [
                    "javac",
                    "--release",
                    "11",
                    "-d",
                    temp,
                    *(
                        src / f"{name}.java"
                        for name in (
                            "Linux",
                            "JobArchive",
                            "Loopback",
                            "Terminal",
                            "lab/CanonicalJson",
                            "lab/JobPublication",
                        )
                    ),
                    ROOT / "tests/host/ClientTest.java",
                    ROOT / "diagnostics/sdk/PublicationCheck.java",
                ],
                check=True,
            )
            for cls in ("ClientTest", "lab.PublicationCheck"):
                sp.run(
                    ["java", "-ea", "-cp", temp, "dev.hyperbionic." + cls, temp],
                    check=True,
                    timeout=15,
                )

    def test_library_has_no_launcher_or_public_job_control(self):
        ns = "{http://schemas.android.com/apk/res/android}"
        manifest = ET.parse(ROOT / "sdk/android/AndroidManifest.xml")
        self.assertIsNone(manifest.find(".//intent-filter"))
        self.assertIsNone(manifest.find("instrumentation"))
        components = {
            component.get(ns + "name").split(".")[-1]: component
            for component in manifest.find("application")
        }
        for name in ("WorkService", "OpenUrlActivity", "WorkProvider"):
            self.assertEqual(components[name].get(ns + "exported"), "false")
        self.assertEqual(
            components["WorkProvider"].get(ns + "authorities"), "${applicationId}.work"
        )
        self.assertEqual(
            components["RecoveryService"].get(ns + "permission"),
            "android.permission.BIND_JOB_SERVICE",
        )

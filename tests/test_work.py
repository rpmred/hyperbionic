"""Unified non-debuggable WorkService host unit and CLI tests."""

import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import lzma
import os
import subprocess as sp
import tarfile
import tempfile
import threading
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
        for cmd in (
            "bash", "git", "rg", "curl", "openssl", "sqlite3", "gcc", "node", "npm",
            "pnpm", "tsc", "python3", "pytest", "uv", "go", "rustc", "cargo",
            "xdg-open", "hb-apt", "apt-get", "apt", "dpkg",
        ):
            if preload.PROFILE == "minimal" and cmd in (
                "gcc", "node", "npm", "pnpm", "tsc", "pytest", "uv", "go", "rustc", "cargo",
            ):
                self.assertNotIn(cmd, manifest["commands"])
                self.assertFalse((TREE / "usr/bin" / cmd).exists())
                continue
            if preload.PROFILE == "compact" and cmd in ("cargo", "rustc"):
                self.assertNotIn(cmd, manifest["commands"])
                self.assertFalse((TREE / "usr/bin" / cmd).exists())
                continue
            self.assertIn(cmd, manifest["commands"], cmd)
        self.assertTrue((TREE / "etc/ssl/certs/ca-certificates.crt").is_file())
        self.assertTrue((TREE / "usr/lib/python3/dist-packages").is_dir())
        self.assertEqual((TREE / "etc/nsswitch.conf").read_text(), "hosts: files dns\n")
        base_pkgs = json.loads((TREE / "var/lib/hyperbionic/base-packages.json").read_text())
        expected_base = ("libc6", "zlib1g", "libstdc++6") if preload.PROFILE == "minimal" else ("libc6", "libc6-dev", "zlib1g", "libstdc++6")
        for pkg in expected_base:
            self.assertIn(pkg, base_pkgs, pkg)
        if preload.PROFILE == "minimal":
            self.assertNotIn("libc6-dev", base_pkgs)


class JavaWorkStore(unittest.TestCase):
    def test_canonical_log_segments_and_version_pruning(self):
        with tempfile.TemporaryDirectory() as temp:
            sources = [
                ROOT / "app/src/dev/hyperbionic/lab/CanonicalJson.java",
                ROOT / "app/src/dev/hyperbionic/lab/SegmentedLog.java",
                ROOT / "app/src/dev/hyperbionic/lab/ActionLog.java",
                ROOT / "app/src/dev/hyperbionic/lab/ProjectStore.java",
                ROOT / "app/src/dev/hyperbionic/lab/UrlValidator.java",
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

    def test_start_stops_on_workspace_error_after_foreground_start(self):
        client = work.Client("phone")
        replies = [{"needsAmStart": True}, {"error": "package conflicts with new image"}]
        with patch.object(client, "_content_call", side_effect=replies) as call, \
                patch("work.sp.check_call"), patch("work.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "package conflicts"):
                client.start()
        self.assertEqual(call.call_count, 2)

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

    def test_resolve_serial_auto_detect(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ANDROID_SERIAL", None)
            self.assertEqual(work.resolve_serial("explicit-1"), "explicit-1")
            with patch("work.sp.check_output", return_value="List of devices attached\nABC123\tdevice\n\n"):
                self.assertEqual(work.resolve_serial(None), "ABC123")
            with (
                patch("work.sp.check_output", return_value="List of devices attached\n\n"),
                self.assertRaisesRegex(ValueError, "no ADB device"),
            ):
                work.resolve_serial(None)
            with (
                patch("work.sp.check_output", return_value="List of devices attached\nA\tdevice\nB\tdevice\n"),
                self.assertRaisesRegex(ValueError, "multiple ADB devices"),
            ):
                work.resolve_serial(None)
        with patch.dict(os.environ, {"ANDROID_SERIAL": "ENV999"}):
            self.assertEqual(work.resolve_serial(None), "ENV999")

    def test_no_debuggable_workbench_remains(self):
        self.assertFalse((ROOT / "experiments/workbench/AndroidManifest.xml").exists())
        self.assertFalse((ROOT / "experiments/workbench/controller.py").exists())
        manifest = (ROOT / "app/AndroidManifest.xml").read_text()
        self.assertIn('android:debuggable="false"', manifest)
        self.assertNotIn('android:debuggable="true"', manifest)


def _load_script_module(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _make_ar(members):
    out = bytearray(b"!<arch>\n")
    for name, data in members:
        hdr = f"{name:<16}{'0':<12}{'0':<6}{'0':<6}{'100644':<8}{len(data):<10}`\n".encode("ascii")
        out.extend(hdr)
        out.extend(data)
        if len(data) & 1:
            out.append(ord("\n"))
    return bytes(out)


class GuestBridgeTools(unittest.TestCase):
    def test_xdg_open_validation_and_forwarding(self):
        mod = _load_script_module("hb_xdg_open", ROOT / "linux/bin/xdg-open")
        for bad in ("file:///etc/passwd", "javascript:alert(1)", "intent://x", "http://a b"):
            with self.assertRaises(ValueError):
                mod.validate_url(bad)
        seen = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen["auth"] = self.headers.get("Authorization")
                n = int(self.headers.get("Content-Length", "0"))
                seen["body"] = json.loads(self.rfile.read(n).decode())
                resp = json.dumps({"seq": 1, "notificationPosted": True, "launchError": ""}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

            def log_message(self, *args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            env = {
                "HB_OPEN_URL_ENDPOINT": f"http://127.0.0.1:{srv.server_port}/v1/open-url",
                "HB_OPEN_URL_TOKEN": "scoped-token-abc",
            }
            with patch.dict(os.environ, env):
                rc = mod.main(["xdg-open", "http://127.0.0.1:9999/login?state=1"])
            self.assertEqual(rc, 0)
            self.assertEqual(seen["auth"], "Bearer scoped-token-abc")
            self.assertEqual(seen["body"]["url"], "http://127.0.0.1:9999/login?state=1")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_hb_apt_resolution_and_deb_extraction(self):
        mod = _load_script_module("hb_apt_mod", ROOT / "linux/bin/hb-apt")
        release = (
            "Suite: trixie\n"
            "SHA256:\n"
            " deadbeef1234 999 main/binary-arm64/Packages.xz\n"
        )
        self.assertEqual(
            mod.parse_release_sha256(release, "main/binary-arm64/Packages.xz"),
            "deadbeef1234",
        )
        pkg_text = (
            "Package: libfoo-dev\n"
            "Version: 1.2-1\n"
            "Depends: libc6 (>= 2.38), libfoo1 (= 1.2-1)\n"
            "Filename: pool/main/f/foo/libfoo-dev_1.2-1_arm64.deb\n"
            "Size: 123\n"
            "SHA256: aaaa\n"
            "Description: Foo headers\n\n"
            "Package: libfoo1\n"
            "Version: 1.2-1\n"
            "Depends: libc6 (>= 2.38)\n"
            "Filename: pool/main/f/foo/libfoo1_1.2-1_arm64.deb\n"
            "Size: 456\n"
            "SHA256: bbbb\n"
            "Description: Foo runtime\n"
        )
        pkgs, prov = mod.parse_packages(pkg_text, "https://deb.debian.org/debian")
        plan = mod.resolve_closure(
            ["libfoo-dev"],
            {"packages": pkgs, "provides": prov},
            {"libc6": {"version": "2.41", "source": "base"}},
        )
        self.assertEqual([r["package"] for r in plan], ["libfoo1", "libfoo-dev"])

        # Build a real .deb with regular file, usrmerge lib/, symlink, hardlink, and skipped doc.
        tar_buf = io.BytesIO()
        with tarfile.open(fileobj=tar_buf, mode="w") as tf:
            def add_file(name, data, mode=0o644):
                ti = tarfile.TarInfo(name)
                ti.size = len(data)
                ti.mode = mode
                tf.addfile(ti, io.BytesIO(data))

            add_file("./usr/include/foo.h", b"#define FOO 42\n")
            add_file("./lib/aarch64-linux-gnu/libfoo.so.1.0", b"ELFDATA", 0o755)
            add_file("./usr/lib/aarch64-linux-gnu/blas/libblas.so.3", b"BLAS", 0o644)
            add_file("./usr/lib/jvm/java-21-openjdk-arm64/bin/java", b"JVM", 0o755)
            sym = tarfile.TarInfo("./lib/aarch64-linux-gnu/libfoo.so.1")
            sym.type = tarfile.SYMTYPE
            sym.linkname = "libfoo.so.1.0"
            tf.addfile(sym)
            hl = tarfile.TarInfo("./usr/include/foo_copy.h")
            hl.type = tarfile.LNKTYPE
            hl.linkname = "./usr/include/foo.h"
            tf.addfile(hl)
            add_file("./usr/share/doc/foo/README", b"ignored doc\n")

        deb_bytes = _make_ar(
            [
                ("debian-binary", b"2.0\n"),
                ("data.tar.xz", lzma.compress(tar_buf.getvalue())),
            ]
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "rootfs"
            root.mkdir()
            deb_file = Path(td) / "libfoo-dev_1.2-1_arm64.deb"
            deb_file.write_bytes(deb_bytes)
            files = mod.extract_deb(deb_file, root=root)
            self.assertEqual((root / "usr/include/foo.h").read_text(), "#define FOO 42\n")
            # Hardlink converted to independent regular file (Android-safe).
            self.assertEqual((root / "usr/include/foo_copy.h").read_text(), "#define FOO 42\n")
            # usrmerge normalized lib/ -> usr/lib/.
            self.assertEqual((root / "usr/lib/aarch64-linux-gnu/libfoo.so.1.0").read_bytes(), b"ELFDATA")
            self.assertTrue((root / "usr/lib/aarch64-linux-gnu/libfoo.so.1").is_symlink())
            # Documentation skipped.
            self.assertFalse((root / "usr/share/doc/foo/README").exists())
            self.assertIn("/usr/include/foo.h", files)
            # Debian alternatives reconciled & recorded for PackageUpgrade.
            self.assertTrue((root / "usr/lib/aarch64-linux-gnu/libblas.so.3").is_symlink())
            self.assertEqual(os.readlink(root / "usr/lib/aarch64-linux-gnu/libblas.so.3"), "blas/libblas.so.3")
            self.assertIn("/usr/lib/aarch64-linux-gnu/libblas.so.3", files)
            self.assertTrue((root / "usr/bin/java").is_symlink())
            self.assertEqual(os.readlink(root / "usr/bin/java"), "../lib/jvm/java-21-openjdk-arm64/bin/java")
            self.assertIn("/usr/bin/java", files)
            # Lock file works cleanly.
            old_lock = mod.LOCK_FILE
            try:
                mod.LOCK_FILE = Path(td) / ".hb-apt.lock"
                with mod.apt_lock():
                    self.assertTrue(mod.LOCK_FILE.is_file())
            finally:
                mod.LOCK_FILE = old_lock
            # Clean removes cached .deb archives.
            cache_dir = Path(td) / "cache/archives"
            cache_dir.mkdir(parents=True)
            cached = cache_dir / "foo.deb"
            cached.write_bytes(b"deb")
            old_archives = mod.ARCHIVES_DIR
            try:
                mod.ARCHIVES_DIR = cache_dir
                self.assertEqual(mod.cmd_clean(), 0)
                self.assertFalse(cached.exists())
            finally:
                mod.ARCHIVES_DIR = old_archives

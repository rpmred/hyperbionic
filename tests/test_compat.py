"""Reject misleading comparisons, and exercise the real guest bridge client."""

import contextlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from inputs import ROOT


def load(path):
    loader = importlib.machinery.SourceFileLoader(path.stem, str(path))
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader)
    )
    loader.exec_module(module)
    return module


class Comparisons(unittest.TestCase):
    def test_paired_bootstrap(self):
        bench = load(ROOT / "diagnostics/compat/bench.py")
        pairs = [
            [
                {"mode": mode, "wallUs": value, "sha256": "same"}
                for mode, value in [("general", 200), ("normal", 100)]
            ]
            for _ in range(8)
        ]
        pairs[0].reverse()
        self.assertEqual(bench.summarize(pairs, "wallUs", 12)["ci95"], [2, 2])
        pairs[0][0]["sha256"] = "different"
        with self.assertRaises(ValueError):
            bench.summarize(pairs, "wallUs", 12)

    def test_replay_rejects_mismatch_and_inactive_control(self):
        paths = load(ROOT / "diagnostics/compat/paths.py")
        with (
            patch.object(
                paths, "replay", side_effect=[([b"yes"], None), ([b"no"], None)]
            ),
            self.assertRaises(AssertionError),
        ):
            paths.compare(1, 1)
        with (
            patch.object(
                paths, "replay", return_value=([b"yes"], {"handler": {"56": 2}})
            ),
            self.assertRaises(RuntimeError),
        ):
            paths.compare(1, 1, "tracer")


class Bridge(unittest.TestCase):
    def test_scoped_guest_requests(self):
        host = load(ROOT / "linux/bin/hb-host")
        calls = []

        class Reply(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append(
                    (self.path, self.headers["Authorization"], data["command"])
                )
                denied = data["command"] == "clipboard"
                self.send_response(403 if denied else 200)
                self.end_headers()
                self.wfile.write(
                    b"content" if data["command"] == "pick" else b'{"ok": true}'
                )

        with http.server.HTTPServer(("127.0.0.1", 0), Reply) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with (
                    tempfile.TemporaryDirectory() as d,
                    patch.dict(
                        os.environ,
                        {
                            "HB_OPEN_URL_ENDPOINT": f"http://127.0.0.1:{server.server_port}/v1/open-url",
                            "HB_OPEN_URL_TOKEN": "guest-test",
                            "http_proxy": "http://127.0.0.1:1",
                        },
                    ),
                ):
                    host.request("battery", {})
                    self.assertEqual(
                        calls[-1], ("/v1/host", "Bearer guest-test", "battery")
                    )
                    host.request("open", {"url": "https://example.com"})
                    self.assertEqual(calls[-1][0], "/v1/open-url")
                    with self.assertRaises(PermissionError):
                        host.request("clipboard", {})
                    dest = Path(d) / "picked"
                    with (
                        patch("sys.argv", ["hb-host", "pick", str(dest)]),
                        contextlib.redirect_stdout(io.StringIO()),
                        contextlib.redirect_stderr(io.StringIO()),
                    ):
                        self.assertEqual(host.main(), 0)
                        self.assertEqual(dest.read_bytes(), b"content")
                        dest.write_bytes(b"keep")
                        self.assertNotEqual(host.main(), 0)
                        self.assertEqual(dest.read_bytes(), b"keep")
                    os.environ["HB_OPEN_URL_ENDPOINT"] = (
                        "http://example.com:123/v1/open-url"
                    )
                    with self.assertRaises(RuntimeError):
                        host.request("capabilities", {})
            finally:
                server.shutdown()
                worker.join()

"""Run a real wl_shm client and server over a private Unix socket on Android."""

import hashlib
import http.client
import json
import os
import socket
import struct
import subprocess as sp
import sys
import tempfile
import urllib.parse

with tempfile.TemporaryDirectory(dir="/work") as d:
    for name, source in zip(["server", "client"], sys.argv[1:3], strict=True):
        sp.run(
            [
                "gcc",
                "-O2",
                "-Wall",
                "-Werror",
                "-x",
                "c",
                "-",
                "-o",
                name,
                "-lwayland-" + name,
            ],
            cwd=d,
            input=source,
            text=True,
            check=True,
        )
    with tempfile.TemporaryFile(dir=d) as output:
        server, client = socket.socketpair()
        with server, client:
            job = sp.Popen(
                [d + "/server", str(server.fileno())],
                pass_fds=(server.fileno(),),
                stdout=output,
            )
            server.close()
            try:
                sp.run(
                    [d + "/client", str(client.fileno())],
                    pass_fds=(client.fileno(),),
                    timeout=15,
                    check=True,
                )
                assert job.wait(timeout=10) == 0
            finally:
                if job.poll() is None:
                    job.kill()
                    job.wait()
        output.seek(0)
        frame = output.read()
    bars = [
        0xFFF8F6EA,
        0xFFFFC44C,
        0xFF55DBCE,
        0xFF4BB883,
        0xFFC475ED,
        0xFFEF5348,
        0xFF436BF1,
        0xFF171825,
    ]

    def band(colors):
        return b"".join(struct.pack("<I", c) * 64 for c in colors)

    assert (
        frame
        == struct.pack("<II", 512, 320) + band(bars) * 240 + band(reversed(bars)) * 80
    )
    result = {
        "bytes": len(frame) - 8,
        "sha256": hashlib.sha256(frame[8:]).hexdigest(),
        "released": True,
    }
    for action in sys.argv[3:]:
        assert action in ("present", "gpu-check")
        port = urllib.parse.urlsplit(os.environ["HB_OPEN_URL_ENDPOINT"]).port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(
            "POST",
            "/v1/" + action,
            frame,
            {"Authorization": "Bearer " + os.environ["HB_OPEN_URL_TOKEN"]},
        )
        response = conn.getresponse()
        result[action] = json.loads(response.read())
        assert response.status == 200, result
        conn.close()
    print(json.dumps(result))

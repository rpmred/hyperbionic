"""Send binary requests across a caller-provided ADB TCP forward."""

import hashlib
import http.client
import json
import sys

client = http.client.HTTPConnection("127.0.0.1", int(sys.argv[1]), timeout=45)
body = b"ping\x00pong\xff" * 100
frames = []
for _ in range(3):
    client.request("POST", "/ping", body)
    response = client.getresponse()
    frame = response.read()
    assert response.status == 200 and len(frame) == len(body) + 28
    assert response.getheader("Content-Type") == "application/octet-stream"
    assert frame[12:-16] != body and frame[12:-16] not in frames
    frames.append(frame[12:-16])
    print(
        json.dumps(
            {
                "status": response.status,
                "sent": len(body),
                "received": len(frame),
                "ciphertextSHA256": hashlib.sha256(frames[-1]).hexdigest(),
            }
        ),
        flush=True,
    )
client.close()

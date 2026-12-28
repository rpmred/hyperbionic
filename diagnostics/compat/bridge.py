"""Check the real guest token's authorization boundary without opening any UI."""

import http.client
import json
import os
import urllib.parse

port = urllib.parse.urlsplit(os.environ["HB_OPEN_URL_ENDPOINT"]).port
token = os.environ["HB_OPEN_URL_TOKEN"]


def check(method, path, payload, expected, credential=token):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(
            method, "/v1/" + path, payload, {"Authorization": "Bearer " + credential}
        )
        reply = conn.getresponse()
        data = json.loads(reply.read())
        assert reply.status == expected, (method, path, reply.status)
        return data
    finally:
        conn.close()


caps = check("POST", "host", '{"command":"capabilities"}', 200)
check("POST", "host", '{"command":"capabilities"}', 401, "invalid")
check("GET", "jobs", "", 401)
check("GET", "health", "", 401)
check("POST", "host", '{"command":"unknown"}', 400)
if not caps["pick"]:
    check("POST", "host", '{"command":"pick"}', 403)
if not caps["clipboard"]:
    check("POST", "host", '{"command":"clipboard"}', 403)
if not caps["present"]:
    check("POST", "present", b"", 403)
check("POST", "gpu-check", bytes(12), 400)
print(json.dumps({"capabilities": caps, "scopeChecked": True}))

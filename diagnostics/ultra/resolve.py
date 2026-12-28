"""Live guest checks for the Android name-service provider."""

import concurrent.futures
import json
import os
import socket
import subprocess as sp
from pathlib import Path

host = "registry.npmjs.org"
assert host not in Path("/etc/hosts").read_text()


def resolve(name):
    return {
        family
        for family, *rest in socket.getaddrinfo(name, 443, type=socket.SOCK_STREAM)
    }


for family, expected in [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]:
    addresses = socket.getaddrinfo("localhost", 443, family, socket.SOCK_STREAM)
    assert {addr[4][0] for addr in addresses} == {expected}, addresses
try:
    resolve("missing.invalid")
    raise AssertionError("invalid hostname resolved")
except socket.gaierror:
    pass
with concurrent.futures.ThreadPoolExecutor(4) as threads:
    results = list(threads.map(resolve, [host, "pypi.org"] * 4))
assert all(results)
env = os.environ.copy()
del env["HB_RESOLVER"]
assert (
    sp.run(
        ["curl", "-s", "--max-time", "10", "https://" + host], check=False, env=env
    ).returncode
    == 6
)
sp.run(
    [
        "node",
        "-e",
        "require('node:dns').lookup(process.argv[1],(e,a)=>{if(e||!a)process.exit(1)})",
        host,
    ],
    check=True,
)
result = sp.check_output(
    ["curl", "-fsS", "--max-time", "30", "https://" + host + "/typescript/5.9.3"]
)
assert json.loads(result)["version"] == "5.9.3"
print(
    "localhost, negative response, 8 concurrent lookups, absent resolver, Node lookup, curl TLS passed"
)

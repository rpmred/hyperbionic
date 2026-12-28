"""Summarize a trusted local-model exercise without saving session IDs or model text."""

import hashlib
import json
import re
import subprocess as sp
import sys
import time
from pathlib import Path


def workbench(status, stream):
    if (
        status["state"] != "done"
        or any(status[k] for k in ("exit", "signal", "error", "cleanup"))
        or json.loads(status["stdout"]) != {"bytes": len(stream), "truncated": False}
    ):
        raise ValueError("incomplete agent job")
    return summarize(stream, status["image"], status["ns"])


def summarize(stream, image, ns):
    lines = stream.decode().splitlines()
    if lines[-1] != "validated" or not re.fullmatch(
        "[a-f0-9]{64}  stable.cjs", lines[-2]
    ):
        raise ValueError("failed independent verification")
    events = []
    for line in lines:
        if not line.startswith("{"):
            continue
        row = json.loads(line)
        if row.get("type") != "item.completed":
            continue
        item = row["item"]
        if item["type"] == "command_execution":
            events.append(
                {
                    "kind": "shell",
                    "exit": item["exit_code"],
                    "outputBytes": len(item["aggregated_output"].encode()),
                }
            )
        if item["type"] == "file_change":
            events.append(
                {
                    "kind": "edit",
                    "status": item["status"],
                    "paths": [Path(f["path"]).name for f in item["changes"]],
                }
            )
    # Shell writes need not produce a file_change event. Verify the fixture itself.
    before = hashlib.sha256(
        b"module.exports = version => version.length > 0\n"
    ).hexdigest()
    if lines[-2].split()[0] == before or not any(e["kind"] == "shell" for e in events):
        raise ValueError("missing commands or unchanged source")
    return {
        "version": lines[0],
        "image": image,
        "seconds": ns / 1e9,
        "logBytes": len(stream),
        "events": events,
        "outputSHA256": lines[-2].split()[0],
        "independentChecks": True,
    }


def add_model(data, model):
    latencies = [
        float(t)
        for t in re.findall(
            r'\| 200 \|\s*([0-9.]+)s\s*\|.*POST\s+"/v1/responses"', model
        )
    ]
    if not latencies:
        raise ValueError("no response times")
    data["responsesSeconds"] = latencies
    return data


def ultra(image, script):
    start = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    result = sp.run(["sh", "-ec", script], stdout=sp.PIPE, check=True)
    elapsed = time.clock_gettime_ns(time.CLOCK_BOOTTIME) - start
    return summarize(result.stdout, image, elapsed)


if __name__ == "__main__":
    if sys.argv[1] == "--run":
        data = ultra(*sys.argv[2:])
    elif sys.argv[1] == "--model":
        record, model = map(Path, sys.argv[2:])
        data = add_model(json.loads(record.read_bytes()), model.read_text())
    else:
        status, log, model = map(Path, sys.argv[1:])
        data = add_model(
            workbench(json.loads(status.read_bytes()), log.read_bytes()),
            model.read_text(),
        )
    print(json.dumps(data, indent=2))

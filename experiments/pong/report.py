"""Validate the captures and print medians of the three run-level metrics."""

import json
import sys
from pathlib import Path
from statistics import median


def parse(rows):
    ready, *cases, totals = rows
    assert ready["node"] == "v26.15.1" and ready["listenMs"] > 0
    assert ready["pid"] > 0 and 0 < ready["port"] < 65536
    expected = [
        (s, n, c)
        for n in (1, 8)
        for s, c in ((1024, 4096), (65536, 2048), (1048576, 256))
    ]
    assert [(r["size"], r["parallel"], r["count"]) for r in cases] == expected
    for r in cases:
        assert 0 < r["p50"] <= r["p95"] <= r["p99"] <= r["ms"]
        assert abs(r["rps"] * r["ms"] / 1000 - r["count"]) < 1e-6
    assert totals["verified"] == 3
    assert totals["requests"] == 3 + sum(c + 16 for s, n, c in expected)
    assert totals["bytes"] == 8 + sum(s * (c + 16) for s, n, c in expected)
    assert 0 < totals["encryptNs"] < 1e6 * sum(r["ms"] for r in cases)
    return rows


def captures(folder):
    linux = [
        json.loads(line) for line in (folder / "linux.jsonl").read_text().splitlines()
    ]
    assert len(linux) == 24
    phone = []
    for i in range(1, 4):
        job, status, *lines = (folder / f"pong{i}.txt").read_text().splitlines()
        result = json.loads(status)
        assert result["id"] == job == f"pong{i}" and result["state"] == "done"
        assert not any(
            result[k]
            for k in (
                "error",
                "exit",
                "signal",
                "cleanup",
                "stderr",
                "thermalStart",
                "thermalEnd",
            )
        )
        assert not json.loads(result["stdout"])["truncated"]
        phone.append(parse([json.loads(line) for line in lines]))
    return phone, [parse(linux[i : i + 8]) for i in range(0, 24, 8)]


def external(folder):
    replies = [
        json.loads(line)
        for line in (folder / "external.jsonl").read_text().splitlines()
    ]
    status, ready, server = [
        json.loads(line) for line in (folder / "listen.txt").read_text().splitlines()
    ]
    assert status["state"] == "done" and ready["port"] == 19753
    assert server["requests"] == server["verified"] == len(replies) == 3
    assert len({row["ciphertextSHA256"] for row in replies}) == 3
    assert all(
        r["sent"] == 1000 and r["received"] == 1028 and r["status"] == 200
        for r in replies
    )
    assert server["bytes"] == sum(r["sent"] for r in replies)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    external(folder)
    for group, runs in zip(("Xiaomi", "Linux"), captures(folder)):
        print(group, "listen ms", [round(r[0]["listenMs"], 2) for r in runs])
        for series in list(zip(*runs))[1:-1]:
            print(
                series[0]["size"],
                series[0]["parallel"],
                *(
                    round(median(r[k] for r in series), 3)
                    for k in ("rps", "p50", "p95", "p99")
                ),
            )
        print("peak RSS KiB", [r[-1]["maxRSS"] for r in runs])

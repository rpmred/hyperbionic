"""Reproduce the phase breakdown from the two on-device diagnostic captures."""
import json
from pathlib import Path
import re
import sys
from statistics import median

RESULTS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "results"
PREFIX = "INSTRUMENTATION_STATUS: record="
TIMING = re.compile("files=256\n" * 8 + r"fork8=(\d+) exec1=(\d+) exec8=(\d+) walk8=(\d+)")


def require(condition):
    if not condition:
        raise ValueError("unexpected or incomplete phone evidence")


def capture(name, count, case):
    lines = (RESULTS / name).read_text().splitlines()
    require(lines[-2:] == ["INSTRUMENTATION_RESULT: failures=0", "INSTRUMENTATION_CODE: -1"])
    head, *rows = [json.loads(s[len(PREFIX):]) for s in lines if s.startswith(PREFIX)]
    require(head.pop("pairs") == count and head["engine"] == "tawc" and head["target"] == 37)
    require(all(r["ok"] and r["thermal"] == 0 for r in rows))
    require(sum(r["case"] == case and r["rc"] == 0 for r in rows) == 1)
    return head, [r for r in rows if r["case"] == "phases"]


def main():
    first, _ = capture("diagnostic-build.txt", 0, "buildtest")
    header, rows = capture("diagnostic-phases.txt", 60, "reopen")
    require(header == first)
    paths = ("direct", "tawc")
    expected = [(i, path) for i in range(-1, 60) for path in (paths if i % 2 == 0 else paths[::-1])]
    require([(r["pair"], r["path"]) for r in rows] == expected)
    data = {path: [] for path in paths}
    for r in rows:
        match = TIMING.fullmatch(r["out"])
        require(match and r["rc"] == 0)
        values = [int(x) for x in match.groups()]
        require(min(values) > 0 and sum(values) <= r["ns"])
        if r["pair"] >= 0:
            data[r["path"]].append(values + [sum(values), r["ns"], r["ns"] - sum(values)])
    for i, label in enumerate(["fork8", "exec1", "exec8", "walk8", "inside", "overall", "other"]):
        parts = []
        for stat in (median, lambda samples: sorted(samples)[56]):
            a, b = [stat([row[i] for row in data[p]]) / 1e6 for p in paths]
            parts.append(f"{a:.2f} → {b:.2f} ms ({(b/a-1)*100:+.1f}%)")
        slower = sum(x[i] < y[i] for x, y in zip(data["direct"], data["tawc"]))
        print(label, *parts, f"slower in {slower}/60")


if __name__ == "__main__":
    main()

"""Score captured Android instrumentation logs, never run a workload here."""
import argparse
import json
from pathlib import Path
from statistics import median

PREFIX = "INSTRUMENTATION_STATUS: record="
EXPECTED = {"walk": "files=256", "tree": "children=8", "cpu": "cpu=132744266"}
CHECKS = {"answer": "compiled=42", "go": "reads=1024", "hello": "Hello, world!",
          "compile": "", "setup": "files=256", "wait": "ready", "child": "", "missing": None}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse(text):
    lines = text.strip().splitlines()
    require(lines[-2:] == ["INSTRUMENTATION_RESULT: failures=0", "INSTRUMENTATION_CODE: -1"],
            "incomplete run or functional failure")
    records = [json.loads(line[len(PREFIX):]) for line in lines if line.startswith(PREFIX)]
    require(bool(records), "missing header")
    header, *rows = records
    engine = header.get("engine", "shroot")  # First pilot supported Shroot only.
    require(engine in ("tawc", "shroot"), "unknown engine")
    require(header["target"] == 37 and header["uid"] % 100000 >= 10000, "unexpected app context")
    count = header["pairs"]
    require(30 <= count <= 100, "need 30 to 100 pairs")
    checks = {(-2, name, engine) for name in CHECKS}
    checks.update([(-3, "answer", engine), (-2, "setup", "direct")])
    series = {case: {"direct": [], engine: []} for case in EXPECTED}
    sequence = [(case, i, path) for case in EXPECTED for i in range(-1, count)
                for path in ((engine, "direct") if i % 2 else ("direct", engine))]
    measured = []
    for row in rows:
        case, i, path = row["case"], row["pair"], row["path"]
        require(row["ok"] is True and row["ns"] > 0, f"{case} failed")
        require(row["thermal"] == 0, "thermal status changed, inspect separately")
        if i < -1:
            token = (i, case, path)
            require(token in checks, f"unexpected functional record {token}")
            checks.remove(token)
            codes = {"child": (42,), "missing": (-2, 127)}.get(case, (0,))
            require(row["rc"] in codes and (CHECKS[case] is None or row["out"] == CHECKS[case]),
                    f"incorrect functional result for {case}")
        else:
            require(case in EXPECTED and path in series[case], "unexpected timing row")
            require(row["rc"] == 0 and row["out"] == EXPECTED[case], f"wrong output for {case}")
            measured.append((case, i, path))
            if i >= 0:
                series[case][path].append(row["ns"])
    require(not checks and measured == sequence, "missing, reordered or duplicate records")
    return engine, series


def stats(times):
    return median(times), sorted(times)[(95 * len(times) - 1) // 100]


def grade(direct, candidate):
    if any(c * 100 > d * 110 for d, c in zip(direct, candidate)):
        return "FAIL"
    if any(c * 100 > d * 108 for d, c in zip(direct, candidate)):
        return "WITHIN CAP"
    return "TARGET"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    failed = False
    for log in args.logs:
        try:
            engine, series = parse(log.read_text())
        except (KeyError, ValueError, TypeError, OSError) as exc:
            parser.error(f"{log} invalid run, {exc}")
        print(log, engine, "direct → candidate, median and p95 in ms")
        for case, paths in series.items():
            direct, candidate = stats(paths["direct"]), stats(paths[engine])
            label = grade(direct, candidate)
            failed |= label == "FAIL"
            print(case, *(f"{d/1e6:.2f} → {c/1e6:.2f} ({100*(c/d-1):+.2f}%)"
                          for d, c in zip(direct, candidate)), label)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

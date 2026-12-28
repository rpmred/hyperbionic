"""Measure one Linux process tree and validate its work before reporting."""

import collections
import hashlib
import json
import os
import subprocess as sp
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
clock = time.monotonic_ns


def boot():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def check(value, why):
    if not value:
        raise ValueError(why)


def measure(args, folder):
    """wait4 covers reaped children. schedstat is for the leader alone."""
    with (folder / "out").open("wb") as out, (folder / "err").open("wb") as err:
        start = boot()
        awake = clock()
        cpu = time.process_time_ns()
        child = sp.Popen(args, stdout=out, stderr=err)
        stats = Path(f"/proc/{child.pid}/schedstat")
        # WNOWAIT leaves /proc present until we collect the scheduler counters.
        try:
            os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
            elapsed = clock() - awake
            wall = boot() - start
            latest = tuple(map(int, stats.read_text().split()))
        finally:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        observer = time.process_time_ns() - cpu
    stdout = (folder / "out").read_text()
    stderr = (folder / "err").read_text()
    check(child.returncode == 0, (child.returncode, stdout[-340:], stderr[-640:]))
    ms = lambda ns: round(ns / 1e6, 3)
    record = {
        "wall": ms(wall),
        "awake": ms(elapsed),
        "observer": ms(observer),
        "user": round(usage.ru_utime * 1000, 3),
        "sys": round(usage.ru_stime * 1000, 3),
        "rss": usage.ru_maxrss,
        "min": usage.ru_minflt,
        "maj": usage.ru_majflt,
        "vol": usage.ru_nvcsw,
        "invol": usage.ru_nivcsw,
        "samples": 1,
        "leader": ms(latest[0]),
        "queue": ms(latest[1]),
        "slices": latest[2],
    }
    return record, stdout.strip(), stderr.strip()


def v8(profile):
    data = json.loads(profile.read_bytes())
    # Exclusive attribution. Keep GC, idle and native frames separate.
    locations = {}
    functions = {}
    for n in data["nodes"]:
        frame = n["callFrame"]
        url = frame["url"]
        fn = frame["functionName"] or "(anonymous)"
        if "/node_modules/" in url:
            parts = url.rsplit("/node_modules/", 1)[1].split("/")
            key = "/".join(parts[:2]) if parts[0].startswith("@") else parts[0]
        elif url.startswith("node:"):
            key = "node"
        elif not url:
            key = (
                fn
                if fn in ("(garbage collector)", "(idle)", "(program)")
                else "unresolved"
            )
        else:
            key = "other"
        locations[n["id"]] = key
        functions[n["id"]] = (key, fn)
    ids = data["samples"]
    check(
        len(ids) > 0 and len(ids) == len(data["timeDeltas"]), "incomplete CPU profile"
    )
    counts = collections.Counter(locations[i] for i in ids)
    top = collections.Counter(functions[i] for i in ids).most_common(5)
    return {
        "ticks": len(ids),
        "self": counts.most_common(9),
        "top": [[group, fn[:36], n] for (group, fn), n in top],
    }


def digest(file):
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def webpack(folder, node):
    os.chdir("/work/projects/monaco")
    check(
        digest(node)
        == "5d3771437eada9a26009423fa81132b679d5d85caf8127f96cc2e3fe7ca0dd79",
        "Node provenance",
    )
    args = [
        node,
        "--cpu-prof",
        "--cpu-prof-interval=5000",
        f"--cpu-prof-dir={folder}",
        "--cpu-prof-name=webpack.cpuprofile",
        "--max-old-space-size=2304",
        "build.cjs",
        node,
    ]
    row, out, err = measure(args, folder)
    build = json.loads(err)
    check(
        out == "webpack=ok"
        and build["modules"] == 1195
        and build["warnings"] == 0
        and build["assets"] == 204,
        "incomplete bundle",
    )
    check(
        build["appHash"]
        == digest("dist/app.js")
        == "6c0f525d9893c9554e4a93d8f271bac0923805baed54792a288b1379e150bcd4",
        "bundle changed",
    )
    row.update(v8(folder / "webpack.cpuprofile"))
    row.update(modules=build["modules"], hash=build["appHash"], build=build["ms"])
    return row


def tool_costs(path):
    graph = json.loads(path.read_bytes())
    totals = collections.Counter()
    packages = collections.Counter()
    for task in graph:
        check(not task.get("Failed"), "failed Go action")
        ns = task.get("CmdUser", 0) + task.get("CmdSys", 0)
        if ns:
            totals[task["Mode"]] += ns
            packages[task["Package"]] += ns
    return {
        "toolCPU": {k: round(v / 1e6, 2) for k, v in totals.items()},
        "packages": len(packages),
        "top": [(k, round(v / 1e6, 2)) for k, v in packages.most_common(5)],
    }


def trace(args):
    raw = sp.check_output(
        [
            "/tmp/calls"
            if "HOT_NODE" in os.environ
            else str(Path(os.environ["HB_BUILD"]) / "calls"),
            *args,
        ],
        stderr=sp.STDOUT,
        text=True,
    )
    lines = raw.strip().splitlines()
    data = json.loads(lines[-1])
    check(data["exit"] == 0 and data["tasks"] > 0, "bad trace")
    entries = data["entries"]
    if args == ["./pure"]:
        check("go=1.27.5 reads=1024 child=42" in lines, "missing Go result")
    result = {
        "traps": data["sigsys"],
        "tasks": data["tasks"],
        "entries": {
            key: entries.get(key, 0)
            for key in [
                "56",
                "63",
                "64",
                "66",
                "78",
                "79",
                "80",
                "98",
                "135",
                "139",
                "220",
                "221",
                "222",
                "226",
                "291",
                "435",
            ]
        },
    }
    if len(args) > 1 and args[1].endswith("/http.cjs"):
        served = json.loads(lines[-2])["served"]
        check(served == (96 if args[-1] == "trace" else 4128), "bad HTTP result")
        result["served"] = served
    return result


def run_or_trace(name, args, folder):
    if name.endswith(".trace"):
        return trace(args)
    return measure(args, folder)[0]


def workload(name, folder, root, node):
    tools = Path("/work/tests")
    os.chdir(folder)
    env = os.environ
    env.update(
        GOMAXPROCS="2",
        GOPROXY="off",
        GOTOOLCHAIN="local",
        CGO_ENABLED="0",
        npm_config_cache=str(folder / "npm"),
        PIP_CONFIG_FILE="/dev/null",
    )
    if name.startswith("http."):
        size = "65536" if name == "http.64k" else "1024"
        profile = name == "http.cpu"
        args = [node, str(HERE / "http.cjs"), size, "profile" if profile else "plain"]
        if name.endswith(".trace"):
            if name == "http.trace":
                args[-1] = "trace"
            return trace(args)
        row, out, _ = measure(args, folder)
        stats = json.loads(out)
        row.update({k: round(v, 3) for k, v in stats.items()})
        if profile:
            row.update(v8(folder / "http.cpuprofile"))
        return row
    if name.startswith("cpp."):
        # Extract the pinned CMake fixture without touching its workspace.
        import re

        template = (tools / "tools.sh").read_text()
        for file in ("answer.h", "answer.c", "main.cc", "CMakeLists.txt"):
            code = template.split("cat > src/" + file + " <<'C'\n", 1)[1].split(
                "\nC\n", 1
            )[0]
            (folder / file).write_text(code + "\n")
        sp.run(
            [
                "cmake",
                "-G",
                "Ninja",
                "-S",
                ".",
                "-B",
                "build",
                "-DCMAKE_BUILD_TYPE=Release",
                "-DCMAKE_CXX_FLAGS=" + ("-ftime-report" if name == "cpp.cpu" else ""),
            ],
            stdout=sp.DEVNULL,
            check=True,
        )
        args = ["ninja", "-C", "build", "-j2"]
        sp.run(args, stdout=sp.DEVNULL, check=True)
        obj = Path("build/CMakeFiles/answer.dir/answer.c.o")
        before = obj.stat().st_mtime_ns
        if name != "cpp.noop":
            main = Path("main.cc")
            main.write_text(main.read_text().replace("answer(21)", "answer(22)"))
        if name.endswith(".trace"):
            row = trace(args)
        else:
            row, out, _ = measure(args, folder)
            if name == "cpp.noop":
                check("no work to do" in out, "unexpected rebuild")
            else:
                check("main.cc.o" in out and "Linking" in out, "no rebuild")
                phases = {}
                for line in out.splitlines():
                    m = re.match(
                        r"^\s*phase (.+?)\s*:\s*([0-9.]+)\s*\(.*?\)\s*([0-9.]+)\s*\(",
                        line,
                    )
                    if m:
                        phases[m[1]] = round(1000 * (float(m[2]) + float(m[3])))
                if name == "cpp.cpu":
                    check(
                        "parsing" in phases and "opt and generate" in phases, out[-320:]
                    )
                    row["phases"] = phases
        check(obj.stat().st_mtime_ns == before, "unexpected library rebuild")
        result = sp.check_output(["build/demo"], text=True).strip()
        check(result == ("main=42" if name == "cpp.noop" else "main=44"), result)
        row["verified"] = result
        return row
    if name.startswith("go."):
        src = folder / "pure.go"
        src.write_bytes((tools / "pure.go").read_bytes())
        graph = name.endswith(".cpu")
        flags = ["-debug-actiongraph=actions.json"] if graph else []
        args = ["go", "build", "-p", "2", *flags, "-o", "pure", "pure.go"]
        name = name.removesuffix(".cpu")
        env["GOCACHE"] = str(
            folder / "cache" if name == "go.clean" else root / "profile-go"
        )
        if name != "go.clean":
            sp.run(args, check=True)
            original = digest("pure")
        if name == "go.relink.trace":
            Path("pure").unlink()
            row = trace(args)
            check(original == digest("pure"), "cached binary mismatch")
            out = sp.check_output(["./pure"], text=True).strip()
        elif name == "go.trace":
            row = trace(["./pure"])
            out = sp.check_output(["./pure"], text=True).strip()
        elif name == "go.run":
            row, out, _ = measure(["./pure"], folder)
        else:
            if name == "go.cached":
                Path("pure").unlink()
            elif name == "go.edit":
                src.write_text(
                    src.read_text().replace('fmt.Print("42")', "fmt.Print(6*7)")
                )
            row, _, _ = measure(args, folder)
            if graph:
                row.update(tool_costs(Path("actions.json")))
            if name == "go.cached":
                check(original == digest("pure"), "different cached binary")
            if name == "go.edit":
                check(original != digest("pure"), "no rebuild")
            out = sp.check_output(["./pure"], text=True).strip()
        check(out == "go=1.27.5 reads=1024 child=42", out)
        row["verified"] = out
        return row
    if name.startswith("npm"):
        Path("package.json").write_text('{"name":"consumer","version":"1.0.0"}')
        profile = (
            ["--cpu-prof", "--cpu-prof-interval=1000", "--cpu-prof-name=npm.cpuprofile"]
            if name == "npm.cpu"
            else []
        )
        args = [
            node,
            *profile,
            "/opt/node/lib/node_modules/npm/bin/npm-cli.js",
            "install",
            str(tools / "package"),
            "--offline",
            "--no-audit",
            "--no-fund",
            "--ignore-scripts",
            "--silent",
        ]
        row = run_or_trace(name, args, folder)
        lock = json.loads(Path("package-lock.json").read_text())
        check("node_modules/hb-local" in lock["packages"], "npm lock incomplete")
        sp.run(
            [node, "-e", "require('assert').equal(require('hb-local'), 40)"], check=True
        )
        if profile:
            row.update(v8(Path("npm.cpuprofile")))
        row["verified"] = "hb-local"
        return row
    if name.startswith("pip"):
        import pstats

        sp.run(
            [
                "gcc",
                "-shared",
                "-fPIC",
                "-I/opt/python/include/python3.15",
                tools / "pymodule.c",
                "-o",
                "hbext.so",
            ],
            check=True,
        )
        # Reuse the locked wheel builder, stopping before its global pip install.
        code, sep, _ = (tools / "wheel.py").read_text().partition("subprocess.run(")
        check(sep, "unknown wheel builder")
        sp.run([sys.executable, "-I", "-c", code], check=True)
        (wheel,) = folder.glob("*.whl")
        profile = ["-m", "cProfile", "-o", "pip.prof"] if name == "pip.cpu" else []
        args = [
            sys.executable,
            "-I",
            *profile,
            "-m",
            "pip",
            "install",
            "--no-index",
            "--no-deps",
            "--target",
            "local",
            "--disable-pip-version-check",
            "-qq",
            wheel.name,
        ]
        row = run_or_trace(name, args, folder)
        sp.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import sys; sys.path.insert(0,'local'); import hbext; assert hbext.answer()==42 and '/local/' in hbext.__file__",
            ],
            check=True,
        )
        if profile:
            stats = pstats.Stats("pip.prof")
            times = collections.Counter()
            for (_, _, fn), (_, _, t, _, _) in stats.stats.items():
                times[fn] += t
            row["top"] = [
                (key[:52], round(t * 1000, 3)) for key, t in times.most_common(7)
            ]
            row["profileMS"] = round(stats.total_tt * 1000, 3)
        row["verified"] = "wheel=42"
        return row
    raise ValueError(name)


CASES = {
    "npm",
    "npm.cpu",
    "npm.trace",
    "pip",
    "pip.cpu",
    "pip.trace",
    "http.1k",
    "http.64k",
    "http.cpu",
    "http.trace",
    "http.full.trace",
    "cpp.edit",
    "cpp.noop",
    "cpp.cpu",
    "cpp.trace",
    "go.clean",
    "go.edit",
    "go.cached",
    "go.run",
    "go.clean.cpu",
    "go.edit.cpu",
    "go.cached.cpu",
    "go.trace",
    "go.relink.trace",
    "webpack",
}


def main(name):
    import tempfile

    check(name in CASES, "unknown workload")
    node = os.environ.get("HOT_NODE", "/opt/node/bin/node")
    root = Path(os.environ.get("HB_BUILD", "/work/hot")).absolute()
    root.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        if name == "webpack":
            row = webpack(folder, node)
        else:
            row = workload(name, folder, root, node)
        print(json.dumps({"case": name, **row}, separators=(",", ":")))


if __name__ == "__main__":
    main(sys.argv[1])

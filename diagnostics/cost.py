"""Build and run an isolated measurement APK. No production job accepts these options."""

import gzip
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
import build
import phone
from inputs import digest, LOCK
from catalog import catalog

OUT = ROOT / ".build/cost"
LIB = OUT / "lib/arm64-v8a"
ASSETS = OUT / "assets"
APP = "dev.hyperbionic.cost"
HOST = ("baseline", "plain", "direct", "linux")
OPS = ("walk", "tree", "child")
N = 32


def sequence(routes, op, n):
    # Williams design balances position and first-order carryover.
    order = {2: [0, 1], 4: [0, 1, 3, 2], 8: [0, 1, 7, 2, 6, 3, 5, 4]}[len(routes)]
    result = [r + "." + op for r in routes]
    for i in range(n):
        result.extend(routes[(i + j) % len(routes)] + "." + op for j in order)
    return result


def jobs():
    source, _ = catalog()
    items = {}
    suites = {"hostcost": ["direct.setup", "linux.setup"]}
    for route in HOST:
        name = "direct" if route == "plain" else route
        for op in (*OPS, "setup", "cpu"):
            spec = source[name + "." + ("walk" if op == "child" else op)].copy()
            spec["route"] = {"baseline": 0, "direct": 1, "linux": 2}[name]
            if op == "child":
                spec.update(
                    argv=[spec["argv"][0], "child", "unused"], expect="", exit=42
                )
            items[route + "." + op] = spec
    for op in OPS:
        suites["hostcost"] += sequence(HOST, op, N)
    suites["detail"] = ["direct.setup", "linux.setup"]
    for i in range(-1, N):
        for lane in ("direct", "linux") if i % 2 == 0 else ("linux", "direct"):
            name = f"{lane}.detail{i % 8}"
            spec = items[lane + ".walk"].copy()
            argv = (
                ["libdetail.so", "tree", "@LIB@/libprobe.so"]
                if lane == "direct"
                else ["/usr/bin/detail", "/tmp/tree", "/usr/bin/probe"]
            )
            spec.update(argv=argv + [str(i % 8)], match=r"[0-9]+( [0-9]+){11}")
            items[name] = spec
            suites["detail"].append(name)
    for key, spec in list(items.items()):
        items["v" + key] = spec.copy()
    routes = HOST + tuple("v" + r for r in HOST)
    suites["spawncost"] = ["direct.setup", "linux.setup"]
    for op in OPS:
        suites["spawncost"] += sequence(routes, op, N)
    suites["vdetail"] = ["direct.setup", "linux.setup"] + [
        "v" + name for name in suites["detail"][2:]
    ]
    variants = ("control", "each", "group", "compat")
    suites["batch"] = ["vdirect.setup", "vlinux.setup"]
    for count in (1, 4, 16):
        for variant, kind in zip(variants, ("baseline", "direct", "direct", "linux")):
            items[f"{variant}.{count}"] = dict(
                items[kind + ".walk"], count=count, each=variant == "each"
            )
        suites["batch"] += sequence(variants, str(count), N)
    suites["scratch"] = ["vdirect.setup", "vlinux.setup"]
    for op in ("walk", "tree", "cpu"):
        suites["scratch"] += sequence(tuple("v" + r for r in HOST), op, 60)
    suites["slots"] = ["vdirect.setup"]
    for op in ("walk", "tree", "cpu"):
        items["vslot." + op] = items["direct." + op].copy()
        suites["slots"] += sequence(("vbaseline", "vdirect", "vplain", "vslot"), op, 60)
    items["storage.sync"] = items["direct.walk"].copy()
    suites["storage"] = ["storage.sync"] * 301
    return items, suites


def instrument(s):
    # Fail closed if a production boundary has moved.
    def insert(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise ValueError(f"missing measurement boundary: {old}")
        s = s.replace(old, new)

    insert(
        "private static native void interrupt",
        "private static native void strategy(boolean fast);\n    private static native long[] times();\n    private static native void interrupt",
    )
    insert(
        "        open();",
        "        long received = SystemClock.elapsedRealtimeNanos();\n        open();",
    )
    insert(
        "boolean record = route != 0;",
        """long prepared = SystemClock.elapsedRealtimeNanos();
        strategy(id.startsWith("v"));
        Workspace.syncNs=0;
        boolean record = route != 0 && !id.startsWith("plain.") && !id.startsWith("vplain.");""",
    )
    insert(
        "int rc = execute(",
        """long synced = Workspace.syncNs;
        long launched = SystemClock.elapsedRealtimeNanos();
        int rc = execute(""",
    )
    insert(
        "if (record)\n            workspace.end",
        """long returned = SystemClock.elapsedRealtimeNanos();
        if (record)
            workspace.end""",
    )
    insert(
        "String out = new String",
        """long finished = SystemClock.elapsedRealtimeNanos();
        long[] times = times();
        String out = new String""",
    )
    insert(
        '.put("case", id)',
        """.put("case", id)
        .put("stamps",new JSONArray(new long[]{received-token,prepared-token,launched-token,
            times[0]-token,times[1]-token,times[2]-token,returned-token,finished-token}))
        .put("spawnThreadCpu", times[3]).put("origin",token)
        .put("beginSync",synced).put("endSync",Workspace.syncNs-synced)""",
    )
    return s


def sources(full=False):
    src = OUT / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir()
    for path in [
        *(ROOT / "app/src").rglob("*.java"),
        ROOT / "tests/android/FaultTest.java",
        ROOT / "app/AndroidManifest.xml",
    ]:
        data = path.read_text().replace("dev.hyperbionic.lab", APP)
        if path.name == "Workspace.java":
            data = data.replace(
                "private static void sync(",
                "static long syncNs;\n    private static void sync(",
            )
            for op in ["stream.getFD().sync();", "Os.fsync(fd);"]:
                if data.count(op) != 1:
                    raise ValueError(op)
                data = data.replace(
                    op,
                    "long ts = System.nanoTime(); "
                    + op
                    + " syncNs+=System.nanoTime()-ts;",
                )
        if path.name == "Journal.java":
            op = "file.force(false);"
            if data.count(op) != 1:
                raise ValueError(op)
            data = data.replace(
                op,
                "long ts = System.nanoTime(); "
                + op
                + " Workspace.syncNs+=System.nanoTime()-ts;",
            )
        if path.name == "RuntimeService.java":
            data = instrument(data)
            if not full:
                for call, phase in (
                    ("workspace.begin(gen, id);", 0),
                    ("workspace.end(gen, s[4] == 0);", 1),
                ):
                    before = "if (record)\n            " + call
                    if data.count(before) != 1:
                        raise ValueError(before)
                    data = data.replace(
                        before,
                        f'if (id.startsWith("vslot.")) Storage.mark(gen,token,{phase},s[4]); else '
                        + before,
                    )
                shutil.copyfile(HERE / "Batch.java", src / "Batch.java")
                shutil.copyfile(HERE / "Storage.java", src / "Storage.java")
                data = data.replace(
                    "String dir = gen.toString();",
                    'if (id.equals("storage.sync")) return Storage.run(workspace,gen,id);\n        String dir = gen.toString();',
                )
                data = data.replace(
                    "private static native int execute", "static native int execute"
                )
                data = data.replace(
                    "private static native void strategy", "static native void strategy"
                )
                data = data.replace(
                    "byte[] stdout =",
                    'if (spec.has("count")) return Batch.run(workspace,gen,id,token,route,libs,argv,env,spec);\n        byte[] stdout =',
                )
            if full:
                data = data.replace('strategy(id.startsWith("v"));', "strategy(true);")
                data = data.replace(
                    'route != 0 && !id.startsWith("plain.") && !id.startsWith("vplain.")',
                    "route != 0",
                )
        if path.name == "Runner.java":
            data = data.replace(
                '.put("thermal", power.getCurrentThermalStatus())',
                '.put("interactive",power.isInteractive()).put("savePower",power.isPowerSaveMode()).put("thermal", power.getCurrentThermalStatus())',
            )
        ((OUT if path.suffix == ".xml" else src) / path.name).write_text(data)
    jni = (
        (ROOT / "host/jni.c")
        .read_text()
        .replace("Java_dev_hyperbionic_lab_", "Java_dev_hyperbionic_cost_")
    )
    (OUT / "jni.c").write_text(jni)
    llvm = build.ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin"
    sp.run(
        [
            llvm / "aarch64-linux-android34-clang",
            "-O3",
            "-DNDEBUG",
            "-D_FORTIFY_SOURCE=2",
            "-fvisibility=hidden",
            "-fPIC",
            "-shared",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Ihost/include",
            "-Ilinux",
            "-Wl,-z,max-page-size=16384,-z,defs,--wrap=posix_spawn,--wrap=waitpid,-soname,libhb.so",
            "host/job.c",
            "linux/adapter.c",
            "tests/native/control.c",
            OUT / "jni.c",
            HERE / "stamps.c",
            "-o",
            LIB / "libhb.so",
        ],
        cwd=ROOT,
        check=True,
    )
    sp.run([llvm / "llvm-strip", LIB / "libhb.so"], check=True)


def assemble(full=False):
    ASSETS.mkdir(exist_ok=True, parents=True)
    shutil.rmtree(LIB, ignore_errors=True)
    LIB.mkdir(exist_ok=True, parents=True)
    sources(full)
    for name in ("libprobe.so", "libtawcroot.so"):
        shutil.copyfile(build.lib / name, LIB / name)
    if digest(LIB / "libtawcroot.so") != LOCK["tawcroot"]["arm64"] or digest(
        LIB / "libprobe.so"
    ) != digest(build.TREE / "usr/bin/probe"):
        raise ValueError("unverified engine or mismatched probe")
    if full:
        for lib in build.lib.glob("*.so"):
            if lib.name != "libhb.so":
                shutil.copyfile(lib, LIB / lib.name)
        shutil.copyfile(build.ASSETS / "rootfs.tar.gz", ASSETS / "rootfs.tar.gz")
        manifest = json.loads((build.ASSETS / "manifest.json").read_text())
        if digest(ASSETS / "rootfs.tar.gz") != manifest["image"]:
            raise ValueError("wrong image")
        manifest["libraries"]["libhb.so"] = digest(LIB / "libhb.so")
        manifest["diagnostic"] = "Bionic POSIX_SPAWN_USEVFORK, timings enabled"
        (ASSETS / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
        build.package(OUT, OUT, OUT / "unused")
        return
    tree = OUT / "rootfs"
    shutil.rmtree(tree, ignore_errors=True)
    for d in ("usr/bin", "tmp", "dev", "proc", "etc", "root"):
        (tree / d).mkdir(parents=True)
    shutil.copyfile(LIB / "libprobe.so", tree / "usr/bin/probe")
    (tree / "usr/bin/probe").chmod(0o755)
    sp.run(
        [
            "zig",
            "cc",
            "-target",
            "aarch64-linux-musl",
            "-static",
            "-O2",
            "-Wall",
            "-Werror",
            "-Wl,-z,max-page-size=16384",
            "-s",
            HERE / "detail.c",
            "-o",
            LIB / "libdetail.so",
        ],
        check=True,
    )
    shutil.copyfile(LIB / "libdetail.so", tree / "usr/bin/detail")
    (tree / "usr/bin/detail").chmod(0o755)
    items, suites = jobs()
    image = ASSETS / "rootfs.tar.gz"
    with (
        image.open("wb") as stream,
        gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w|") as t,
    ):
        for path in sorted(tree.rglob("*")):
            info = t.gettarinfo(str(path), str(path.relative_to(tree)))
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            if path.is_file():
                with path.open("rb") as f:
                    t.addfile(info, f)
            else:
                t.addfile(info)
    manifest = dict(
        jobs=items,
        suites=suites,
        image=digest(image),
        size=sum(p.stat().st_size for p in tree.rglob("*") if p.is_file()),
        libraries={p.name: digest(p) for p in sorted(LIB.glob("*.so"))},
    )
    (ASSETS / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
    build.package(OUT, OUT, OUT / "unused")


if __name__ == "__main__":
    phone.PACKAGE = APP
    phone.APK = OUT / "hyperbionic.apk"
    if sys.argv[1:] == ["build"]:
        assemble()
    elif sys.argv[1:] == ["full"]:
        assemble(True)
    elif sys.argv[1:2] in (["run"], ["qualify"]):
        try:
            sys.exit(phone.main())
        except (ValueError, KeyError, OSError, sp.CalledProcessError) as exc:
            print(exc, file=sys.stderr)
            sys.exit(2)
    else:
        sys.exit(
            "use build, full, run SUITE --serial PHONE or qualify --serial PHONE --pairs 60"
        )

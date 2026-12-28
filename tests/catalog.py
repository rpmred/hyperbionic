"""Only test fixtures know package names. Each registered job declares its full ABI."""

ENV = ["LANG=C", "LC_ALL=C", "PATH=/system/bin", "TMPDIR=@DATA@/direct"]
GUEST = [
    "LANG=C",
    "LC_ALL=C",
    "TERM=dumb",
    "PATH=/opt/node/bin:/opt/go/bin:/opt/python/bin:/usr/bin:/bin",
    "HOME=/root",
    "TMPDIR=/tmp",
    "GOMAXPROCS=2",
    "GOPROXY=off",
    "GOTOOLCHAIN=local",
    "GOCACHE=/root/go-cache",
    "CC=/usr/bin/gcc",
    "TZ=UTC",
]


def catalog():
    jobs = {}
    suites = {}

    def add(suite, name, abi, args, expect="", **extra):
        jobs[name] = dict(
            abi=abi,
            argv=args,
            expect=expect,
            env=GUEST if abi == "linux" else ENV,
            **extra,
        )
        if suite:
            suites.setdefault(suite, []).append(name)

    for route in ("baseline", "direct", "linux"):
        for op, value in (
            ("setup", "files=256"),
            ("walk", "files=256"),
            ("tree", "children=8"),
            ("cpu", "cpu=132744266"),
        ):
            guest = route == "linux"
            add(
                None,
                route + "." + op,
                "linux" if guest else "static",
                [
                    "/usr/bin/probe" if guest else "libprobe.so",
                    op,
                    "/tmp/tree" if guest else "tree",
                ],
                value,
                control=route == "baseline",
            )

    def android(suite, name, op, *args, **kw):
        add(suite, name, "android", ["libnative.so", op, *args], **kw)

    android(
        "host",
        "features",
        "features",
        match=r"page=(4096|16384) spawn=1 getrandom=1 shm_open=[01] argp=[01]",
    )
    android(
        "host",
        "direct.plugin",
        "plugin",
        "@LIB@/libanswer.so",
        expect="plugin=42",
        plugins=["libanswer.so"],
    )
    android("host", "direct.sqlite", "sqlite", expect="sqlite=42")
    android("host", "direct.read", "read", expect="reads=1024")
    android("host", "direct.cancel", "grandchild", cancel=True)
    android("host", "direct.timeout", "timeout", timeout=1200, expire=True)
    android("host", "direct.streams", "streams", overflow=True)
    android("reopen", "direct.reopen", "reopen", expect="sqlite=42")
    add(
        "host",
        "direct.cli",
        "android",
        ["libsqlcli.so", ":memory:", "select sqlite_version(), 40+2;"],
        "3.55.0|42",
    )
    add("guest", "hello", "linux", ["/usr/bin/hello"], "Hello, world!")
    add("guest", "child", "linux", ["/usr/bin/probe", "child"], exit=42)
    add("guest", "build", "linux", ["/usr/bin/probe", "buildtest", "/tmp/tree"])
    add("reopen", "linux.reopen", "linux", ["/usr/bin/probe", "reopen", "/tmp/tree"])
    add(
        "versions",
        "node.version",
        "linux",
        ["/opt/node/bin/node", "--version"],
        "v26.15.1",
    )
    add(
        "versions",
        "python.version",
        "linux",
        ["/opt/python/bin/python3", "--version"],
        "Python 3.15.3",
    )
    add(
        "versions",
        "go.version",
        "linux",
        ["/opt/go/bin/go", "version"],
        "go version go1.27.5 linux/arm64",
    )

    def script(name, filename, expected, *args, suite="projects"):
        add(
            suite,
            name,
            "linux",
            ["/bin/sh", "/work/tests/" + filename, *args],
            expected,
            timeout=420000,
        )

    script(
        "node", "node.sh", "node=26.15.1 addon+package=42 child=42 link=ok localhost=ok"
    )
    script("python.wheel", "wheel.sh", "wheel=42")
    add(
        "projects",
        "python.pool",
        "linux",
        ["/opt/python/bin/python3", "-I", "/work/tests/pool.py"],
        "python=3.15.3 sqlite=42 pool=36 shm=ok",
        timeout=60000,
    )
    script("go.std", "go.sh", "go std=ok", "std")
    script("go.pure", "go.sh", "go=1.27.5 reads=1024 child=42", "pure")
    script("go.cgo", "go.sh", "cgo sqlite=42", "cgo")
    script("sqlite.clean", "sqlite.sh", "3.55.0|42", "clean")
    script("sqlite.incremental", "sqlite.sh", "3.55.0|42", "incremental")
    for kind in ("autotools", "cmake", "meson"):
        script("tools." + kind, "tools.sh", kind + "=42", kind, suite="tools")
    script("tools.git", "tools.sh", "git-2=42", "git", suite="tools")
    script("sqlite.reopen", "sqlite.sh", "3.55.0|42", "reopen", suite="saved")
    add(
        "saved",
        "go.reopen",
        "linux",
        ["/work/pure"],
        "go=1.27.5 reads=1024 child=42",
        generated=True,
    )
    add("saved", "cgo.reopen", "linux", ["/work/cgo"], "cgo sqlite=42", generated=True)
    add(
        "guest",
        "links",
        "linux",
        ["/opt/python/bin/python3", "-I", "/work/tests/storage.py"],
        "link rename unlink fd symlink exclusive=ok",
    )
    for suite, step in (("projects", "make"), ("saved", "check")):
        add(
            suite,
            "links." + step,
            "linux",
            ["/opt/python/bin/python3", "-I", "/work/tests/links.py", step],
            "links=ok",
            timeout=60000,
        )
    suites["smoke"] = (
        suites["host"]
        + ["direct.setup", "direct.walk", "direct.tree", "direct.cpu"]
        + suites["guest"]
        + suites["versions"]
    )
    for route in ("direct", "linux"):
        guest = route == "linux"
        suites.setdefault("profile", []).append(route + ".setup")
        add(
            "profile",
            route + ".phases",
            "linux" if guest else "static",
            [
                "/usr/bin/probe" if guest else "libprobe.so",
                "phases",
                "/tmp/tree" if guest else "tree",
            ],
            match=r"(files=256\n){8}fork8=[0-9]+ exec1=[0-9]+ exec8=[0-9]+ walk8=[0-9]+",
        )
    suites.update(
        {
            "faults": ["faults.storage"],
            "crash": ["faults.crash"],
            "recovery": ["faults.recover"],
        }
    )
    return jobs, suites


# Independent requirements include programs and plugins opened after initial startup.
ELF_ROOTS = [
    "/usr/lib/aarch64-linux-gnu/libnss_hb.so.2",
    "/usr/bin/probe",
    "/usr/bin/hello",
    "/bin/sh",
    "/usr/bin/tcc",
    "/usr/bin/gcc",
    "/usr/bin/ld",
    "/usr/bin/as",
    "/usr/libexec/gcc/aarch64-linux-gnu/14/cc1",
    "/usr/libexec/gcc/aarch64-linux-gnu/14/collect2",
    "/usr/bin/g++",
    "/usr/libexec/gcc/aarch64-linux-gnu/14/cc1plus",
    "/usr/libexec/gcc/aarch64-linux-gnu/14/lto1",
    "/usr/libexec/gcc/aarch64-linux-gnu/14/liblto_plugin.so",
    *[
        "/usr/bin/" + name
        for name in """bash awk sed grep find xargs diff cmp tar gzip bzip2 xz zstd patch
        file make ninja cmake ctest perl m4 bison flex pkg-config git msgfmt ps getopt flock
        ls cp mv rm mkdir ln cat install sort env uname tr head tail readelf strip ranlib
        objcopy getconf iconv rg curl sqlite3 openssl rustc rustdoc cargo uv uvx""".split()
    ],
    "/opt/node/bin/node",
    "/opt/python/bin/python3",
    "/opt/go/bin/go",
    "/opt/go/pkg/tool/linux_arm64/compile",
    "/opt/go/pkg/tool/linux_arm64/link",
    "/opt/go/pkg/tool/linux_arm64/cgo",
    "/usr/lib/aarch64-linux-gnu/libsqlite3.so.0",
    *[
        "/opt/python/lib/python3.15/lib-dynload/"
        + name
        + ".cpython-315-aarch64-linux-gnu.so"
        for name in ("_sqlite3", "_multiprocessing", "_posixshmem")
    ],
]

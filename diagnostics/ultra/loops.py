"""Run one workload in a new private guest directory. Emit verified command timings."""

import hashlib
import json
import os
import resource
import select
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

rows = []
traces = {}
TRACE = {
    "npm.cached",
    "git.status",
    "rg.search",
    "ts.leaf",
    "ts.noop",
    "pytest.repeat",
    "go.reuse",
    "cargo.edit",
    "gyp.build",
    "wheel.install",
    "db.recover",
}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def write(name, data):
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)


def atomic(name, data):
    pending = Path(str(name) + ".new")
    write(pending, data)
    os.replace(pending, name)


def run(label, *cmd, expected=0, contains=None, **kw):
    if sys.argv[2:3] == ["--trace"] and label in TRACE:
        # Keep tracer output out of fixture stdout. The last line is its JSON.
        result = sp.run(
            ["./.calls", *cmd],
            check=False,
            capture_output=True,
            text=True,
            **kw,
        )
        check(result.returncode == expected, (label, result.stderr[-500:]))
        output, _, last = result.stdout.rstrip("\n").rpartition("\n")
        traces[label] = json.loads(last)
        check(traces[label]["exit"] == expected, label)
        if output:
            output += "\n"
        check(not contains or contains in output, label)
        return output

    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
    awake = time.monotonic_ns()
    result = sp.run(cmd, check=False, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, **kw)
    active = time.monotonic_ns() - awake
    wall = time.clock_gettime_ns(time.CLOCK_BOOTTIME) - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    check(
        result.returncode == expected and (not contains or contains in result.stdout),
        (label, result.returncode, result.stdout[-1600:]),
    )
    if label:
        rows.append(
            [
                label,
                wall // 1000,
                active // 1000,
                round(1e6 * (after.ru_utime - before.ru_utime)),
                round(1e6 * (after.ru_stime - before.ru_stime)),
                after.ru_minflt - before.ru_minflt,
                after.ru_majflt - before.ru_majflt,
                after.ru_nvcsw - before.ru_nvcsw,
                after.ru_nivcsw - before.ru_nivcsw,
                len(result.stdout.encode()),
                result.returncode,
            ]
        )
    return result.stdout


def rust():
    write("Cargo.toml", '[workspace]\nmembers=["lib","app"]\nresolver="2"\n')
    for member in ["app", "lib"]:
        write(
            member + "/Cargo.toml",
            f'[package]\nname="hb{member}"\nversion="0.1.0"\nedition="2021"\n'
            + ('[dependencies]\nhblib={path="../lib"}\n' if member == "app" else ""),
        )
    write("lib/src/lib.rs", "pub fn answer() -> u32 { 41 }\n")
    write("app/src/main.rs", 'fn main(){println!("{}", hblib::answer())}\n')
    cargo = ["cargo", "build", "--offline", "-j2"]
    run("cargo.clean", *cargo)
    path = "target/debug/hbapp"
    check(run(None, path).strip() == "41", "initial binary")
    run("cargo.noop", *cargo, "--locked")
    atomic("lib/src/lib.rs", "pub fn answer() -> u32 { 42 }\n")
    run("cargo.edit", *cargo, "--locked")
    check(run(None, path).strip() == "42", "stale Rust dependency")
    run("cargo.test", "cargo", "test", "--offline", "--locked", "-j2")


def golang():
    write(
        "go.mod",
        "module example.test/app\n\ngo 1.24\nrequire example.test/lib v0.0.0\nreplace example.test/lib => ./lib\n",
    )
    write("lib/go.mod", "module example.test/lib\n\ngo 1.24\n")
    write("lib/value.go", "package lib\nfunc Value() int { return 41 }\n")
    write(
        "main_test.go",
        'package app\nimport ("testing";"example.test/lib")\nfunc TestValue(t *testing.T){if lib.Value()!=42 { t.Fatal("wrong value") }}\n',
    )
    os.environ.update(GOPROXY="off", GOTOOLCHAIN="local")
    test = ["go", "test", "-p", "2", "-run", "^TestValue$", "./..."]
    run("go.red", *test, expected=1, contains="wrong value")
    atomic("lib/value.go", "package lib\nfunc Value() int { return 42 }\n")
    run("go.edit", *test, contains="ok")
    run("go.reuse", *test, contains="(cached)")
    atomic("lib/value.go", "package lib\nfunc Value() int { return 40 }\n")
    run("go.invalidate", *test, expected=1, contains="wrong value")


def python():
    run(
        "uv.venv",
        "uv",
        "venv",
        "--offline",
        "--no-python-downloads",
        "--system-site-packages",
        "--python",
        "/opt/python/bin/python3",
        ".venv",
    )
    write("sample.py", "value = 41\n")
    write(
        "test_sample.py",
        "from sample import value\ndef test_target(): assert value == 42\ndef test_excluded(): assert False\n",
    )
    cmd = [".venv/bin/python", "-B", "-m", "pytest", "-q", "-k", "target"]
    run("pytest.red", *cmd, expected=1, contains="1 failed, 1 deselected")
    atomic("sample.py", "value = 42\n")
    run("pytest.edit", *cmd, contains="1 passed, 1 deselected")
    run("pytest.repeat", *cmd, contains="1 passed, 1 deselected")
    run(
        "db.migrate",
        "sqlite3",
        "app.db",
        "PRAGMA journal_mode=WAL; BEGIN; CREATE TABLE items(n INTEGER); INSERT INTO items VALUES(41); COMMIT;",
        contains="wal",
    )
    run("db.rollback", "sqlite3", "app.db", "BEGIN; UPDATE items SET n=0; ROLLBACK;")
    run("db.reopen", "sqlite3", "app.db", "SELECT n+1 FROM items;", contains="42")


def checkout():
    # A real source tree plus ignored and untracked files. No user checkout.
    root = Path("/opt/go/src")
    shutil.copytree(root, "src", symlinks=True)
    write(
        ".gitignore", "/ignored/\n" + ("/.calls\n" if Path(".calls").exists() else "")
    )
    write("src/feature.txt", "value=41\n")
    run(None, "git", "init", "-q")
    run(None, "git", "add", "-f", "src", ".gitignore")
    run(
        None,
        "git",
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Initial",
    )
    check(len(run("git.files", "git", "ls-files").splitlines()) > 5000, "too few files")
    for i in range(250):
        write(f"ignored/{i}", "value=41")
    write("todo.txt", "later")
    check(
        run("git.status", "git", "status", "--porcelain") == "?? todo.txt\n", "ignored"
    )
    found = run("rg.search", "rg", "--threads", "2", "-l", "^value=41$")
    check(found.strip() == "src/feature.txt", found[:200])
    check(
        run("git.search", "git", "grep", "--threads=2", "-l", "^value=41$") == found,
        "search differs",
    )
    patch = "diff --git a/src/feature.txt b/src/feature.txt\n--- a/src/feature.txt\n+++ b/src/feature.txt\n@@ -1 +1 @@\n-value=41\n+value=42\n"
    run(
        "patch.reject",
        "git",
        "apply",
        "-",
        input=patch.replace("41", "40"),
        expected=1,
        contains="does not apply",
    )
    check(
        os.pread((fd := os.open("src/feature.txt", os.O_RDONLY)), 2, 6) == b"41",
        "partial read",
    )
    run("patch.apply", "git", "apply", "-", input=patch)
    check(os.pread(fd, 2, 6) == b"41", "old descriptor")
    os.close(fd)
    check(Path("src/feature.txt").read_text() == "value=42\n", "patch")
    check(
        run("git.diff", "git", "diff", "--name-only") == "src/feature.txt\n",
        "wrong diff",
    )


def web():
    write("package.json", '{"name":"hb-workspace","private":true}')
    write("pnpm-workspace.yaml", "packages:\n  - packages/*\n")
    for name in ["core", "client", "server"]:
        dep = {} if name == "core" else {"@fixture/core": "workspace:*"}
        write(
            f"packages/{name}/package.json",
            json.dumps(
                {
                    "name": "@fixture/" + name,
                    "version": "1.0.0",
                    "main": "dist/index.js",
                    "dependencies": dep,
                }
            ),
        )
        write(
            f"packages/{name}/tsconfig.json",
            json.dumps(
                {
                    "compilerOptions": {
                        "strict": True,
                        "target": "ES2022",
                        "module": "commonjs",
                        "composite": True,
                        "outDir": "dist",
                        "rootDir": "src",
                    },
                    "include": ["src/*.ts"],
                    "references": [] if not dep else [{"path": "../core"}],
                }
            ),
        )
        if dep:
            write(
                f"packages/{name}/src/index.ts",
                'import {value} from "@fixture/core"; export const total = value+1;\n',
            )
    core = "packages/core/src/index.ts"
    leaf = "packages/client/src/index.ts"
    write(core, "export const value = 40;\n")
    write(
        "tsconfig.json",
        json.dumps(
            {
                "files": [],
                "references": [{"path": "packages/" + n} for n in ("client", "server")],
            }
        ),
    )
    pnpm = ["pnpm", "install", "--offline", "--ignore-scripts"]
    run("pnpm.lock", *pnpm, "--lockfile-only")
    run("pnpm.frozen", *pnpm, "--frozen-lockfile")
    tsc = ["tsc", "-b", "--pretty", "false"]
    run("ts.clean", *tsc)
    run("ts.noop", *tsc)
    js = Path("packages/server/dist/index.js")
    old = js.stat().st_mtime_ns
    atomic(leaf, Path(leaf).read_text().replace("+1", "+2"))
    run("ts.leaf", *tsc)
    check(js.stat().st_mtime_ns == old, "rebuilt unrelated app")
    run("js.syntax", "node", "--check", str(js))
    write(
        "test.cjs",
        """const test = require('node:test')
const assert = require('node:assert/strict')
test('clients',()=>{assert.equal(require('./packages/client').total,43)
assert.equal(require('./packages/server').total,42)})
""",
    )
    run("node.red", "node", "--test", "test.cjs", expected=1, contains="ERR_ASSERTION")
    atomic(core, "export const value = 41;\n")
    run("ts.shared", *tsc)
    run("node.green", "node", "--test", "test.cjs", contains="pass 1")
    hashes = [
        hashlib.sha256(p.read_bytes()).digest()
        for p in sorted(Path("packages").glob("*/dist/index.js"))
    ]
    run("ts.force", *tsc, "--force")
    check(
        hashes
        == [
            hashlib.sha256(p.read_bytes()).digest()
            for p in sorted(Path("packages").glob("*/dist/index.js"))
        ],
        "stale output",
    )
    m = Path("packages/server/package.json")
    spec = json.loads(m.read_bytes())
    spec["dependencies"]["@fixture/client"] = "workspace:*"
    atomic(m, json.dumps(spec))
    run(
        "pnpm.stale",
        *pnpm,
        "--frozen-lockfile",
        expected=1,
        contains="OUTDATED_LOCKFILE",
    )
    run("pnpm.repair", *pnpm, "--no-frozen-lockfile")
    check(
        Path("packages/server/node_modules/@fixture/client").is_dir(),
        "missing workspace",
    )
    write(
        "watch.cjs",
        """const fs=require('node:fs'),http=require('node:http'),assert=require('node:assert/strict')
const timeout=setTimeout(()=>process.exit(2),15000)
const source='./packages/core/dist/index.js'
let value=require(source).value
let watcher
const server=http.createServer((req,res)=>res.end(String(value+1)))
server.listen(0,'127.0.0.1',async()=>{
 const url='http://127.0.0.1:'+server.address().port
 assert.equal(await (await fetch(url)).text(),'42')
 watcher=fs.watch('./packages/core/dist',(event,file)=>{
   if(file!=='index.js')return
   watcher.close()
   delete require.cache[require.resolve(source)]
   value=require(source).value
   fetch(url).then(r=>r.text()).then(s=>{assert.equal(s,'43');server.close();clearTimeout(timeout);console.log('reloaded')})
 })
 fs.writeFileSync(source+'.new','exports.value=42;')
 fs.renameSync(source+'.new',source)
})
""",
    )
    run("watch.http", "node", "watch.cjs", contains="reloaded")


def native():
    write(
        "binding.gyp",
        json.dumps({"targets": [{"target_name": "answer", "sources": ["answer.c"]}]}),
    )
    write(
        "answer.c",
        """#include <node_api.h>
NAPI_MODULE_INIT() {
    napi_value n;
    napi_create_int32(env,42,&n);
    return n;
}
""",
    )
    gyp = [
        "node",
        "/opt/node/lib/node_modules/npm/node_modules/node-gyp/bin/node-gyp.js",
    ]
    headers = (
        "--dist-url=http://127.0.0.1:1"
        if "--cached-headers" in sys.argv[2:]
        else "--nodedir=/opt/node"
    )
    run("gyp.build", *gyp, "rebuild", headers, "-j", "2")
    run(
        "gyp.load",
        "node",
        "-e",
        "require('node:assert/strict').equal(require('./build/Release/answer.node'),42)",
    )
    write(
        "pyproject.toml",
        '[build-system]\nrequires=[]\nbuild-backend="backend"\nbackend-path=["."]\n',
    )
    write(
        "forty.c",
        """#include <Python.h>
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT,"forty",NULL,-1,NULL};
PyMODINIT_FUNC PyInit_forty(void) {
    PyObject *module=PyModule_Create(&def);
    if(module) PyModule_AddIntConstant(module,"answer",42);
    return module;
}
""",
    )
    write(
        "backend.py",
        r"""import base64, hashlib, subprocess, sysconfig, zipfile
from pathlib import Path
def build_wheel(wheel_directory,config_settings=None,metadata_directory=None):
    tag='cp315-cp315-linux_aarch64'
    name='forty-1.0-'+tag+'.whl'
    ext='forty'+sysconfig.get_config_var('EXT_SUFFIX')
    subprocess.run(['gcc','-fPIC','-shared','-I'+sysconfig.get_path('include'),'forty.c','-o',ext],check=True)
    dist='forty-1.0.dist-info/'
    files={ext:Path(ext).read_bytes(),dist+'METADATA':b'Metadata-Version: 2.1\nName: forty\nVersion: 1.0\n',
           dist+'WHEEL':('Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: '+tag+'\n').encode()}
    record=''
    with zipfile.ZipFile(Path(wheel_directory)/name,'w') as archive:
        for path,data in files.items():
            archive.writestr(path,data)
            h=base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')
            record+=f'{path},sha256={h},{len(data)}\n'
        archive.writestr(dist+'RECORD',record+dist+'RECORD,,\n')
    return name
""",
    )
    run(
        "wheel.build",
        "python3",
        "-m",
        "pip",
        "wheel",
        "--no-index",
        "--no-build-isolation",
        "-w",
        "wheelhouse",
        ".",
    )
    (wheel,) = Path("wheelhouse").glob("*.whl")
    run(
        "wheel.install",
        "uv",
        "pip",
        "install",
        "--offline",
        "--target",
        "installed",
        str(wheel),
    )
    run(
        "wheel.import",
        "python3",
        "-I",
        "-c",
        "import sys;sys.path.insert(0,'installed');import forty;assert forty.answer==42",
    )


def registry():
    import http.server
    import io
    import tarfile
    import threading

    payloads = {}
    names = [f"fixture-{i}" for i in range(96)]
    for name in names:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz", compresslevel=1) as tar:
            for path, body in [
                ("package.json", json.dumps({"name": name, "version": "1.0.0"})),
                ("index.js", "module.exports=1"),
            ]:
                info = tarfile.TarInfo("package/" + path)
                info.size = len(body)
                tar.addfile(info, io.BytesIO(body.encode()))
        payloads[name] = buffer.getvalue()

    class Registry(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = self.path.split("/")[1]
            if name not in payloads:
                return self.send_error(404)
            data = payloads[name]
            archive = self.path.endswith(".tgz")
            if not archive:
                data = json.dumps(
                    {
                        "name": name,
                        "dist-tags": {"latest": "1.0.0"},
                        "versions": {
                            "1.0.0": {
                                "name": name,
                                "version": "1.0.0",
                                "dist": {
                                    "tarball": url + name + "/-/package.tgz",
                                    "shasum": hashlib.sha1(data).hexdigest(),
                                },
                            }
                        },
                    }
                ).encode()
            self.send_response(200)
            self.send_header(
                "Content-Type",
                "application/octet-stream" if archive else "application/json",
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = http.server.HTTPServer(("127.0.0.1", 0), Registry)
    url = f"http://127.0.0.1:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        write(
            "package.json",
            json.dumps(
                {
                    "name": "test-root",
                    "private": True,
                    "dependencies": dict.fromkeys(names, "1.0.0"),
                    "scripts": {"postinstall": "node post.cjs"},
                }
            ),
        )
        write(
            "post.cjs",
            """const fs=require('node:fs')
fs.writeFileSync('post.marker','started')
if(fs.existsSync('interrupt')) setInterval(()=>{},1000)
else fs.writeFileSync('post.marker','finished')
""",
        )
        flags = [
            "--no-fund",
            "--no-audit",
            "--fetch-retries=0",
            "--cache",
            ".npm",
            "--registry",
            url,
            "--maxsockets=4",
        ]
        run(
            "npm.resolve",
            "npm",
            "install",
            "--package-lock-only",
            "--ignore-scripts",
            *flags,
        )
        original = Path("package-lock.json").read_bytes()
        run("npm.cold", "npm", "ci", *flags)
        check(Path("post.marker").read_text() == "finished", "missing lifecycle")
    finally:
        server.shutdown()
        server.server_close()
    Path("post.marker").unlink()
    write("interrupt", "")
    child = sp.Popen(
        ["npm", "ci", "--offline", *flags], start_new_session=True, stdout=sp.DEVNULL
    )
    try:
        for _ in range(3000):
            if Path("post.marker").exists() or child.poll() is not None:
                break
            time.sleep(0.02)
        check(
            child.poll() is None and Path("post.marker").read_text() == "started",
            "interrupt point",
        )
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
        child.wait()
    check(child.returncode == -signal.SIGKILL, "missed interruption")
    Path("interrupt").unlink()
    run("npm.retry", "npm", "ci", "--offline", *flags)
    check(
        Path("post.marker").read_text() == "finished"
        and Path("package-lock.json").read_bytes() == original,
        "stale lifecycle or lock",
    )
    run("npm.cached", "npm", "ci", "--offline", *flags)
    run(
        "npm.check",
        "node",
        "-e",
        "let n=0;for(let i=0;i<96;i++)n+=require('fixture-'+i);if(n!==96)process.exit(1)",
    )


def storage():
    # Keep both the server and its SQLite WAL open while another thread reads.
    write(
        "service.py",
        """import http.server, sqlite3, threading, urllib.request, concurrent.futures
db = sqlite3.connect("service.db")
assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
db.executescript("CREATE TABLE counter(n); INSERT INTO counter VALUES(41);")
class Read(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        reader = sqlite3.connect("file:service.db?mode=ro", uri=True, timeout=1)
        n = reader.execute("SELECT n FROM counter").fetchone()[0]
        reader.close()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(str(n).encode())
with http.server.ThreadingHTTPServer(("127.0.0.1",0),Read) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url = "http://127.0.0.1:%s/" % server.server_port
    def get(_):
        with urllib.request.urlopen(url,timeout=10) as r: return int(r.read())
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE counter SET n=42")
        assert list(pool.map(get,range(16))) == [41]*16
        db.commit()
        assert list(pool.map(get,range(16))) == [42]*16
    server.shutdown()
db.close()
print("snapshot verified")
""",
    )
    run("db.http", "python3", "-I", "service.py", contains="snapshot verified")
    # Terminate an actual writer after acquiring its lock and making a change.
    with sp.Popen(
        ["sqlite3", "service.db"], stdin=sp.PIPE, stdout=sp.PIPE, text=True
    ) as writer:
        try:
            writer.stdin.write(
                "BEGIN IMMEDIATE; UPDATE counter SET n=0;\n.print ready\n"
            )
            writer.stdin.flush()
            check(select.select([writer.stdout], [], [], 10)[0], "no writer response")
            check(writer.stdout.readline().strip() == "ready", "writer not ready")
            run(
                "db.busy",
                "sqlite3",
                "service.db",
                "BEGIN IMMEDIATE;",
                expected=5,
                contains="database is locked",
            )
        finally:
            writer.terminate()
            writer.wait(timeout=10)
        check(writer.returncode == -signal.SIGTERM, "writer not cancelled")
    check(
        run(
            "db.recover",
            "sqlite3",
            "service.db",
            "BEGIN IMMEDIATE; SELECT n FROM counter; COMMIT; PRAGMA integrity_check;",
        )
        == "42\nok\n",
        "uncommitted value leaked",
    )


def eslint():
    """Additional online run. Supply a compressed, checked-in npm lock."""

    import base64
    import gzip

    lock = gzip.decompress(base64.b64decode(sys.argv[2]))
    metadata = json.loads(lock)["packages"][""]
    write("package.json", json.dumps(dict(metadata, private=True)))
    Path("package-lock.json").write_bytes(lock)
    ci = [
        "npm",
        "ci",
        "--cache",
        ".npm",
        "--ignore-scripts",
        "--no-audit",
        "--no-fund",
        "--fetch-retries=1",
        "--maxsockets=4",
    ]
    run("eslint.fetch", *ci)
    run("eslint.offline", *ci, "--offline")
    check(Path("package-lock.json").read_bytes() == lock, "changed lockfile")
    write(
        "eslint.config.cjs",
        'module.exports=[{rules:{"no-unused-vars":"error","no-undef":"error"}}]',
    )
    for i in range(256):
        write(f"packages/p{i % 4}/file{i}.js", f"export const n={i}\n")
    path = "packages/p0/file0.js"
    cmd = [
        "./node_modules/.bin/eslint",
        "--cache",
        "--cache-strategy",
        "content",
        "packages",
    ]
    run("eslint.clean", *cmd)
    run("eslint.reuse", *cmd)
    atomic(path, "const hidden = 42\n")
    run("eslint.reject", *cmd, expected=1, contains="no-unused-vars")
    atomic(path, "export const n=42\n")
    run("eslint.edit", *cmd)


def main(name):
    with tempfile.TemporaryDirectory(dir="/work") as folder:
        os.chdir(folder)
        try:
            tracing = sys.argv[2:3] == ["--trace"]
            if tracing:
                run(
                    None,
                    "gcc",
                    "-O2",
                    "-x",
                    "c",
                    "-",
                    "-o",
                    ".calls",
                    input=sys.argv[3],
                )
            {
                f.__name__: f
                for f in (
                    python,
                    rust,
                    golang,
                    web,
                    checkout,
                    native,
                    registry,
                    storage,
                    eslint,
                )
            }[name]()
            print(
                json.dumps(
                    {"workload": name, "traces": traces}
                    if tracing
                    else {"workload": name, "measurements": rows},
                    separators=(",", ":"),
                )
            )
        finally:
            os.chdir("/work")


if __name__ == "__main__":
    main(sys.argv[1])

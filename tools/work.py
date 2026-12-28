"""Host side of the private, debuggable workspace experiment."""

import argparse
import hashlib
import io
import json
import re
import shlex
import shutil
import subprocess as sp
import sys
import time
import uuid
import zipfile
from pathlib import Path

import build

PKG = "dev.hyperbionic.workbench"
OUT = build.OUT / "workbench"
SOURCE = build.ROOT / "experiments/workbench"


def package():
    lib = OUT / "lib/arm64-v8a"
    assets = OUT / "assets"
    lib.mkdir(parents=True, exist_ok=True)
    assets.mkdir(exist_ok=True)
    for name in ("libhb.so", "libtawcroot.so"):
        shutil.copy2(build.lib / name, lib / name)
    m = json.loads((build.ASSETS / "manifest.json").read_text())
    meta = {
        "image": m["image"],
        "size": m["size"],
        "env": m["jobs"]["linux.setup"]["env"],
    }
    (assets / "manifest.json").write_text(json.dumps(meta))
    shutil.copy2(SOURCE / "controller.py", assets)
    source = OUT / "app"
    shutil.copytree(build.ROOT / "app", source, dirs_exist_ok=True)
    shutil.copytree(SOURCE, source, dirs_exist_ok=True)
    build.package(OUT, source=source, payload=("manifest.json", "controller.py"))


def identifier(value):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}", value):
        raise ValueError("invalid name")
    return value


def archive(request, source=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as z:

        def add(key, data, mode=0o644):
            entry = zipfile.ZipInfo(key)
            entry.external_attr = mode << 16
            z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)

        add("request.json", json.dumps(request, sort_keys=True).encode())
        if source:
            if not source.is_dir() or source.is_symlink():
                raise ValueError("invalid project")
            for p in sorted(source.rglob("*")):
                if p.is_symlink():
                    raise ValueError(f"symlink: {p}")
                if p.is_dir():
                    continue
                if not p.is_file():
                    raise ValueError(f"not a regular file: {p}")
                add(
                    "src/" + p.relative_to(source).as_posix(),
                    p.read_bytes(),
                    p.stat().st_mode & 0o777,
                )
    return output.getvalue()


class Client:
    def __init__(self, serial):
        self.adb = ["adb", "-s", serial]
        self.image = json.loads((OUT / "assets/manifest.json").read_text())["image"]
        self.prefix = f"cd files/g-{self.image}/rootfs/work/.jobs || exit 1; "

    def shell(self, script, data=b"", jobs=True):
        cmd = shlex.join(
            ["run-as", PKG, "sh", "-ec", (self.prefix if jobs else "") + script]
        )
        return sp.check_output(self.adb + ["shell", "-T", cmd], input=data)

    def worker(self):
        return (
            self.shell(
                f"""
        state=$(cat files/worker 2>/dev/null || echo stopped)
        case "$state" in
          ready*) if test "$state" != "ready $(pidof {PKG})"; then state=interrupted; fi ;;
        esac
        echo "$state"
        """,
                jobs=False,
            )
            .decode()
            .strip()
        )

    def submit(self, job, seconds, request, source=None):
        identifier(job)
        if not 1 <= seconds <= 86400:
            raise ValueError("invalid timeout")
        data = archive(request, source)
        digest = hashlib.sha256(data).hexdigest()
        self.shell(
            f"""
        tmp=$(mktemp -d .incoming.XXXXXX)
        trap 'rm -rf "$tmp"' EXIT
        cat > "$tmp/request.zip"
        test "$(sha256sum "$tmp/request.zip" | cut -d' ' -f1)" = {digest}
        echo {seconds} > "$tmp/seconds"
        echo {digest} > "$tmp/sha"
        if ! mv -T "$tmp" {job} 2>/dev/null; then
          test "$(cat {job}/sha)" = {digest} && test "$(cat {job}/seconds)" = {seconds} || exit 42
        fi
        if ! test -f {job}/status; then touch .pending/{job}; fi
        """,
            data,
        )
        print(job, flush=True)

    def status(self, job):
        identifier(job)
        raw = self.shell(
            f'test -d {job}; if test -e {job}/status; then cat {job}/status; else echo "{{\\"state\\":\\"queued\\"}}"; fi'
        )
        result = json.loads(raw)
        if result["state"] in ("queued", "running"):
            state = self.worker()
            if not state.startswith("ready "):
                result.update(
                    state="interrupted" if result["state"] == "running" else "offline",
                    worker=state,
                )
        return result

    def wait(self, job):
        while True:
            status = self.status(job)
            if status["state"] not in ("queued", "running"):
                return status
            time.sleep(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial")
    parser.add_argument("--id", default=uuid.uuid4().hex)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument(
        "action",
        choices=[
            "build",
            "install",
            "start",
            "stop",
            "worker",
            "import",
            "run",
            "status",
            "wait",
            "log",
            "cancel",
            "list",
            "export",
        ],
    )
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    action = args.action
    if action == "build":
        return package()
    if not args.serial:
        parser.error("--serial required")
    c = Client(args.serial)
    if action == "install":
        if (
            sp.run(
                c.adb + ["shell", "pidof", PKG], check=False, capture_output=True
            ).returncode
            == 0
        ):
            raise RuntimeError("stop the worker before reinstalling")
        return sp.check_call(
            c.adb + ["install", "-r", "--no-incremental", str(OUT / "hyperbionic.apk")]
        )
    if action == "start":
        sp.check_call(
            c.adb
            + [
                "shell",
                f"if pidof {PKG} >/dev/null; then exit 1; fi; am instrument {PKG}/dev.hyperbionic.lab.Workbench",
            ]
        )
        for _ in range(60):
            time.sleep(1)
            state = c.worker()
            if state.startswith("ready "):
                print(state)
                return
            if state.startswith("error "):
                raise RuntimeError(state)
        raise TimeoutError("worker did not start")
    if action == "worker":
        print(c.worker())
        return
    if action == "stop":
        c.shell("touch files/stop", jobs=False)
        return
    if action == "list":
        print(c.shell("ls -1").decode())
        return
    if not args.args:
        parser.error("project or job ID required")
    target = identifier(args.args[0])
    rest = args.args[1:]
    if action in ("status", "wait"):
        print(json.dumps(c.status(target) if action == "status" else c.wait(target)))
        return
    if action == "log":
        if args.offset < 0:
            parser.error("negative offset")
        sys.stdout.buffer.write(
            c.shell(
                f"test -d {target}; if test -f {target}/log; then tail -c +{args.offset + 1} {target}/log; fi"
            )
        )
        return
    if action == "cancel":
        c.shell(f"test -f {target}/request.zip; touch {target}/cancel")
        return
    req = {"action": action, "project": target}
    source = None
    if action == "import":
        (folder,) = rest
        source = Path(folder)
    elif action == "run":
        if not rest:
            parser.error("command required")
        req["argv"] = rest
    elif action == "export":
        req["file"], destination = rest
    if not c.worker().startswith("ready "):
        raise RuntimeError("start the worker before submitting")
    c.submit(args.id, args.timeout, req, source)
    if args.wait or action != "run":
        status = c.wait(args.id)
        print(json.dumps(status), flush=True)
        if action == "run":
            sys.stdout.buffer.write(
                c.shell(f"if test -f {args.id}/log; then cat {args.id}/log; fi")
            )
        if status["state"] != "done":
            sys.exit(1)
        if action == "export":
            data = c.shell(f"cat {args.id}/artifact")
            if hashlib.sha256(data).hexdigest() != status["stdout"].strip():
                raise ValueError("export hash mismatch")
            Path(destination).write_bytes(data)


if __name__ == "__main__":
    main()

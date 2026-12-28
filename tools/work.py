"""Host side of the private, debuggable workspace experiment."""

import argparse
import contextlib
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
import zlib
from pathlib import Path

import build

PKG = "dev.hyperbionic.workbench"
OUT = build.OUT / "workbench"
SOURCE = build.ROOT / "experiments/workbench"


def package(lab_apk=None):
    lib = OUT / "lib/arm64-v8a"
    assets = OUT / "assets"
    lib.mkdir(parents=True, exist_ok=True)
    assets.mkdir(exist_ok=True)
    for name in ("libhb.so", "libtawcroot.so"):
        shutil.copy2(build.lib / name, lib / name)
    if lab_apk:
        with zipfile.ZipFile(lab_apk) as lab:
            m = json.loads(lab.read("assets/manifest.json"))
    else:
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


def retryable(error):
    # A missing job or generation (44), conflicting request (42), and
    # failed log snapshot (75) are not transport outages.
    return isinstance(error, sp.TimeoutExpired) or error.returncode in (1, 255)


class Client:
    def __init__(self, serial, reconnect=None, session=""):
        if len(session) > 32:
            raise ValueError("session name too long")
        self.files = "files/s-" + identifier(session) if session else "files"
        self.instrument_args = f"-e session {session} " if session else ""
        self.reconnect = reconnect
        key = hashlib.sha256(json.dumps([serial, session]).encode()).hexdigest()
        self.cache = build.ROOT / ".cache" / "observations" / key
        self.adb = ["adb", "-s", serial]
        # A second host can attach without the original APK or build directory.
        self.prefix = (
            f"cd {self.files} || exit 44; "
            + """
        generation=$(cat active) || exit 44
        case "$generation" in g-*) ;; *) exit 44 ;; esac
        case "${generation#g-}" in *[!0-9a-f]*) exit 44 ;; esac
        test "${#generation}" -eq 66 || exit 44
        cd "$generation/rootfs/work/.jobs" || exit 44
        """
        )

    def shell(self, script, data=b"", jobs=True, timeout=None):
        cmd = shlex.join(
            ["run-as", PKG, "sh", "-ec", (self.prefix if jobs else "") + script]
        )
        return sp.check_output(
            self.adb + ["shell", "-T", cmd], input=data, timeout=timeout
        )

    def worker(self):
        return (
            self.shell(
                f"""
        state=$(cat {self.files}/worker 2>/dev/null || echo stopped)
        case "$state" in
          ready*) if test "$state" != "ready $(pidof {PKG})"; then state=interrupted; fi ;;
          recovering*) if test "$state" != "recovering $(pidof {PKG}:recovery)"; then state=interrupted; fi ;;
        esac
        if test "$state" = interrupted && test -f {self.files}/scheduled; then state=pending; fi
        echo "$state"
        """,
                jobs=False,
                timeout=30,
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
        print(job, flush=True)
        self.shell(
            f"""
        tmp=$(mktemp -d .incoming.XXXXXX)
        trap 'rm -rf "$tmp"' EXIT
        cat > "$tmp/request.zip"
        test "$(sha256sum "$tmp/request.zip" | cut -d' ' -f1)" = {digest}
        echo {seconds} > "$tmp/seconds"
        echo {digest} > "$tmp/sha"
        touch "$tmp/ready"
        if ! mv -T "$tmp" {job} 2>/dev/null; then
          test "$(cat {job}/sha)" = {digest} && test "$(cat {job}/seconds)" = {seconds} || exit 42
        fi
        """,
            data,
        )

    def status(self, job):
        identifier(job)
        raw = self.shell(
            f"""
        test -f {job}/request.zip || exit 44
        if test -f {job}/status; then cat {job}/status; else printf '{{"state":"queued"}}'; fi
        echo
        if test -f {job}/progress; then cat {job}/progress; else printf '{{}}'; fi
        echo
        """,
            timeout=30,
        )
        record, separator, snapshot = raw.partition(b"\n")
        if not separator:
            raise ValueError("incomplete job record")
        status = json.loads(record.decode("utf-8"))
        # The heartbeat can be torn by a reboot even when the durable claim
        # and worker identity remain readable. Never infer success from it.
        try:
            progress = json.loads(snapshot.decode("utf-8"))
        except ValueError:
            progress = None
        if not isinstance(progress, dict):
            progress = None
            status["progressError"] = "unreadable heartbeat"
        status.setdefault("id", job)
        if progress:
            status["progress"] = progress
        if status["state"] in ("queued", "running"):
            state = self.worker()
            if state.startswith("recovering ") or state in ("starting", "pending"):
                status.update(state="recovering", worker=state)
            elif not state.startswith("ready ") or (
                "workerPid" in status and state != f"ready {status['workerPid']}"
            ):
                status.update(
                    state="interrupted" if status["state"] == "running" else "offline",
                    worker=state,
                )
        self.remember(job, status)
        return status

    def remember(self, job, status):
        # Never cache stdout, stderr, arguments or project files.
        fields = (
            "state",
            "startedMs",
            "finishedMs",
            "timeoutSeconds",
            "image",
            "workerPid",
            "attempt",
            "progress",
        )
        snapshot = {k: status[k] for k in fields if k in status}
        snapshot["observedMs"] = time.time_ns() // 1000000
        tmp = self.cache / ("." + uuid.uuid4().hex)
        try:
            self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp.write_text(json.dumps(snapshot))
            tmp.replace(self.cache / job)
        except OSError:
            # Cache availability must not affect observation of a live job.
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)

    def disconnected(self, job):
        result = {"id": identifier(job), "state": "disconnected"}
        with contextlib.suppress(OSError, ValueError):
            result["lastKnown"] = json.loads((self.cache / job).read_text())
        return result

    def snapshot(self, job):
        try:
            return self.status(job)
        except (sp.TimeoutExpired, sp.CalledProcessError) as error:
            if not retryable(error):
                raise
            return self.disconnected(job)

    def events(self, job, start=0):
        """Return complete records at or beyond the zero-based cursor."""
        identifier(job)
        if not isinstance(start, int) or not 0 <= start < 2**63 - 1:
            raise ValueError("invalid event position")
        raw = self.shell(
            f"test -d {job} || exit 44; if test -f {job}/events; then tail -n +{start + 1} {job}/events; fi",
            timeout=30,
        )
        # A concurrent append may end in an incomplete line. Re-read that
        # position on the next poll. Legacy records have no position or CRC.
        complete = raw[: raw.rfind(b"\n") + 1]
        for position, line in enumerate(complete.splitlines(), start):
            row = json.loads(line)
            if "v" in row:
                checksum = row.pop("crc32")
                data = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
                if (
                    row["v"] != 1
                    or row["position"] != position
                    or zlib.crc32(data) != checksum
                ):
                    raise ValueError("invalid action record")
        return complete

    def log(self, job, offset):
        identifier(job)
        if not 0 <= offset < 2**63 - 1:
            raise ValueError("invalid log offset")
        # A failed read during rotation is discarded in full. Read the next
        # snapshot from the same absolute offset, never splice partial data.
        script = f"""
        cd {job} || exit 44
        if test -f log; then echo 0; tail -c +{offset + 1} log; exit; fi
        segments=$(for f in log.[0-9]*; do
            if test -f "$f"; then echo "${{f#log.}}"; fi
        done | sort -n)
        set -- $segments
        echo "${{1:-0}}"
        for start do
            skip=$(({offset} - start))
            if test "$skip" -lt 0; then skip=0; fi
            tail -c +$((skip+1)) "log.$start" || exit 75
        done
        """
        for attempt in range(3):
            try:
                first, body = self.shell(script, timeout=60).split(b"\n", 1)
                return max(offset, int(first)), body
            except sp.CalledProcessError as e:
                if e.returncode != 75 or attempt == 2:
                    raise

    def observe(self, job, read):
        """Retry reads only. A missing transport never triggers a new submission."""
        deadline = None
        delay = 2
        while True:
            try:
                result = read()
                if deadline is not None:
                    print(f"{job}: reconnected", file=sys.stderr)
                return result
            except (sp.TimeoutExpired, sp.CalledProcessError) as error:
                if not retryable(error):
                    raise
                if deadline is None:
                    deadline = time.monotonic() + (
                        float("inf") if self.reconnect is None else self.reconnect
                    )
                    print(
                        json.dumps(self.disconnected(job)), file=sys.stderr, flush=True
                    )
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SystemExit(
                        f"Cannot observe {job}. Reattach with wait {job}. Job state unknown."
                    ) from error
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, 30)
                serial = self.adb[-1]
                if re.fullmatch(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}:[0-9]{1,5}", serial):
                    try:
                        sp.run(
                            ["adb", "connect", serial],
                            capture_output=True,
                            check=False,
                            timeout=15,
                        )
                    except sp.TimeoutExpired:
                        pass

    def emit(self, job, offset):
        start, data = self.observe(job, lambda: self.log(job, offset))
        if start > offset:
            print(
                f"{job}: log rotated, skipped bytes {offset}..{start - 1}",
                file=sys.stderr,
            )
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        return start + len(data)

    def wait(self, job, follow=False, offset=0):
        last_stage = None
        next_update = 0
        while True:
            status = self.observe(job, lambda: self.status(job))
            done = status["state"] not in ("queued", "running", "recovering")
            if follow and (
                done or status.get("progress", {}).get("logEnd", offset + 1) > offset
            ):
                offset = self.emit(job, offset)
            if done:
                return status
            if follow:
                progress = status.get("progress", {})
                stage = progress.get("stage", status["state"])
                if stage != last_stage or time.monotonic() >= next_update:
                    print(
                        json.dumps(
                            {
                                "id": job,
                                "state": status["state"],
                                "offset": offset,
                                "progress": progress,
                            }
                        ),
                        file=sys.stderr,
                        flush=True,
                    )
                    last_stage = stage
                    next_update = time.monotonic() + 30
            time.sleep(30 if status.get("worker") == "pending" else 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial")
    parser.add_argument(
        "--session", default="", help="separate named Workbench storage"
    )
    parser.add_argument(
        "--lab-apk", type=Path, help="build against this signed lab image"
    )
    parser.add_argument("--id", default=uuid.uuid4().hex)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--wait", action="store_true")
    parser.add_argument(
        "--reconnect",
        type=int,
        help="ADB reconnect window in seconds (default: keep observing)",
    )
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
            "plan",
            "follow",
            "events",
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
        return package(args.lab_apk)
    if not args.serial:
        parser.error("--serial required")
    c = Client(args.serial, args.reconnect, args.session)
    if action == "start" and c.worker().startswith("recovering "):
        raise RuntimeError(
            "wait for the recovering worker before starting or reinstalling"
        )
    if action == "install":
        if sp.run(
            c.adb + ["shell", "pm", "path", PKG], capture_output=True, check=False
        ).stdout.strip() and c.worker().startswith(("recovering ", "pending")):
            raise RuntimeError("wait for recovery before reinstalling")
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
                f"if pidof {PKG} >/dev/null; then exit 1; fi; am instrument {c.instrument_args}{PKG}/dev.hyperbionic.lab.Workbench",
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
        c.shell(f"touch {c.files}/stop", jobs=False)
        return
    if action == "list":
        print(c.shell("ls -1").decode())
        return
    if not args.args:
        parser.error("project or job ID required")
    target = identifier(args.args[0])
    rest = args.args[1:]
    if action in ("status", "wait", "follow"):
        result = (
            c.snapshot(target)
            if action == "status"
            else c.wait(target, action == "follow", args.offset)
        )
        print(json.dumps(result), file=sys.stderr if action == "follow" else sys.stdout)
        if result["state"] == "disconnected":
            sys.exit(2)
        if action != "status" and result["state"] != "done":
            sys.exit(1)
        return
    if action == "events":
        if len(rest) > 1 or (rest and not re.fullmatch("[0-9]{1,18}", rest[0])):
            parser.error("events takes a job ID and optional zero-based position")
        position = int(rest[0]) if rest else 0
        sys.stdout.buffer.write(c.observe(target, lambda: c.events(target, position)))
        return
    if action == "log":
        c.emit(target, args.offset)
        return
    if action == "cancel":
        c.shell(f"test -f {target}/request.zip; touch {target}/cancel")
        return
    req = {"action": action, "project": target}
    source = None
    if action == "import":
        (folder,) = rest
        source = Path(folder)
    elif action == "plan":
        (filename,) = rest
        req["stages"] = json.loads(Path(filename).read_text())
    elif action == "run":
        if not rest:
            parser.error("command required")
        req["argv"] = rest
    elif action == "export":
        req["file"], destination = rest
    if not c.worker().startswith("ready "):
        raise RuntimeError("start the worker before submitting")
    c.submit(args.id, args.timeout, req, source)
    if args.wait or action not in ("run", "plan"):
        status = c.wait(args.id)
        print(json.dumps(status), flush=True)
        if action in ("run", "plan"):
            c.emit(args.id, 0)
        if status["state"] != "done":
            sys.exit(1)
        if action == "export":
            data = c.shell(f"cat {args.id}/artifact")
            if hashlib.sha256(data).hexdigest() != status["stdout"].strip():
                raise ValueError("export hash mismatch")
            Path(destination).write_bytes(data)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except sp.CalledProcessError as e:
        if e.returncode == 44:
            sys.exit("Job or workspace unavailable. Check the device, session and ID.")
        if e.returncode == 42:
            sys.exit("Job ID already used for a different request or deadline.")
        sys.exit(
            f"ADB command failed ({e.returncode}). Check job status before retrying."
        )

"""Host CLI for Hyperbionic's unified non-debuggable Foreground Service.

Discovers the loopback control endpoint and per-process 256-bit bearer token
through the shell-only WorkProvider (`Binder.getCallingUid() == SHELL_UID`),
then talks HTTP/1.1 over `adb forward`. Requires no `android:debuggable="true"`,
no `adb run-as`, no `am instrument`, and no duplicate rootfs extraction.
"""

import argparse
import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import select
import shutil
import signal
import socket
import struct
import subprocess as sp
import sys
import termios
import threading
import time
import tty
import urllib.parse
import uuid
import zipfile
import zlib
from pathlib import Path

import build
import preview
from phone import BESIDE, PACKAGE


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


def parse_bundle(text):
    """Parse Android `content call` stdout (`Result: Bundle[{k=v, ...}]`)."""
    m = re.search(r"Bundle\[\{(.*)\}\]", text, re.S)
    if not m:
        return {}
    body = m.group(1).strip()
    if not body:
        return {}
    result = {}
    # Split on ", " only when followed by a valid bundle key + "=".
    for part in re.split(r",\s+(?=[A-Za-z_][A-Za-z0-9_]*=)", body):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        v = v.strip()
        if v == "true":
            result[k] = True
        elif v == "false":
            result[k] = False
        elif v == "null":
            result[k] = None
        elif re.fullmatch(r"-?[0-9]+", v):
            result[k] = int(v)
        else:
            result[k] = v
    return result


class TransportError(RuntimeError):
    """Transient ADB or loopback HTTP disconnect; safe to retry read-only queries."""


class HttpError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, serial, reconnect=None, session="", pkg=PACKAGE):
        if len(session) > 32:
            raise ValueError("session name too long")
        if session:
            identifier(session)
        self.serial = serial
        self.session = session
        self.pkg = pkg
        self.reconnect = reconnect
        key = hashlib.sha256(json.dumps([serial, pkg, session]).encode()).hexdigest()
        self.cache = build.ROOT / ".cache" / "observations" / key
        self.adb = ["adb", "-s", serial]
        self._remote_port = None
        self._local_port = None
        self._token = None

    def close(self):
        if self._local_port is not None:
            with contextlib.suppress(Exception):
                sp.run(
                    self.adb + ["forward", "--remove", f"tcp:{self._local_port}"],
                    capture_output=True,
                    check=False,
                    timeout=10,
                )
        self._local_port = None
        self._remote_port = None

    def _content_call(self, method, timeout=30):
        cmd = self.adb + [
            "shell",
            "content",
            "call",
            "--uri",
            f"content://{self.pkg}.work",
            "--method",
            method,
        ]
        if self.session:
            cmd += ["--extra", f"session:s:{self.session}"]
        try:
            out = sp.check_output(cmd, stderr=sp.PIPE, timeout=timeout).decode(
                "utf-8", errors="replace"
            )
        except (sp.TimeoutExpired, sp.CalledProcessError) as exc:
            raise TransportError(f"content call {method} failed: {exc}") from exc
        if "Error while accessing provider" in out or "SecurityException" in out:
            raise RuntimeError(out.strip())
        return parse_bundle(out)

    def start(self):
        info = self._content_call("start", timeout=120)
        if info.get("needsAmStart"):
            sp.check_call(
                self.adb
                + [
                    "shell",
                    "am",
                    "start-foreground-service",
                    "-n",
                    f"{self.pkg}/dev.hyperbionic.lab.WorkService",
                ],
                stdout=sys.stderr,
            )
            for _ in range(20):
                time.sleep(0.5)
                info = self._content_call("start", timeout=120)
                if info.get("running") or "error" in info:
                    break
        if "error" in info:
            raise RuntimeError(info["error"])
        if not info.get("running"):
            raise RuntimeError(f"WorkService did not start: {info}")
        self._bind_endpoint(info)
        return info

    def _bind_endpoint(self, info):
        port = info.get("port")
        token = info.get("token")
        if not isinstance(port, int) or not token:
            raise TransportError("WorkService endpoint unavailable")
        if self._remote_port != port or self._local_port is None:
            self.close()
            try:
                local = (
                    sp.check_output(
                        self.adb + ["forward", "tcp:0", f"tcp:{port}"],
                        stderr=sp.PIPE,
                        timeout=15,
                    )
                    .decode()
                    .strip()
                )
            except (sp.TimeoutExpired, sp.CalledProcessError) as exc:
                raise TransportError(f"adb forward failed: {exc}") from exc
            self._local_port = int(local)
            self._remote_port = port
        self._token = token

    def _ensure_connected(self, auto_start=False):
        if self._local_port is not None and self._token is not None:
            return
        info = self._content_call("endpoint", timeout=30)
        if not info.get("running"):
            if auto_start:
                self.start()
                return
            raise TransportError("WorkService is not running")
        self._bind_endpoint(info)

    def _request(self, method, path, params=None, body=b"", timeout=60, auto_start=False):
        self._ensure_connected(auto_start=auto_start)
        query = dict(params or {})
        if self.session:
            query["session"] = self.session
        target = path
        if query:
            target += "?" + urllib.parse.urlencode(query)
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Length": str(len(body)),
        }
        try:
            conn = http.client.HTTPConnection("127.0.0.1", self._local_port, timeout=timeout)
            try:
                conn.request(method, target, body=body, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
                status = resp.status
            finally:
                conn.close()
        except (OSError, http.client.HTTPException) as exc:
            self.close()
            raise TransportError(str(exc)) from exc

        if status == 401:
            # Process may have restarted with a fresh token; re-discover once.
            self.close()
            raise TransportError("endpoint rotated")
        if status >= 400:
            msg = data.decode("utf-8", errors="replace")
            with contextlib.suppress(ValueError):
                msg = json.loads(msg).get("error", msg)
            raise HttpError(status, msg)
        return status, resp_headers, data

    def health(self):
        _, _, data = self._request("GET", "/v1/health", timeout=30)
        return json.loads(data.decode("utf-8"))

    def open_url_status(self):
        _, _, data = self._request("GET", "/v1/open-url", timeout=30)
        return json.loads(data.decode("utf-8"))

    def run_pty(
        self,
        argv,
        project="_exec",
        timeout=600,
        route="linux",
        cols=None,
        rows=None,
        term=None,
        stdin_fd=None,
        stdout_write=None,
    ):
        """Attach an interactive PTY session over POST /v1/pty (framed duplex stream)."""
        self._ensure_connected(auto_start=True)
        is_tty = stdin_fd is None and sys.stdin.isatty()
        if cols is None or rows is None:
            ts = shutil.get_terminal_size((80, 24))
            cols = cols or ts.columns
            rows = rows or ts.lines
        payload = json.dumps(
            {
                "project": identifier(project),
                "argv": list(argv),
                "route": route,
                "cols": int(cols),
                "rows": int(rows),
                "timeout": int(timeout),
                "term": term or os.environ.get("TERM", "xterm-256color"),
            }
        ).encode("utf-8")
        target = "/v1/pty"
        if self.session:
            target += "?" + urllib.parse.urlencode({"session": self.session})

        sock = socket.create_connection(("127.0.0.1", self._local_port), timeout=30)
        sock.settimeout(None)
        send_lock = threading.Lock()

        def send_frame(ftype, data=b""):
            hdr = struct.pack(">BI", ftype, len(data))
            with send_lock:
                sock.sendall(hdr + data)

        req = (
            f"POST {target} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self._local_port}\r\n"
            f"Authorization: Bearer {self._token}\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(payload)}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii") + payload
        sock.sendall(req)

        # Read HTTP response header line-by-line before switching to binary frames.
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                sock.close()
                raise TransportError("PTY connection closed before response headers")
            buf.extend(chunk)
        sep = buf.index(b"\r\n\r\n")
        header_bytes = bytes(buf[:sep])
        extra = bytes(buf[sep + 4 :])
        status_line = header_bytes.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
        parts = status_line.split(" ", 2)
        code = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 500
        if code != 200:
            body_rest = extra + sock.recv(4096)
            sock.close()
            raise HttpError(code, body_rest.decode("utf-8", errors="replace"))

        r_buf = bytearray(extra)

        def recv_exact(n):
            while len(r_buf) < n:
                chunk = sock.recv(max(4096, n - len(r_buf)))
                if not chunk:
                    raise EOFError("PTY stream closed")
                r_buf.extend(chunk)
            out = bytes(r_buf[:n])
            del r_buf[:n]
            return out

        stop_in = threading.Event()
        in_fd = stdin_fd if stdin_fd is not None else sys.stdin.fileno()
        out_fn = stdout_write if stdout_write is not None else (
            lambda b: (sys.stdout.buffer.write(b), sys.stdout.buffer.flush())
        )
        old_termios = None
        old_winch = None
        if is_tty:
            old_termios = termios.tcgetattr(in_fd)
            tty.setraw(in_fd)

            def on_winch(_sig, _frame):
                ts_now = shutil.get_terminal_size((80, 24))
                with contextlib.suppress(OSError):
                    send_frame(3, struct.pack(">HH", ts_now.columns, ts_now.lines))

            old_winch = signal.signal(signal.SIGWINCH, on_winch)

        def stdin_pump():
            try:
                while not stop_in.is_set():
                    ready, _, _ = select.select([in_fd], [], [], 0.1)
                    if not ready:
                        continue
                    data = os.read(in_fd, 4096)
                    if not data:
                        with contextlib.suppress(OSError):
                            send_frame(6, b"")
                        return
                    send_frame(1, data)
            except OSError:
                pass

        pump = threading.Thread(target=stdin_pump, name="hb-tty-in", daemon=True)
        pump.start()
        exit_code = 1
        sig = 0
        try:
            while True:
                fhdr = recv_exact(5)
                ftype, flen = struct.unpack(">BI", fhdr)
                fdata = recv_exact(flen) if flen > 0 else b""
                if ftype == 2:
                    out_fn(fdata)
                elif ftype == 4 and len(fdata) == 8:
                    exit_code, sig = struct.unpack(">ii", fdata)
                    break
        except EOFError:
            pass
        finally:
            stop_in.set()
            if old_winch is not None:
                signal.signal(signal.SIGWINCH, old_winch)
            if old_termios is not None:
                termios.tcsetattr(in_fd, termios.TCSADRAIN, old_termios)
            sock.close()
        return (128 + sig) if sig > 0 else exit_code

    def worker(self):
        try:
            info = self._content_call("endpoint", timeout=30)
        except TransportError:
            return "disconnected"
        if not info.get("running"):
            return "stopped"
        self._bind_endpoint(info)
        try:
            h = self.health()
            return h.get("worker", f"ready {info.get('pid')}")
        except TransportError:
            return "disconnected"

    def stop(self):
        info = self._content_call("stop", timeout=30)
        self.close()
        return info

    def list_jobs(self):
        _, _, data = self._request("GET", "/v1/jobs", timeout=30)
        return json.loads(data.decode("utf-8"))["jobs"]

    def submit(self, job, seconds, request, source=None):
        identifier(job)
        if not 1 <= seconds <= 86400:
            raise ValueError("invalid timeout")
        data = archive(request, source)
        digest = hashlib.sha256(data).hexdigest()
        print(job, flush=True)
        self._request(
            "POST",
            f"/v1/jobs/{job}",
            params={"seconds": seconds, "sha": digest},
            body=data,
            timeout=300,
        )

    def status(self, job):
        identifier(job)
        _, _, data = self._request("GET", f"/v1/jobs/{job}/status", timeout=30)
        st = json.loads(data.decode("utf-8"))
        self.remember(job, st)
        return st

    def remember(self, job, status):
        fields = (
            "state",
            "startedMs",
            "finishedMs",
            "timeoutSeconds",
            "image",
            "workerPid",
            "attempt",
            "killRetries",
            "foreground",
            "progress",
        )
        snapshot = {k: status[k] for k in fields if k in status}
        snapshot["observedMs"] = time.time_ns() // 1_000_000
        tmp = self.cache / ("." + uuid.uuid4().hex)
        try:
            self.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp.write_text(json.dumps(snapshot))
            tmp.replace(self.cache / job)
        except OSError:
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
        except TransportError:
            return self.disconnected(job)

    def events(self, job, start=0):
        identifier(job)
        if not isinstance(start, int) or not 0 <= start < 2**63 - 1:
            raise ValueError("invalid event position")
        _, _, raw = self._request(
            "GET", f"/v1/jobs/{job}/events", params={"start": start}, timeout=30
        )
        complete = raw[: raw.rfind(b"\n") + 1]
        for position, line in enumerate(complete.splitlines(), start):
            row = json.loads(line)
            if "v" in row:
                checksum = row.pop("crc32")
                encoded = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
                if (
                    row["v"] != 1
                    or row["position"] != position
                    or zlib.crc32(encoded) != checksum
                ):
                    raise ValueError("invalid action record")
        return complete

    def log(self, job, offset):
        identifier(job)
        if not 0 <= offset < 2**63 - 1:
            raise ValueError("invalid log offset")
        _, hdrs, body = self._request(
            "GET", f"/v1/jobs/{job}/log", params={"offset": offset}, timeout=60
        )
        start = int(hdrs.get("x-log-start", offset))
        return max(offset, start), body

    def cancel(self, job):
        identifier(job)
        self._request("POST", f"/v1/jobs/{job}/cancel", timeout=30)

    def download_artifact(self, job, destination):
        identifier(job)
        _, hdrs, data = self._request("GET", f"/v1/jobs/{job}/artifact", timeout=300)
        expected = hdrs.get("x-artifact-sha256", "")
        actual = hashlib.sha256(data).hexdigest()
        if expected and actual != expected:
            raise ValueError("export hash mismatch")
        Path(destination).write_bytes(data)
        return actual

    def observe(self, job, read):
        """Retry read-only queries across ADB or worker restarts; never re-submit."""
        deadline = None
        delay = 2
        while True:
            try:
                result = read()
                if deadline is not None:
                    print(f"{job}: reconnected", file=sys.stderr)
                return result
            except TransportError as error:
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
                if re.fullmatch(
                    r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}:[0-9]{1,5}", self.serial
                ):
                    with contextlib.suppress(sp.TimeoutExpired):
                        sp.run(
                            ["adb", "connect", self.serial],
                            capture_output=True,
                            check=False,
                            timeout=15,
                        )
                self.close()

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
        delay = 0.1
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
            time.sleep(delay)
            delay = min(2, delay * 2)


def resolve_serial(explicit):
    if explicit:
        return explicit
    env_serial = os.environ.get("ANDROID_SERIAL", "").strip()
    if env_serial:
        return env_serial
    out = sp.check_output(["adb", "devices"], text=True, timeout=15)
    devices = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    if len(devices) == 1:
        return devices[0]
    if not devices:
        raise ValueError("no ADB device connected (pass --serial or connect a phone)")
    raise ValueError(f"multiple ADB devices connected ({', '.join(devices)}); pass --serial")


def _grant_notifications(adb, pkg):
    with contextlib.suppress(Exception):
        sp.run(
            adb + ["shell", "pm", "grant", pkg, "android.permission.POST_NOTIFICATIONS"],
            check=False,
            capture_output=True,
            timeout=15,
        )


def run_exec(argv, force_tty=False):
    parser = argparse.ArgumentParser(prog="hb tty" if force_tty else "hb exec")
    parser.add_argument("--serial", default=None)
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument("--preview", action="store_true")
    targets.add_argument("--beside", action="store_true")
    parser.add_argument("--session", default="")
    parser.add_argument("--project", default="_exec")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--route", choices=["linux", "direct"], default="linux")
    parser.add_argument("--tty", "-t", action="store_true", default=force_tty)
    parser.add_argument("--cols", type=int, default=None)
    parser.add_argument("--rows", type=int, default=None)
    parser.add_argument("cmd", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        if force_tty or args.tty:
            cmd = ["/usr/bin/bash", "-i"]
        else:
            parser.error("command required (use -- CMD...)")
    try:
        serial = resolve_serial(args.serial)
    except ValueError as err:
        parser.error(str(err))
    pkg = preview.PACKAGE if args.preview else BESIDE if args.beside else PACKAGE
    c = Client(serial, None, args.session, pkg=pkg)
    try:
        if force_tty or args.tty:
            rc = c.run_pty(
                cmd,
                project=args.project,
                timeout=args.timeout,
                route=args.route,
                cols=args.cols,
                rows=args.rows,
            )
            if rc != 0:
                sys.exit(rc)
            return
        c._ensure_connected(auto_start=True)
        job_id = uuid.uuid4().hex
        req = {
            "action": "exec",
            "project": identifier(args.project),
            "route": args.route,
            "argv": cmd,
        }
        data = archive(req, None)
        digest = hashlib.sha256(data).hexdigest()
        c._request(
            "POST",
            f"/v1/jobs/{job_id}",
            params={"seconds": args.timeout, "sha": digest},
            body=data,
            timeout=300,
        )
        status = c.wait(job_id)
        c.emit(job_id, 0)
        if status["state"] != "done":
            code = status.get("exit", 1)
            sys.exit(code if isinstance(code, int) and code != 0 else 1)
    finally:
        c.close()


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "exec":
        return run_exec(sys.argv[2:], force_tty=False)
    if len(sys.argv) >= 2 and sys.argv[1] == "tty":
        return run_exec(sys.argv[2:], force_tty=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial")
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument("--preview", action="store_true")
    targets.add_argument(
        "--beside",
        action="store_true",
        help="target the parallel dev.hyperbionic.beside install",
    )
    parser.add_argument(
        "--session", default="", help="separate named workspace storage"
    )
    parser.add_argument("--id", default=uuid.uuid4().hex)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--route", choices=["linux", "direct"], default="linux")
    parser.add_argument("--max-kill-retries", type=int, default=3)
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
            "health",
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
    pkg = preview.PACKAGE if args.preview else BESIDE if args.beside else PACKAGE
    apk = (build.OUT / "beside/hyperbionic.apk") if args.beside else build.apk

    if args.preview:
        apk = preview.APK
    if action == "build":
        if args.preview:
            sp.run([str(build.ROOT / "hb"), "preview"], check=True)
        elif args.beside:
            build.beside()
        else:
            sp.run([str(build.ROOT / "hb"), "build", "--offline"], check=True)
        return
    try:
        serial = resolve_serial(args.serial)
    except ValueError as err:
        parser.error(str(err))

    c = Client(serial, args.reconnect, args.session, pkg=pkg)
    try:
        if action == "install":
            if args.preview:
                preview.check_install(apk)
                installed = sp.check_output(
                    c.adb + ["shell", "pm", "list", "packages", pkg], text=True
                ).splitlines()
                if f"package:{pkg}" in installed:
                    endpoint = c._content_call("endpoint")
                    if endpoint.get("running") is not False:
                        sys.exit("Stop the preview after its jobs finish before upgrading.")
                sp.check_call(c.adb + ["install", "-r", "--no-incremental", str(apk)])
                _grant_notifications(c.adb, pkg)
                preview.check_device(c.adb, apk)
                return
            if (
                sp.run(
                    c.adb + ["shell", "pidof", f"{pkg}:worker"],
                    check=False,
                    capture_output=True,
                ).returncode
                == 0
            ):
                with contextlib.suppress(Exception):
                    c.stop()
                    time.sleep(1)
            sp.check_call(c.adb + ["install", "-r", "--no-incremental", str(apk)])
            _grant_notifications(c.adb, pkg)
            return
        if action == "start":
            info = c.start()
            print(
                f"ready {info.get('pid')} foreground={info.get('foreground')} dns={info.get('dnsPort')}"
            )
            return
        if action == "health":
            print(json.dumps(c.health()))
            return
        if action == "worker":
            print(c.worker())
            return
        if action == "stop":
            c.stop()
            print("stopped")
            return
        if action == "list":
            for job_id in c.list_jobs():
                print(job_id)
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
            print(
                json.dumps(result),
                file=sys.stderr if action == "follow" else sys.stdout,
            )
            if result["state"] == "disconnected":
                sys.exit(2)
            if action != "status" and result["state"] != "done":
                sys.exit(1)
            return
        if action == "events":
            if len(rest) > 1 or (rest and not re.fullmatch("[0-9]{1,18}", rest[0])):
                parser.error("events takes a job ID and optional zero-based position")
            position = int(rest[0]) if rest else 0
            sys.stdout.buffer.write(
                c.observe(target, lambda: c.events(target, position))
            )
            return
        if action == "log":
            c.emit(target, args.offset)
            return
        if action == "cancel":
            c.cancel(target)
            return

        req = {
            "action": action,
            "project": target,
            "route": args.route,
            "maxKillRetries": args.max_kill_retries,
        }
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

        c._ensure_connected(auto_start=True)
        c.submit(args.id, args.timeout, req, source)
        if args.wait or action not in ("run", "plan"):
            status = c.wait(args.id)
            print(json.dumps(status), flush=True)
            if action in ("run", "plan"):
                c.emit(args.id, 0)
            if status["state"] != "done":
                sys.exit(1)
            if action == "export":
                digest = c.download_artifact(args.id, destination)
                if digest != status["stdout"].strip():
                    raise ValueError("export hash mismatch")
    finally:
        c.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except HttpError as e:
        if e.status == 404:
            sys.exit("Job or workspace unavailable. Check the device, session and ID.")
        if e.status == 409:
            if "job id" in str(e).lower():
                sys.exit("Job ID already used for a different request or deadline.")
            sys.exit(f"Conflict (409): {e}")
        sys.exit(f"Service error ({e.status}): {e}")
    except (TransportError, sp.CalledProcessError) as e:
        sys.exit(f"Transport error: {e}")

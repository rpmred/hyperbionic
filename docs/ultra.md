# Unified Preloaded ARM64 Linux Runtime (`./hb exec`, `./hb tty`, `./hb work`)

Hyperbionic ships one unified, non-debuggable (`android:debuggable="false"`) Android Foreground Service APK (`dev.hyperbionic.lab`) that includes persistent workspaces (`./hb work`), non-interactive command execution (`./hb exec`), full interactive PTY terminals (`./hb tty` / `./hb exec --tty`), a Browser OAuth redirect bridge (`xdg-open` → Android Chrome → `127.0.0.1` callback), and an on-demand Debian 13 (`trixie`) ARM64 package manager (`hb-apt` / `apt-get` / `apt` / `dpkg`). No separate `dev.hyperbionic.ultra` or debuggable `dev.hyperbionic.workbench` APK is needed.

See the [Android bridge and compatibility diagnostics](compatibility.md) and [full and compact builds](preview.md).

## Build, install, and run

```sh
export SERIAL='your-device-serial'
./hb fetch
./hb build --offline
./hb verify
./hb work --serial "$SERIAL" install
./hb work --serial "$SERIAL" start
./hb exec --serial "$SERIAL" -- sh -ec 'node --version; go version; rustc -V; pytest --version; uv --version; rg --version | head -n1'
./hb exec --serial "$SERIAL" -- curl -sS -o /dev/null -w '%{http_code}\n' https://example.com
./hb tty --serial "$SERIAL" -- /usr/bin/bash -i
./hb exec --serial "$SERIAL" -- sh -ec 'apt-get update && apt-get install -y zlib1g-dev'
```

* Runs inside `WorkService` (`FOREGROUND_SERVICE_TYPE_SPECIAL_USE`) to supervise long builds. Android may still suspend execution or kill the process. See the [developer preview](preview.md) for upgrade and recovery limits.
* Streams stdout/stderr live via `SegmentedLog` and `hb_start_fd` (no 16 KiB truncation cap), with up to 24 h deadlines, detached recovery (`RecoveryService`), bounded `SIGKILL` retry limits, and automatic `project/versions/` pruning.
* Supports full-duplex interactive PTY sessions (`POST /v1/pty`, `hb_start_pty`, `POSIX_SPAWN_SETSID` controlling `/dev/tty`, `TIOCSWINSZ` resize, password echo-off) for interactive shells and login prompts (`npm login`, etc.).
* Provides a scoped Browser OAuth bridge: guest `BROWSER=/usr/bin/xdg-open` posts validated `http://`/`https://` URLs to `WorkService` (`POST /v1/open-url`) using a narrow guest token isolated from admin endpoints; `OpenUrlActivity` (when visible) launches Android Chrome immediately while headless calls post a high-priority 1-tap `PendingIntent` notification.
* Installs additional Debian 13 (`trixie`) ARM64 libraries and tools on demand via `hb-apt` / `apt-get` / `apt` / `dpkg`, checking index and archive SHA-256 digests over HTTPS. The helper does not validate Debian release signatures or run maintainer scripts.
* Resolves DNS across Node, Python, `curl`, `cargo`, and pure Go via host-assisted `DnsProxy` (`127.0.0.53:53` -> Android `DnsResolver`) and bundles TLS root certificates at `/etc/ssl/certs/ca-certificates.crt`.
* Supports both `linux` (`HB_LINUX`) and `direct` (`HB_DIRECT`) routes natively in Java (`WorkEngine`), with no guest Python supervisor.
* Historical workflow measurements from the earlier standalone Ultra prototype are preserved in [results/ultra-20261228](../results/ultra-20261228/README.md).

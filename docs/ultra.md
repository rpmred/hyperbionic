# Preloaded 29-Tool Linux Userspace (`./hb exec` & `./hb work`)

Hyperbionic ships one unified, non-debuggable (`android:debuggable="false"`) Android Foreground Service APK (`dev.hyperbionic.lab`) that includes both persistent workspaces (`./hb work`) and a 29-tool preloaded ARM64 Linux userspace (`./hb exec`). No separate `dev.hyperbionic.ultra` or debuggable `dev.hyperbionic.workbench` APK is needed.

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
./hb exec --serial "$SERIAL" -- cat /usr/share/hyperbionic/tools.json
```

* Runs inside `WorkService` (`FOREGROUND_SERVICE_TYPE_SPECIAL_USE`) to supervise long builds. Android may still suspend execution or kill the process. See the [developer preview](preview.md) for upgrade and recovery limits.
* Streams stdout/stderr live via `SegmentedLog` and `hb_start_fd` (no 16 KiB truncation cap), with up to 24 h deadlines, detached recovery (`RecoveryService`), bounded `SIGKILL` retry limits, and automatic `project/versions/` pruning.
* Resolves DNS across Node, Python, `curl`, `cargo`, and pure Go via host-assisted `DnsProxy` (`127.0.0.53:53` -> Android `DnsResolver`) and bundles TLS root certificates at `/etc/ssl/certs/ca-certificates.crt`.
* Supports both `linux` (`HB_LINUX`) and `direct` (`HB_DIRECT`) routes natively in Java (`WorkEngine`), with no guest Python supervisor.
* Historical workflow measurements from the earlier standalone Ultra prototype are preserved in [results/ultra-20261228](../results/ultra-20261228/README.md).

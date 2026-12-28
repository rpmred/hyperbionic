# Hyperbionic Ultra

Ultra is a headless ARM64 developer package for running trusted Linux tools on stock Android. The platform supplies an ordinary Linux userspace with glibc. A project can use the installed defaults or put its own binaries first on PATH. It needs no Hyperbionic SDK or source changes.

## Install and run

Use the [build prerequisites](implementation.md#build-and-run), an authorized ADB connection, and a stock ARM64 phone with API 34 or later. Set `SERIAL` to the exact device shown by `adb devices`.

```sh
export SERIAL='your-device-serial'
./hb fetch
./hb ultra
./hb verify
adb -s "$SERIAL" install --no-incremental -r .build/ultra/apk/hyperbionic.apk
./hb exec --serial "$SERIAL" -- node --version
./hb exec --serial "$SERIAL" -- sh -ec 'pwd; go version; rustc -V; pytest --version'
./hb exec --serial "$SERIAL" -- cat /usr/share/hyperbionic/tools.json
```

The measured APK is 558 MB. First use extracts about 1.56 GB of files. Leave room for filesystem overhead, compilation caches, project data and any previous generations. A different image digest gets a separate root including a fresh home and working directory. Keep source and irreplaceable results elsewhere. There is no automatic migration or garbage collection.

* `./hb exec` starts in `/work`. Each argument stays separate. Use an explicit shell for redirection, pipelines or expansion. Standard input is unavailable. Use one invocation at a time. Avoid secrets in command arguments, output and project files.
* Up to 60 arguments and 48,000 bytes of base64-encoded JSON are accepted. Each text stream is capped at 16 KiB. Truncation fails the command. The timeout is ten minutes. A normal failure returns the guest exit code. This synchronous ADB client does not implement detached Workbench submission or automatic retry. An interrupted worker can quarantine the workspace.
* `/root/.local/bin` and `/root/.cargo/bin` precede the installed defaults. The default Go process parallelism is two. The Go cache stays in `/root/go-cache`. Projects and caches persist across clean executions on the same image. All jobs can modify the private filesystem.
* **Use trusted inputs only.** `dev.hyperbionic.ultra` has the Android internet permission. The service is private and the app is non-debuggable. Every tool shares its app UID and network access. Guest root does not give Android root. The lab app keeps its existing permissionless policy and fixed jobs. The local research signing key is unsuitable for distribution.

## What is prepared

The [input lock](../inputs.lock) pins the archives and their digests. The [installer](../tools/preload.py) adds the tools to the shared image during assembly. It extracts pinned wheels and npm archives without installation scripts. The [inventory](../tools/preload.py) records the resolved path and SHA-256 of each of 29 entry points when the image is built. It describes the initial files, so it cannot attest a modified workspace.

The existing ELF checks now cover 168 Linux objects, including the resolver plugin. The build still generates load plans for [15 frequently used ELF files](../tools/prepare.py) and orders the image using dependency information. Programs start on demand. The package does not start compilers, language servers or an agent at boot. It does not preload every file into RAM.

Ultra selects the [private ARM64 syscall stack](../results/soak-20261228/README.md) by default and checks the exact candidate engine digest at packaging. Advancing that pin requires reviewing a new engine and reproducing its measurements. The lab APK retains the standard engine. Physical 16 KiB pages, repeated interruptions and stack exhaustion remain qualification gaps.

## Name resolution

Linux checks `/etc/hosts` first. The [glibc NSS plugin](../linux/nss_hb.c) sends address requests over an abstract Unix socket to an [Android worker](../app/src/dev/hyperbionic/lab/AndroidResolver.java). The worker checks the kernel peer UID, calls the phone's resolver and returns up to 16 addresses per query. Requests are serialized. The bridge handles ASCII hostnames and IPv4 or IPv6 address lookup. Reverse lookups, raw DNS records, software with its own DNS client and static musl binaries fall outside this mechanism. An Android unknown-host result may include a temporary failure. The bridge does not change TLS policy. The image includes the pinned pip certificate bundle. There is no embedded registry address or public DNS server.

See [the measurements and reproduction steps](../results/ultra-20261228/README.md) for what has actually run.

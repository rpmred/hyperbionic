# Compatibility checks and Android capabilities

Run these checks on a trusted ARM64 phone with the [developer preview](preview.md). Export `SERIAL` first. All scripts target the preview explicitly. Use a disposable installation for the migration rehearsal. It writes fixtures in `/work` and cleans cached package archives.

## File operations

The guest variable `HB_PATH_MODE` selects file dispatch when an executable starts. Descendants that inherit the setting use the same mode. The normal route is the default. The general route skips the quick handlers for open, metadata, access, readlink, mkdir, unlink, getcwd and directory reads at patched call sites. It still uses Hyperbionic's general handler and underlying path cache. The dynamic loader retains its normal handling so it can load the patched libc. Process, signal and memory operations keep their usual behavior.

```sh
./hb exec --preview --serial "$SERIAL" -- env HB_PATH_MODE=general node --version
sh diagnostics/compat/check.sh paths 6 5000
sh diagnostics/preview/check.sh paths
sh diagnostics/compat/check.sh bench 21 314159
```

[paths.py](../diagnostics/compat/paths.py) compares independent executions of the same seeded filesystem changes. It exercises missing components, link replacement, hard links, long names, file descriptors, directory renames, permissions, statx, reads and error codes. Each replay has a private temporary directory. It compares observable data and checks open descriptor identity within each replay. It never runs a user's arbitrary command twice. Run the separate preview paths test for concurrent mutations.

The first 100 queries also exercise the [recorder](../diagnostics/early/calls.c). In `profile` and `profile-general` modes only, the runtime inserts a tagged getpid call with a syscall number and route. The recorder excludes these markers from entry counts. `quick` means a quick handler answered, `handler` means the general handler answered in process, and `trapFallback` means the shim handed control back for a trap. The independent `sigsys` count includes signals outside these sites too. A program can generate markers itself. These are diagnostics for trusted fixtures. Never time a profiled run.

[bench.py](../diagnostics/compat/bench.py) verifies the expected output digest for each variant, excludes one warmup, randomizes order within a pair and resamples whole pairs to estimate a 95% interval for the ratio of medians. A ratio above one favors the normal route. Both variants run under Hyperbionic. Wall time includes suspend. Awake time excludes it. Child CPU time sums user and system time. A separate pass samples the leader's last CPU and cumulative scheduler delay from procfs. Missing data is null. Observed CPU changes are a lower bound and sampling can affect scheduling. The test makes no CPU affinity changes.

## Android capabilities

```sh
./hb exec --preview --serial "$SERIAL" -- hb-host capabilities
./hb exec --preview --serial "$SERIAL" -- hb-host thermal
./hb exec --preview --serial "$SERIAL" -- hb-host battery
./hb exec --preview --serial "$SERIAL" -- hb-host graphics
./hb exec --preview --serial "$SERIAL" -- python3 -I -c "$(cat diagnostics/compat/bridge.py)"
```

The [guest CLI](../linux/bin/hb-host) uses the existing loopback guest credential when WorkService is available. It cannot authorize the administrative job API. A detached recovery without that service has no live bridge. All guest projects share an app UID, so only run trusted projects. The CLI returns JSON for successful commands and exits 2 for invalid usage, 3 for denied access and 4 for transport or local errors.

| Guest command | Effect |
|---|---|
| `hb-host notify "Build" "Complete"` | Posts to the Linux job channel if Android notifications are enabled. New messages replace the previous one. |
| `hb-host open https://example.com` | Uses the existing browser flow for HTTP and HTTPS. |
| `hb-host share "Build complete"` | Opens Android's text share chooser in the foreground. The user chooses a destination. |
| `hb-host pick output.bin` | Opens the system document picker. Copies a selected file of up to 8 MiB into a new guest file. |
| `hb-host clipboard` | Requests confirmation for a single read of plain text in the foreground. |
| `hb-host graphics` | Reports the Android GLES version and whether the preview's visible display is enabled. |

The bridge does not request new Android permissions. A capability can become unavailable between discovery and use. Notifications, sharing and browser requests can repeat if a job retries.

## Upgrade and display rehearsal

On the old image with hb-apt, run `sh diagnostics/compat/check.sh seed`. This installs the Wayland development libraries, protocol definitions and tools. Save important outputs and stop the worker. Install a build with a new image digest, then run the checks below. The package check requires no downloads.

```sh
sh diagnostics/compat/check.sh after
sh diagnostics/wayland/check.sh gpu-check
```

The [Wayland probe](../diagnostics/wayland/probe.py) compiles a paired client and server on the phone, passes a shared memory buffer across a private Unix socket, checks buffer release and verifies every byte of a color-bar pattern. The optional GPU check converts XRGB to RGBA, uploads a texture to Android GLES, attaches a framebuffer and compares the readback. The renderer string identifies the driver. This is a transport and texture check. It cannot establish Linux application GPU acceleration.

For visible output, open Hyperbionic Preview and enable **Show Linux display**. Keep the activity in focus and run `sh diagnostics/wayland/check.sh present`. Expect eight vertical color bars with a reversed lower band. The foreground endpoint accepts one bounded frame at a time. This test server accepts only the paired client. It has no desktop shell, input routing or general application support.

## Design references

The [OmaLauncher benchmarking approach](https://github.com/SimonSchubert/omalauncher/tree/b1526c36169d0ef9755bdd636e920b2b88464a87/scripts/proot-bench), [package inventory](https://github.com/SimonSchubert/omalauncher/blob/b1526c36169d0ef9755bdd636e920b2b88464a87/app/src/main/kotlin/dev/omalauncher/linux/LinuxAppList.kt) and [launcher architecture](https://github.com/SimonSchubert/omalauncher/blob/b1526c36169d0ef9755bdd636e920b2b88464a87/docs/ARCHITECTURE.md) inspired this work. Hyperbionic retains its in-process engine. It does not import the PRoot patches.

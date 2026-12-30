# Android Subsystem for Linux

**Linux programs, running natively on a stock Android phone. No root. No VM. No emulator.**

The Android Subsystem for Linux (ASL) — formerly Hyperbionic — runs unmodified ARM64 Linux binaries inside an ordinary Android app. The guest and the host are the same process: ARM64 instructions execute directly on the phone CPU, and the Android kernel answers every syscall the two environments agree on. ASL intervenes only where Android and Linux differ.

> **Status: 0.1.0-alpha.3 — private developer preview.** Trusted code only. See [Limits](#limits) before use.

## Why

A stock Android phone is the most capable computer most people own, and it will not run the programs they choose: no shell, no `/bin`, no hard links, no compiler, no package manager. Root, a VM, and an emulator each buy that back at a price ASL refuses to pay. ASL takes the fourth door: an ordinary app answers Linux system calls from inside its own process.

## How it works

1. **No stop, where possible.** A patched copy of the dynamic loader, libc, and static binaries sits in `<store>.shim/`. Calls ASL answers jump directly to the engine; originals are never modified.
2. **Paths resolved once.** A shared table maps guest directories to real directories for every process in a session. Rename, link, and unlink invalidate exactly the affected entries.
3. **Fewer kernel round-trips.** Paths are issued relative to the working directory or an open directory where shorter, and a new program inherits engine state instead of rebuilding it.
4. **Hard links, emulated only where needed.** Android refuses hard links to apps, so linked files live behind special symlinks in a store, with a bitmap marking open files whose link count needs correction.
5. **A safe fallback for everything else.** Unusual calls take a stopped (seccomp-style) route, and every shortcut falls back to that route when unsure.

## What ships

One non-debuggable Android Foreground Service APK (`dev.hyperbionic.lab`, preview: `dev.hyperbionic.preview`) with:

- Node.js, TypeScript, pnpm, Python, pytest, uv, Go, Rust, Cargo, Git, ripgrep, SQLite, GCC/G++, CMake, Ninja
- `./hb exec` — non-interactive commands, streamed output, up to 24 h deadlines
- `./hb tty` — full interactive PTY (`./hb exec --tty`) with resize and controlling terminal
- `./hb work` — persistent workspaces, detached jobs, disconnect/reconnect, cancellation, recovery after worker loss
- `hb-apt` / `apt-get` — on-demand Debian 13 (`trixie`) ARM64 packages, SHA-256 verified
- Host-assisted guest DNS (`127.0.0.53:53` → Android `DnsResolver`) and bundled TLS roots
- A Browser OAuth bridge: guest `xdg-open` opens validated URLs in Android Chrome and returns the localhost callback
- An Android library API (`./hb sdk`) for job submission, logs, cancellation, terminal sessions, and verified exports — see [the API guide](docs/android-sdk.md)

## Quick start

Requires a Mac build host and an authorized ARM64 phone (API 34+, 4 KiB pages tested).

```sh
export SERIAL="$(adb devices | awk 'NR==2{print $1}')"   # or omit with one device attached
./hb fetch
./hb preview                                             # builds .build/preview/hyperbionic.apk
(cd .build/preview && shasum -a 256 -c SHA256SUMS)
./hb work --preview --serial "$SERIAL" install
./hb work --preview --serial "$SERIAL" start
./hb exec --preview --serial "$SERIAL" -- node --version
./hb tty  --preview --serial "$SERIAL" -- /usr/bin/bash -i
```

Use the same local signing key for upgrades. Image upgrades preserve idle workspaces, project versions, `hb-apt` packages, and the emulated link store; details and failure modes are in [the preview guide](docs/preview.md).

## What it runs

Measured on a physical Pixel 11 Pro XL — single observations, not a speed rating:

| Input | Result on the phone | Elapsed |
| --- | --- | ---: |
| Node.js 26.15.1 | Built native addon, installed offline npm package, self-launch, hard-link identity check | 4.22 s |
| CPython 3.15.3 | Built native extension, assembled and installed wheel offline, isolated import | 8.46 s |
| Go 1.27.5 | Pure Go across 8 goroutines; cgo program with SQLite transaction | 14.38 s · 3.14 s |
| SQLite 3.55.0 | Built amalgamation, CLI, and loadable extension; relink and reopen | 6.18 s · 1.63 s |

**Performance, honestly:** the gate requires both median and p95 overhead within 8% (target) / 10% (pass). Compute passes on both routes. File traversal (256 files) and process-spawn-heavy work (eight children) currently miss the gate in the app and in the Linux VM reference. ASL is a compatibility layer today, not yet a performance-qualified one. Full data: [qualification](docs/qualification.md) and [performance](docs/performance.md).

## Limits

- **Trusted code only.** All projects share the app UID and private files. ASL is a compatibility environment, not a security boundary or sandbox.
- Android can suspend or kill the worker; recovery can repeat unfinished commands, including external writes.
- Both phones tested so far use 4 KiB pages. 16 KiB-page devices, interrupted extraction, low storage, and reboot recovery remain open.
- The Linux (`HB_LINUX`) route is experimental and outside the performance-qualified set. Direct execution is the default.
- Locally signed builds only — no distribution key, no third-party artifact verification yet.

## Build

```sh
./hb fetch
./hb build --offline
./hb verify
./hb sdk        # Android library + separate Linux image
```

## What we take from WSL — and what we don't

Microsoft's Windows Subsystem for Linux is the obvious prior art, and the mirror image of this project. We take five lessons from the WSL record:

1. **Syscall translation is a long tail, so design for the fallback first.** WSL 1 (2016, `lxcore.sys` pico processes) translated Linux syscalls onto the NT kernel and spent years chasing filesystem, signal, and `/proc` semantics. ASL answers the common calls without a stop and routes everything unusual through a stopped fallback — coverage grows without correctness depending on it.
2. **Don't reach for a VM to escape the tail.** WSL 2 (2019) bought compatibility with a real kernel in a utility VM, and paid for it in cross-boundary filesystem performance, memory, and networking integration. On a phone, that cost is worse. ASL's bet is the opposite: stay native, stay in-process, accept a narrower compatibility surface.
3. **Filesystem semantics are the product.** WSL's VolFs/DrvFs → 9P → ext4-on-VHDX evolution is a decade of learning that metadata, case, and link behavior matter more than raw throughput. ASL's path cache and emulated link store are the same lesson, learned early.
4. **Interop is what makes the subsystem feel native.** WSL grew Windows↔Linux interop, localhost networking, and eventually WSLg. ASL's `xdg-open` OAuth bridge, host-assisted DNS, and `hb-host capabilities` follow that order: CLI first, GUI (Wayland) explicitly deferred.
5. **Ship the lifecycle, not just the runtime.** One-command install, decoupled image updates, and preserved user state made WSL durable. ASL's image generations and upgrade contract aim at the same property.

What we are **not** taking, yet: systemd and service management, GUI support, Docker/kernel features, a broad distro matrix, or a general security-boundary claim. WSL added each of those years after launch, on a desktop OS. ASL stays over its skis on none of them.

## Documents

[Developer preview](docs/preview.md) · [Unified runtime](docs/ultra.md) · [Android SDK](docs/android-sdk.md) · [Build and run](docs/implementation.md) · [Compatibility](docs/compatibility.md) · [Qualification](docs/qualification.md) · [Performance](docs/performance.md) · [Next steps](docs/next-steps.md) · [MolmoWeb2 lessons](research/molmoweb2-lessons.md)

Illustrated briefing: [rpmred.github.io/hyperbionic](https://rpmred.github.io/hyperbionic/)

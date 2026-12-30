<p align="center">
  <img src="docs/assets/asl-penguin.png" alt="Android Subsystem for Linux mascot: an iridescent penguin with no ears" width="220">
</p>

# Android Subsystem for Linux

**Run Linux programs on a stock Android phone. No root. No VM. No emulator.**

Getting anything real to run on Android is a pain, for reasons every Android developer already knows: the app lifecycle kills your process, there is no `/bin`, no shell, no hard links, no compiler, and the sandbox was designed to keep programs in, not let your programs run. Root fixes it by breaking the phone's security model. A VM fixes it by paying for a second computer inside the first.

The Android Subsystem for Linux is the other door: an ordinary app that answers Linux system calls from inside its own process. ARM64 code runs natively on the phone CPU. The Android kernel handles every call the two systems agree on. This runtime intervenes only where Android and Linux disagree — patched loader and libc for the fast path, a stopped fallback for everything unusual.

> Status: 0.1.0-alpha.3, private developer preview. Trusted code only.

## Pick your package

| Package | Size | What is inside |
| --- | --- | --- |
| **Light** (`./hb preview --minimal`) | 84 MiB APK, 213 MiB unpacked | Debian userspace, bash, git, ripgrep, curl, SQLite, Python 3.15, and `hb-apt` to install the rest on demand |
| **Full** (`./hb preview`) | ~558 MiB APK, 1.56 GiB unpacked | Everything in Light, plus Node.js, TypeScript, pnpm, Go, Rust, Cargo, GCC/G++, CMake, Ninja, uv, and pytest — the whole workstation, preloaded |

Both packages are the same runtime, same engine, same signing key. Light installs compilers and runtimes later with `hb-apt install nodejs` or `hb-apt install gcc g++ make`. Full starts working offline immediately.

## Try it

```sh
./hb fetch
./hb preview            # or: ./hb preview --minimal
./hb work --preview install
./hb work --preview start
./hb exec --preview -- node --version
./hb tty  --preview -- /usr/bin/bash -i
```

One authorized ARM64 phone (API 34+), auto-detected when a single device is attached. Long jobs survive disconnects; `./hb work` lists, rejoins, and cancels them. Guest `xdg-open` opens OAuth in Chrome and returns the callback. See the [preview guide](docs/preview.md).

## Performance, shown straight

<p align="center">
  <img src="docs/assets/performance.svg" alt="Cell-shaded bar chart of overhead versus native on a Pixel: compute +1.8 percent inside the 10 percent gate, child programs and file traversal outside the gate, Linux route highest" width="100%">
</p>

The gate is 10% overhead against a matched native control, median and p95. Compute is inside the gate. Program startup and file traversal are not — yet. The chart does not hide the misses, and the work to close them is named: per-program engine start cost and per-file lookup cost ([Group D and Group E](docs/next-steps.md)). Already removed: a 50–150 ms process copy per job, three storage syncs per job, and repeated path walks. Full measurements and raw logs: [performance](docs/performance.md) and [qualification](docs/qualification.md).

What runs today, measured on a Pixel 11 Pro XL: Node.js 26 builds a native addon and installs an offline npm package in 4.2 s. CPython 3.15 builds and installs a wheel in 8.5 s. Go 1.27 builds pure Go and cgo+SQLite programs. SQLite builds from the amalgamation. These are single observations, not a speed rating.

## Limits

- Trusted code only. All projects share one app UID. Compatibility, not a security boundary.
- Android can suspend or kill the worker. Recovery can repeat unfinished commands.
- Tested on 4 KiB-page phones. 16 KiB-page devices and reboot recovery remain open.
- Locally signed builds only. No distribution key yet.

## Documents

[Preview guide](docs/preview.md) · [Unified runtime](docs/ultra.md) · [Android SDK](docs/android-sdk.md) · [Build and run](docs/implementation.md) · [Compatibility](docs/compatibility.md) · [Next steps](docs/next-steps.md) · [MolmoWeb2 lessons](research/molmoweb2-lessons.md) · [File-batch plan](research/file-batch-plan.md)

The mascot: the Linux penguin, evolved — no ears, iridescent skin. The penguin on the tin is not Tux and is not a promise of penguin-grade maturity. Alpha.3 is alpha.

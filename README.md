<p align="center">
  <img src="docs/assets/hyperbionic-banner.svg" alt="Hyperbionic — android runtime, linux syscalls, run anything" width="100%">
</p>

```text


                 _________    \
            /   /         \    \
           /   /    __\__  \    \____             ______ _______  ____
          /   /   \ \    \  \               /\
         /   /      /    /   \_________/\  /  \  _________________     \
        /   /      /    /                \/    \/                 \     \
       /   /      /    /\______   _ ___/\\____ ___/\\____ ___/\\___\     \
          /      /      \\_    / / \\_        \\_        \\_      \ \     \
     /   /     /          /   / /    /          /    __    /      / /\       'execve
    /   /     /    __    /   / /    /    __    /    __/   /    __/ / /      'openat2
   /   /     /      //  /   /      /      //  /   _____  /    /     /      'faccessat2
  /   /     /      //  /          /    _ /   /   ____   /    /     /      'linkat
 /   /     /      //  /          /          /        \ /    /     /      'io_uring
/   /    _/      /  _/          /         _/         _/    /     /      'shmget
\  /     \  __   \_ \  ____    /    _____ \  _______ \  __ \    /
   \      \/    \/   \/ ___   /      /     \/\_____   \/       /    ______ _____
    \                  /     /      /                         /                 \
   \ \           |     \____ \_____/        |                /                   \
    \ \          |                          |               /_____________
     \ \         :                          :                             \
      \ \        .          __\__     ____  .                      ____    \        \
         \                \ \    \  /    /                       /    /     \        \
        \ \                 /    /  \___/                        \___/       \        \
         \ \__________     /    /                                             \        \
          \          /    /    /\______ ___/\\____ ___/\\____ ______ ____/\\___\
           \____    /    /      \\_    \\_        \\_        \\_    \\_        \\\       \
                   /   /          /      /          /          /      /    ____/ \       /
                  /   /    __    /      /    __    /    __    /      /    /    _//      /
                 /   /      //  /      /      //  /      //  /      /    /      /      /
                /   /    _ /   /      /    _ /   /      //  /      /    /__    /      /
               /   /          /      /          /      //  /      /         / //     /
              /  _/         _/     _/         _/      /  _/     _/         / //     /
              \  \  _______ \  ___ \  _______ \  __   \_ \  ___ \  ________ //     /
               \  \/\_____   \/\_   \/\_____   \/    \/   \/\_   \/\______ /
                \__________________/\__________________/\_________________/      /
                  ____ ____  _______ ________ ____  _______ ________ ____  _____/
                          |                    |                      :
                          :                    |                      .
                          .                    :
                                               .


                                a n d r o i d   r u n t i m e

                                linux syscalls. run anything.

            stock arm64 // no root // no vm // no emulator // 8% overhead or bust
```

<p align="center"><b>a n d r o i d&nbsp;&nbsp;r u n t i m e</b> · <b>linux syscalls. run anything.</b></p>
<p align="center"><sub>stock arm64 · no root · no vm · no emulator · 8% overhead or bust</sub></p>
<p align="center"><a href="https://rpmred.github.io/hyperbionic/"><b>Read the illustrated briefing →</b></a></p>

---

## The premise

A stock Android phone is the most capable computer most people own, and it will not run the programs they choose: no shell, no `/bin`, no hard links, no compiler, no package manager. Root, a virtual machine and an emulator each buy that back at a price this project refuses to pay.

Hyperbionic takes the fourth door. An ordinary app answers Linux system calls from inside its own process, so the guest and the host live as one organism: nothing emulated, nothing virtualised, ARM64 instructions executed natively on the phone's CPU.

Ideally, an application runs directly on the Android kernel wherever the two environments agree. Hyperbionic intervenes only where their behavior differs.

## How a call is answered

A Linux program asks for something the kernel will not give it. Upstream stops the program at every such call. The engine here answers most of them without stopping at all.

1. **Without a stop.** A patched copy of the dynamic loader, libc and each static program sits beside the image, in `<store>.shim/`. In the copy, the instructions that enter the kernel for the calls the engine answers jump to the engine instead. The originals are never written to.
2. **From memory.** A table shared by every process of a session maps a guest directory to the real one, so a path is walked once. Renaming, linking or removing a name drops the entries that contain it.
3. **In fewer steps.** Paths go to the kernel relative to the working directory or the open directory where that is shorter, and a new program inherits the engine's state instead of rebuilding it.
4. **Emulated hard links, only where there are any.** Android refuses hard links to apps, so linked files live in a store behind special symlinks, and a bitmap says which open files need their link count corrected.
5. **With a stop.** Anything unusual still takes upstream's route, and every shortcut falls back to it when it is unsure.

## What it runs

Built and run on a physical Pixel 11 Pro XL. Single observations, no speed rating — a stock phone cannot run the same Linux programs without the engine, so there is nothing to compare them against.

| Input | What it did on the phone | Elapsed |
| --- | --- | ---: |
| Node.js 26.15.1 | Compiled and loaded a native addon, installed an offline npm package, launched itself, checked hard-link identity | 4.22 s |
| CPython 3.15.3 | Compiled a native extension, assembled and installed its wheel offline, imported it in isolated mode | 8.46 s |
| Go 1.27.5 | Built and ran a pure Go program across eight goroutines, then a cgo program with a SQLite transaction | 14.38 s · 3.14 s |
| SQLite 3.55.0 | Built the amalgamation, CLI and loadable extension, relinked one object and reopened the stored query | 6.18 s · 1.63 s |

## Unified Developer Runtime (`./hb exec`, `./hb tty`, `./hb work`)

The [unified runtime](docs/ultra.md) ships Node, TypeScript, pnpm, Python, pytest, uv, Go, Rust, Cargo, Git, ripgrep, SQLite, GCC/G++, CMake, Ninja, `xdg-open` (Browser OAuth redirect bridge to Android Chrome), full interactive PTY terminals (`./hb tty`), and `hb-apt` / `apt-get` (on-demand Debian 13 `trixie` ARM64 package installs) inside one non-debuggable Android Foreground Service APK (`dev.hyperbionic.lab`) with host-assisted guest DNS. Projects share the app UID; use trusted code only. See the [earlier Ultra measurements](results/ultra-20261228/README.md) for registry installation, coding agents, builds, edit loops, and recovery tests.

## Android library

Run `./hb sdk` to build the Android library and its separate Linux image. The [API guide](docs/android-sdk.md) covers project import, job submission, logs, cancellation, terminal sessions and verified exports. The [Xiaomi check](results/sdk-20261229/README.md) uses the packaged Java client against an existing worker.

## Developer preview

[0.1.0-alpha.3](docs/preview.md) is a locally signed ARM64 build for testing on a phone. It installs alongside the lab app under `dev.hyperbionic.preview` with its own data. The [alpha.2 Pixel checks](results/compat-20261228/README.md) cover system package migration, filesystem comparisons, a GPU texture round trip and real developer workloads. Use `hb-host capabilities` inside Linux to discover the Android bridge.

```sh
./hb fetch
./hb preview
./hb work --preview --serial "$SERIAL" install
./hb exec --preview --serial "$SERIAL" -- node --version
```

Set `SERIAL` to an entry from `adb devices`. Use the same local signing key for upgrades. This build is for private evaluation.

## Where it stands

> The gate is applied twice: both the median and the nearest-rank p95 must stay within **8%** to hit the target and within **10%** to pass. A workflow that misses either fails.

In the app on the phone, compute passes on both routes. File walks and eight child programs fail on both. In a Linux VM, against a plain `chroot` into the same files, real builds are inside the cap and work made only of tiny commands is not.

| In the app on the Pixel | Overhead | Repeat | Within 10% |
| --- | ---: | ---: | :---: |
| Direct, 256 files | +27.4% | +24.1% | No |
| Direct, eight children | +13.5% | +16.1% | No |
| Direct, compute | +1.8% | +0.9% | **Yes** |
| Linux, 256 files | +39.6% | +37.8% | No |
| Linux, eight children | +89.4% | +96.5% | No |
| Linux, compute | +2.9% | +1.3% | **Yes** |

The Linux route stays experimental and outside the performance-qualified set. Use trusted projects only: workloads share the app UID, and the Linux environment is compatibility, not a security boundary.

## Build

```sh
./hb fetch
./hb build --offline
./hb verify
```

## Documents

[Build and run](docs/implementation.md) · [Pixel results and limits](docs/qualification.md) · [Performance investigation](docs/performance.md) · [Engineering plan](SOLUTION.md) · [121-issue map](COVERAGE.md)

[Linux engine speedups](SPEEDUPS.md) · [Guest runtime, patches and benchmarks](research/ndk-perf/README.md)

[Node TCP and Codex on Xiaomi](results/xiaomi-node-codex-20261228/README.md) · [Developer workbench](experiments/README.md) · [Detached jobs](experiments/detached/README.md)

[Next steps and performance budgets](docs/next-steps.md) · [Xiaomi tests](results/xiaomi-20261228/README.md) · [Two-CPU Linux reference](results/linux-arm64-20261228/README.md)

---

<p align="center"><sub>The illustrated briefing — the sermon, the architecture and the measurements — is at <a href="https://rpmred.github.io/hyperbionic/">rpmred.github.io/hyperbionic</a>.</sub></p>

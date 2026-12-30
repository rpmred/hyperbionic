# Hyperbionic 0.1.0-alpha.3

This is a private developer preview for trusted projects on stock ARM64 Android. After installation, open **Run Linux command** in Hyperbionic and enter a trusted shell command such as `node --version`. Closing the dialog leaves the job running. Reopen it to see the last submitted job, read output or request cancellation. The dialog uses the [Android library API](android-sdk.md). The developer CLI remains available through ADB. The APK includes the [Linux image](ultra.md), the foreground job service and the test runner. It can access the network. Every project in the app shares its Android UID and private files. Guest sandbox features can be incomplete. Keep credentials and untrusted code out of the installation.

## Build and try it

Use the [Mac toolchain](implementation.md#build-and-run) and an authorized phone. The manifest requires API 34 or later. [Earlier alpha.2 evidence](../results/compat-20261228/README.md) covers a Pixel with 4 KiB pages. Budget at least 558 MB for the APK and 1.56 GB for image contents, plus filesystem overhead, app installation space, caches, build outputs and any previous generations.

```sh
./hb fetch
./hb preview
(cd .build/preview && shasum -a 256 -c SHA256SUMS)
./hb work --preview install
./hb work --preview start
./hb exec --preview -- node --version
sh diagnostics/preview/check.sh paths
sh diagnostics/preview/check.sh smoke
./hb work --preview stop
```

Pass `--serial DEVICE` (or export `ANDROID_SERIAL`) when more than one phone is connected; with a single ADB device, `./hb work`, `./hb exec` and `./hb tty` auto-select it. `./hb work install` also grants `POST_NOTIFICATIONS` over ADB so background `xdg-open` prompts can post notifications.

`./hb preview` builds offline after fetch, runs verification and packages `.build/preview/hyperbionic.apk`. The adjacent `preview.json` identifies the package, version, APK, tool inputs, image and engine. The packager compares the shipped code and assets against the verified lab APK. Installation checks the signed APK and compares the installed bytes with the local file. Keep `.cache/research.jks` local. Changing it breaks upgrades. The checksums identify one build and do not authenticate a third party's download.

Use `--preview` on every work and exec command. It selects `dev.hyperbionic.preview` with its own storage. Omitting it selects the lab app. For a detached job, use the [project workflow](../experiments/README.md) with the same flag. Losing the ADB connection can interrupt observation. Android can suspend or terminate the worker. Recovery can repeat unfinished commands including external writes and requests.

## Compact build

Use `./hb preview --compact` for the smaller image. It omits the Rust compiler, Cargo, the packaged Rust standard library and LLVM 19. The default retains them. The build host still verifies the full input cache. Both APKs have the same package name and use the same signing key. Choose one per installation. Each image digest has its own generation. Switching back to a previously used image reopens its older data.

```sh
./hb preview --compact
(cd .build/preview-compact && shasum -a 256 -c SHA256SUMS)
HB_IMAGE_PROFILE=compact ./hb work --preview --serial "$SERIAL" install
./hb exec --preview --serial "$SERIAL" -- hb-host capabilities
```

The compact profile uses the same guest commands. Check the installed tools in `/usr/share/hyperbionic/tools.json`. To add Rust later use `hb-apt install rustc cargo` in Linux. Repository versions can differ from the full image. Rebuild the default with `./hb preview` to restore the full local build tree. The [compatibility guide](compatibility.md) covers the test controls, Android bridge and optional Wayland probe.

## Minimal build

Use `./hb preview --minimal` for the lean base Linux image (84 MiB APK, 213 MiB unpacked) when you do not want prebundled Go, Node.js, Rust, LLVM, or C/C++ compilers. It keeps Debian userspace (`bash`, coreutils, `find`, `grep`, `sed`, `awk`, `diff`, `patch`, `tar`, `gzip`, `bzip2`, `xz`, `zstd`, `file`, `ps`), `git`, `rg`, `curl`, `openssl`, `sqlite3`, CA certificates, Python 3.15 (`/opt/python`), `hb-apt`, `xdg-open`, and `hb-host`. Install compilers and runtimes on demand with `hb-apt install` (for example `hb-apt install nodejs` or `hb-apt install gcc g++ make`).

```sh
./hb preview --minimal
(cd .build/preview-minimal && shasum -a 256 -c SHA256SUMS)
HB_IMAGE_PROFILE=minimal ./hb work --preview install
./hb work --preview start
./hb exec --preview -- hb-apt install nodejs
./hb exec --preview -- node --version
```

The build host still verifies the full input cache. Rebuild the default with `./hb preview` to restore the full local build tree.

## Upgrade contract

1. Check all sessions for unfinished work with `./hb work --preview --serial "$SERIAL" list` and `status JOB`. Include `--session NAME` before the action for named sessions. Finish jobs, export important outputs and stop the worker. The installer refuses a running preview.
2. Install the next preview in place with the same key. Start it and allow extra time and space for a changed image. An unchanged image reuses its generation.
3. On a new image digest, the worker copies idle session data into a staging directory before publishing it. It keeps project versions, build outputs, homes, ordinary files in `/work`, guest symlinks and the emulated link store. The previous generation remains on disk. A changed tool inventory drops the managed Go cache. Tools still own their normal dependency and source invalidation.
4. For packages installed by `hb-apt`, the worker reads the old receipts, copies their regular files and symlinks under `/usr`, `/etc`, `/opt` and `/var`, and recreates the installed inventory offline. Packages promoted to the signed base use that version. A package executable can replace a fallback link from `/usr/bin/NAME` to `../../opt/TOOL/bin/NAME`. A package link like `python3 -> python3.13` can also replace it when the upgrade restores the named sibling executable. The bundled copy in `/opt` remains intact. Other collisions, missing files, symlinks in parent directories and reserved paths block the upgrade. The worker preserves guest edits without resolving dependencies or checking ABI compatibility again.
5. The queue, job history, patched binaries, path cache, package downloads, bundled fixtures under `/work/{projects,tests,sqlite}` and unlisted system files stay with the old generation. Keep all names of a hard-linked file inside the migrated workspace. A downgrade can reopen an older snapshot. There is no merge or automatic garbage collection of old generations.

An interrupted journal, outstanding claim, pending submission, special file such as a socket, or insufficient space can block migration. The old generation remains intact. Resolve pending work on the original build before updating. Keep independent backups. Do not clear app data to resolve an upgrade error.

For a migration rehearsal use a fresh preview installation and run `sh diagnostics/preview/check.sh seed` before an image change. It downloads the pinned ESLint fixture with package scripts disabled. Run `sh diagnostics/preview/check.sh after` after the change. The latter runs offline and deliberately edits and restores the disposable fixture.

## Before external distribution

- Repeat clean install and upgrade on the Xiaomi and test a 16 KiB page device. Exercise interrupted extraction, low storage and recovery on disposable installs.
- Provide an accessible backup, restore and old-generation cleanup flow. Decide which project data and history must follow a rollback.
- Review permissions, exported components, app isolation, bundled tool licenses and required notices. Provision a separate distribution key and independent artifact verification.
- Publish supported devices and compatibility limits alongside the actual results. The [existing performance qualification](qualification.md) remains separate and open.

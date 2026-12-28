# Hyperbionic 0.1.0-alpha.1

This is a private developer preview for trusted projects on stock ARM64 Android. Use a developer machine with ADB. There is no launcher UI. The APK includes the 29-tool [Linux image](ultra.md), the foreground job service and the test runner. It can access the network. Every project in the app shares its Android UID and private files. Guest sandbox features can be incomplete. Keep credentials and untrusted code out of the installation.

## Build and try it

Use the [Mac toolchain](implementation.md#build-and-run) and an authorized phone. The manifest requires API 34 or later. [Release evidence](../results/preview-20261228/README.md) covers a Pixel with 4 KiB pages. Budget at least 558 MB for the APK and 1.56 GB for image contents, plus filesystem overhead, app installation space, caches, build outputs and any previous generations.

```sh
export SERIAL='your-adb-serial'
./hb fetch
./hb preview
(cd .build/preview && shasum -a 256 -c SHA256SUMS)
./hb work --preview --serial "$SERIAL" install
./hb work --preview --serial "$SERIAL" start
./hb exec --preview --serial "$SERIAL" -- node --version
sh diagnostics/preview/check.sh paths
sh diagnostics/preview/check.sh smoke
./hb work --preview --serial "$SERIAL" stop
```

`./hb preview` builds offline after fetch, runs verification and packages `.build/preview/hyperbionic.apk`. The adjacent `preview.json` identifies the package, version, APK, tool inputs, image and engine. The packager compares the shipped code and assets against the verified lab APK. Installation checks the signed APK and compares the installed bytes with the local file. Keep `.cache/research.jks` local. Changing it breaks upgrades. The checksums identify one build and do not authenticate a third party's download.

Use `--preview` on every work and exec command. It selects `dev.hyperbionic.preview` with its own storage. Omitting it selects the lab app. For a detached job, use the [project workflow](../experiments/README.md) with the same flag. Losing the ADB connection can interrupt observation. Android can suspend or terminate the worker. Recovery can repeat unfinished commands including external writes and requests.

## Upgrade contract

1. Check all sessions for unfinished work with `./hb work --preview --serial "$SERIAL" list` and `status JOB`. Include `--session NAME` before the action for named sessions. Finish jobs, export important outputs and stop the worker. The installer refuses a running preview.
2. Install the next preview in place with the same key. Start it and allow extra time and space for a changed image. An unchanged image reuses its generation.
3. On a new image digest, the worker copies idle session data into a staging directory before publishing it. It keeps project versions, build outputs, homes, ordinary files in `/work`, guest symlinks and the emulated link store. The previous generation remains on disk. A changed tool inventory drops the managed Go cache. Tools still own their normal dependency and source invalidation.
4. The queue, job history, patched binaries, path cache, bundled fixtures under `/work/{projects,tests,sqlite}` and files elsewhere in the Linux image stay with the old generation. Keep all names of a hard-linked file inside the migrated workspace. A downgrade can reopen an older snapshot. There is no merge or automatic garbage collection of old generations.

An interrupted journal, outstanding claim, pending submission, special file such as a socket, or insufficient space can block migration. The old generation remains intact. Resolve pending work on the original build before updating. Keep independent backups. Do not clear app data to resolve an upgrade error.

For a migration rehearsal use a fresh preview installation and run `sh diagnostics/preview/check.sh seed` before an image change. It downloads the pinned ESLint fixture with package scripts disabled. Run `sh diagnostics/preview/check.sh after` after the change. The latter runs offline and deliberately edits and restores the disposable fixture.

## Before external distribution

- Repeat clean install and upgrade on the Xiaomi and test a 16 KiB page device. Exercise interrupted extraction, low storage and recovery on disposable installs.
- Provide an accessible backup, restore and old-generation cleanup flow. Decide which project data and history must follow a rollback.
- Review permissions, exported components, app isolation, bundled tool licenses and required notices. Provision a separate distribution key and independent artifact verification.
- Publish supported devices and compatibility limits alongside the actual results. The [existing performance qualification](qualification.md) remains separate and open.

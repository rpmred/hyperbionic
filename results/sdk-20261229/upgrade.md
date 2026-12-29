# Xiaomi in-place upgrade · 29 December 2026

The existing `dev.hyperbionic.lab` installation on the Xiaomi 2506BPN68G moved from image `bc397ad1…` to `f89792bf…` without clearing app data. The tested full lab APK had SHA-256 `554702d2b2140ecdeb70c0cacdb7a255028d082ba465eefe2b00a8b265a1c046`.

## What failed and what changed

The old workspace had Debian packages owning paths that the new image populated with fallback links. Migration stopped at `python3-minimal` on `/usr/bin/python3`. Handling the versioned link exposed a second collision at the `python3-pip` executable `/usr/bin/pip`. Each failed attempt left the previous workspace available for the next upgrade attempt.

The [upgrade code](../../app/src/dev/hyperbionic/lab/PackageUpgrade.java) replaces only qualifying fallback links in the unpublished stage. It checks versioned link targets after processing all packages, since another package can supply the executable. The CLI now reports a provider error immediately instead of repeating extraction on every foreground startup poll.

## Checks on the updated phone

- The restored inventory contained 77 packages. `/usr/bin/python3` linked to `python3.13` and reported 3.13.5. `/usr/bin/pip` reported 25.1.1 using that interpreter. The bundled `/opt/python/bin/python3` reported 3.15.3.
- A two-file GCC build returned 41. Changing one source and rebuilding returned 42. The untouched object retained its inode and modification time. Make reported the target up to date after each build.
- In the launcher, **Run Linux command** ran `node --version; sleep 8; /usr/bin/python3 -V`. Closing and reopening the dialog redisplayed running job `b8d50721…`, followed by exit 0, Node v26.15.1 and Python 3.13.5. ADB drove the UI. The activity submitted the job through the app-owned provider.
- [Phone check output](upgrade-phone.txt) came from `sh diagnostics/sdk/check.sh codex` without the legacy flag. An identical HTTP submission replayed successfully. A changed request using the same ID returned 409. Codex used scripted local Responses events to edit a failing fixture. No live model was involved.
- The [three-stage plan](../../experiments/detached/recovery.json) compiled, served 12,899 encrypted HTTP requests covering 849,379,336 input bytes, and verified the executable. All three stages finished on attempt 1 in 4.48 seconds. Android terminated the worker after the job finished, so that run cannot establish recovery after worker death.

# Android runtime library

The Java API runs trusted ARM64 Linux software under the owning Android application's UID. It uses the same worker, project store, checkpoint journal and guest environment as Hyperbionic Preview. The [Xiaomi results](../results/sdk-20261229/README.md) identify which parts ran on hardware.

## Build

After `./hb fetch`, run `./hb sdk` for the full image, `./hb sdk --compact` to omit the Rust toolchain and LLVM 19, or `./hb sdk --minimal` for the lean 80 MiB image without prebundled Go, Node.js, Rust, LLVM, or C/C++ toolchains. Select the corresponding output directory under `.build/sdk/full`, `.build/sdk/compact`, or `.build/sdk/minimal`. Verify the pair using `shasum -a 256 -c SHA256SUMS` inside that directory.

| File | Contents |
|---|---|
| `hyperbionic.aar` | Java API, worker, recovery service, private control provider and ARM64 native code |
| `hyperbionic-image.aar` | Linux filesystem and manifest in the hyperbionic asset directory |

Keep both artifacts from one build together. For a local Android build, put the two files in the module's libs directory. Use compile SDK 37, min SDK 34 or later and an ARM64 Android device. The native launcher needs an extracted executable in nativeLibraryDir. Keep the native binaries intact. These are the intended Kotlin DSL settings. A separate application build remains untested.

```kotlin
dependencies {
    implementation(files("libs/hyperbionic.aar", "libs/hyperbionic-image.aar"))
}
android {
    packaging {
        jniLibs {
            useLegacyPackaging = true
            keepDebugSymbols += setOf("**/libhb.so", "**/libtawcroot.so")
        }
    }
}
```

The [library manifest](../sdk/android/AndroidManifest.xml) has no launcher or instrumentation. Its worker and provider are private. Only Android's JobScheduler may bind the recovery service. The owning app supplies the application ID. Reserve its `.work` provider authority, the `:hb_worker` and `:hb_recovery` processes, and the `s-hyperbionic` files directory. Exclude runtime files from cloud backup. Projects, jobs and guest programs share access to the app's data and network. Keep secrets and untrusted code out of the installation.

## Run

Call the blocking API off the UI thread, starting from a visible activity. The first call unpacks the image, so allow space for the [workspace](preview.md). Hyperbionic manages the worker credential inside the app. No port or token is needed from the developer machine.

```java
import dev.hyperbionic.Hyperbionic;
import dev.hyperbionic.Linux;
import java.util.List;
import java.util.Map;

// Inside a background task with an Android Context.
Linux linux = Hyperbionic.initialize(context);
String id = Linux.newJobId();
// Save id before sending if the caller needs to recover from a lost reply.
linux.exec(id, "example", List.of("node", "--version"), 60);
Map<String, Object> status = linux.await(id, 90_000);
String output = linux.log(id, 0).utf8();
```

A successful submission acknowledges a queue entry. Inspect `status.get("state")` for `done`, `failed`, `cancelled`, `timeout` or `error` and read the exit and signal fields when present. A caller's wait timeout leaves the job running. A command deadline is in seconds, up to 86,400. The poll budget is in milliseconds. One blocked I/O call can exceed that budget.

| Operation | Behavior |
|---|---|
| `exec`, `execAt` | Run an argument vector in /work or choose an absolute guest directory and environment overrides. Each project keeps its HOME and HB_BUILD. Use explicit shell arguments for shell syntax. |
| `importProject`, `submit` | Pass a map of relative file names to bytes. Wait for successful import before running in the new source directory. The client accepts up to 4,096 regular files and 16 MiB total. It does not preserve executable bits. |
| `plan` | Supply ordered argument vectors for an imported project. Completed stages are checkpointed. An interrupted stage can repeat, including network writes. |
| `exportFile`, `artifact` | Queue an export relative to HB_BUILD. After success read up to 16 MiB and check the returned SHA-256. |
| `jobs`, `status`, `log`, `cancel` | Reopen the session with initialize after losing the worker or app process. Look up the saved ID. Pass log.next() to the next read. An offset jump indicates rotation. Output combines stdout and stderr. |
| `terminal` | Open an interactive PTY. Read binary chunks until null, then inspect exitCode and signal. Write bytes, resize, send EOF or cancel from a separate thread. A terminal is tied to its connection. |
| `stop` | Stop an idle session. Leave active sessions running if the UI closes. |

The default embedded session is `hyperbionic`. The lab and preview use their existing default workspace. Additional named sessions each unpack their own image and have independent queues. One queue runs one job at a time. Use several projects within one session to share installed packages. Reinitialize after a worker restart. Reuse an ID only with the same encoded request and deadline. Different requests conflict. Job history stays with its image generation across upgrades.

## Verify

```sh
./hb sdk
./hb preview
./hb work --preview --serial "$SERIAL" install
./hb work --preview --serial "$SERIAL" start
PREVIEW=1 sh diagnostics/sdk/check.sh core
```

Export SERIAL before running. The check uses its own `sdk_check` session, which remains on disk. Two Android command-line processes exercise the packaged Java client. ADB launches them. For the optional coding test use `codex` in place of `core` on a disposable, trusted installation without credentials. It fetches pinned packages, disables Codex's sandbox and uses fixed local Responses events to request a known edit. It does not contact a model provider. To use a lab worker, omit PREVIEW. An explicit second argument `legacy` skips HTTP replay only for older workers with the known duplicate-submission bug.

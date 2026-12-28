# Running persistent workspace workloads

[Results, test boundaries and caveats](../results/xiaomi-node-codex-20261228/README.md)

Use a trusted device with USB or paired wireless debugging. Persistent workspaces run inside the single non-debuggable `dev.hyperbionic.lab` Android Foreground Service (`WorkService`), sharing one signed rootfs extraction, live host-assisted guest DNS (`DnsProxy`), and a shell-only (`Binder.getCallingUid() == SHELL_UID`) discovery bridge (`WorkProvider`) over authenticated loopback HTTP (`adb forward`). No `android:debuggable="true"`, no `adb run-as`, and no `am instrument` worker harness are used. Use `--beside` to target a parallel `dev.hyperbionic.beside` install without touching an existing `dev.hyperbionic.lab` install.

```sh
./hb build --offline
./hb verify
# Set DEVICE to one exact adb serial.
work() { ./hb work --serial "$DEVICE" "$@"; }
work install
work start
work import pong experiments/pong
work --wait run pong node test.cjs
```

The host submits an argument array and a SHA-256 checked archive over authenticated loopback HTTP. Native Android supervision (`WorkEngine`, `ActionLog`, `ProjectStore`) processes requests serially per session for both `linux` and `direct` routes, prunes old `project/versions/` directories after atomic symlink switches, writes non-authoritative 5 s heartbeats without `fsync`, and caps automatic `SIGKILL`/OOM retries (default 3). Host-assisted guest DNS (`DnsProxy` + `tawcroot` redirect from `127.0.0.53:53`) resolves domain names automatically through Android's `DnsResolver` without `/etc/hosts` edits.

Without `--wait`, run prints a job ID and returns. Use `workbench list`, `workbench status ID`, `workbench wait ID`, `workbench --offset 0 log ID`, `workbench cancel ID` and `workbench export PROJECT FILE LOCAL_PATH`. New jobs retain the most recent four 256 KiB segments. Older captures keep their original first MiB. Export paths are relative to the build directory. Use `--id ID` before the action for idempotent submissions. The same ID requires the same archive and deadline and returns the original job even if the current project revision changed. Run IDs and project names are single ASCII identifiers. Disconnecting ADB leaves the worker running. [Automatic recovery](detached/README.md#automatic-recovery) is enabled for every new job. Interrupted commands can repeat network requests and other side effects. Stop the worker with `workbench stop` when idle.

For long tasks, [submit a complete on-device plan](detached/README.md). Stage transitions, deadlines and heartbeat updates continue while ADB is disconnected.

## Encrypted TCP traffic

For the external smoke test, run the following in a shell with the function above. Confirm the listening record before sending the requests. Only loopback is bound.

```sh
port=$(adb -s "$DEVICE" forward tcp:0 tcp:19753)
workbench --id listener run pong sh -ec 'node server.cjs 19753 & child=$!; sleep 55; kill -TERM $child; wait $child'
workbench log listener
python3 experiments/pong/external.py "$port"
adb -s "$DEVICE" forward --remove "tcp:$port"
workbench wait listener
workbench log listener
```

Use a fresh ID on subsequent runs. For comparable timing, start the Apple container system and use an available local Linux ARM64 Alpine image. The VM has loopback and no external network. To collect new captures use a fresh directory, save the external client output as `external.jsonl` and concatenate the listener wait and log outputs into `listen.txt`.

```sh
for i in 1 2 3; do
  workbench --id "pong$i" --wait run pong node test.cjs > "$dir/pong$i.txt"
done
sh experiments/pong/linux.sh > "$dir/linux.jsonl"
python3 experiments/pong/report.py "$dir"
```

## Codex exercise

This minimal image lacks normal Android DNS integration. Resolve the npm registry on the device and use the IPv4 result only for the test image. TLS verification stays enabled. Refresh the entry if the address changes. The example assumes a fresh project named cli. The exercise overwrites its own two fixture files under `$HB_BUILD/exercise`.

```sh
workbench import cli experiments/coding-cli
ip=$(adb -s "$DEVICE" shell ping -c 1 -W 2 registry.npmjs.org | sed -n '1s/.*(\([0-9.]*\)).*/\1/p')
test -n "$ip" && workbench --timeout 1800 --wait run cli sh -ec \
  'grep -q registry.npmjs.org /etc/hosts || echo "$1 registry.npmjs.org" >> /etc/hosts; sh install.sh' sh "$ip"
```

On the Mac run the following in separate terminals with the local model already available. The HTTP relay accepts just the selected model and endpoint. Stop both processes and remove the reverse connection after testing. Other apps on the phone may reach the local inference port while the reverse mapping exists.

```sh
OLLAMA_HOST=127.0.0.1:21546 OLLAMA_NO_CLOUD=1 OLLAMA_CONTEXT_LENGTH=32768 ollama serve
python3 experiments/coding-cli/relay.py
```

The first command after setting up the mapping tests normal workspace-write behavior. The optional second exercise uses Android app isolation alone and allows commands throughout that UID. Use it only in a dedicated disposable test package with no sensitive data. It does not qualify the CLI sandbox.

```sh
adb -s "$DEVICE" reverse --no-rebind tcp:21547 tcp:21547
workbench --timeout 200 --wait run cli sh task.sh
workbench --timeout 200 --wait run cli sh task.sh danger-full-access
adb -s "$DEVICE" reverse --remove tcp:21547
workbench export cli exercise/unique.cjs "$dir/unique.cjs"
workbench stop
```

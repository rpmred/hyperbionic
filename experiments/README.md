# Running the Xiaomi workload tests

[Results, test boundaries and caveats](../results/xiaomi-node-codex-20261228/README.md)

Use a trusted device with USB or paired wireless debugging. This is a separate **debuggable, network-enabled** Android package. All projects share one UID. Import only trusted files, never a directory containing credentials. The normal lab APK must already be installed with the same signing key and image digest. The worker checks both before publishing its own filesystem. Do not reinstall the lab on a device with an active build.

```sh
./hb build --offline
./hb verify
./hb work build
# Set DEVICE to one exact adb serial.
workbench() { ./hb work --serial "$DEVICE" "$@"; }
workbench install
workbench start
workbench import pong experiments/pong
workbench --wait run pong node test.cjs
```

The host submits an argument array and a SHA-256 checked archive using ADB run-as. A single worker owns the workspace lease and processes requests serially. Wait for an import to finish before submitting dependent work. Each import publishes a new source revision. The home, Go cache and `$HB_BUILD` persist across revisions. Keep an eye on device space. Archives, results and prior revisions remain in private storage. The 512 MiB input cap and free-space check apply during import. Runtime output files have no quota.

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

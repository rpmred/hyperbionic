# The Workbench action log

A job owns one stream in private device storage. A command in a plan is an action. A plain `run` is one action. The Android worker still owns the queue and execution budget. Its process lease and the guest's inherited lock protect local execution. Every new job uses the local log automatically. There is no network dependency, additional service or consensus group.

## What survives a kill

1. The controller persists a random stream ID. For an existing plan it derives each action ID from that stream, the request and revision identity, and the stage index. The checked request archive holds the arguments.
2. Before launching a command the controller commits an intent with that ID and the attempt number. The child receives `HB_ACTION_ID`. Existing tools can ignore it.
3. When the child returns, the controller appends a result referencing the exact intent position. It updates the heartbeat separately. A completed failure remains terminal.
4. After a kill, replay skips stages with committed successes. An intent without a matching result has an unknown outcome. A new attempt uses the same action ID, records the previous position in `replaces` and sets `mayRepeatEffects`. A new stage following a previous success has no such warning.

Read the events with `./hb work --serial "$DEVICE" events JOB [START]`. START is a zero-based position, inclusive. Save the last position plus one after processing a batch. An interrupted write can leave a partial line. A reader ignores that fragment and the next writer removes it before appending. Each new complete record includes its position, stream ID and CRC32 for corruption detection. The controller checks identities and action order on replay. Existing completion-only histories are readable as a prefix.

The controller saves no registers, arbitrary process memory or open sockets. It cannot see actions inside opaque commands. For example, a CMake invocation can reuse compiler outputs, but individual compiler invocations do not get separate intents. An HTTP server might already have accepted a request when the caller dies. A stable action ID can help a cooperating caller derive a per-request deduplication key. It cannot deduplicate arbitrary external effects on its own.

## Storage adapter

[Actions](controller.py) accepts sequential decisions, including a next action computed from an earlier result. Workbench currently supplies decisions from the checked request. The [adapter tests](../../tests/test_work.py) also use a dynamically chosen action and a second in-memory implementation. The backend factory receives the job directory and stable stream ID. Production selects `LocalLog` only.

| Operation | Contract |
|---|---|
| `stream` | Stable identity scoped to one job, distinct across independent submissions |
| `poll(start)` | Read a contiguous ordered prefix from the inclusive position and establish the next append position |
| `commit_intent(expected, fields)` | Commit the intent at exactly the expected position and return that integer only when authorized to execute |
| `append_result(expected, fields)` | Commit the result at that position, bound to the intent position, action and attempt |

Local commits take an exclusive file lock, check the cursor and file length, append one line and sync it. The first append also syncs the directory. A stale writer, rejected intent or missing acknowledgement stops dispatch. The caller must reload authoritative history after an uncertain write. A complete record with a broken checksum stops replay.

The split follows the ordered append and read operations of [Meta AgentBus](https://github.com/facebookresearch/logact/blob/main/bus/api/src/traits.rs) and separates [intent approval](https://github.com/facebookresearch/logact/blob/main/logact/commit_service/api/src/traits.rs). A future bridge could wrap an AgentBus stream and map physical positions, votes and decisions to this job's contiguous action positions. Approval must precede dispatch. The bridge would need conditional writes or a single sequencer, authenticated identities, and fencing that prevents a displaced worker from executing new actions. A local file lock cannot establish ownership on another computer.

A shared deployment would also need a way to move or reconstruct files and to resolve ambiguous remote effects. A disconnected phone cannot independently grant itself shared ownership. Choosing a replicated backend, deploying LogAct or Raft, and migrating live jobs between devices are outside the local implementation.

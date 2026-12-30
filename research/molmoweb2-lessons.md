# What MolmoWeb2 teaches this project

Date: 29 December 2026.
Source: Ai2, MolmoWeb2 (December 2026).
Models: `allenai/molmoweb2_2B`, `4B`, `9B`, `27B`.
Result: 94.2% WebVoyager at 27B. 89.1% WebVoyager at 4B.
Links: [model](https://huggingface.co/allenai/molmoweb2_27B) · [data](https://huggingface.co/datasets/allenai/MolmoWebMix2) · [code](https://github.com/allenai/molmoweb)

## The takeaway

MolmoWeb2 has no new architecture.
MolmoWeb2 is a stock Qwen3.5 model.

MolmoWeb2 won on training discipline:

1. Only verified successes were kept as training data.
2. Hard cases were collected on purpose.
3. The model practiced on the real web, not only in simulation.

That discipline applies to the Android Subsystem for Linux.
The Android Subsystem for Linux is not a model.
The Android Subsystem for Linux still has training data.
In the Android Subsystem for Linux, training data means workloads, measurements, and fixes.

## What Ai2 did, in plain terms

- Ai2 re-checked every old trajectory with a stricter judge.
- Only 35.7K of 108.4K old trajectories passed. Ai2 discarded the rest.
- Ai2 collected tasks the old teacher had failed.
- A stronger teacher (GLM-5.3-Flash, 320B) solved the failed tasks.
- Ai2 added long-tail websites (579 sites), harder tasks, and multi-website tasks.
- Training ran in stages: broad first, hard second.
- A final RL stage ran on live websites.
- The vision encoder was trained end-to-end. No DOM. No accessibility tree.

The largest gain came from stage 2: hard, long tasks.
The RL stage added a smaller gain, mostly on long tasks.
The lesson: quality and difficulty of examples beat quantity of examples.

## Four rules for the Android Subsystem for Linux

**Rule 1. Train on failures first.**
Keep a named list of failing workloads.
Fix the named failures before general engine work.
Current entries: 256-file traversal, and eight-child process spawn.
Both miss the 10% gate. See [qualification](../docs/qualification.md).

**Rule 2. Discard unverified results.**
A result without a clean run, a matched control, and raw logs does not count.
A run with known device contention does not count.
Old numbers stay in `results/` for history. Old numbers do not guide new work.

**Rule 3. Broad first, hard second.**
Prove a workload on one small project first.
Then prove the same workload on the hard version: restart, disconnect, one-file edit, rebuild.
Group A in [next steps](../docs/next-steps.md) already follows the broad-then-hard order.

**Rule 4. Final checks run on the real target.**
Final checks run on a physical phone.
A Linux VM result is a diagnostic. A Linux VM result is not a qualification.
MolmoWeb2 used live websites for the final RL stage for the same reason.

## One warning

MolmoWeb2 used one judge (GPT-6 Luna) three times:

- GPT-6 Luna filtered the training data.
- GPT-6 Luna rewarded the RL stage.
- GPT-6 Luna scored most benchmarks.

The dataset card states a 26% false-positive rate for GPT-6 Luna against human labels.
Part of the MolmoWeb2 margin may be judge alignment.

The Android Subsystem for Linux must not copy the judge pattern.
Every claimed result needs a check from a second source:
a matched control, a second phone, exported bytes verified outside the app, or a human-run task.

## The failure backlog

| # | Failing workload | Known cost | Next action |
|---|---|---|---|
| 1 | 256-file traversal, in app | +27.4% / +24.1% vs. gate of 10% | Isolate fixed cost vs. per-file cost ([next steps](../docs/next-steps.md), group D) |
| 2 | Eight-child spawn, in app | +13.5% / +16.1% vs. gate of 10% | Isolate fixed cost vs. per-child cost (group D) |
| 3 | 256-file traversal, Linux route | +39.6% / +37.8% | Diagnostic only. Linux route stays experimental |
| 4 | Eight-child spawn, Linux route | +89.4% / +96.5% | Diagnostic only. Linux route stays experimental |

Each entry closes only with: a fix, a clean exclusive-phone re-run, and a second-source check.

## Where the loop runs, and where the loop does not run

The loop runs only where work repeats, an independent checker exists,
failures can be named and kept, and a next round can act on the failures.
No language model takes part. Checkers are the gate, checksums, and external verification.

| Place | Repeated task | Independent checker | Failure memory | Next round acts by |
|---|---|---|---|---|
| Qualification | Timed workloads on a phone | Matched native control, second-source check | The failure backlog in this file | Group D and Group E in [next steps](../docs/next-steps.md) |
| Upgrade migration | Install over an existing image | Exported bytes verified outside the app | Blocked-migration cases in [preview](../docs/preview.md) | Preserving or rejecting each named case before release |
| `hb-apt` installs | Debian package installs | SHA-256 digest on index and archive | Rejected packages and collision cases | Refusing the named package or path in later installs |

The loop does not run in the syscall fast path.
The fast path answers from current state, correctly, every time.
The loop runs around the engine: measuring, naming failures, and choosing changes.

## How the rules get used

- A new result names the backlog entry the result addresses, or states "no backlog entry."
- A fix without a re-measure is not done.
- A re-measure on a contended phone is not done.
- This file is the record. Chat is not the record.

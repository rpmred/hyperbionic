# When to make compatibility decisions

Decide each question at the earliest point where its answer is reliable. A byte in the signed archive is stable. A path opened by a compiler can change between calls, even if its contents came from that archive.

[Agent workflow priorities and timings](../results/agent-20261228/README.md) · [Runtime profiles on Xiaomi and Pixel](../results/hot-20261228/README.md) · [Pixel experiments and reproduction](../results/early-pixel-20261228/README.md) · [Engine](engine.md) · [Workspace milestones](next-steps.md)

## Status after on-device measurements

Phone benchmarks ([early-pixel-20261228](../results/early-pixel-20261228/README.md), [stack-20261228](../results/stack-20261228/README.md), [soak-20261228](../results/soak-20261228/README.md), [hot-20261228](../results/hot-20261228/README.md), and [agent-20261228](../results/agent-20261228/README.md)) established that syscall/loader micro-optimizations do not move real Android wall time while Doze suspend (51.5% of Pixel Webpack), persistent workspaces/caches (18×–534×), and host-assisted DNS do:

- **Removed dead / zero-ROI experiments:**
  - Private ARM64 syscall stack (`TAWC_STACK_CALLS`, `shim_section.h`, `diagnostics/stack/`): zero repeatable wall-time win (68/128 coin-flip soak pairs, worse p95) and slot-leak hazard.
  - Pre-parsed ELF load plans (`tools/prepare.py`, `tools/prepare.c`, `TAWC_PREPARED`): +71.9 KB engine bloat for 51.9 ns/exec.
  - Tar launch-set reordering (`layout.order`) and predictive paging (`diagnostics/early/pages.py`): zero runtime effect because Android extracts the full archive upfront and warm trials had zero major faults.
- **Kept & fixed:**
  - Go standard library packaging fix (`tools/image.py`: `--exclude=^go/doc`, `--exclude=^go/test`).
  - `statx` glibc variadic shim (`vendor/tawcroot/src/shim.c`) and archive index (`tools/layout.py`, `.build/layout.json`).
  - Fixed lock-free ARM64 memory-ordering UB in `vendor/tawcroot/src/pathcache.c` using per-entry seqlock (`seq` CAS `ACQ_REL` / `RELEASE` publish + reader `ACQUIRE` snapshot + `ACQUIRE` fence).
  - Replaced the separate `debuggable="true"` Workbench APK and guest-side `controller.py` with one unified non-debuggable Android Foreground Service (`WorkService`, `WorkProvider`, `WorkEngine`, `ActionLog`, `ProjectStore`, `DnsProxy`, fixed `RecoveryService`) inside `dev.hyperbionic.lab`.

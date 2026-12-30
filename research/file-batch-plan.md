# Batch the file calls: plan

Date: 30 December 2026.
Backlog entry: 256-file traversal. See [failure backlog](molmoweb2-lessons.md).
Measured gap: 256 metadata checks cost 0.265 ms direct, 3.116 ms on the Linux route.
256 opens and closes cost 0.574 ms direct, 3.461 ms on the Linux route.
Source: [performance, section 4](../docs/performance.md).

## What one walk does today

The probe in `tests/native/probe.c` walks 256 files.
For each file the probe makes four calls:

1. `fstatat` — check the file size.
2. `openat` — open the file.
3. `read` — read four bytes.
4. `close` — close the file.

Total: about 1,024 calls for one walk.
On the Linux route, each name-based call pays path recovery and path walking.
A directory listing (`getdents64`) is already one call for all names. Listing is not the gap.
Name lookup and metadata are the gap.

## What batching means here

Batching does not change the guest program. The guest still makes 1,024 calls.
Batching changes the engine answer:

- Answer `fstatat` from engine memory when the directory is unchanged.
- Prove the directory unchanged with one `statx` on the directory, not one walk per file.
- Drop cached answers on rename, link, unlink, and directory replacement.
  The path table already drops entries on those events.

The guest sees the same results. The engine crosses into path walking once per directory, not once per file.

## Steps, in order

1. **Instrument first.** Count time in path recovery, path walking, and metadata adjustment
   for one 256-file walk. Code points are named in [performance, section 4](../docs/performance.md):
   `vendor/tawcroot/src/syscalls_fs.c`, `path_walk.c`, `syscalls_stat.c`.
   No fix before the split is measured. Rule 2 in [the lessons file](molmoweb2-lessons.md) applies.
2. **Prototype behind a flag.** Serve metadata from memory for one directory at a time.
   Validate with one `statx` per directory walk. Keep the stopped fallback for any doubt.
3. **Run the engine tests in the VM.** `tests/engine/run.sh` holds 1,104 tests.
   All tests must pass. Add a test: rename a file mid-walk, expect the new name's metadata.
4. **Measure on one phone, alone.** Exclusive Pixel window, 60 pairs, production build.
   A contended run does not count. Rule 4 in [the lessons file](molmoweb2-lessons.md) applies.
5. **Close or keep the backlog entry.** The entry closes only at or under the 10% gate,
   with a second-source check. Otherwise the measured split stays in the performance doc.

## Audit: every fast-call site, classified

Source: `vendor/tawcroot/src/fastcall.c`, lines 926–943 and 955–1014.
A site earns a cache only when three conditions hold together:
the call repeats in a real workload, the answer is stable or provably invalidated,
and the measured cost is material. A missing condition means no cache.

**Cache candidates (repeated, name-based, read-only):**

- `fstatat` / `statx` — metadata. The measured gap. First candidate.
- `faccessat` / `faccessat2` — existence and access checks. Compilers and shells repeat these.
  Risk: a cached yes after a `chmod` is a wrong permission answer. Validate with the directory check.
- `readlinkat` — link targets. Git and loaders repeat these. Invalidate on link changes.
- `openat` — the file descriptor cannot be cached; each open owns offset and locks.
  Only the resolved path can be reused. Path reuse already exists in the path table.

**Already batched or constant (no work):**

- `getdents64` — one call lists all names. Listing is not the gap.
- `getuid` / `geteuid` / `getgid` / `getegid`, `uname`, `getcwd` — constant or near-constant per process.
- Directory path mapping — the shared path table already answers from memory.

**Never cache:**

- `read`, `write`, positional reads and writes — file data changes under the engine.
- `clone`, `execve` — process creation. A separate backlog entry, not a cache problem.
- `mmap`, `mprotect`, `munmap`, `brk` — memory state belongs to the kernel.
- `unlinkat`, `mkdirat`, `renameat`, `linkat`, `symlinkat`, `fchmodat`, `utimensat`, `chdir` —
  mutations. Mutations are invalidation sources for the caches, never cache subjects.
- `dup`, `dup3`, `close` — descriptor state belongs to the kernel.

Order of work follows measured cost, not the length of the candidate list:
metadata first, then access checks, then link targets. Each candidate repeats the five steps above.

## What batching will not fix

Batching does not fix child program start. Eight-child spawn is a separate backlog entry.
Batching does not make the Linux route qualified. Batching is one candidate for one entry.

/* Shared cache of resolved directory prefixes.
 *
 * Translating a path means one readlinkat per component, because a
 * symlink's absolute target must be resolved in the guest's root. The
 * answer for a directory prefix ("usr/include/c++/14") hardly ever
 * changes, so it is remembered: normalized guest prefix -> resolved,
 * symlink-free path relative to the rootfs fd. The leaf is never cached.
 *
 * One table per rootfs, a file next to it mapped MAP_SHARED by every
 * process of every session on that rootfs, so what one compiler process
 * resolved the next one reuses. Without that file there is no cache:
 * sessions could not see each other's changes.
 *
 * What a prefix resolves to changes only when a name on the way stops
 * being, or becomes, a symlink. The handlers that can do that (symlinkat,
 * unlinkat of a symlink, renames of directories and symlinks) bump the
 * generation, which every entry carries. A resolved directory that is
 * merely removed or renamed away needs no bump: the kernel then fails the
 * lookup below it, which is the right answer. Prefixes with an inner `..`
 * also depend on the directory it climbs out of: rmdir bumps those.
 *
 * Entries are not locked. Each carries a checksum over its key, result
 * and generation, and a reader validates its own copy, so a torn or
 * half-written entry is a miss. */

#pragma once

#include <stddef.h>
#include <stdint.h>

/* Longest key + result an entry can hold. */
#define TAWCROOT_PC_DATA 232

/* Map the table named by the store path (`<store>.cache`). `fresh`: a
 * top-level start, which creates the file and drops what is in it, since
 * the rootfs may have changed while no session was running. */
void tawcroot_pathcache_open(const char *store_host_path, int fresh);

int tawcroot_pathcache_on(void);
/* The table's fd (-1: none), handed on by exec; adopt maps it in the new
 * image and returns where. */
int tawcroot_pathcache_fd(void);
uintptr_t tawcroot_pathcache_adopt(int fd);

/* Entry flag: nothing that an open could wait on (a FIFO, a character
 * device) was at the resolved name. Holds as long as the entry does:
 * mknod of one bumps the generation, as does renaming one. */
#define TAWCROOT_PC_PLAIN 1

/* The generation to read before resolving something to be added. */
uint32_t tawcroot_pathcache_gen(int dotdot);

/* Resolved form of key[0..n) into `out` (NUL-terminated), or -1. `dotdot`:
 * the key holds a `..`. An empty key is the root and always resolves. */
long tawcroot_pathcache_get(const char *key, size_t n, int dotdot,
			    char *out, size_t cap, int *flags);
void tawcroot_pathcache_put(const char *key, size_t n, int dotdot,
			    uint32_t gen, const char *res, size_t rn,
			    int flags);

/* A symlink may have come or gone / a directory was removed. */
void tawcroot_pathcache_bump(void);
void tawcroot_pathcache_bump_rmdir(void);

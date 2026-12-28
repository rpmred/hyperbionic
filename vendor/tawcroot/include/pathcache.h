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
 * being, or becomes, a symlink, or stands for another directory. Every
 * name has a counter (it shares it with the few names that hash alike), an
 * entry remembers which names its walk met and the sum of their counters,
 * and the handlers that can make such a change (symlink, link, whose
 * emulation makes symlinks, unlink of a symlink, rmdir, renames of either,
 * mknod of what an open can wait on) count its name up, before and after.
 *
 * Entries are not locked. Each carries a checksum over its key, result
 * and generation, and a reader validates its own copy, so a torn or
 * half-written entry is a miss. */

#pragma once

#include <stddef.h>
#include <stdint.h>

/* Longest key + result an entry can hold. */
#define TAWCROOT_PC_DATA 212

/* Map the table named by the store path (`<store>.cache`). `fresh`: a
 * top-level start, which creates the file and drops what is in it, since
 * the rootfs may have changed while no session was running. */
void tawcroot_pathcache_open(const char *store_host_path, int fresh);

/* As opening it `fresh` does: what it knows is no longer believed. */
void tawcroot_pathcache_forget(void);
/* Tests: as if it had never been opened. */
void tawcroot_pathcache_close(void);

int tawcroot_pathcache_on(void);
/* The table's fd (-1: none), handed on by exec; adopt maps it in the new
 * image and returns where. */
int tawcroot_pathcache_fd(void);
uintptr_t tawcroot_pathcache_adopt(int fd);

/* Entry flag: nothing that an open could wait on (a FIFO, a character
 * device) was at the resolved name. Holds as long as the entry does:
 * mknod of one bumps the generation, as does renaming one. */
#define TAWCROOT_PC_PLAIN 1

/* The names a walk has met. */
#define TAWCROOT_PC_NAMES 12
struct tawcroot_pc_names {
	uint8_t  n;           /* > TAWCROOT_PC_NAMES: too many to cache */
	uint16_t id[TAWCROOT_PC_NAMES];
};
void tawcroot_pathcache_names(struct tawcroot_pc_names *set,
			      const char *path, size_t n);

/* Changes with every change of any name. Read before a walk, and given to
 * _put, which drops what a change overtook. */
uint32_t tawcroot_pathcache_now(void);

/* Resolved form of key[0..n) into `out` (NUL-terminated), or -1. An empty
 * key is the root and always resolves. The names it rests on go into `add`
 * unless that is NULL. */
long tawcroot_pathcache_get(const char *key, size_t n, char *out, size_t cap,
			    int *flags, struct tawcroot_pc_names *add);
/* Like get, but if the resolved prefix equals the caller's own key,
 * set *same to 1 without writing out. Never returns shared memory. */
long tawcroot_pathcache_lookup(const char *key, size_t n, char *out, size_t cap,
			    int *flags, struct tawcroot_pc_names *add,
			    int *same);
/* `names`: of the walk, in which those of `key` need not be. NULL: `key`
 * was found to hold no symlink. `view`: tawcroot_view_seq() from before the
 * walk; nothing is added when a chroot came since, for the answer is the
 * old root's. */
void tawcroot_pathcache_put(const char *key, size_t n, uint32_t now,
			    uint32_t view,
			    const struct tawcroot_pc_names *names,
			    const char *res, size_t rn, int flags);

/* A sum that changes with each of them. */
uint32_t tawcroot_pathcache_sum(const struct tawcroot_pc_names *names);

/* 0: the file is certainly no object of the link store. Whoever makes one
 * adds it first. All are forgotten by _objects(0), and until _objects(1)
 * any file may be one; call these with the store locked. */
int tawcroot_pathcache_may_be_object(uint64_t ino);
/* `stamp` changes with the store. Whether that is still as it was at the
 * last _stamp(), and so is what is known of it: a table written back in part
 * before the power went is not. */
int tawcroot_pathcache_objects_kept(uint64_t stamp);
void tawcroot_pathcache_objects_stamp(uint64_t stamp);
void tawcroot_pathcache_add_object(uint64_t ino);
void tawcroot_pathcache_objects(int known);
/* There is no store: a new table is right as it is. */
void tawcroot_pathcache_no_objects(void);

/* The last name in `path` changes, or did. */
void tawcroot_pathcache_bump(const char *path);

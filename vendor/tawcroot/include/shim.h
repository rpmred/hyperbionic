/* Patched copies of the guest's ld.so and libc.so.6 (fastcall.h), made on
 * first use and kept in `<store>.shim/`, named after the original's
 * identity, so a changed library gets a new one. Only code differs: the
 * replaced `svc`s, and stubs in the slack after the text segment. aarch64
 * glibc only; without a copy the original runs, and traps. */

#pragma once

#include <stddef.h>
#include <sys/stat.h>

/* Open the directory; `create` at a session's start. */
void tawcroot_shim_open_dir(const char *store_host_path, int create);
int  tawcroot_shim_dir_fd(void);   /* -1: none; handed on by exec */
void tawcroot_shim_adopt(int fd);

/* The copy of the library open at `fd` (`st`: its fstat), O_CLOEXEC, or
 * -1. `is_ld`: it is the ld.so of a guest being started. */
int tawcroot_shim_open(int fd, const struct stat *st, int is_ld);

/* Is this a libc.so.6 by name? */
int tawcroot_shim_is_libc(const char *path);

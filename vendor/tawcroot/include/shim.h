/* Patched copies of the guest's ld.so, libc.so.6 and static programs
 * (fastcall.h), made on first use (a program: on its second, since many are
 * run only once) and kept in `<store>.shim/`, named after the original's
 * identity, so a changed file gets a new one. Only code differs: the
 * replaced `svc`s, and stubs in the slack after the text segment. aarch64
 * only. Go programs are skipped by default. TAWC_STACK_CALLS tests a
 * private stack for a recognized syscall wrapper (see shim_section.h).
 * Without a copy the original runs, and traps. */

#pragma once

#include <stddef.h>
#include <sys/stat.h>

/* Open the directory; `create` at a session's start. */
void tawcroot_shim_open_dir(const char *store_host_path, int create);
int  tawcroot_shim_dir_fd(void);   /* -1: none; handed on by exec */
void tawcroot_shim_adopt(int fd);

/* The copy of the file open at `fd` (`st`: its fstat), O_CLOEXEC, or -1. */
enum tawc_shim {
	TAWC_SHIM_LIBC,
	TAWC_SHIM_LD,       /* the ld.so of a guest being started */
	TAWC_SHIM_PROGRAM,  /* a program without one */
};
int tawcroot_shim_open(int fd, const struct stat *st, enum tawc_shim kind);

/* Is this a libc.so.6 by name? */
int tawcroot_shim_is_libc(const char *path);

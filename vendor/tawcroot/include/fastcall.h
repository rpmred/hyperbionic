/* Calls that reach us without a trap.
 *
 * A trapped syscall costs a signal delivery and a sigreturn, several times
 * what the call itself does. glibc makes nearly all of a build's calls, so
 * its ld.so and libc.so.6 are run from patched copies (shim.c): the
 * `svc #0` of the calls below is a branch to a stub that calls
 * tawcroot_fast, at the fixed address we are linked at.
 *
 * tawcroot_fast answers only what is simple: a path the cache can resolve,
 * no bind, no emulated link, no error that a handler would act on. For all
 * else it restores the registers and makes the call at an `svc` that
 * traps, so the handlers see it as ever.
 *
 * It runs on the guest's stack with the guest's signals open, and a guest
 * handler may longjmp out of it: no locks, no scratch slots, no fds held. */

#pragma once

#include <stddef.h>
#include <stdint.h>

/* The stubs' targets (arch/aarch64_stub.S); the second one for ld.so's. */
extern char tawcroot_fast[], tawcroot_fast_ld[];

/* The same in place of glibc's __syscall_cancel_arch(&cancelhandling, nr,
 * a..f), which every cancellable call of a threaded program goes through;
 * x17: that function, for all we don't answer and once the thread is
 * cancelled. One cancelled meanwhile notices at its next such call. */
extern char tawcroot_fast_cancel[];

/* Nonzero: tawcroot_fast_call may answer it. The others cost a lookup. */
#define TAWC_FAST_NRS 512
extern const uint8_t tawcroot_fast_nr[TAWC_FAST_NRS];

struct tawc_fast_ret {
	long rv;
	long done;   /* 0: make the call the usual way */
};

/* clone(2) with these arguments, outside the handler (syscalls_ipc.c), if
 * it is a plain fork; else -ENOSYS. */
long tawcroot_fork(const long a[5]);

/* execve(2) outside the handler (exec_handler.c). Returns only if it fails,
 * then maybe 1: leave it to the handler. */
long tawcroot_exec_fast(const char *path, const char *const *argv,
			const char *const *envp);

/* A raw syscall that goes to its handler, as the guest's own do. */
long tawcroot_trapping_syscall(long nr, long a, long b, long c, long d,
			       long e, long f);

/* `r`: the guest's x0..x15. */
struct tawc_fast_ret tawcroot_fast_call(const long *r, long from_ld);

/* This process's working directory changes, or did: before and after. */
void tawcroot_cwd_changes(void);
/* getdents64 as its handler does it, called from anywhere; a lot of stack
 * only if an entry must be hidden or retyped. */
long tawcroot_getdents(int fd, void *buf, unsigned int count);

/* tawcroot_open_exec() of a path the cache knows to be no more than a
 * file's; else -EAGAIN. */
struct stat;
long tawcroot_quick_open_exec(const char *path, struct stat *st, char *exe,
			      size_t cap);

/* A page of the guest's may become unreadable, or did: before and after. */
void tawcroot_mm_changes(void);

/* Configure the file-operation control before entering a guest. */
void tawcroot_configure_paths(char *const *env);

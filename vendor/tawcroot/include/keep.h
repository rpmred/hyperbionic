/* `tawcroot -k FD -r ROOTFS [-b ...]`: set up once, then start a program for
 * each request that arrives on FD.
 *
 * Installing the seccomp filter makes the kernel interrupt every core, which
 * has to wait for those that sleep, and the rest of the set-up is the same
 * for every start with the same arguments. Here it is done once; each
 * program begins as a guest's own exec does (exec_direct.h).
 *
 * FD is a SOCK_SEQPACKET socket. A request is a struct tawcroot_keep_request
 * and then its argv and envp strings, each with its NUL, in one message with
 * three fds: the program's 0, 1 and 2. The answer is an int32_t: the pid,
 * or -errno if nothing was started. The program is the caller's child, not
 * ours (CLONE_PARENT), so FD's other end must be with our parent. It leads
 * a process group of its own and starts in our working directory. ESTALE:
 * the rootfs is no longer the one we have open; EAGAIN: 256 programs are
 * running. If the program can't be run it says so and exits with 126 or 127,
 * as one started the usual way does.
 *
 * Every start is a session of its own: it sees what others have changed in
 * the image since the last one.
 *
 * When FD's other end is closed, as it is when the caller dies, the programs
 * that still run are killed and this process ends. */

#pragma once

#include <stdint.h>

#define TAWCROOT_KEEP_MAX (96 * 1024)

struct tawcroot_keep_request {
	uint32_t argc, envc;
};

/* main.c: argv[0] as this process's first program, or a message and exit. */
__attribute__((noreturn))
void tawcroot_exec_first(char *const *argv, char *const *envp);

__attribute__((noreturn)) void tawcroot_keep(int fd, const char *rootfs);

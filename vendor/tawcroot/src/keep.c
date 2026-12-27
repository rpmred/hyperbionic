/* See include/keep.h. */

#include <stddef.h>
#include <stdint.h>

#include <signal.h>
#include <poll.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/uio.h>

#include "errno_neg.h"
#include "exec_handler.h"
#include "io.h"
#include "keep.h"
#include "linkstore.h"
#include "path.h"
#include "pathcache.h"
#include "raw_sys.h"
#include "stack_budget.h"
#include "sysnr.h"
#include "tawc_string.h"
#include "tawc_uapi.h"

/* On tawcroot's own full-size stack. */
TAWCROOT_FRAME_CAP_EXEMPT

#define STRINGS 1024            /* argv and envp together */
#define RUNNING 256             /* programs at a time */
#define CLONE_PIDFD_  0x00001000L
#define CLONE_VM_     0x00000100L
#define CLONE_VFORK_  0x00004000L
#define CLONE_PARENT_ 0x00008000L

/* The child runs on this stack until its exec, as after vfork(2). */
__attribute__((returns_twice))
extern long tawcroot_raw_syscall(long nr, long a, long b, long c, long d,
				 long e, long f);

static _Alignas(16) char g_message[TAWCROOT_KEEP_MAX];
static char *g_strings[STRINGS + 2];

/* A pidfd of each program that may still run. */
static struct pollfd g_running[RUNNING];
static size_t g_n_running;

/* Forgets those that ended. */
static void prune(void)
{
	const long none[2] = { 0, 0 };
	if (!g_n_running ||
	    TAWC_RAW(TAWC_SYS_ppoll, (long)g_running, (long)g_n_running,
		     (long)none, 0, 0, 0) <= 0)
		return;
	size_t kept = 0;
	for (size_t i = 0; i < g_n_running; i++) {
		if (g_running[i].revents) tawc_close(g_running[i].fd);
		else g_running[kept++] = g_running[i];
	}
	g_n_running = kept;
}

/* Splits the message's strings into argv and envp; 0 if it is malformed. */
static int split(size_t n)
{
	struct tawcroot_keep_request q;
	if (n < sizeof q || g_message[n - 1] != 0) return 0;
	memcpy(&q, g_message, sizeof q);
	if (q.argc == 0 || q.argc > STRINGS || q.envc > STRINGS - q.argc)
		return 0;
	size_t at = sizeof q, k = 0;
	for (uint32_t i = 0; i < q.argc + q.envc; i++) {
		if (i == q.argc) g_strings[k++] = 0;
		if (at >= n) return 0;
		g_strings[k++] = g_message + at;
		at += tawc_strlen(g_message + at) + 1;
	}
	if (q.envc == 0) g_strings[k++] = 0;
	g_strings[k] = 0;
	return at == n;
}

static int same_rootfs(const char *rootfs)
{
	struct stat a, b;
	return TAWC_RAW(TAWC_SYS_fstatat, AT_FDCWD, (long)rootfs, (long)&a, 0,
			0, 0) == 0 &&
	       TAWC_RAW(TAWC_SYS_fstat, tawcroot_rootfs_fd, (long)&b, 0, 0, 0,
			0) == 0 &&
	       a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}

static __attribute__((noreturn, noinline)) void child(const int fds[3])
{
	(void)TAWC_RAW(TAWC_SYS_setpgid, 0, 0, 0, 0, 0, 0);
	for (int i = 0; i < 3; i++)
		(void)TAWC_RAW(TAWC_SYS_dup3, fds[i], i, 0, 0, 0, 0);
	size_t argc = 0;
	while (g_strings[argc]) argc++;
	tawcroot_exec_first(g_strings, g_strings + argc + 1);
}

static __attribute__((noinline)) long start(const int fds[3])
{
	static int pidfd;
	prune();
	if (g_n_running == RUNNING) return TAWC_EAGAIN;
	pidfd = -1;
	long pid = tawcroot_raw_syscall(
		TAWC_SYS_clone,
		CLONE_VM_ | CLONE_VFORK_ | CLONE_PARENT_ | CLONE_PIDFD_, 0,
		(long)&pidfd, 0, 0, 0);
	if (pid == 0) child(fds);
	if (pid > 0 && pidfd >= 0)
		g_running[g_n_running++] = (struct pollfd){ pidfd, POLLIN, 0 };
	return pid;
}

/* The caller is gone, and its programs go with it. PR_SET_PDEATHSIG would
 * be about the thread that started us, not about its process. */
static __attribute__((noreturn)) void end(int status)
{
	for (size_t i = 0; i < g_n_running; i++)
		(void)TAWC_RAW(TAWC_SYS_pidfd_send_signal, g_running[i].fd,
			       SIGKILL, 0, 0, 0, 0);
	tawc_exit_group(status);
}

void tawcroot_keep(int fd, const char *rootfs)
{
	(void)tawc_prctl(PR_SET_PDEATHSIG, 0, 0, 0, 0);
	(void)tawc_fcntl(fd, F_SETFD, FD_CLOEXEC);
	for (;;) {
		struct iovec v = { g_message, sizeof g_message };
		union {
			struct cmsghdr h;
			char room[CMSG_SPACE(3 * sizeof(int))];
		} c;
		struct msghdr m = {
			.msg_iov = &v, .msg_iovlen = 1,
			.msg_control = &c, .msg_controllen = sizeof c,
		};
		const long n = TAWC_RAW(TAWC_SYS_recvmsg, fd, (long)&m,
					MSG_CMSG_CLOEXEC, 0, 0, 0);
		if (n == TAWC_EINTR) continue;
		if (n <= 0) end(n < 0);

		int fds[3] = { -1, -1, -1 };
		size_t got = 0;
		if (m.msg_controllen >= sizeof c.h &&
		    c.h.cmsg_level == SOL_SOCKET &&
		    c.h.cmsg_type == SCM_RIGHTS) {
			got = (c.h.cmsg_len - CMSG_LEN(0)) / sizeof(int);
			if (got > 3) got = 3;
			memcpy(fds, CMSG_DATA(&c.h), got * sizeof(int));
		}
		int32_t answer;
		if (got != 3 || (m.msg_flags & (MSG_TRUNC | MSG_CTRUNC)) ||
		    !split((size_t)n)) {
			answer = TAWC_EINVAL;
		} else if (!same_rootfs(rootfs)) {
			answer = TAWC_ESTALE;
		} else {
			/* As every session: what others did to the image since
			 * the last one is not in the caches. */
			tawcroot_pathcache_forget();
			tawcroot_linkstore_index();
			answer = (int32_t)start(fds);
		}
		for (size_t i = 0; i < got; i++) tawc_close(fds[i]);
		(void)TAWC_RAW(TAWC_SYS_sendto, fd, (long)&answer,
			       sizeof answer, MSG_NOSIGNAL, 0, 0);
	}
}

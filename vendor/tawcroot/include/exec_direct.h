/* The quick way to run a guest execve (exec_handler.c has the general
 * one, which takes over whenever this one declines).
 *
 * The kernel execs tawcroot itself with the guest's own argv, and the
 * guest's envp followed by a few strings of ours: the view's paths and,
 * last, the rest of the state as text. The new image finds that marker,
 * adopts the state and the inherited fds (the ELF, its ld.so, rootfs,
 * binds, link store, path cache), maps the guest, takes its strings out of
 * the initial stack and starts the guest on it. So argv, envp, stack,
 * cmdline and size limits are the kernel's own work, and nothing is opened
 * or resolved twice.
 *
 * Divergence: /proc/<pid>/environ ends in NULs where our strings were. */

#pragma once

#include <stddef.h>
#include <stdint.h>

#include "identity.h"
#include "linkstore.h"
#include "path.h"

/* How the last string of envp starts, and what follows in it: struct
 * tawcroot_exec_direct up to and with its last bind and its identity, seven
 * bits to a byte so that it holds no NUL. */
#define TAWCROOT_EXEC_DIRECT_MARK "\001tawcroot-exec-1:"
#define TAWCROOT_EXEC_DIRECT_MARK_LEN (sizeof TAWCROOT_EXEC_DIRECT_MARK - 1)

struct tawcroot_exec_direct {
	int32_t  exe_fd;
	int32_t  interp_fd;       /* -1: none */
	int32_t  cache_fd;
	int32_t  ipc_fd;
	uint32_t n_strings;       /* ours in envp, this one included; even */
	int32_t  shim_fd;
	uint64_t sigmask;
	uint64_t ipc_key_dev, ipc_key_ino;
	uint64_t exec_dev;        /* a device known not to be noexec */
	struct tawcroot_store_fds store;
	tawc_identity identity;
	struct tawcroot_view_fds view;
};

/* The strings before it, in order: the path the guest exec'd, its ELF's
 * canonical guest path ("": unknown), the link store's host path, then
 * tawcroot_view_export's, then "" if that makes the count even. */
enum { TAWC_ED_PATH, TAWC_ED_EXE, TAWC_ED_STORE, TAWC_ED_VIEW };
#define TAWCROOT_EXEC_DIRECT_MAX_STRINGS (TAWC_ED_VIEW + 1 + \
					  2 * TAWCROOT_MAX_BINDS + 2)

/* Bytes `n` bytes take as such text (no NUL), and the conversions. */
static inline size_t tawcroot_text_len(size_t n)
{
	return n + (n + 6) / 7;
}
void tawcroot_text_put(char *out, const void *in, size_t n);
void tawcroot_text_get(void *out, const char *in, size_t n);

/* A device exec_handler.c has seen without MS_NOEXEC. */
extern uint64_t tawcroot_exec_dev;

/* Is envp's last string such a marker? Then the process never returns
 * from exec_direct_child. `auxv` is the kernel's. */
int tawcroot_exec_direct_is_child(char *const *envp, size_t envc);
__attribute__((noreturn))
void tawcroot_exec_direct_child(int argc, char **argv, char **envp,
				size_t envc, void *auxv);

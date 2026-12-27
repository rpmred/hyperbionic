/* Runtime-control syscall handlers — guest-side denials and shadow
 * virtualization for seccomp/prctl/rt_sigaction/rt_sigprocmask and the
 * mount-management family. See syscalls_control.c.
 */

#pragma once

#include <stdint.h>

/* Register the control handler set in the dispatch table. Called from
 * tawcroot_dispatch_init. */
void tawcroot_control_register(void);

/* Signals the guest has ever installed a handler for, bit (sig - 1), and
 * CLONE_CLEAR_SIGHAND for those in `sigs`; clone3 (syscalls_ipc.c). */
uint64_t tawcroot_caught_signals(void);
void tawcroot_reset_signals(uint64_t sigs);
extern char tawcroot_clone3_insn[];

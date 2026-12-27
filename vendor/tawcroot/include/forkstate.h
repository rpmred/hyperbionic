/* Does this process have anything that a fork child must reset
 * (child_reset, syscalls_ipc.c)? Set, for good, before a lock the reset
 * frees is taken, or a handoff slot, broker connection or attached segment
 * comes to be. Few processes ever do, and looking at each of those takes a
 * fork child a page fault apiece. */

#pragma once

extern int tawcroot_fork_state;

static inline void tawcroot_fork_state_set(void)
{
	if (!__atomic_load_n(&tawcroot_fork_state, __ATOMIC_RELAXED))
		__atomic_store_n(&tawcroot_fork_state, 1, __ATOMIC_SEQ_CST);
}

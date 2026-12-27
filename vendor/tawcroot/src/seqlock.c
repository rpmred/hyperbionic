/* See include/seqlock.h. */

#include <stddef.h>
#include <stdint.h>

#include "raw_sys.h"
#include "seqlock.h"
#include "sysnr.h"

#define MADV_WIPEONFORK_ 18

static uint32_t g_writers_plain;
/* The largest page, so that nothing else is wiped with it. In .bss that is
 * past the file: MADV_WIPEONFORK is for anonymous memory (elsewhere it
 * fails, and the plain counter does). */
static uint8_t g_wiped[16384] __attribute__((aligned(16384)));
uint32_t *tawc_seq_writers = &g_writers_plain;

void tawc_seq_init(void)
{
	if (tawc_seq_writers != &g_writers_plain) return;
	if (TAWC_RAW(TAWC_SYS_madvise, (long)g_wiped, sizeof g_wiped,
	             MADV_WIPEONFORK_, 0, 0, 0) != 0)
		return;
	uint32_t *w = (uint32_t *)(void *)g_wiped;
	*w = __atomic_load_n(&g_writers_plain, __ATOMIC_RELAXED);
	tawc_seq_writers = w;
}

void tawc_seq_repair(struct tawc_seqlock *l)
{
	uint32_t s = __atomic_load_n(&l->seq, __ATOMIC_SEQ_CST);
	if (!(s & 1) || __atomic_load_n(tawc_seq_writers, __ATOMIC_SEQ_CST))
		return;
	/* Odd, and no writer here: a fork child's copy of a write in
	 * progress. A live writer would have changed `seq` before it
	 * stopped counting, so this CAS fails unless it is inherited.
	 * Claimed at s + 2 (still odd), counted, like a writer. */
	__atomic_fetch_add(tawc_seq_writers, 1, __ATOMIC_SEQ_CST);
	if (__atomic_compare_exchange_n(&l->seq, &s, s + 2, 0,
					__ATOMIC_SEQ_CST, __ATOMIC_RELAXED)) {
		if (__atomic_load_n(&l->staged, __ATOMIC_ACQUIRE) == s)
			for (size_t i = 0; i < l->n; i++)
				__atomic_store_n(&l->data[i],
						 __atomic_load_n(&l->stage[i],
								 __ATOMIC_RELAXED),
						 __ATOMIC_RELAXED);
		__atomic_store_n(&l->seq, s + 3, __ATOMIC_SEQ_CST);
	}
	__atomic_fetch_sub(tawc_seq_writers, 1, __ATOMIC_SEQ_CST);
}

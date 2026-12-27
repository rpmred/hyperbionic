/* Pure cBPF builder; see filter_build.h. Kept free of raw_sys.h and
 * process globals so the unit tests can run its output through an
 * interpreter.
 *
 * Shape:
 *
 *     LD arch; wrong arch            → KILL_PROCESS
 *     LD nr;   x86_64 nr ≥ 2^30      → ERRNO(ENOSYS)   (x32 ABI)
 *     binary search over runs of nrs that share a verdict
 *     untrapped                      → ALLOW
 *     trapped: predicates (if any) hold, else → ALLOW
 *     tail: ip == one of ours        → ALLOW, else TRAP(tag)
 *
 * Untrapped numbers reach ALLOW having loaded only arch and nr, which
 * is what lets the kernel's seccomp action cache (5.11+) skip the
 * filter for them; older kernels walk the tree (test_filter.c prints
 * the current figures).
 *
 * To fill that cache the kernel runs the program once per syscall
 * number when it is installed, so every start pays for its length and
 * for its depth: hence runs, and shared RETs.
 *
 * Written from the last instruction to the first. BPF only jumps
 * forward, so every target is there already and nothing is patched.
 * jt/jf reach 255 instructions; near() puts a stepping stone where a
 * target is further away than that. */

#include <stddef.h>
#include <stdint.h>

#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>

#include "errno_neg.h"
#include "filter_build.h"
#include "string.h"

#define X32_SYSCALL_BIT 0x40000000u
#define ENOSYS_ERRNO    38
#define REACH           250             /* two stones short of 255 */

/* A target: an index into prog, or one of these, wherever the nearest is. */
enum { ALLOW = -1, TAIL = -2 };

struct bld {
	struct sock_filter *prog;
	long at;                /* the first instruction so far */
	long allow, tail;       /* the nearest RET ALLOW, and way to the tail */
	int overflow;
};

static long emit(struct bld *b, uint16_t code, uint32_t k, long jt, long jf)
{
	if (b->at == 0) {
		b->overflow = 1;
		return 0;
	}
	b->prog[--b->at] = (struct sock_filter){ code, (uint8_t)jt,
						 (uint8_t)jf, k };
	return b->at;
}

static long ja(struct bld *b, long to)
{
	return emit(b, BPF_JMP | BPF_JA, (uint32_t)(to - b->at), 0, 0);
}

/* `to`, or a stepping stone to it, within reach of what comes next. */
static long near(struct bld *b, long to)
{
	if (to == ALLOW) {
		if (b->allow - b->at > REACH)
			b->allow = emit(b, BPF_RET | BPF_K, SECCOMP_RET_ALLOW,
					0, 0);
		return b->allow;
	}
	if (to == TAIL) {
		if (b->tail - b->at > REACH) b->tail = ja(b, b->tail);
		return b->tail;
	}
	return to - b->at > REACH ? ja(b, to) : to;
}

static long cond(struct bld *b, uint16_t op, uint32_t k, long yes, long no)
{
	yes = near(b, yes);
	no = near(b, no);
	return emit(b, BPF_JMP | op | BPF_K, k, yes - b->at, no - b->at);
}

/* A = the word at `off`, then on to `next`. */
static long load(struct bld *b, size_t off, long next)
{
	next = near(b, next);
	if (next != b->at) ja(b, next);
	return emit(b, BPF_LD | BPF_W | BPF_ABS, (uint32_t)off, 0, 0);
}

/* Low and high words of args[i] (both arches are little-endian). */
#define ARG_LO(i)    (offsetof(struct seccomp_data, args) + 8 * (i))
#define ARG_HI(i)    (ARG_LO(i) + 4)

/* args[arg] != 0 and not in [lo, hi). lo != 0, so a NULL is never inside;
 * lo and hi share their high word (validated). */
static long outside(struct bld *b, const tawcroot_trap_pred *p, long next)
{
	const uint32_t lo_hi = (uint32_t)(p->lo >> 32);
	long not_in = TAIL, below = TAIL;
	if (lo_hi != 0) {
		not_in = cond(b, BPF_JEQ, 0, next, TAIL);
		not_in = load(b, ARG_LO(p->arg), not_in);
		not_in = cond(b, BPF_JEQ, 0, not_in, TAIL);
	} else {
		below = cond(b, BPF_JEQ, 0, next, TAIL);
	}
	long in = cond(b, BPF_JGE, (uint32_t)p->hi, TAIL, next);
	in = cond(b, BPF_JGE, (uint32_t)p->lo, in, below);
	in = load(b, ARG_LO(p->arg), in);
	return load(b, ARG_HI(p->arg), cond(b, BPF_JEQ, lo_hi, in, not_in));
}

/* Where a trapped number goes. */
static long trapped(struct bld *b, const struct tawcroot_trap *t)
{
	if (t->n_preds == 0) return TAIL;
	long next = ALLOW;
	for (int i = t->n_preds - 1; i >= 0; i--) {
		const tawcroot_trap_pred *p = &t->preds[i];
		if (p->op == TAWC_TRAP_ARG_NONNULL_OUTSIDE)
			next = outside(b, p, next);
		else if (p->op == TAWC_TRAP_ARG_BITS_CLEAR)
			/* Any bit set: next predicate; else trap. */
			next = load(b, ARG_LO(p->arg),
				    cond(b, BPF_JSET, p->k, next, TAIL));
		else
			next = load(b, ARG_LO(p->arg),
				    cond(b, p->op == TAWC_TRAP_ARG_GE
					    ? BPF_JGE : BPF_JEQ,
					 p->k, TAIL, next));
	}
	return next;
}

/* The numbers from `nr` up to the next run's. */
struct run {
	uint32_t nr;
	int32_t  trap;          /* ALLOW, TAIL, or the index of a trap */
};

/* At most two per trap, and one. */
static size_t find_runs(struct run *r, const struct tawcroot_trap *t, size_t n)
{
	size_t k = 0;
	r[k++] = (struct run){ 0, ALLOW };
	for (size_t i = 0; i < n; i++) {
		const uint32_t nr = (uint32_t)t[i].nr;
		const int32_t to = t[i].n_preds ? (int32_t)i : TAIL;
		if (r[k - 1].nr == nr)
			k--;            /* no gap before this one */
		if (k == 0 || to != TAIL || r[k - 1].trap != TAIL)
			r[k++] = (struct run){ nr, to };
		r[k++] = (struct run){ nr + 1, ALLOW };
	}
	return k;
}

static long search(struct bld *b, const struct run *r, size_t n,
		   const struct tawcroot_trap *t)
{
	if (n == 1) return r->trap < 0 ? r->trap : trapped(b, &t[r->trap]);
	/* One number among others that share a verdict. */
	if (n == 3 && r[0].trap < 0 && r[0].trap == r[2].trap &&
	    r[2].nr - r[1].nr == 1) {
		long it = search(b, &r[1], 1, t);
		return cond(b, BPF_JEQ, r[1].nr, it, r[0].trap);
	}
	const size_t mid = n / 2;
	long from = search(b, r + mid, n - mid, t);
	long below = search(b, r, mid, t);
	return cond(b, BPF_JGE, r[mid].nr, from, below);
}

long tawcroot_build_filter(struct sock_filter *prog, size_t prog_cap,
			   const struct tawcroot_trap *traps, size_t n_traps,
			   const uint64_t *allow_ips, size_t n_ips,
			   uint32_t audit_arch)
{
	if (!prog || prog_cap == 0 || (n_traps && !traps) || !allow_ips ||
	    n_ips == 0 || n_ips > TAWCROOT_FILTER_MAX_IPS)
		return TAWC_EINVAL;
	for (size_t i = 0; i < n_traps; i++) {
		if (traps[i].nr < 0 || traps[i].n_preds > TAWCROOT_TRAP_PREDS ||
		    (i && traps[i].nr <= traps[i - 1].nr))
			return TAWC_EINVAL;
		for (int j = 0; j < traps[i].n_preds; j++) {
			const tawcroot_trap_pred *p = &traps[i].preds[j];
			if (p->arg > 5) return TAWC_EINVAL;
			if (p->op == TAWC_TRAP_ARG_NONNULL_OUTSIDE &&
			    (p->lo == 0 || p->hi <= p->lo ||
			     (p->lo >> 32) != ((p->hi - 1) >> 32)))
				return TAWC_EINVAL;
		}
	}

	if (n_traps > BPF_MAXINSNS) return TAWC_E2BIG;
	struct run runs[2 * n_traps + 1];
	const size_t n_runs = find_runs(runs, traps, n_traps);

	if (prog_cap > BPF_MAXINSNS) prog_cap = BPF_MAXINSNS;
	struct bld b = { .prog = prog, .at = (long)prog_cap };

	/* Tail: one check per allowed IP, then TRAP. */
	long next = emit(&b, BPF_RET | BPF_K,
			 SECCOMP_RET_TRAP | TAWCROOT_TRAP_DATA, 0, 0);
	b.allow = emit(&b, BPF_RET | BPF_K, SECCOMP_RET_ALLOW, 0, 0);
	const size_t ip = offsetof(struct seccomp_data, instruction_pointer);
	for (size_t i = n_ips; i-- > 0;) {
		const uint64_t a = allow_ips[i];
		long hi = cond(&b, BPF_JEQ, (uint32_t)(a >> 32), ALLOW, next);
		hi = load(&b, ip + 4, hi);
		next = load(&b, ip, cond(&b, BPF_JEQ, (uint32_t)a, hi, next));
	}
	b.tail = next;

	long to = search(&b, runs, n_runs, traps);
	if (audit_arch == AUDIT_ARCH_X86_64)
		to = cond(&b, BPF_JGE, X32_SYSCALL_BIT,
			  emit(&b, BPF_RET | BPF_K,
			       SECCOMP_RET_ERRNO | ENOSYS_ERRNO, 0, 0), to);
	const long kill = emit(&b, BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS,
			       0, 0);
	to = load(&b, offsetof(struct seccomp_data, nr), to);
	load(&b, offsetof(struct seccomp_data, arch),
	     cond(&b, BPF_JEQ, audit_arch, to, kill));
	if (b.overflow) return TAWC_E2BIG;

	const long len = (long)prog_cap - b.at;
	memmove(prog, prog + b.at, (size_t)len * sizeof *prog);
	return len;
}

/* ARM64 ELF section layout and exact wrapper recognition. */
#pragma once

#include <stddef.h>
#include <stdint.h>

#define SVC 0xd4000001u

struct shdr {
	uint32_t name, type;
	uint64_t flags, addr, offset, size;
	uint32_t link, info;
	uint64_t align, entsize;
};

#ifdef TAWC_STACK_CALLS
/* A leaf Linux syscall wrapper with all arguments on the stack. Match
 * both complete return paths. x0..x5 are dead before the loads, and cmn
 * overwrites flags after svc. Never redirect a clone or sigreturn. */
static int stack_wrapper(const uint32_t *w, size_t i, size_t n)
{
	static const uint32_t body[] = {
		0xf94007e8, 0xf9400be0, 0xf9400fe1, 0xf94013e2,
		0xf94017e3, 0xf9401be4, 0xf9401fe5, SVC,
		0xb13ffc1f, 0x540000e3, 0x92800004, 0xf90023e4,
		0xf90027ff, 0xcb0003e0, 0xf9002be0, 0xd65f03c0,
		0xf90023e0, 0xf90027e1, 0xf9002bff, 0xd65f03c0,
	};
	return i >= 7 && n - i >= 13 && !memcmp(w + i - 7, body, sizeof body);
}

/* Select by ABI, independently of symbols and program name. Two
 * matches are ambiguous, so leave that program alone. */
static uint64_t stack_site(const uint8_t *f, const struct shdr *sh, unsigned n,
			   uint64_t begin, uint64_t end)
{
	uint64_t site = 0;
	for (unsigned i = 0; i < n; i++) {
		if (sh[i].type != 1 || !(sh[i].flags & 4) || (sh[i].offset & 3) ||
		    sh[i].offset < begin || sh[i].offset > end ||
		    sh[i].size > end - sh[i].offset)
			continue;
		const uint32_t *w = (const void *)(f + sh[i].offset);
		size_t nw = sh[i].size / 4;
		for (size_t k = 7; k < nw; k++) {
			if (w[k] != SVC || !stack_wrapper(w, k, nw)) continue;
			if (site) return UINT64_MAX;
			site = sh[i].offset + 4 * k;
		}
	}
	return site;
}

#endif

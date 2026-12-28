/* See include/shim.h. */

#include <stddef.h>
#include <stdint.h>

#include <sys/stat.h>

#include "errno_neg.h"
#include "fastcall.h"
#include "fdtab.h"
#include "io.h"
#include "loader_elf.h"
#include "loader_exec.h"
#include "loader_map.h"
#include "path.h"
#include "raw_sys.h"
#include "shim.h"
#include "sysnr.h"
#include "tawc_string.h"
#include "tawc_uapi.h"

static int g_dir = -1;

int tawcroot_shim_dir_fd(void)
{
	return g_dir;
}

void tawcroot_shim_adopt(int fd)
{
	if (fd >= 0 && tawcroot_fd_adopt(fd) >= 0) g_dir = fd;
}

int tawcroot_shim_is_libc(const char *path)
{
	static const char name[] = "libc.so.6";
	size_t n = tawc_strlen(path), k = sizeof name - 1;
	return n >= k && memcmp(path + n - k, name, k) == 0 &&
	       (n == k || path[n - k - 1] == '/');
}

#if !defined(__aarch64__)

void tawcroot_shim_open_dir(const char *store, int create)
{
	(void)store;
	(void)create;
}

int tawcroot_shim_open(int fd, const struct stat *st, enum tawc_shim kind)
{
	(void)fd;
	(void)st;
	(void)kind;
	return -1;
}

#else

#ifdef TAWC_STACK_CALLS
#include "resume.h"
extern char tawcroot_stack_call[];
/* Private stack entry in arch/aarch64_stub.S materializes this frame. */
_Static_assert(sizeof(tawcroot_syscall_args) == 56 &&
	       offsetof(tawcroot_syscall_args, nr) == 0 &&
	       offsetof(tawcroot_syscall_args, a) == 8 &&
	       offsetof(tawcroot_syscall_args, f) == 48 &&
	       TAWCROOT_RV_TRAP == LONG_MIN + 1, "stack call ABI");
#define FORMAT 11
#else
#define FORMAT 10         /* of the patching below; part of the name */
#endif
#define MAX_SIZE (16u << 20)
#define MAX_COPIES 256
#include "shim_section.h"

/* A session's start empties a directory that has become large: nobody
 * tells us when an original goes, and what is still needed comes back. */
static void prune(int fd)
{
	static _Alignas(8) char buf[32 * 1024];   /* init only */
	int n = 0;
	for (int pass = 0; pass < 2; pass++) {
		long got;
		(void)TAWC_RAW(TAWC_SYS_lseek, fd, 0, 0, 0, 0, 0);
		while ((got = TAWC_RAW(TAWC_SYS_getdents64, fd, (long)buf,
				       sizeof buf, 0, 0, 0)) > 0) {
			for (long i = 0; i + 19 < got;) {
				uint16_t len;
				memcpy(&len, buf + i + 16, sizeof len);
				if (len < 24) return;
				const char *name = buf + i + 19;
				if (pass && name[0] != '.')
					(void)TAWC_RAW(TAWC_SYS_unlinkat, fd,
						       (long)name, 0, 0, 0, 0);
				n++;
				i += len;
			}
		}
		if (n <= MAX_COPIES) return;
	}
}

void tawcroot_shim_open_dir(const char *store, int create)
{
	static char path[4096];   /* init only */
	size_t pos = 0;
	if (!store || !store[0] ||
	    tawc_str_append(path, sizeof path, &pos, store) ||
	    tawc_str_append(path, sizeof path, &pos, ".shim"))
		return;
	if (create)
		(void)TAWC_RAW(TAWC_SYS_mkdirat, AT_FDCWD, (long)path, 0700, 0,
			       0, 0);
	long fd = tawc_openat(AT_FDCWD, path,
			      O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW, 0);
	if (fd < 0) return;
	if (create) prune((int)fd);
	long r = tawcroot_fd_reserve_inherit((int)fd);
	if (r < 0) tawc_close((int)fd);
	else g_dir = (int)r;
}

static int put_hex(char *out, size_t cap, size_t *at, uint64_t v)
{
	char b[18];
	size_t n = sizeof b;
	b[--n] = 0;
	do {
		b[--n] = "0123456789abcdef"[v & 15];
		v >>= 4;
	} while (v);
	return tawc_str_append(out, cap, at, b + n) == 0 &&
	       tawc_str_append(out, cap, at, "-") == 0;
}

/* Everything the copy depends on. */
static int shim_name(char *out, size_t cap, const struct stat *st,
		     enum tawc_shim kind)
{
	const uint64_t v[] = {
		(uint64_t)st->st_dev, (uint64_t)st->st_ino,
		(uint64_t)st->st_size, (uint64_t)st->st_ctim.tv_sec,
		(uint64_t)st->st_ctim.tv_nsec, (uint64_t)st->st_mtim.tv_sec,
		(uint64_t)st->st_mtim.tv_nsec,
		(uint64_t)kind,
		(uint64_t)(uintptr_t)(kind == TAWC_SHIM_LD ? tawcroot_fast_ld
							   : tawcroot_fast),
		(uint64_t)(uintptr_t)tawcroot_fast_cancel,
#ifdef TAWC_STACK_CALLS
		(uint64_t)(uintptr_t)tawcroot_stack_call,
#endif
		(uint64_t)tawcroot_host_page_size(), FORMAT,
	};
	size_t at = 0;
	out[0] = 0;
	for (size_t i = 0; i < sizeof v / sizeof v[0]; i++)
		if (!put_hex(out, cap, &at, v[i])) return 0;
	return 1;
}

/* A clone that is a plain fork: glibc's _Fork (SIGCHLD and the two TID
 * flags) or musl's (SIGCHLD alone), and in both no stack for the child. */
static int plain_fork(const uint32_t *code, size_t i)
{
	int flags = 0, other_hi = 0, stack = 0;
	for (size_t back = 1; back <= 10 && back <= i; back++) {
		uint32_t w = code[i - back];
		/* mov w0/x0, #SIGCHLD */
		flags    |= (w & 0x7fffffffu) == 0x52800220u;
		/* movk w0/x0, but for CLONE_CHILD_{SET,CLEAR}TID */
		other_hi |= (w & 0x7f80001fu) == 0x72800000u &&
			    (w & 0x7fffffffu) != 0x72a02400u;
		/* mov w1/x1, #0, or from the zero register */
		stack    |= (w & 0x7fffffffu) == 0x52800001u ||
			    (w & 0x7fffffffu) == 0x2a1f03e1u;
	}
	return flags && !other_hi && stack;
}

/* The number of the call made at code[i], loaded into x8 a few instructions
 * before, or -1. */
static int number(const uint32_t *code, size_t i)
{
	for (size_t back = 1; back <= 16 && back <= i; back++) {
		uint32_t w = code[i - back];
		/* mov w8/x8, #imm */
		if ((w & 0x7fe0001fu) == 0x52800008u) return (w >> 5) & 0xffff;
		/* Any branch, or another svc: another path or call. */
		if (w == SVC || (w & 0x7c000000u) == 0x14000000u ||
		    (w & 0xfe000000u) == 0x54000000u ||
		    (w & 0x7c000000u) == 0x34000000u ||
		    (w & 0xfe000000u) == 0xd6000000u ||
		    (w & 0x1fu) == 8)
			return -1;
	}
	return -1;
}

/* Is it a thread's munmap of its own stack, with exit(2) next? So it is in
 * musl's __unmapself, bionic's _exit_with_stack_teardown and Zig. */
static int unmaps_stack(const uint32_t *code, size_t i, size_t n)
{
	if (number(code, i) != TAWC_SYS_munmap) return 0;
	for (size_t k = i + 1; k < n && k <= i + 3; k++) {
		/* mov w8/x8, #93 */
		if ((code[k] & 0x7fffffffu) == 0x52800ba8u) return 1;
		/* At most exit's argument comes first: a mov. */
		if ((code[k] & 0x7f800000u) != 0x52800000u &&
		    (code[k] & 0x7fe0ffe0u) != 0x2a0003e0u)
			return 0;
	}
	return 0;
}

/* Is this the site of a call tawcroot_fast answers? A wrong guess is
 * harmless, since the stub makes any call correctly, but the sites that must
 * stay as they are (sigreturn, thread exit, the cancellable one that glibc
 * recognises by address, whose number comes in a register, and a clone that
 * is no plain fork) never match. */
static int wanted(const uint32_t *code, size_t i, size_t n)
{
	const int nr = number(code, i);
	if (nr < 0 || nr >= TAWC_FAST_NRS) return 0;
	if (nr == TAWC_SYS_munmap) return !unmaps_stack(code, i, n);
	if (nr == TAWC_SYS_clone) return plain_fork(code, i);
	return tawcroot_fast_nr[nr] != 0;
}

/* glibc's variadic syscall(2) wrapper. Only redirect statx. In particular
 * clone must still see the original svc with the caller's stack untouched.
 * The following cmn overwrites NZCV before the wrapper uses it. */
static int glibc_syscall(const uint32_t *w, size_t i, size_t n)
{
	static const uint32_t pre[] = {
		0xd503245fu, 0x2a0003e8u, /* bti c; mov w8, w0 */
		0xaa0103e0u, 0xaa0203e1u, 0xaa0303e2u, 0xaa0403e3u,
		0xaa0503e4u, 0xaa0603e5u, 0xaa0703e6u,
	};
	return i >= 9 && i + 3 < n && w[i + 1] == 0xb13ffc1fu &&
	       w[i + 2] == 0x54000042u && w[i + 3] == 0xd65f03c0u &&
	       !memcmp(w + i - 9, pre, sizeof pre);
}

/* musl's sccp(), which makes the cancellable calls of a program without
 * threads: syscall(nr, a, b, c, d, e, f), then a plain return. */
static int musl_sccp(const uint32_t *w, size_t i, size_t n)
{
	if (i < 7 || i + 1 >= n || w[i + 1] != 0xd65f03c0u /* ret */ ||
	    w[i - 7] != 0xaa0003e8u /* mov x8, x0 */)
		return 0;
	for (uint32_t r = 0; r < 6; r++)       /* mov x<r>, x<r+1> */
		if (w[i - 6 + r] != (0xaa0003e0u | (r + 1) << 16 | r)) return 0;
	return 1;
}

/* glibc 2.41's __syscall_cancel_arch, given its svc's index: the call for
 * threaded programs. Its cancellation handler knows it by address, so it
 * stays; its one caller is sent to tawcroot_fast_cancel instead. */
static int cancel_arch(const uint32_t *w, size_t i, size_t n)
{
	return i >= 10 && i + 1 < n && w[i] == SVC &&
	       w[i - 10] == 0xd503245fu &&       /* bti c */
	       w[i - 9] == 0xb9400000u &&        /* ldr w0, [x0] */
	       w[i - 7] == 0xaa0103e8u &&        /* mov x8, x1 */
	       w[i - 1] == 0xaa0703e5u &&        /* mov x5, x7 */
	       w[i + 1] == 0xd65f03c0u;          /* ret */
}

/* The caller (__internal_syscall_cancel) of the function at index `fn`:
 * its bl, and in `*single` its own svc, for single-threaded programs. */
static size_t cancel_caller(const uint32_t *w, size_t n, size_t fn,
			    size_t *single)
{
	for (size_t i = 0; i < n; i++) {
		if (w[i] != (0x94000000u | ((uint32_t)(fn - i) & 0x03ffffffu)))
			continue;
		for (size_t k = i + 1; k < i + 24 && k < n; k++)
			if (w[k] == SVC) *single = k;
		return i;
	}
	return 0;
}

/* ±128 MiB */
static uint32_t branch(uint32_t op, uint64_t from, uint64_t to)
{
	return op | ((uint32_t)((int64_t)(to - from) >> 2) & 0x03ffffffu);
}

static long write_at(int fd, const void *p, size_t n, uint64_t off)
{
	while (n > 0) {
		long w = TAWC_RAW(TAWC_SYS_pwrite64, fd, (long)p, (long)n,
				  (long)off, 0, 0);
		if (w <= 0) return w < 0 ? w : TAWC_EIO;
		p = (const char *)p + w;
		n -= (size_t)w;
		off += (uint64_t)w;
	}
	return 0;
}

/* A Go program: it makes calls on stacks with no room for ours. */
static int is_go(const uint8_t *f, size_t size, const struct shdr *sh,
		 unsigned n, unsigned names)
{
	static const char want[] = ".gopclntab";
	if (names >= n || sh[names].offset > size ||
	    sh[names].size > size - sh[names].offset)
#ifdef TAWC_STACK_CALLS
		return -1;  /* Malformed names: no wrapper of either kind. */
#else
		return 1;
#endif
	const char *s = (const char *)f + sh[names].offset;
	for (size_t i = 0; i + sizeof want <= sh[names].size; i++)
		if (memcmp(s + i, want, sizeof want - 1) == 0) return 1;
	return 0;
}

#ifdef TAWC_STACK_CALLS
static int stack_patch(int out, uint64_t site, uint64_t stub, uint64_t moved)
{
	const uint64_t target = (uintptr_t)tawcroot_stack_call;
	const uint32_t code[12] = {
		0x10000065, /* adr x5, .+12 */
		0x58000124, /* ldr x4, .+36 */
		0xd61f0080, /* br x4 */
		0x540000a0, /* b.eq +20: engine declined */
		0xf94017e3, 0xf9401be4, 0xf9401fe5, /* reload x3..5 */
		branch(0x14000000u, stub + 28, site + 4),
		0xf9400be0, /* displaced ldr x0, [sp, #16] */
		branch(0x14000000u, stub + 36, site - 20),
		(uint32_t)target, (uint32_t)(target >> 32),
	};
	const uint32_t b = branch(0x14000000u, site - 24, stub);
	return write_at(out, code, sizeof code, stub + moved) ||
	       write_at(out, &b, sizeof b, site - 24 + moved);
}

#endif

/* Write the patched copy of `f` (an ELF of `size` bytes) to `out`: 1, or 0
 * if there is nothing to patch or no room for it, or -1. */
static int build(const uint8_t *f, size_t size, enum tawc_shim kind, int out)
{
	const tawc_elf64_ehdr *eh = (const void *)f;
	const int program = kind == TAWC_SHIM_PROGRAM;
	/* 64-bit little-endian ELF */
	if (size < sizeof *eh || memcmp(f, "\177ELF\2\1", 6) != 0 ||
	    eh->e_machine != TAWC_EM_AARCH64 ||
	    !(eh->e_type == TAWC_ET_DYN ||
	      (program && eh->e_type == TAWC_ET_EXEC)) ||
	    eh->e_phoff % 8 || eh->e_phoff > size ||
	    eh->e_phentsize != sizeof(tawc_elf64_phdr) ||
	    (size_t)eh->e_phnum * sizeof(tawc_elf64_phdr) > size - eh->e_phoff ||
	    eh->e_shentsize != sizeof(struct shdr) || eh->e_shoff % 8 ||
	    eh->e_shoff > size ||
	    (size_t)eh->e_shnum * sizeof(struct shdr) > size - eh->e_shoff)
		return 0;
	const struct shdr *sh = (const void *)(f + eh->e_shoff);
#ifdef TAWC_STACK_CALLS
	int small = program ? is_go(f, size, sh, eh->e_shnum, eh->e_shstrndx) : 0;
	if (small < 0) return 0;
#else
	if (program && is_go(f, size, sh, eh->e_shnum, eh->e_shstrndx))
		return 0;
#endif

	/* The one text segment, and how far it can grow: to the page where
	 * the next segment starts, in memory and in the file. */
	const tawc_elf64_phdr *ph = (const void *)(f + eh->e_phoff), *text = 0;
	const uint64_t page = tawcroot_host_page_size();
	uint64_t room = 0, file_room = 0;
	for (unsigned i = 0; i < eh->e_phnum; i++) {
		if (ph[i].p_type != TAWC_PT_LOAD) continue;
		if (text) {
			file_room = (ph[i].p_offset & ~(page - 1)) - text->p_offset;
			room = (ph[i].p_vaddr & ~(page - 1)) - text->p_vaddr;
			break;
		}
		if ((ph[i].p_flags & 1) && ph[i].p_filesz == ph[i].p_memsz)
			text = &ph[i];
	}
	if (!text || (text->p_offset & 3) || (text->p_vaddr & 3) ||
	    text->p_offset > size || text->p_filesz > size - text->p_offset ||
	    room <= text->p_filesz || room > MAX_SIZE)
		return 0;
	/* Where the segment goes in the copy: where it was, or if other data
	 * comes right after it there, past the end. */
	uint64_t moved = 0;
	int free = file_room > text->p_filesz &&
		   file_room <= size - text->p_offset;
	if (free) {
		if (file_room < room) room = file_room;
		for (uint64_t o = text->p_filesz; free && o < room; o++)
			free = !f[text->p_offset + o];
	}
	if (!free) {
		/* The program headers stay mapped where they are. */
		if (!program || (text->p_offset < eh->e_phoff + 64 &&
				 text->p_offset + text->p_filesz > eh->e_phoff))
			return 0;
		moved = ((size + page - 1) & ~(page - 1)) +
			(text->p_offset & (page - 1)) - text->p_offset;
	}
	const uint64_t start = (text->p_offset + text->p_filesz + 15) & ~15ULL;
	const uint64_t limit = text->p_offset + room;

#ifdef TAWC_STACK_CALLS
	const uint64_t site = program ? stack_site(f, sh, eh->e_shnum,
					text->p_offset, text->p_offset + text->p_filesz) : 0;
	if (site == UINT64_MAX || (site && start + 48 > limit) ||
	    (small && !site)) return 0;
#endif

	const uint64_t target =
		(uint64_t)(uintptr_t)(kind == TAWC_SHIM_LD ? tawcroot_fast_ld
							   : tawcroot_fast);
	const uint32_t common[8] = {
		0xa9bf47f0u,                               /* stp x16, x17, [sp, #-16]! */
		0xd2800010u | (uint32_t)(target & 0xffff) << 5,         /* movz x16 */
		0xf2a00010u | (uint32_t)((target >> 16) & 0xffff) << 5, /* movk */
		0xf2c00010u | (uint32_t)((target >> 32) & 0xffff) << 5, /* movk */
		0xd61f0200u,                               /* br x16 */
	};
	if (write_at(out, f, size, 0) != 0 ||
	    (moved && write_at(out, f + text->p_offset, text->p_filesz,
			       text->p_offset + moved) != 0))
		return -1;
	/* Below, offsets are those of the original: `moved` is added where
	 * something is written. */
#ifdef TAWC_STACK_CALLS
	/* A recognized small-stack entry is the only site we may change.
	 * No generic stubs that write below the guest's SP. */
	if (site) {
		if (stack_patch(out, site, start, moved)) return -1;
		tawc_elf64_phdr t = *text;
		t.p_filesz = t.p_memsz = start + 48 - text->p_offset;
		t.p_offset += moved;
		return write_at(out, &t, sizeof t, (const uint8_t *)text - f) ? -1 : 1;
	}
#endif
	size_t n = 0;
	for (unsigned i = 0; i < eh->e_shnum; i++) {
		if (sh[i].type != 1 /* PROGBITS */ || !(sh[i].flags & 4) ||
		    (sh[i].offset & 3) || sh[i].offset < text->p_offset ||
		    sh[i].offset > start || sh[i].size > start - sh[i].offset)
			continue;
		const uint32_t *w = (const void *)(f + sh[i].offset);
		const size_t nw = sh[i].size / 4;
		size_t single = 0;
		for (size_t k = 0; k < nw; k++) {
			if (!cancel_arch(w, k, nw)) continue;
			size_t call = cancel_caller(w, nw, k - 10, &single);
			uint64_t stub = start + 32 + 16 * n;
			if (!call || stub + 32 > limit) break;
			uint64_t fn = (uint64_t)(uintptr_t)tawcroot_fast_cancel;
			const uint64_t to = sh[i].offset + 4 * (k - 10);
			const int64_t pages = (int64_t)(to >> 12) -
					      (int64_t)(stub >> 12);
			const uint32_t s[8] = {
				/* adrp x17, fn; add x17, x17, :lo12:fn
				 * (offsets for addresses: a library's text
				 * is page-aligned with its file) */
				0x90000011u | ((uint32_t)pages & 3) << 29 |
					((uint32_t)(pages >> 2) & 0x7ffff) << 5,
				0x91000231u | (uint32_t)(to & 0xfff) << 10,
				0xd2800010u | (uint32_t)(fn & 0xffff) << 5,
				0xf2a00010u | (uint32_t)((fn >> 16) & 0xffff) << 5,
				0xf2c00010u | (uint32_t)((fn >> 32) & 0xffff) << 5,
				0xd61f0200u,       /* br x16 */
			};
			uint64_t site = sh[i].offset + 4 * call;
			const uint32_t b = branch(0x94000000u, site, stub);
			if (write_at(out, s, sizeof s, stub + moved) != 0 ||
			    write_at(out, &b, sizeof b, site + moved) != 0)
				return -1;
			n += 2;
			break;
		}
		/* The trap of an exit(2) with the stack gone needs the spare one
		 * of sigalt.h, which a thread gets at its first trap. That may
		 * be this one now, so have one while there is a stack. */
		for (size_t k = 0; k < nw; k++) {
			if (w[k] != SVC || !unmaps_stack(w, k, nw)) continue;
			uint64_t stub = start + 32 + 16 * n;
			if (stub + 32 > limit) return 0;
			uint64_t site = sh[i].offset + 4 * k;
			const uint32_t s[8] = {
				0xf81f0fe0u,       /* str x0, [sp, #-16]! */
				0xd28015c8u,       /* mov x8, #174 (getuid) */
				SVC,
				0xf84107e0u,       /* ldr x0, [sp], #16 */
				0xd2801ae8u,       /* mov x8, #215 (munmap) */
				SVC,
				branch(0x14000000u, stub + 24, site + 4),
			};
			const uint32_t b = branch(0x14000000u, site, stub);
			if (write_at(out, s, sizeof s, stub + moved) != 0 ||
			    write_at(out, &b, sizeof b, site + moved) != 0)
				return -1;
			n += 2;
		}
		if (kind == TAWC_SHIM_LIBC) {
			for (size_t k = 0; k < nw; k++) {
				if (w[k] != SVC || !glibc_syscall(w, k, nw)) continue;
				uint64_t stub = start + 32 + 16 * n;
				if (stub + 32 > limit) break;
				uint64_t site = sh[i].offset + 4 * k;
				const uint32_t s[8] = {
					w[k - 1], /* mov x6, x7 */
					0x7100011fu | (TAWC_SYS_statx << 10), /* cmp w8, #statx */
					0x54000040u, /* b.eq +8 */
					branch(0x14000000u, stub + 12, site),
					0xf81f0ffeu, /* str x30, [sp, #-16]! */
					branch(0x94000000u, stub + 20, start),
					0xf84107feu, /* ldr x30, [sp], #16 */
					branch(0x14000000u, stub + 28, site + 4),
				};
				const uint32_t b = branch(0x14000000u, site - 4, stub);
				if (write_at(out, s, sizeof s, stub) != 0 ||
				    write_at(out, &b, sizeof b, site - 4) != 0)
					return -1;
				n += 2;
				break;
			}
		}
		for (size_t k = 0; k < nw; k++) {
			if (w[k] != SVC || !(wanted(w, k, nw) || (single && k == single) ||
					  (program && musl_sccp(w, k, nw))))
				continue;
			uint64_t stub = start + 32 + 16 * n;
			if (stub + 16 > limit) break;
			uint64_t site = sh[i].offset + 4 * k;
			const uint32_t s[4] = {
				0xf81f0ffeu,       /* str x30, [sp, #-16]! */
				branch(0x94000000u, stub + 4, start),
				0xf84107feu,       /* ldr x30, [sp], #16 */
				branch(0x14000000u, stub + 12, site + 4),
			};
			const uint32_t b = branch(0x14000000u, site, stub);
			if (write_at(out, s, sizeof s, stub + moved) != 0 ||
			    write_at(out, &b, sizeof b, site + moved) != 0)
				return -1;
			n++;
		}
	}
	if (n == 0) return 0;
	tawc_elf64_phdr t = *text;
	t.p_filesz = t.p_memsz = start + 32 + 16 * n - text->p_offset;
	t.p_offset += moved;
	return write_at(out, common, sizeof common, start + moved) == 0 &&
	       write_at(out, &t, sizeof t,
			(uint64_t)((const uint8_t *)text - f)) == 0 ? 1 : -1;
}

/* In place of a copy: a link, which the open of a copy fails on. */
#define SEEN "1"    /* the program ran once */
#define NONE "-"    /* no copy can be made */

/* Make the copy `name` and open it. Its data is on disk before the name
 * is, so a crash leaves a whole one or none. */
static int make(int fd, const struct stat *st, enum tawc_shim kind,
		const char *name)
{
	size_t size = (size_t)st->st_size;
	struct { unsigned long long cur, max; } rl;
	if (tawc_getrlimit64(1 /* RLIMIT_FSIZE */, &rl) != 0 ||
	    rl.cur < 2 * MAX_SIZE)
		return -1;
	int built = 0;
	uintptr_t m = 0;
	if (st->st_size > 0 && size <= MAX_SIZE) {
		m = (uintptr_t)tawc_mmap(0, size, TAWC_MM_PROT_READ,
					 TAWC_MM_MAP_PRIVATE, fd, 0);
		if (tawc_loader_mmap_is_err(m)) return -1;
	}
	char tmp[32];
	size_t at = 0;
	tmp[0] = 0;
	int rv = -1;
	if (put_hex(tmp, sizeof tmp, &at,
		    (uint64_t)TAWC_RAW(TAWC_SYS_gettid, 0, 0, 0, 0, 0, 0)) &&
	    tawc_str_append(tmp, sizeof tmp, &at, "tmp") == 0) {
		(void)TAWC_RAW(TAWC_SYS_unlinkat, g_dir, (long)tmp, 0, 0, 0, 0);
		long out = tawc_openat(g_dir, tmp,
				       O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC,
				       0700);
		if (out >= 0) {
			if (m) built = build((const uint8_t *)m, size, kind,
					     (int)out);
			if (built > 0 &&
			    TAWC_RAW(TAWC_SYS_fdatasync, out, 0, 0, 0, 0, 0) == 0 &&
			    TAWC_RAW(TAWC_SYS_renameat, g_dir, (long)tmp, g_dir,
				     (long)name, 0, 0) == 0)
				rv = (int)tawc_openat(g_dir, name,
						      O_RDONLY | O_CLOEXEC, 0);
			else
				(void)TAWC_RAW(TAWC_SYS_unlinkat, g_dir,
					       (long)tmp, 0, 0, 0, 0);
			tawc_close((int)out);
			if (built == 0 &&
			    TAWC_RAW(TAWC_SYS_symlinkat, (long)NONE, g_dir,
				     (long)tmp, 0, 0, 0) == 0)
				(void)TAWC_RAW(TAWC_SYS_renameat, g_dir,
					       (long)tmp, g_dir, (long)name, 0,
					       0);
		}
	}
	if (m) (void)tawc_munmap((void *)m, size);
	return rv < 0 ? -1 : rv;
}

int tawcroot_shim_open(int fd, const struct stat *st, enum tawc_shim kind)
{
	char name[192], is[2];
	if (g_dir < 0 || !shim_name(name, sizeof name, st, kind)) return -1;
	long r = tawc_openat(g_dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW, 0);
	if (r >= 0) return (int)r;
	if (r == TAWC_ELOOP) {
		if (TAWC_RAW(TAWC_SYS_readlinkat, g_dir, (long)name, (long)is,
			     sizeof is, 0, 0) != 1 || is[0] != SEEN[0])
			return -1;
	} else if (r != TAWC_ENOENT) {
		return -1;
	} else if (kind == TAWC_SHIM_PROGRAM) {
		(void)TAWC_RAW(TAWC_SYS_symlinkat, (long)SEEN, g_dir,
			       (long)name, 0, 0, 0);
		return -1;
	}
	return make(fd, st, kind, name);
}

#endif

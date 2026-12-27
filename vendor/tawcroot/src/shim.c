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

int tawcroot_shim_open(int fd, const struct stat *st, int is_ld)
{
	(void)fd;
	(void)st;
	(void)is_ld;
	return -1;
}

#else

#define FORMAT 3          /* of the patching below; part of the name */
#define MAX_SIZE (16u << 20)
#define SVC 0xd4000001u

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
static int shim_name(char *out, size_t cap, const struct stat *st, int is_ld)
{
	const uint64_t v[] = {
		(uint64_t)st->st_dev, (uint64_t)st->st_ino,
		(uint64_t)st->st_size, (uint64_t)st->st_ctim.tv_sec,
		(uint64_t)st->st_ctim.tv_nsec, (uint64_t)st->st_mtim.tv_sec,
		(uint64_t)st->st_mtim.tv_nsec,
		(uint64_t)(uintptr_t)(is_ld ? tawcroot_fast_ld : tawcroot_fast),
		(uint64_t)(uintptr_t)tawcroot_fast_cancel,
		(uint64_t)tawcroot_host_page_size(), FORMAT,
	};
	size_t at = 0;
	out[0] = 0;
	for (size_t i = 0; i < sizeof v / sizeof v[0]; i++)
		if (!put_hex(out, cap, &at, v[i])) return 0;
	return 1;
}

/* Is this the site of a call tawcroot_fast answers? Its number is loaded
 * into x8 a few instructions before. A wrong guess is harmless, since the
 * stub makes any call correctly, but the sites that must stay as they are
 * (sigreturn, thread exit, the cancellable one that glibc recognises by
 * address, whose number comes in a register, and a clone whose child gets
 * another stack than the stub's) never match. */
static int plain_fork(const uint32_t *code, size_t i)
{
	int flags = 0, flags_hi = 0, stack = 0;
	for (size_t back = 1; back <= 10 && back <= i; back++) {
		uint32_t w = code[i - back];
		flags    |= w == 0xd2800220u;     /* mov x0, #SIGCHLD */
		flags_hi |= w == 0xf2a02400u;     /* movk x0, #0x120, lsl #16 */
		stack    |= w == 0xd2800001u;     /* mov x1, #0 */
	}
	return flags && flags_hi && stack;
}

static int wanted(const uint32_t *code, size_t i)
{
	for (size_t back = 1; back <= 16 && back <= i; back++) {
		uint32_t w = code[i - back];
		/* mov w8/x8, #imm */
		if ((w & 0x7fe0001fu) == 0x52800008u) {
			switch ((w >> 5) & 0xffff) {
			case TAWC_SYS_openat:
			case TAWC_SYS_fstatat:
			case TAWC_SYS_fstat:
			case TAWC_SYS_faccessat:
			case TAWC_SYS_faccessat2:
			case TAWC_SYS_readlinkat:
			case TAWC_SYS_getcwd:
			case TAWC_SYS_dup3:
			case TAWC_SYS_getuid:
			case TAWC_SYS_geteuid:
			case TAWC_SYS_getgid:
			case TAWC_SYS_getegid:
			case TAWC_SYS_rt_sigaction:
			case TAWC_SYS_rt_sigprocmask:
			case TAWC_SYS_execve:
				return 1;
			case TAWC_SYS_clone:
				return plain_fork(code, i);
			}
			return 0;
		}
		/* Any branch, or another svc: another path or call. */
		if (w == SVC || (w & 0x7c000000u) == 0x14000000u ||
		    (w & 0xfe000000u) == 0x54000000u ||
		    (w & 0x7c000000u) == 0x34000000u ||
		    (w & 0xfe000000u) == 0xd6000000u ||
		    (w & 0x1fu) == 8)
			return 0;
	}
	return 0;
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

struct shdr {
	uint32_t name, type;
	uint64_t flags, addr, offset, size;
	uint32_t link, info;
	uint64_t align, entsize;
};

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

/* Write the patched copy of `f` (an ELF of `size` bytes) to `out`. */
static int build(const uint8_t *f, size_t size, int is_ld, int out)
{
	const tawc_elf64_ehdr *eh = (const void *)f;
	/* 64-bit little-endian ELF */
	if (size < sizeof *eh || memcmp(f, "\177ELF\2\1", 6) != 0 ||
	    eh->e_machine != TAWC_EM_AARCH64 || eh->e_type != TAWC_ET_DYN ||
	    eh->e_phoff % 8 || eh->e_phoff > size ||
	    eh->e_phentsize != sizeof(tawc_elf64_phdr) ||
	    (size_t)eh->e_phnum * sizeof(tawc_elf64_phdr) > size - eh->e_phoff ||
	    eh->e_shentsize != sizeof(struct shdr) || eh->e_shoff % 8 ||
	    eh->e_shoff > size ||
	    (size_t)eh->e_shnum * sizeof(struct shdr) > size - eh->e_shoff)
		return 0;

	/* The one text segment, and how far it can grow: to the page where
	 * the next segment starts, in the file and in memory. */
	const tawc_elf64_phdr *ph = (const void *)(f + eh->e_phoff), *text = 0;
	const uint64_t page = tawcroot_host_page_size();
	uint64_t room = 0;
	for (unsigned i = 0; i < eh->e_phnum; i++) {
		if (ph[i].p_type != TAWC_PT_LOAD) continue;
		if (text) {
			uint64_t a = (ph[i].p_offset & ~(page - 1)) - text->p_offset;
			uint64_t b = (ph[i].p_vaddr & ~(page - 1)) - text->p_vaddr;
			room = a < b ? a : b;
			break;
		}
		if ((ph[i].p_flags & 1) && ph[i].p_filesz == ph[i].p_memsz)
			text = &ph[i];
	}
	if (!text || (text->p_offset & 3) || (text->p_vaddr & 3) ||
	    text->p_offset > size || text->p_filesz > size - text->p_offset ||
	    room <= text->p_filesz || room > size - text->p_offset)
		return 0;
	const uint64_t start = (text->p_offset + text->p_filesz + 15) & ~15ULL;
	const uint64_t limit = text->p_offset + room;
	for (uint64_t o = text->p_offset + text->p_filesz; o < limit; o++)
		if (f[o]) return 0;

	const uint64_t target =
		(uint64_t)(uintptr_t)(is_ld ? tawcroot_fast_ld : tawcroot_fast);
	const uint32_t common[8] = {
		0xa9bf47f0u,                               /* stp x16, x17, [sp, #-16]! */
		0xd2800010u | (uint32_t)(target & 0xffff) << 5,         /* movz x16 */
		0xf2a00010u | (uint32_t)((target >> 16) & 0xffff) << 5, /* movk */
		0xf2c00010u | (uint32_t)((target >> 32) & 0xffff) << 5, /* movk */
		0xd61f0200u,                               /* br x16 */
	};
	if (write_at(out, f, size, 0) != 0) return 0;
	size_t n = 0;
	const struct shdr *sh = (const void *)(f + eh->e_shoff);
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
				/* adrp x17, fn; add x17, x17, :lo12:fn */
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
			if (write_at(out, s, sizeof s, stub) != 0 ||
			    write_at(out, &b, sizeof b, site) != 0)
				return 0;
			n += 2;
			break;
		}
		for (size_t k = 0; k < nw; k++) {
			if (w[k] != SVC || !(wanted(w, k) || (single && k == single)))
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
			if (write_at(out, s, sizeof s, stub) != 0 ||
			    write_at(out, &b, sizeof b, site) != 0)
				return 0;
			n++;
		}
	}
	if (n == 0) return 0;
	tawc_elf64_phdr t = *text;
	t.p_filesz = t.p_memsz = start + 32 + 16 * n - text->p_offset;
	return write_at(out, common, sizeof common, start) == 0 &&
	       write_at(out, &t, sizeof t,
			(uint64_t)((const uint8_t *)text - f)) == 0;
}

/* Make the copy `name` and open it. Its data is on disk before the name
 * is, so a crash leaves a whole one or none. */
static int make(int fd, const struct stat *st, int is_ld, const char *name)
{
	size_t size = (size_t)st->st_size;
	struct { unsigned long long cur, max; } rl;
	if (st->st_size <= 0 || size > MAX_SIZE ||
	    tawc_getrlimit64(1 /* RLIMIT_FSIZE */, &rl) != 0 || rl.cur < size)
		return -1;
	uintptr_t m = (uintptr_t)tawc_mmap(0, size, TAWC_MM_PROT_READ,
					   TAWC_MM_MAP_PRIVATE, fd, 0);
	if (tawc_loader_mmap_is_err(m)) return -1;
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
			if (build((const uint8_t *)m, size, is_ld, (int)out) &&
			    TAWC_RAW(TAWC_SYS_fdatasync, out, 0, 0, 0, 0, 0) == 0 &&
			    TAWC_RAW(TAWC_SYS_renameat, g_dir, (long)tmp, g_dir,
				     (long)name, 0, 0) == 0)
				rv = (int)tawc_openat(g_dir, name,
						      O_RDONLY | O_CLOEXEC, 0);
			else
				(void)TAWC_RAW(TAWC_SYS_unlinkat, g_dir,
					       (long)tmp, 0, 0, 0, 0);
			tawc_close((int)out);
		}
	}
	(void)tawc_munmap((void *)m, size);
	return rv < 0 ? -1 : rv;
}

int tawcroot_shim_open(int fd, const struct stat *st, int is_ld)
{
	char name[192];
	if (g_dir < 0 || !shim_name(name, sizeof name, st, is_ld)) return -1;
	long r = tawc_openat(g_dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW, 0);
	if (r == TAWC_ENOENT) r = make(fd, st, is_ld, name);
	return r < 0 ? -1 : (int)r;
}

#endif

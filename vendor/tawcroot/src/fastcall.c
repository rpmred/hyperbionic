/* See include/fastcall.h. Every "not simple" is `return BAIL`: the call
 * is then made again, by its handler. */

#include <stddef.h>
#include <stdint.h>

#include <sys/stat.h>

#include "errno_neg.h"
#include "dispatch.h"
#include "fastcall.h"
#include "fdtab.h"
#include "identity.h"
#include "io.h"
#include "ipc.h"
#include "linkstore.h"
#include "path.h"
#include "pathcache.h"
#include "raw_sys.h"
#include "rescue.h"
#include "resume.h"
#include "shim.h"
#include "signal_shadow.h"
#include "syscalls_control.h"
#include "syscalls_fs.h"
#include "syscalls_fs_internal.h"
#include "sysnr.h"
#include "tawc_string.h"
#include "tawc_uapi.h"
#include "usercopy.h"

#define BAIL    ((struct tawc_fast_ret){ 0, 0 })
#define DONE(v) ((struct tawc_fast_ret){ (v), 1 })

/* A longer path is a handler's. The stack is the guest's. */
#define CAP 400
#define NOINLINE __attribute__((noinline))

struct fpath {
	int    root_fd;
	uint32_t seq;       /* the view's */
	const char *full;   /* symlink-free up to the leaf, below the rootfs */
	const char *res;    /* what of it to give the kernel with root_fd */
	int    known;       /* the leaf too: it exists as no symlink, or not */
	int    plain;       /* known, and no open of it can wait */
	int    bound;       /* it is one of resolve_bound()'s, below the
	                     * bind's root_fd */
	int    dir;         /* asked for as a directory: `x/`, `x/.`, `..` */
	int    self;        /* no name in it: the cwd, above it, or / */
	uint32_t now;       /* the cache's */
	struct tawcroot_pc_names names;
	size_t n, base;     /* of key; of the cwd's part in it */
	size_t cwd;         /* the same if all of the cwd is, else CAP */
	char   key[CAP];    /* guest path, normalized, no leading '/' */
	char   out[CAP];
};

static size_t parent_end(const char *s, size_t n)
{
	while (n > 0 && s[n - 1] != '/') n--;
	return n ? n - 1 : 0;
}

static inline int below(const char *s, size_t n, const char *dir, size_t dn)
{
	return n >= dn && (!dn || s[0] == dir[0]) && memcmp(s, dir, dn) == 0 && (n == dn || s[dn] == '/');
}

/* Any place where names mean something else than the rootfs's files. */
static int special(const char *s, size_t n)
{
	for (size_t i = 0; i < tawcroot_n_binds; i++) {
		const struct tawcroot_bind *b = &tawcroot_binds[i];
		if (b->active && below(s, n, b->dst, b->dst_len)) return 1;
	}
	return below(s, n, "proc", 4) || below(s, n, "dev", 3);
}

/* The key of the cwd, and of the last directory fd: naming either costs the
 * kernel more than the call it is for. Good while no name in it changes,
 * and the fd is the same directory. `seq` is odd in a write; a reader that
 * raced one, or a writer that did, does without. */
struct memo {
	uint32_t seq, sum, view;
	int      fd;
	uint64_t dev, ino;          /* of the cwd: g_cwd_gen */
	struct tawcroot_pc_names names;
	size_t   n;
	char     key[CAP];
};
static struct memo g_dir_memo, g_cwd_memo;

/* Counts chdirs. A vfork child shares this memory but not the cwd: once one
 * changes its own, nobody goes by the memo any more. */
static uint32_t g_cwd_gen = 1;
static int g_cwd_split;

void tawcroot_cwd_changes(void)
{
	if (tawcroot_ipc_borrowed())
		__atomic_store_n(&g_cwd_split, 1, __ATOMIC_SEQ_CST);
	__atomic_fetch_add(&g_cwd_gen, 1, __ATOMIC_SEQ_CST);
}

static NOINLINE long memo_get(struct fpath *p, const struct memo *m, int fd,
			      uint64_t dev, uint64_t ino)
{
	uint32_t s = __atomic_load_n(&m->seq, __ATOMIC_ACQUIRE);
	size_t n = m->n;
	struct tawcroot_pc_names names = m->names;
	if ((s & 1) || !m->ino || m->fd != fd || m->ino != ino ||
	    m->dev != dev || m->view != p->seq || n >= CAP ||
	    names.n > TAWCROOT_PC_NAMES ||
	    m->sum != tawcroot_pathcache_sum(&names))
		return -1;
	memcpy(p->key, m->key, n);
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	return __atomic_load_n(&m->seq, __ATOMIC_RELAXED) == s ? (long)n : -1;
}

/* `now`: of the cache, before the kernel was asked. */
static NOINLINE void memo_put(const struct fpath *p, size_t n, struct memo *m,
			      int fd, uint64_t dev, uint64_t ino, uint32_t now)
{
	struct tawcroot_pc_names names = { 0 };
	tawcroot_pathcache_names(&names, p->key, n);
	if (names.n > TAWCROOT_PC_NAMES) return;
	uint32_t sum = tawcroot_pathcache_sum(&names);
	if (tawcroot_pathcache_now() != now) return;
	uint32_t s = __atomic_load_n(&m->seq, __ATOMIC_RELAXED);
	if ((s & 1) ||
	    !__atomic_compare_exchange_n(&m->seq, &s, s + 1, 0,
					 __ATOMIC_ACQUIRE, __ATOMIC_RELAXED))
		return;
	__atomic_thread_fence(__ATOMIC_RELEASE);
	m->fd = fd;
	m->sum = sum;
	m->view = p->seq;
	m->dev = dev;
	m->ino = ino;
	m->names = names;
	m->n = n;
	memcpy(m->key, p->key, n);
	__atomic_store_n(&m->seq, s + 2, __ATOMIC_RELEASE);
}

static long dir_key(struct fpath *p, int fd);

/* As dir_key(), which it saves; p->seq is set. */
static NOINLINE long start_key(struct fpath *p, int fd)
{
	struct stat st;
	struct memo *m = &g_dir_memo;
	const int split = __atomic_load_n(&g_cwd_split, __ATOMIC_ACQUIRE);
	if (fd == AT_FDCWD) {
		m = &g_cwd_memo;
		st.st_dev = 0;
		st.st_ino = __atomic_load_n(&g_cwd_gen, __ATOMIC_ACQUIRE);
	} else if (fd < 0 || fd >= TAWCROOT_RESERVED_FD_BASE ||
		   TAWC_RAW(TAWC_SYS_fstat, fd, (long)&st, 0, 0, 0, 0) != 0 ||
		   !S_ISDIR(st.st_mode)) {
		return -1;
	}
	const int use = m == &g_dir_memo || !split;
	long n = use ? memo_get(p, m, fd, st.st_dev, st.st_ino) : -1;
	if (n >= 0) return n;
	uint32_t now = tawcroot_pathcache_now();
	n = dir_key(p, fd);
	if (n >= 0 && use) memo_put(p, (size_t)n, m, fd, st.st_dev, st.st_ino, now);
	return n;
}

/* The cwd, or the directory open at `fd`, as a key prefix into p->key; its
 * length or -1. */
static NOINLINE long dir_key(struct fpath *p, int fd)
{
	static const char deleted[] = " (deleted)";
	char host[CAP];
	size_t rl = tawcroot_rootfs_host_path_len, n;
	if (rl == 0) return -1;
	if (fd == AT_FDCWD) {
		long r = TAWC_RAW(TAWC_SYS_getcwd, (long)host, sizeof host, 0, 0,
				  0, 0);
		if (r <= 1) return -1;
		n = (size_t)r - 1;
	} else {
		long r = tawcroot_proc_fd_to_host_path(fd, host, sizeof host);
		if (r <= 0) return -1;
		n = (size_t)r;
		if (n >= sizeof deleted &&
		    memcmp(host + n - (sizeof deleted - 1), deleted,
			   sizeof deleted - 1) == 0)
			return -1;
	}
	if (!below(host, n, tawcroot_rootfs_host_path, rl)) return -1;
	for (size_t i = 0; i < tawcroot_n_binds; i++) {
		const struct tawcroot_bind *b = &tawcroot_binds[i];
		if (b->active && (!b->src_len || below(host, n, b->src, b->src_len)))
			return -1;
	}
	if (n == rl) return 0;
	n -= rl + 1;
	memcpy(p->key, host + rl + 1, n);
	return (long)n;
}

/* Pages seen readable, as page << 28 | g_mm_gen's low bits. That counts what
 * may take one away: libc and ld.so do it through quick() below. (A program
 * that does so past them, and then has a path there and wants EFAULT for it,
 * gets SIGSEGV.) */
static uint32_t g_mm_gen = 1;
static uint64_t g_readable[16];

void tawcroot_mm_changes(void)
{
	__atomic_fetch_add(&g_mm_gen, 1, __ATOMIC_SEQ_CST);
}

static inline int readable(const char *p)
{
	const uint64_t page = (uintptr_t)p / TAWC_GUEST_PAGE;
	const uint32_t gen = __atomic_load_n(&g_mm_gen, __ATOMIC_ACQUIRE);
	const uint64_t want = page << 28 | (gen & 0xfffffff);
	uint64_t *e = &g_readable[page % 16];
	if (__atomic_load_n(e, __ATOMIC_RELAXED) == want) return 1;
	if (!tawc_guest_readable(p)) return 0;
	__atomic_store_n(e, want, __ATOMIC_RELAXED);
	return 1;
}

/* What such a call does; the arguments are the guest's. */
static long mm_call(const long *r)
{
	const int takes = r[8] != TAWC_SYS_mmap || (r[3] & 0x10 /* MAP_FIXED */);
	if (takes) tawcroot_mm_changes();
	long rv = TAWC_RAW(r[8], r[0], r[1], r[2], r[3], r[4], r[5]);
	if (takes) tawcroot_mm_changes();
	return rv;
}

/* The guest's string at `g`. */
static int fetch(char *out, const char *g)
{
	for (size_t n = 0; readable(g + n);) {
		size_t end = n + TAWC_GUEST_PAGE -
			     ((uintptr_t)(g + n) & (TAWC_GUEST_PAGE - 1));
		while (n < end) {
			if (n + 8 > CAP) return 0;
			if (((uintptr_t)(g + n) & 7) == 0) {
				uint64_t w = *(const volatile uint64_t *)
						     (const void *)(g + n);
				memcpy(out + n, &w, 8);
				if (TAWC_HAS_ZERO(w)) return 1;
				n += 8;
			} else if (!(out[n] = ((const volatile char *)g)[n])) {
				return 1;
			} else {
				n++;
			}
		}
	}
	return 0;
}

/* `s` onto p->key[0..n), the cwd, as path_walk.c's normalize does. The cwd
 * holds no symlink, so `..` climb it here; after a name they stay, for the
 * cache to know. */
static int append(struct fpath *p, const char *s, size_t n)
{
	int named = 0;
	for (;;) {
		while (*s == '/') s++;
		const char *q = s;
		while (*q && *q != '/') q++;
		size_t len = (size_t)(q - s);
		if (len == 0) {
			p->dir = 1;
			break;
		}
		if (len == 1 && s[0] == '.') {
			p->dir = !*q;
		} else if (len == 2 && s[0] == '.' && s[1] == '.' && !named) {
			n = parent_end(p->key, n);
		} else {
			if (n + len + 2 > CAP) return 0;
			if (!named) p->base = n;
			named = 1;
			if (n) p->key[n++] = '/';
			memcpy(p->key + n, s, len);
			n += len;
		}
		if (!*q) break;
		s = q;
	}
	p->self = !named;
	p->dir |= p->self;
	p->key[n] = 0;
	p->n = n;
	return 1;
}

/* The memory devices, and what libselinux makes every coreutil read. */
static int resolve_bound(struct fpath *p)
{
	static const char names[][20] = {
		"dev/null", "dev/zero", "dev/urandom", "dev/random",
		"proc/filesystems",
	};
	unsigned w = 0;
	while (w < 5 && !(p->n == tawc_strlen(names[w]) &&
			  memcmp(p->key, names[w], p->n) == 0))
		w++;
	if (p->dir || w == 5) return 0;
	const size_t dl = w < 4 ? 3 : 4;
	for (size_t i = 0; i < tawcroot_n_binds; i++) {
		const struct tawcroot_bind *b = &tawcroot_binds[i];
		if (!b->active || !below(p->key, p->n, b->dst, b->dst_len))
			continue;
		if (p->bound || b->dst_len != dl || b->src_len != dl + 1 ||
		    memcmp(b->src, w < 4 ? "/dev" : "/proc", dl + 1) != 0)
			return 0;
		p->root_fd = b->src_fd;
		p->bound = 1;
	}
	p->full = p->key + dl + 1;
	return p->bound;
}

/* A parallel walk may arrive before another reader publishes the parent.
 * Start at a known ancestor. Check at most three directory components
 * without following links, using one stack frame and no shared scratch. */
static NOINLINE long learn_dir(struct fpath *p, size_t n)
{
	size_t ends[3], depth = 0, up = n;
	int fl;
	long r;
	do {
		ends[depth++] = up;
		up = parent_end(p->key, up);
		r = tawcroot_pathcache_get(p->key, up, p->out, CAP, &fl, &p->names);
	} while (r < 0 && up && depth < 3);
	if (r < 0 || special(p->out, (size_t)r)) return -1;
	size_t at = (size_t)r;
	while (depth) {
		size_t end = ends[--depth];
		size_t start = up ? up + 1 : 0;
		const char *name = p->key + start;
		size_t len = end - start;
		if (at + len + 2 > CAP ||
		    (len == 2 && name[0] == '.' && name[1] == '.'))
			return -1;
		if (at) p->out[at++] = '/';
		memcpy(p->out + at, name, len);
		at += len;
		p->out[at] = 0;
		struct stat st;
		if (special(p->out, at) ||
		    TAWC_RAW(TAWC_SYS_fstatat, p->root_fd, (long)p->out, (long)&st,
			     AT_SYMLINK_NOFOLLOW, 0, 0) != 0 ||
		    !S_ISDIR(st.st_mode) || tawcroot_pathcache_now() != p->now ||
		    tawcroot_view_seq() != p->seq)
			return -1;
		tawcroot_pathcache_put(p->key, end, p->now, p->seq, &p->names,
				       p->out, at, TAWCROOT_PC_PLAIN);
		up = end;
	}
	return (long)at;
}

static NOINLINE int resolve_full(struct fpath *p, int dirfd, const char *g,
				 int follow)
{
	p->seq = tawcroot_view_seq();
	if ((p->seq & 1) || !tawcroot_pathcache_on() || !g) return 0;
	p->root_fd = tawcroot_rootfs_fd;
	p->known = p->plain = p->bound = p->dir = 0;
	p->cwd = CAP;
	p->names.n = 0;
	char raw[CAP];
	if (!fetch(raw, g) || !raw[0]) return 0;
	size_t cwd = 0;
	if (raw[0] != '/') {
		long c = start_key(p, dirfd);
		if (c < 0) return 0;
		cwd = (size_t)c;
	}
	if (!append(p, raw, cwd)) return 0;
	if (dirfd == AT_FDCWD && raw[0] != '/' && !p->self && p->base == cwd)
		p->cwd = cwd;
	/* What `.` and a first `..` need of the fd is for the handler. */
	if (dirfd != AT_FDCWD && raw[0] != '/' &&
	    (p->self || p->base != cwd))
		return 0;
	const size_t n = p->n;
	if (special(p->key, n)) return resolve_bound(p);
	if (p->self) {
		p->known = 1;
		p->full = n ? p->key : ".";
		return 1;
	}
	follow |= p->dir;
	p->now = tawcroot_pathcache_now();
	int fl, same;
	if (follow) {
		long r = tawcroot_pathcache_lookup(p->key, n, p->out, CAP, &fl, 0, &same);
		if (r == 0) return 0;
		if (r > 0) {
			p->known = 1;
			p->plain = (fl & TAWCROOT_PC_PLAIN) != 0;
			p->full = same ? p->key : p->out;
			return same || !special(p->out, (size_t)r);
		}
	}
	size_t dir = parent_end(p->key, n);
	const char *leaf = p->key + (dir ? dir + 1 : 0);
	if (leaf[0] == '.' && leaf[1] == '.' && !leaf[2]) return 0;
	if (dir == 0 || dir == p->base) {
		p->full = p->key;
		return 1;
	}
	long r = tawcroot_pathcache_lookup(p->key, dir, p->out, CAP, &fl,
					 &p->names, &same);
	if (same) {
		/* The complete key, including the leaf, passed special() above. */
		p->full = p->key;
		return 1;
	}
	if (r < 0) r = learn_dir(p, dir);
	if (r < 0) return 0;
	size_t ll = n - (size_t)(leaf - p->key), at = (size_t)r;
	if (at + ll + 2 > CAP) return 0;
	if (at) p->out[at++] = '/';
	memcpy(p->out + at, leaf, ll + 1);
	p->full = p->out;
	return !special(p->out, at + ll);
}

static int resolve(struct fpath *p, int dirfd, const char *g, int follow)
{
	if (!resolve_full(p, dirfd, g, follow)) return 0;
	p->res = p->full;
	/* What a relative path names is mostly below the cwd: a shorter way
	 * for the kernel, and no fd to look up. */
	const size_t c = p->cwd;
	if (c < CAP && !p->bound &&
	    (c == 0 || (memcmp(p->full, p->key, c) == 0 && p->full[c] == '/' &&
			p->full[c + 1]))) {
		p->root_fd = AT_FDCWD;
		if (c) p->res += c + 1;
	}
	return 1;
}

/* The view did not change since resolve(). */
static int same_view(const struct fpath *p)
{
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	return tawcroot_view_seq() == p->seq;
}

/* Have the kernel insist on a directory, if that was asked for. */
static int as_dir(struct fpath *p)
{
	if (!p->dir || p->self) return 1;
	const size_t n = tawc_strlen(p->full);
	if (n + 2 > CAP) return 0;
	char *r = p->full == p->key ? p->key : p->out;
	r[n] = '/';
	r[n + 1] = 0;
	return 1;
}

/* What a followed leaf that resolve() doesn't know is. Known to be no
 * symlink afterwards, and remembered as the walk would; else 0. */
static NOINLINE int probe_leaf(struct fpath *p, long *err)
{
	struct stat st;
	*err = TAWC_RAW(TAWC_SYS_fstatat, p->root_fd, (long)p->res, (long)&st,
			AT_SYMLINK_NOFOLLOW, 0, 0);
	if (*err && *err != TAWC_ENOENT) return 0;
	if (*err == 0 && S_ISLNK(st.st_mode)) return 0;
	p->known = 1;
	p->plain = *err || !(S_ISFIFO(st.st_mode) || S_ISCHR(st.st_mode));
	/* (A missing parent is ENOENT too: also no symlink.) */
	tawcroot_pathcache_put(p->key, p->n, p->now, p->seq, &p->names, p->full,
			       tawc_strlen(p->full),
			       p->plain ? TAWCROOT_PC_PLAIN : 0);
	return 1;
}

static struct tawc_fast_ret finish(long rv)
{
	/* Errors a handler may do something about. */
	if (rv == TAWC_EACCES || rv == TAWC_EPERM || rv == TAWC_ELOOP ||
	    rv == TAWC_EINTR || rv == TAWC_ENOSYS)
		return BAIL;
	return DONE(rv);
}

/* Put libc's patched copy on `fd`, the number the guest expects. */
static NOINLINE void use_shim(int fd)
{
	struct stat st;
	if (TAWC_RAW(TAWC_SYS_fstat, fd, (long)&st, 0, 0, 0, 0) != 0) return;
	int s = tawcroot_shim_open(fd, &st, TAWC_SHIM_LIBC);
	if (s < 0) return;
	(void)TAWC_RAW(TAWC_SYS_dup3, s, fd, O_CLOEXEC, 0, 0, 0);
	tawc_close(s);
}

/* The leaf's own st_mode, or -errno. */
static NOINLINE long leaf_mode(const struct fpath *p)
{
	struct stat st;
	long e = TAWC_RAW(TAWC_SYS_fstatat, p->root_fd, (long)p->res, (long)&st,
			  AT_SYMLINK_NOFOLLOW, 0, 0);
	return e ? e : (long)st.st_mode;
}

/* The rootfs's device. */
static uint64_t root_dev(void)
{
	static uint64_t dev;
	static uint32_t dev_view = 1;     /* odd: never a view's */
	const uint32_t s = tawcroot_view_seq();
	if (__atomic_load_n(&dev_view, __ATOMIC_ACQUIRE) == s) return dev;
	struct stat st;
	if ((s & 1) || TAWC_RAW(TAWC_SYS_fstat, tawcroot_rootfs_fd, (long)&st,
				0, 0, 0, 0) != 0)
		return 0;
	__atomic_store_n(&dev, st.st_dev, __ATOMIC_RELAXED);
	if (tawcroot_view_seq() != s) return 0;
	__atomic_store_n(&dev_view, s, __ATOMIC_RELEASE);
	return st.st_dev;
}

/* A name in a directory of the rootfs is what the kernel finds there,
 * unless it is a symlink or a bind is on it: no need to know where. */
static int name_in(int fd, const char *g, char *name)
{
	if (fd < 0 || fd >= TAWCROOT_RESERVED_FD_BASE || !g || !fetch(name, g) ||
	    !name[0] || tawc_streq(name, ".") || tawc_streq(name, "..") ||
	    tawc_streq(name, "dev") || tawc_streq(name, "proc"))
		return 0;
	for (const char *c = name; *c; c++)
		if (*c == '/') return 0;
	for (size_t i = 0; i < tawcroot_n_binds; i++) {
		const struct tawcroot_bind *b = &tawcroot_binds[i];
		size_t at = parent_end(b->dst, b->dst_len);
		if (tawc_streq(b->dst + (at ? at + 1 : 0), name)) return 0;
	}
	return 1;
}

/* The name stat_in() last found to be a file, through which fd, and which
 * file; `now`: the cache's from before, so that it ends with any change of a
 * name. Only a hint, which other threads may be changing: open_hinted()
 * looks at what it got. */
static struct {
	char     name[32];
	int      fd;
	uint32_t now;
	ino_t    ino;
} hint;

static void hint_put(int fd, const char *name, uint32_t now, ino_t ino)
{
	size_t n = tawc_strlen(name) + 1;
	if (n > sizeof hint.name) return;
	memcpy(hint.name, name, n);
	hint.fd = fd;
	hint.now = now;
	hint.ino = ino;
}

/* Most programs open what they have just looked at. No second look first:
 * a file's open can't wait, and whatever the name has come to mean since,
 * a link included, is another file. (O_NOFOLLOW would show in F_GETFL.) */
static struct tawc_fast_ret open_hinted(int fd, const char *name, int flags,
					uint64_t dev)
{
	struct stat st;
	const ino_t ino = hint.ino;
	long f = tawc_openat(fd, name, flags, 0);
	if (f < 0) return BAIL;
	if (TAWC_RAW(TAWC_SYS_fstat, f, (long)&st, 0, 0, 0, 0) == 0 &&
	    st.st_dev == dev && st.st_ino == ino)
		return DONE(f);
	tawc_close((int)f);
	return BAIL;
}

/* An open of such a name: one look says all that must be known first. The
 * shared table has nothing to add, and an entry for every file of a folder
 * costs page faults. A bind of the rootfs's own device may be read-only. */
static NOINLINE struct tawc_fast_ret open_in(int fd, const char *g, int flags)
{
	char name[CAP];
	struct stat st;
	if ((flags & O_CREAT) || !name_in(fd, g, name)) return BAIL;
	if ((flags & O_TRUNC) || (flags & O_ACCMODE) != O_RDONLY)
		for (size_t i = 0; i < tawcroot_n_binds; i++)
			if (tawcroot_binds[i].read_only) return BAIL;
	const uint64_t dev = root_dev();
	if (dev && fd == hint.fd && !(flags & O_TRUNC) &&
	    (flags & O_ACCMODE) == O_RDONLY && tawc_streq(name, hint.name) &&
	    tawcroot_pathcache_on() && hint.now == tawcroot_pathcache_now()) {
		struct tawc_fast_ret r = open_hinted(fd, name, flags, dev);
		if (r.done) return r;
	}
	if (!dev || TAWC_RAW(TAWC_SYS_fstatat, fd, (long)name, (long)&st,
			     AT_SYMLINK_NOFOLLOW, 0, 0) != 0 ||
	    st.st_dev != dev || !(S_ISREG(st.st_mode) || S_ISDIR(st.st_mode)))
		return BAIL;
	return finish(tawc_openat(fd, name, flags, 0));
}

static NOINLINE struct tawc_fast_ret fast_open(int dirfd, const char *g, int flags,
				      int mode)
{
	const int known_flags = O_ACCMODE | O_CREAT | O_EXCL | O_TRUNC |
				O_APPEND | O_CLOEXEC | O_NOCTTY | O_NOFOLLOW |
				O_DIRECTORY | O_NONBLOCK | O_LARGEFILE;
	if (flags & ~known_flags) return BAIL;
	const int excl = (flags & O_CREAT) && (flags & O_EXCL);
	const int follow = !excl && !(flags & O_NOFOLLOW);
	const int waits = !excl && !(flags & (O_NONBLOCK | O_DIRECTORY));
	if (!follow && waits && (flags & O_CREAT)) return BAIL;
	if (tawcroot_root_ro &&
	    ((flags & (O_CREAT | O_TRUNC)) || (flags & O_ACCMODE) != O_RDONLY))
		return BAIL;
	if (dirfd != AT_FDCWD) {
		struct tawc_fast_ret r = open_in(dirfd, g, flags);
		if (r.done) return r;
	}
	struct fpath p;
	if (!resolve(&p, dirfd, g, follow)) return BAIL;
	if (p.dir && (!follow || (flags & O_CREAT))) return BAIL;
	if (p.bound) {
		if (!follow || (flags & O_DIRECTORY) || !same_view(&p))
			return BAIL;
		return finish(tawc_openat(p.root_fd, p.res, flags, mode));
	}
	if (follow && !p.known) {
		long e;
		if (!probe_leaf(&p, &e)) return BAIL;
		if (e && !(flags & O_CREAT)) return DONE(e);
	}
	if (!follow && waits) {
		long m = leaf_mode(&p);
		if (m < 0) return finish(m);
		p.plain = S_ISREG(m) || S_ISDIR(m);
	}
	if ((waits && !p.plain && !p.dir) || !as_dir(&p) || !same_view(&p))
		return BAIL;
	return finish(tawc_openat(p.root_fd, p.res, flags, mode));
}

long tawcroot_quick_open_exec(const char *path, struct stat *st, char *exe,
			      size_t cap)
{
	struct fpath p;
	if (!resolve(&p, AT_FDCWD, path, 1) || !p.known || !p.plain || p.dir ||
	    p.bound || !same_view(&p))
		return TAWC_EAGAIN;
	const size_t n = tawc_strlen(p.full);
	if (exe && n + 2 > cap) return TAWC_EAGAIN;
	long fd = tawc_openat(p.root_fd, p.res, O_RDONLY | O_CLOEXEC, 0);
	/* Errors are for the slow way to look into. */
	if (fd < 0) return TAWC_EAGAIN;
	if (TAWC_RAW(TAWC_SYS_fstat, fd, (long)st, 0, 0, 0, 0) != 0 ||
	    !S_ISREG(st->st_mode) || !st->st_nlink) {
		tawc_close((int)fd);
		return TAWC_EAGAIN;
	}
	if (exe) {
		exe[0] = '/';
		memcpy(exe + 1, p.full, n + 1);
	}
	return fd;
}

/* The handler itself, called here: no trap, but as in one all signals are
 * blocked. It takes some 4 KiB of stack, which only a program's own one,
 * the kernel's to grow, surely has; other stacks leave it to the trap. */
static NOINLINE struct tawc_fast_ret by_handler(const long *r)
{
	const uint64_t all = ~(1ULL << (31 - 1));   /* SIGSYS never is */
	uint64_t mask;
	if (tawc_stack_end - (uintptr_t)&mask >= 4u << 20) return BAIL;
	const tawcroot_syscall_args args = {
		.nr = r[8], .a = r[0], .b = r[1], .c = r[2], .d = r[3],
		.e = r[4], .f = r[5],
	};
	(void)TAWC_RAW(TAWC_SYS_rt_sigprocmask, 2 /* SIG_SETMASK */, (long)&all,
		       (long)&mask, 8, 0, 0);
	long rv = tawcroot_dispatch_call(&args, 0);
	(void)TAWC_RAW(TAWC_SYS_rt_sigprocmask, 2, (long)&mask, 0, 8, 0, 0);
	return rv == TAWCROOT_RV_TRAP ? BAIL : DONE(rv);
}

/* ld.so's: libc gets its patched copy, also when the open itself is a
 * handler's (the first program of a session finds the cache empty). */
static struct tawc_fast_ret ld_open(int dirfd, const char *g, int flags, int mode)
{
	struct tawc_fast_ret r = fast_open(dirfd, g, flags, mode);
	if (!r.done) {
		const long a[9] = { dirfd, (long)g, flags, mode, 0, 0, 0, 0,
				    TAWC_SYS_openat };
		r = by_handler(a);
	}
	if (!r.done)
		r = DONE(tawcroot_trapping_syscall(TAWC_SYS_openat, dirfd, (long)g,
						   flags, mode, 0, 0));
	if (r.rv >= 0 && (flags & O_ACCMODE) == O_RDONLY &&
	    tawcroot_shim_is_libc(g))
		use_shim((int)r.rv);
	return r;
}

static NOINLINE struct tawc_fast_ret stat_in(int fd, const char *g,
					     struct stat *out, int flags)
{
	char name[CAP];
	if (!name_in(fd, g, name)) return BAIL;
	const uint64_t dev = root_dev();
	const uint32_t now = tawcroot_pathcache_now();
	if (!dev || TAWC_RAW(TAWC_SYS_fstatat, fd, (long)name, (long)out,
			     flags | AT_SYMLINK_NOFOLLOW, 0, 0) != 0 ||
	    out->st_dev != dev || S_ISLNK(out->st_mode))
		return BAIL;
	if (S_ISREG(out->st_mode)) hint_put(fd, name, now, out->st_ino);
	out->st_uid = 0;
	out->st_gid = 0;
	return DONE(0);
}

static NOINLINE struct tawc_fast_ret fast_stat(int dirfd, const char *g,
				      struct stat *out, int flags)
{
	if (!out || (flags & ~(AT_SYMLINK_NOFOLLOW | AT_NO_AUTOMOUNT)))
		return BAIL;
	const int follow = !(flags & AT_SYMLINK_NOFOLLOW);
	if (dirfd != AT_FDCWD) {
		struct tawc_fast_ret r = stat_in(dirfd, g, out, flags);
		if (r.done) return r;
	}
	struct fpath p;
	if (!resolve(&p, dirfd, g, follow) || p.bound || !same_view(&p))
		return BAIL;
	long rv = TAWC_RAW(TAWC_SYS_fstatat, p.root_fd, (long)p.res, (long)out,
			   flags | AT_SYMLINK_NOFOLLOW, 0, 0);
	if (rv) return finish(rv);
	/* To be followed, or perhaps an emulated hard link's name. */
	if (S_ISLNK(out->st_mode) || (p.dir && !S_ISDIR(out->st_mode)))
		return BAIL;
	out->st_uid = 0;
	out->st_gid = 0;
	return DONE(0);
}

static NOINLINE struct tawc_fast_ret statx_path(int fd, const char *path,
					       int flags, unsigned mask, struct statx *sx)
{
	struct fpath p;
	if (!resolve(&p, fd, path, !(flags & AT_SYMLINK_NOFOLLOW)) ||
	    p.bound || !same_view(&p))
		return BAIL;
	long rv = tawc_statx(p.root_fd, p.res, flags | AT_SYMLINK_NOFOLLOW,
			     mask, sx);
	if (rv) return finish(rv);
	if (!(sx->stx_mask & STATX_TYPE) || S_ISLNK(sx->stx_mode) ||
	    (p.dir && !S_ISDIR(sx->stx_mode)))
		return BAIL;
	return DONE(0);
}

/* No scratch slots, temporary fds or unchecked guest stores. Revalidate
 * an open file on each call: fd numbers can be reused by another thread. */
static NOINLINE struct tawc_fast_ret fast_statx(int fd, const char *path,
					       int flags, unsigned mask, void *out)
{
	if (!out || !(mask & STATX_TYPE) || tawcroot_rescue_active() ||
	    (flags & ~(AT_EMPTY_PATH | AT_SYMLINK_NOFOLLOW | AT_NO_AUTOMOUNT)))
		return BAIL;
	struct statx sx;
	if (flags & AT_EMPTY_PATH) {
		if (tawcroot_fd_is_reserved(fd) ||
		    tawcroot_fs_path_is_empty(path) != 1)
			return BAIL;
		long rv = tawc_statx(fd, "", flags, mask, &sx);
		if (rv) return finish(rv);
		if (tawcroot_statx_may_link(&sx)) return BAIL;
	} else {
		struct tawc_fast_ret r = statx_path(fd, path, flags, mask, &sx);
		if (!r.done || r.rv) return r;
	}
	if ((mask & STATX_MNT_ID) && !(sx.stx_mask & STATX_MNT_ID)) return BAIL;
	return DONE(tawcroot_finish_statx(&sx, out));
}

static NOINLINE struct tawc_fast_ret fast_access(int dirfd, const char *g, int mode)
{
	if ((mode & 2) && tawcroot_root_ro) return BAIL;
	struct fpath p;
	if (!resolve(&p, dirfd, g, 1) || p.bound) return BAIL;
	if (!p.known) {
		long e;
		if (!probe_leaf(&p, &e)) return BAIL;
		if (e) return DONE(e);
	}
	if (!as_dir(&p) || !same_view(&p)) return BAIL;
	return finish(TAWC_RAW(TAWC_SYS_faccessat, p.root_fd, (long)p.res, mode,
			       0, 0, 0));
}

static NOINLINE struct tawc_fast_ret fast_readlink(int dirfd, const char *g, char *buf,
					  int size)
{
	if (size <= 0 || !buf) return BAIL;
	struct fpath p;
	if (!resolve(&p, dirfd, g, 0) || p.bound || p.dir || !same_view(&p))
		return BAIL;
	/* Nearly always asked of something that is none (realpath). A link
	 * may be an emulated hard link's, or name us. */
	char *to = p.full == p.key ? p.out : p.key;
	long n = tawc_readlinkat(p.root_fd, p.res, to, CAP);
	if (n == TAWC_EINVAL || n == TAWC_ENOENT) return DONE(n);
	if (n <= 0 || n >= CAP ||
	    (n >= TAWCROOT_LINK_GUARD_PREFIX_LEN &&
	     memcmp(to, TAWCROOT_LINK_GUARD_PREFIX,
		    TAWCROOT_LINK_GUARD_PREFIX_LEN) == 0) ||
	    ((size_t)n == tawcroot_self_host_path_len &&
	     memcmp(to, tawcroot_self_host_path, (size_t)n) == 0))
		return BAIL;
	if (n > size) n = size;
	return tawc_copy_to_guest(buf, to, (size_t)n) < 0 ? BAIL : DONE(n);
}

static NOINLINE struct tawc_fast_ret fast_mkdir(int dirfd, const char *g, int mode)
{
	struct fpath p;
	if (tawcroot_root_ro || !resolve(&p, dirfd, g, 0) || p.bound || p.dir ||
	    !same_view(&p))
		return BAIL;
	return finish(TAWC_RAW(TAWC_SYS_mkdirat, p.root_fd, (long)p.res, mode,
			       0, 0, 0));
}

/* As stat_in(). A bind of the rootfs's own device may be read-only. */
static NOINLINE struct tawc_fast_ret unlink_in(int fd, const char *g, int flags)
{
	char name[CAP];
	struct stat st;
	if (!name_in(fd, g, name)) return BAIL;
	for (size_t i = 0; i < tawcroot_n_binds; i++)
		if (tawcroot_binds[i].read_only) return BAIL;
	const uint64_t dev = root_dev();
	if (!dev || TAWC_RAW(TAWC_SYS_fstatat, fd, (long)name, (long)&st,
			     AT_SYMLINK_NOFOLLOW, 0, 0) != 0 ||
	    st.st_dev != dev || S_ISLNK(st.st_mode))
		return BAIL;
	if (flags) tawcroot_pathcache_bump(name);
	long rv = TAWC_RAW(TAWC_SYS_unlinkat, fd, (long)name, flags, 0, 0, 0);
	if (flags) tawcroot_pathcache_bump(name);
	return finish(rv);
}

static NOINLINE struct tawc_fast_ret fast_unlink(int dirfd, const char *g, int flags)
{
	if (tawcroot_root_ro || (flags & ~AT_REMOVEDIR)) return BAIL;
	if (dirfd != AT_FDCWD) {
		struct tawc_fast_ret r = unlink_in(dirfd, g, flags);
		if (r.done) return r;
	}
	struct fpath p;
	if (!resolve(&p, dirfd, g, 0) || p.bound || p.dir || !same_view(&p))
		return BAIL;
	if (flags & AT_REMOVEDIR) {
		tawcroot_pathcache_bump(p.res);
	} else {
		/* An emulated hard link's name, or one that cached paths
		 * went through. */
		long m = leaf_mode(&p);
		if (m < 0) return finish(m);
		if (S_ISLNK(m)) return BAIL;
	}
	long rv = TAWC_RAW(TAWC_SYS_unlinkat, p.root_fd, (long)p.res, flags,
			   0, 0, 0);
	if (flags & AT_REMOVEDIR) tawcroot_pathcache_bump(p.res);
	return finish(rv);
}

static NOINLINE struct tawc_fast_ret fast_fstat(int fd, struct stat *out)
{
	if (fd >= TAWCROOT_RESERVED_FD_BASE) return BAIL;
	long rv = TAWC_RAW(TAWC_SYS_fstat, fd, (long)out, 0, 0, 0, 0);
	if (rv) return DONE(rv);
	/* An open link object's count is not the kernel's (stat_fd). */
	if (tawcroot_store_link_fd >= 0 && out->st_nlink == 1 &&
	    (unsigned long)out->st_dev == tawcroot_store_dev &&
	    (S_ISREG(out->st_mode) || S_ISLNK(out->st_mode)) &&
	    tawcroot_pathcache_may_be_object(out->st_ino))
		return BAIL;
	out->st_uid = 0;
	out->st_gid = 0;
	return DONE(0);
}

static NOINLINE struct tawc_fast_ret fast_getcwd(char *out, size_t size)
{
	struct fpath p;
	p.seq = tawcroot_view_seq();
	long n = (p.seq & 1) || !tawcroot_pathcache_on()
			 ? -1 : start_key(&p, AT_FDCWD);
	if (n < 0 || !out || (size_t)n + 2 > size || !same_view(&p))
		return BAIL;
	memmove(p.key + 1, p.key, (size_t)n);
	p.key[0] = '/';
	p.key[n + 1] = 0;
	if (tawc_copy_to_guest(out, p.key, (size_t)n + 2) < 0) return BAIL;
	return DONE(n + 2);
}

const uint8_t tawcroot_fast_nr[TAWC_FAST_NRS] = {
	[TAWC_SYS_openat] = 1, [TAWC_SYS_fstatat] = 1, [TAWC_SYS_fstat] = 1,
	[TAWC_SYS_faccessat] = 1, [TAWC_SYS_faccessat2] = 1,
	[TAWC_SYS_readlinkat] = 1, [TAWC_SYS_getcwd] = 1, [TAWC_SYS_dup3] = 1,
	[TAWC_SYS_statx] = 1,
	[TAWC_SYS_getuid] = 1, [TAWC_SYS_geteuid] = 1, [TAWC_SYS_getgid] = 1,
	[TAWC_SYS_getegid] = 1, [TAWC_SYS_rt_sigaction] = 1,
	[TAWC_SYS_rt_sigprocmask] = 1, [TAWC_SYS_clone] = 1,
	[TAWC_SYS_execve] = 1, [TAWC_SYS_getdents64] = 1,
	[TAWC_SYS_unlinkat] = 1, [TAWC_SYS_mkdirat] = 1,
	[TAWC_SYS_munmap] = 1, [TAWC_SYS_mremap] = 1, [TAWC_SYS_brk] = 1,
	[TAWC_SYS_mprotect] = 1, [TAWC_SYS_mmap] = 1,
	/* Only by way of by_handler(). */
	[TAWC_SYS_symlinkat] = 2, [TAWC_SYS_linkat] = 2,
	[TAWC_SYS_renameat] = 2, [TAWC_SYS_renameat2] = 2,
	[TAWC_SYS_fchmodat] = 2, [TAWC_SYS_utimensat] = 2,
	[TAWC_SYS_chdir] = 2, [TAWC_SYS_statfs] = 2,
	[TAWC_SYS_uname] = 2, [TAWC_SYS_fchmod] = 2, [TAWC_SYS_fchown] = 2,
	[TAWC_SYS_fchownat] = 2, [TAWC_SYS_dup] = 2,
};

static struct tawc_fast_ret quick(const long *r, long from_ld)
{
	switch (r[8]) {
	case TAWC_SYS_munmap:
	case TAWC_SYS_mremap:
	case TAWC_SYS_brk:
	case TAWC_SYS_mprotect:
	case TAWC_SYS_mmap:
		return DONE(mm_call(r));
	case TAWC_SYS_openat:
		return (from_ld ? ld_open : fast_open)(
			(int)r[0], (const char *)r[1], (int)r[2], (int)r[3]);
	case TAWC_SYS_statx:
		return fast_statx((int)r[0], (const char *)r[1], (int)r[2],
				  (unsigned)r[3], (void *)r[4]);
	case TAWC_SYS_fstatat:
		return fast_stat((int)r[0], (const char *)r[1],
				 (struct stat *)r[2], (int)r[3]);
	case TAWC_SYS_fstat:
		return fast_fstat((int)r[0], (struct stat *)r[1]);
	case TAWC_SYS_faccessat2:
		if ((int)r[3]) return DONE(TAWC_ENOSYS);   /* the handler's */
		__attribute__((fallthrough));
	case TAWC_SYS_faccessat:
		return fast_access((int)r[0], (const char *)r[1], (int)r[2]);
	case TAWC_SYS_readlinkat:
		return fast_readlink((int)r[0], (const char *)r[1],
				     (char *)r[2], (int)r[3]);
	case TAWC_SYS_mkdirat:
		return fast_mkdir((int)r[0], (const char *)r[1], (int)r[2]);
	case TAWC_SYS_unlinkat:
		return fast_unlink((int)r[0], (const char *)r[1], (int)r[2]);
	case TAWC_SYS_getdents64:
		if ((unsigned)r[0] >= TAWCROOT_RESERVED_FD_BASE) return BAIL;
		return DONE(tawcroot_getdents((int)r[0], (void *)r[1],
					      (unsigned)r[2]));
	case TAWC_SYS_getcwd:
		return fast_getcwd((char *)r[0], (size_t)r[1]);
	case TAWC_SYS_dup3:
		if ((unsigned)r[0] >= TAWCROOT_RESERVED_FD_BASE ||
		    (unsigned)r[1] >= TAWCROOT_RESERVED_FD_BASE)
			return BAIL;
		return DONE(TAWC_RAW(TAWC_SYS_dup3, r[0], r[1], r[2], 0, 0, 0));
	case TAWC_SYS_clone: {
		long rv = tawcroot_fork(r);
		return rv == TAWC_ENOSYS ? BAIL : DONE(rv);
	}
	case TAWC_SYS_execve: {
		long rv = tawcroot_exec_fast((const char *)r[0],
					     (const char *const *)r[1],
					     (const char *const *)r[2]);
		/* What a search of $PATH meets; the rest is the handler's. */
		return rv == TAWC_ENOENT || rv == TAWC_ENOTDIR ? DONE(rv) : BAIL;
	}
	case TAWC_SYS_getuid:
	case TAWC_SYS_geteuid:
	case TAWC_SYS_getgid:
	case TAWC_SYS_getegid: {
		tawc_identity id;
		tawcroot_identity_get(&id);
		return DONE(r[8] == TAWC_SYS_getuid ? id.ruid
			    : r[8] == TAWC_SYS_geteuid ? id.euid
			    : r[8] == TAWC_SYS_getgid ? id.rgid : id.egid);
	}
	case TAWC_SYS_rt_sigaction:
		if ((int)r[0] == 31 /* SIGSYS */) return BAIL;
		return DONE(tawcroot_sigaction((int)r[0], (const void *)r[1],
					       (void *)r[2], (size_t)r[3]));
	case TAWC_SYS_rt_sigprocmask:
		return DONE(tawcroot_sigprocmask((int)r[0], (const void *)r[1],
						 (void *)r[2], (size_t)r[3]));
	}
	return BAIL;
}

/* Exec-local controls. Only the diagnostic builds of a workload request
 * markers. Never emit path names, touch guest fds or take a lock here. */
enum { GENERAL = 1, PROFILE = 2 };
static unsigned path_mode;

void tawcroot_configure_paths(char *const *env)
{
	for (; *env; env++) {
		const char *v = *env;
		if (!tawc_starts_with(v, "HB_PATH_MODE=")) continue;
		v += sizeof("HB_PATH_MODE=") - 1;
		size_t n = strlen(v) + 1;
#define IS(s) (n == sizeof(s) && !memcmp(v, s, sizeof(s)))
		if (IS("general")) path_mode = GENERAL;
		else if (IS("profile")) path_mode = PROFILE;
		else if (IS("profile-general")) path_mode = PROFILE | GENERAL;
#undef IS
		return;
	}
}

static int file_call(long nr)
{
	switch (nr) {
	case TAWC_SYS_openat: case TAWC_SYS_statx: case TAWC_SYS_fstatat:
	case TAWC_SYS_fstat: case TAWC_SYS_faccessat: case TAWC_SYS_faccessat2:
	case TAWC_SYS_readlinkat: case TAWC_SYS_getcwd: case TAWC_SYS_getdents64:
	case TAWC_SYS_mkdirat: case TAWC_SYS_unlinkat:
		return 1;
	}
	return 0;
}

/* A tagged getpid carries only the call number and route to the optional
 * ptrace observer in diagnostics/early/calls.c. Exclude it from timings. */
static NOINLINE struct tawc_fast_ret diagnostic_file_call(const long *r)
{
	struct tawc_fast_ret v = BAIL;
	if (!(path_mode & GENERAL)) v = quick(r, 0);
	int route = 0;
	if (!v.done) {
		v = by_handler(r);
		route = v.done ? 1 : 2;
	}
	if (path_mode & PROFILE)
		(void)TAWC_RAW(TAWC_SYS_getpid, 0x484250415448L, r[8], route, 0, 0, 0);
	return v;
}

struct tawc_fast_ret tawcroot_fast_call(const long *r, long from_ld)
{
	struct tawc_fast_ret v = BAIL;
	/* ld_open also installs the libc shim. Leave the loader alone. */
	if (path_mode && !from_ld && file_call(r[8])) return diagnostic_file_call(r);
	if (tawcroot_fast_nr[r[8]] == 1) v = quick(r, from_ld);
	/* These need the trap for more than its stack. */
	if (v.done || r[8] == TAWC_SYS_clone || r[8] == TAWC_SYS_execve ||
	    r[8] == TAWC_SYS_dup3)
		return v;
	return by_handler(r);
}

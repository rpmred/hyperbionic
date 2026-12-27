/* See include/pathcache.h. Async-signal-safe, no locks. */

#include <stddef.h>
#include <stdint.h>

#include <sys/stat.h>

#include "fdtab.h"
#include "io.h"
#include "loader_map.h"
#include "path.h"
#include "pathcache.h"
#include "raw_sys.h"
#include "tawc_string.h"
#include "tawc_uapi.h"

#define SLOTS 4096u
#define SAME  0xffu                   /* rlen: resolves to itself */
#define MAGIC 0x3165686361636374ULL   /* "tccache1" */

struct pc_entry {
	uint64_t sum;
	uint32_t gen;
	uint8_t  klen, rlen;
	uint8_t  flags;
	uint8_t  pad;
	uint8_t  spare[8];
	char     data[TAWCROOT_PC_DATA];
};
_Static_assert(sizeof(struct pc_entry) == 256, "entry size");

/* Entries 0 and 1 hold this. */
struct pc_header {
	uint64_t magic;
	uint32_t gen;      /* symlinks changed */
	uint32_t gen_dd;   /* or a directory was removed */
};

#define PC_BYTES (SLOTS * sizeof(struct pc_entry))

static struct pc_entry *g_tab;

static struct pc_header *header(void)
{
	return (struct pc_header *)(void *)g_tab;
}

static uint64_t mix(uint64_t h, uint64_t v)
{
	h = (h ^ v) * 0x9E3779B97F4A7C15ULL;
	return h ^ (h >> 29);
}

static uint64_t hash(const char *p, size_t n, uint64_t h)
{
	h = mix(h, n);
	while (n >= 8) {
		uint64_t v;
		memcpy(&v, p, 8);
		h = mix(h, v);
		p += 8;
		n -= 8;
	}
	uint64_t v = 0;
	for (size_t i = 0; i < n; i++) v = v << 8 | (unsigned char)p[i];
	return mix(h, v);
}

/* Keys of different views (another chroot, other binds) share the
 * table: the view is part of the hash. Recomputed on demand after a
 * chroot by way of the view sequence. */
static uint64_t g_salt;
static uint32_t g_salt_seq = 1;   /* odd: never a stable sequence */

static uint64_t salt(void)
{
	uint32_t s = tawcroot_view_seq();
	if (__atomic_load_n(&g_salt_seq, __ATOMIC_ACQUIRE) == s)
		return __atomic_load_n(&g_salt, __ATOMIC_RELAXED);
	uint64_t h = tawcroot_view_hash(hash);
	if (!(s & 1) && tawcroot_view_seq() == s) {
		__atomic_store_n(&g_salt, h, __ATOMIC_RELAXED);
		__atomic_store_n(&g_salt_seq, s, __ATOMIC_RELEASE);
	}
	return h;
}

static int g_fd = -1;

static int map(int fd)
{
	long m = tawc_mmap(0, PC_BYTES, TAWC_MM_PROT_READ | TAWC_MM_PROT_WRITE,
			   0x01 /* MAP_SHARED */, fd, 0);
	if (tawc_loader_mmap_is_err((uintptr_t)m)) return 0;
	g_tab = (struct pc_entry *)(uintptr_t)m;
	return 1;
}

void tawcroot_pathcache_open(const char *store, int fresh)
{
	static char path[4096];   /* init only */
	size_t pos = 0;
	if (!store || !store[0] || tawc_str_append(path, sizeof path, &pos, store) ||
	    tawc_str_append(path, sizeof path, &pos, ".cache"))
		return;
	long fd = tawc_openat(AT_FDCWD, path,
			      O_RDWR | O_CLOEXEC | O_NOFOLLOW |
				      (fresh ? O_CREAT : 0), 0600);
	if (fd < 0) return;
	if (fresh) {
		struct stat st;
		if (TAWC_RAW(TAWC_SYS_fstat, fd, (long)&st, 0, 0, 0, 0) != 0 ||
		    !S_ISREG(st.st_mode) ||
		    ((size_t)st.st_size != PC_BYTES &&
		     tawc_ftruncate((int)fd, (long)PC_BYTES) != 0)) {
			tawc_close((int)fd);
			return;
		}
	}
	if (map((int)fd) && fresh) {
		__atomic_store_n(&header()->magic, MAGIC, __ATOMIC_RELEASE);
		tawcroot_pathcache_bump();
	} else if (g_tab && __atomic_load_n(&header()->magic,
					    __ATOMIC_ACQUIRE) != MAGIC) {
		g_tab = 0;
	}
	long resv = g_tab ? tawcroot_fd_reserve_inherit((int)fd) : -1;
	if (resv < 0) tawc_close((int)fd);
	g_fd = resv < 0 ? -1 : (int)resv;
}

int tawcroot_pathcache_fd(void)
{
	return g_fd;
}

uintptr_t tawcroot_pathcache_adopt(int fd)
{
	if (fd < 0) return 0;
	(void)tawcroot_fd_adopt(fd);
	g_fd = fd;
	return map(fd) ? (uintptr_t)g_tab : 0;
}

int tawcroot_pathcache_on(void)
{
	return g_tab != 0;
}

uint32_t tawcroot_pathcache_gen(int dotdot)
{
	if (!g_tab) return 0;
	uint32_t g = __atomic_load_n(&header()->gen, __ATOMIC_ACQUIRE);
	if (dotdot) g += __atomic_load_n(&header()->gen_dd, __ATOMIC_ACQUIRE);
	return g;
}

/* Two-way: `i` and its neighbour, past the header. */
static uint32_t slot(uint64_t h, int way)
{
	uint32_t i = (uint32_t)(h >> 7) & (SLOTS - 1);
	if (i < 2) i += 2;
	return i ^ (uint32_t)way;
}

static uint64_t entry_sum(uint64_t kh, const char *res, size_t rn,
			  uint32_t gen, int flags)
{
	return hash(res, rn, kh ^ gen ^ (uint64_t)flags << 32);
}

long tawcroot_pathcache_get(const char *key, size_t n, int dotdot,
			    char *out, size_t cap, int *flags)
{
	*flags = 0;
	if (n == 0) {
		if (cap == 0) return -1;
		out[0] = 0;
		return 0;
	}
	if (!g_tab || n >= TAWCROOT_PC_DATA) return -1;
	uint32_t gen = tawcroot_pathcache_gen(dotdot);
	uint64_t kh = hash(key, n, salt() + (uint64_t)dotdot);
	for (int way = 0; way < 2; way++) {
		const struct pc_entry *e = &g_tab[slot(kh, way)];
		size_t rn = e->rlen, at = n;
		if (rn == SAME) {
			rn = n;
			at = 0;
		}
		if (e->klen != n || e->gen != gen ||
		    at + rn > TAWCROOT_PC_DATA || rn >= cap ||
		    memcmp(e->data, key, n) != 0)
			continue;
		int fl = e->flags;
		memcpy(out, e->data + at, rn);
		if (__atomic_load_n(&e->sum, __ATOMIC_ACQUIRE) !=
		    entry_sum(kh, out, rn, gen, fl))
			continue;
		*flags = fl;
		out[rn] = 0;
		return (long)rn;
	}
	return -1;
}

void tawcroot_pathcache_put(const char *key, size_t n, int dotdot,
			    uint32_t gen, const char *res, size_t rn,
			    int flags)
{
	int same = rn == n && memcmp(key, res, n) == 0;
	if (!g_tab || n == 0 || (same ? n : n + rn) > TAWCROOT_PC_DATA) return;
	uint64_t kh = hash(key, n, salt() + (uint64_t)dotdot);
	struct pc_entry *e = &g_tab[slot(kh, 0)];
	uint32_t g0 = tawcroot_pathcache_gen(0), g1 = tawcroot_pathcache_gen(1);
	/* Keep a live neighbour if this one is stale. */
	if ((e->gen == g0 || e->gen == g1) &&
	    !(e->klen == n && memcmp(e->data, key, n) == 0)) {
		struct pc_entry *o = &g_tab[slot(kh, 1)];
		if ((o->gen != g0 && o->gen != g1) || (kh & 1)) e = o;
	}
	__atomic_store_n(&e->sum, 0, __ATOMIC_RELAXED);
	e->klen = (uint8_t)n;
	e->rlen = same ? (uint8_t)SAME : (uint8_t)rn;
	e->flags = (uint8_t)flags;
	e->gen  = gen;
	memcpy(e->data, key, n);
	if (!same) memcpy(e->data + n, res, rn);
	__atomic_store_n(&e->sum, entry_sum(kh, res, rn, gen, flags), __ATOMIC_RELEASE);
}

void tawcroot_pathcache_bump(void)
{
	if (g_tab) __atomic_fetch_add(&header()->gen, 1, __ATOMIC_SEQ_CST);
}

void tawcroot_pathcache_bump_rmdir(void)
{
	if (g_tab) __atomic_fetch_add(&header()->gen_dd, 1, __ATOMIC_SEQ_CST);
}

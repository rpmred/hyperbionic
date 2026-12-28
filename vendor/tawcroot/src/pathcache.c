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
#define MAGIC 0x3465686361636374ULL   /* "tccache4" */
#define NAMES 960u

struct pc_entry {
	uint64_t sum;
	uint32_t seq;            /* 0: empty, odd: writer active, even: live */
	uint32_t gen;
	uint8_t  klen, rlen;
	uint8_t  flags;
	uint8_t  names;
	uint16_t id[TAWCROOT_PC_NAMES];
	char     data[TAWCROOT_PC_DATA];
};
_Static_assert(sizeof(struct pc_entry) == 256, "entry size");
_Static_assert(offsetof(struct pc_entry, seq) == 8, "seq word offset");
_Static_assert(offsetof(struct pc_entry, data) % 4 == 0, "aligned string data");

union pc_entry_words {
	struct pc_entry e;
	uint32_t w[sizeof(struct pc_entry) / sizeof(uint32_t)];
};
#define PC_SEQ_WORD 2u

/* Snapshot a shared-memory entry with atomic relaxed word loads so readers
 * never exhibit C11 data-race UB or inspect live shared memory after the
 * seqlock check. Returns 1 when `dst` holds a consistent even-version copy. */
static int pc_read_entry(union pc_entry_words *dst, const struct pc_entry *src)
{
	uint32_t s1 = __atomic_load_n(&src->seq, __ATOMIC_ACQUIRE);
	if (s1 == 0 || (s1 & 1u)) return 0;
	const uint32_t *sw = (const uint32_t *)(const void *)src;
	/* Package installation probes many short paths. Copy the header and
	 * only the words that hold these strings. Bound even torn lengths
	 * before using them, then verify the sequence as for a full copy. */
	const size_t header_words = offsetof(struct pc_entry, data) / sizeof(uint32_t);
	for (size_t i = 0; i < header_words; i++)
		dst->w[i] = __atomic_load_n(&sw[i], __ATOMIC_RELAXED);
	size_t bytes = dst->e.klen;
	if (dst->e.rlen != SAME) bytes += dst->e.rlen;
	if (bytes > TAWCROOT_PC_DATA) return 0;
	for (size_t i = 0; i < (bytes + 3) / 4; i++)
		dst->w[header_words + i] = __atomic_load_n(&sw[header_words + i],
							    __ATOMIC_RELAXED);
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	uint32_t s2 = __atomic_load_n(&src->seq, __ATOMIC_RELAXED);
	return s2 == s1;
}

/* Publish `src` into `dst` (caller already claimed `dst->seq` to an odd value
 * via ACQ_REL CAS). Skips `dst->seq`; caller publishes the next even version
 * with __ATOMIC_RELEASE after this returns. */
static void pc_write_payload(struct pc_entry *dst,
			     const union pc_entry_words *src)
{
	uint32_t *dw = (uint32_t *)(void *)dst;
	for (size_t i = 0; i < sizeof(src->w) / sizeof(src->w[0]); i++) {
		if (i == PC_SEQ_WORD) continue;
		__atomic_store_n(&dw[i], src->w[i], __ATOMIC_RELAXED);
	}
}

/* The first page, in place of entries. */
struct pc_header {
	uint64_t magic;
	uint32_t gen;            /* of the table: a session starts afresh */
	uint32_t now;
	uint32_t obj_seq;        /* below; 0 or odd: not to be relied on */
	uint32_t obj_new;        /* added since the last count */
	uint64_t obj_sum;        /* of the words */
	uint64_t obj_stamp;      /* of the store as it was then */
	uint32_t pad[54];
	uint32_t name[NAMES];
};
#define HEADER_SLOTS 16u
_Static_assert(sizeof(struct pc_header) == HEADER_SLOTS * sizeof(struct pc_entry),
	       "header size");

/* After the entries, a bit for every object in the link store, by its inode
 * number: most files have none, so an fstat need not ask where one is. */
#define OBJ_WORDS 2048u
#define PC_BYTES (SLOTS * sizeof(struct pc_entry) + OBJ_WORDS * 8)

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

static uint16_t name_id(const char *p, size_t n)
{
	return (uint16_t)((hash(p, n, 0) >> 13) % NAMES);
}

static void add_id(struct tawcroot_pc_names *set, uint16_t id)
{
	if (set->n > TAWCROOT_PC_NAMES) return;
	for (unsigned i = 0; i < set->n; i++)
		if (set->id[i] == id) return;
	if (set->n < TAWCROOT_PC_NAMES) set->id[set->n] = id;
	set->n++;
}

void tawcroot_pathcache_names(struct tawcroot_pc_names *set,
			      const char *path, size_t n)
{
	for (size_t i = 0; i < n;) {
		size_t s = i;
		while (i < n && path[i] != '/') i++;
		if (i > s && !(i == s + 2 && path[s] == '.' && path[s + 1] == '.'))
			add_id(set, name_id(path + s, i - s));
		i++;
	}
}

/* Their counters' sum. */
static uint32_t names_gen(const uint16_t *id, unsigned n)
{
	struct pc_header *h = header();
	uint32_t g = __atomic_load_n(&h->gen, __ATOMIC_ACQUIRE);
	for (unsigned i = 0; i < n; i++)
		g += __atomic_load_n(&h->name[id[i] % NAMES], __ATOMIC_ACQUIRE);
	return g;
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

static uint64_t *obj_words(void)
{
	return (uint64_t *)(void *)(g_tab + SLOTS);
}

static size_t obj_word(uint64_t ino, uint64_t *bit)
{
	uint64_t h = mix(0, ino) >> 20;
	*bit = 1ULL << (h & 63);
	return (h >> 6) % OBJ_WORDS;
}

static uint64_t word_sum(size_t i, uint64_t w) { return w ? mix(i + 1, w) : 0; }

int tawcroot_pathcache_may_be_object(uint64_t ino)
{
	if (!g_tab) return 1;
	const uint32_t *seq = &header()->obj_seq;
	uint64_t bit;
	uint32_t s = __atomic_load_n(seq, __ATOMIC_ACQUIRE);
	if (!s || (s & 1)) return 1;
	uint64_t w = __atomic_load_n(&obj_words()[obj_word(ino, &bit)],
				     __ATOMIC_ACQUIRE);
	return (w & bit) || __atomic_load_n(seq, __ATOMIC_ACQUIRE) != s;
}

void tawcroot_pathcache_add_object(uint64_t ino)
{
	if (!g_tab) return;
	uint64_t bit;
	size_t i = obj_word(ino, &bit);
	uint64_t was = obj_words()[i];
	if (was & bit) return;
	__atomic_store_n(&obj_words()[i], was | bit, __ATOMIC_SEQ_CST);
	header()->obj_sum += word_sum(i, was | bit) - word_sum(i, was);
	header()->obj_new++;
}

int tawcroot_pathcache_objects_kept(uint64_t stamp)
{
	if (!g_tab) return 1;
	const struct pc_header *h = header();
	if (!h->obj_seq || (h->obj_seq & 1) || h->obj_stamp != stamp ||
	    h->obj_new > OBJ_WORDS * 8)
		return 0;
	uint64_t sum = 0;
	for (size_t i = 0; i < OBJ_WORDS; i++) sum += word_sum(i, obj_words()[i]);
	return sum == h->obj_sum;
}

void tawcroot_pathcache_objects_stamp(uint64_t stamp)
{
	if (g_tab) header()->obj_stamp = stamp;
}

void tawcroot_pathcache_objects(int known)
{
	if (!g_tab) return;
	uint32_t *seq = &header()->obj_seq;
	uint32_t s = __atomic_load_n(seq, __ATOMIC_ACQUIRE) | 1;
	if (known) s = s + 1 ? s + 1 : 2;
	__atomic_store_n(seq, s, __ATOMIC_SEQ_CST);
	header()->obj_new = 0;
	if (known) return;
	header()->obj_sum = 0;
	for (unsigned i = 0; i < OBJ_WORDS; i++)
		__atomic_store_n(&obj_words()[i], 0, __ATOMIC_SEQ_CST);
}

void tawcroot_pathcache_no_objects(void)
{
	uint32_t none = 0;
	if (g_tab)
		(void)__atomic_compare_exchange_n(&header()->obj_seq, &none, 2, 0,
						  __ATOMIC_SEQ_CST,
						  __ATOMIC_RELAXED);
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
		    /* (Never smaller: another session may have it mapped.) */
		    ((size_t)st.st_size < PC_BYTES &&
		     tawc_ftruncate((int)fd, (long)PC_BYTES) != 0)) {
			tawc_close((int)fd);
			return;
		}
	}
	if (map((int)fd) && fresh) {
		__atomic_store_n(&header()->magic, MAGIC, __ATOMIC_RELEASE);
		__atomic_fetch_add(&header()->gen, 1, __ATOMIC_SEQ_CST);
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

void tawcroot_pathcache_forget(void)
{
	if (g_tab) __atomic_fetch_add(&header()->gen, 1, __ATOMIC_SEQ_CST);
}
void tawcroot_pathcache_close(void)
{
	if (g_tab) (void)tawc_munmap(g_tab, PC_BYTES);
	g_tab = 0;
	g_fd = -1;
}

int tawcroot_pathcache_on(void)
{
	return g_tab != 0;
}

uint32_t tawcroot_pathcache_now(void)
{
	return g_tab ? __atomic_load_n(&header()->now, __ATOMIC_SEQ_CST) : 0;
}

uint32_t tawcroot_pathcache_sum(const struct tawcroot_pc_names *names)
{
	return names_gen(names->id, names->n);
}

/* Where an entry may be: two neighbours anywhere past the header, and
 * before those, for a short key, two in the table's first 64 KiB, which
 * a process gets with one page fault: what every program start looks up is
 * short, and among the first to come. */
#define HOT_SLOTS 256u
#define HOT_KEY   40u

static int ways(size_t n)
{
	return n <= HOT_KEY ? 4 : 2;
}

static struct pc_entry *slot(uint64_t h, size_t n, int way)
{
	const uint32_t slots = ways(n) - way > 2 ? HOT_SLOTS : SLOTS;
	uint32_t i = (uint32_t)(h >> 7) & (slots - 1);
	if (i < HEADER_SLOTS) i += HEADER_SLOTS;
	return &g_tab[i ^ (uint32_t)(way & 1)];
}

static uint64_t entry_sum(uint64_t kh, const char *res, size_t rn,
			  uint32_t gen, int flags,
			  const struct tawcroot_pc_names *names)
{
	uint64_t h = kh ^ gen ^ (uint64_t)flags << 32;
	for (unsigned i = 0; i < names->n; i++) h = mix(h, names->id[i]);
	return hash(res, rn, h);
}

long tawcroot_pathcache_get(const char *key, size_t n, char *out, size_t cap,
			    int *flags, struct tawcroot_pc_names *add)
{
	return tawcroot_pathcache_lookup(key, n, out, cap, flags, add, 0);
}

long tawcroot_pathcache_lookup(const char *key, size_t n, char *out, size_t cap,
			    int *flags, struct tawcroot_pc_names *add,
			    int *same)
{
	*flags = 0;
	if (same) *same = 0;
	if (n == 0) {
		if (cap == 0) return -1;
		out[0] = 0;
		return 0;
	}
	if (!g_tab || n >= TAWCROOT_PC_DATA) return -1;
	uint64_t kh = hash(key, n, salt());
	union pc_entry_words snap;
	for (int way = 0; way < ways(n); way++) {
		const struct pc_entry *e = slot(kh, n, way);
		if (!pc_read_entry(&snap, e)) continue;
		size_t rn = snap.e.rlen, at = n;
		if (rn == SAME) {
			rn = n;
			at = 0;
		}
		struct tawcroot_pc_names names;
		names.n = snap.e.names;
		if (snap.e.klen != n || names.n > TAWCROOT_PC_NAMES ||
		    at + rn > TAWCROOT_PC_DATA || rn >= cap ||
		    memcmp(snap.e.data, key, n) != 0)
			continue;
		for (unsigned i = 0; i < names.n; i++) names.id[i] = snap.e.id[i];
		uint32_t gen = snap.e.gen;
		int fl = snap.e.flags;
		if (gen != names_gen(names.id, names.n)) continue;
		int borrow = same && !at;
		const char *res = borrow ? key : snap.e.data + at;
		if (snap.e.sum != entry_sum(kh, res, rn, gen, fl, &names))
			continue;
		if (!borrow) {
			memcpy(out, snap.e.data + at, rn);
			out[rn] = 0;
		} else {
			*same = 1;
		}
		if (add)
			for (unsigned i = 0; i < names.n; i++)
				add_id(add, names.id[i]);
		*flags = fl;
		return (long)rn;
	}
	return -1;
}

/* Classify a candidate slot without data races:
 *  0 = empty or stale (safe to claim),
 *  1 = live with a different key (or currently locked by a writer),
 *  2 = live with the same key. */
static int probe_slot(const struct pc_entry *e, const char *key, size_t n)
{
	uint32_t s1 = __atomic_load_n(&e->seq, __ATOMIC_ACQUIRE);
	if (s1 == 0) return 0;
	if (s1 & 1u) return 1;
	union pc_entry_words snap;
	if (!pc_read_entry(&snap, e)) return 1;
	if (snap.e.names == 0 || snap.e.names > TAWCROOT_PC_NAMES ||
	    snap.e.gen != names_gen(snap.e.id, snap.e.names))
		return 0;
	if (snap.e.klen == n && memcmp(snap.e.data, key, n) == 0) return 2;
	return 1;
}

void tawcroot_pathcache_put(const char *key, size_t n, uint32_t now,
			    uint32_t view,
			    const struct tawcroot_pc_names *more,
			    const char *res, size_t rn, int flags)
{
	int same = rn == n && memcmp(key, res, n) == 0;
	if (!g_tab || n == 0 || (same ? n : n + rn) > TAWCROOT_PC_DATA) return;
	struct tawcroot_pc_names names = { 0 };
	tawcroot_pathcache_names(&names, key, n);
	if (more) {
		if (more->n > TAWCROOT_PC_NAMES) return;
		for (unsigned i = 0; i < more->n; i++) add_id(&names, more->id[i]);
	}
	if (names.n > TAWCROOT_PC_NAMES) return;
	/* A bump counts in `now` first: with that unchanged after the
	 * counters were read, none of them holds a change the walk missed. */
	uint32_t gen = names_gen(names.id, names.n);
	if (tawcroot_pathcache_now() != now) return;
	uint64_t kh = hash(key, n, salt());
	__atomic_thread_fence(__ATOMIC_ACQUIRE);
	if ((view & 1) || tawcroot_view_seq() != view) return;
	/* The first stale one, else its own, else one of the last two. */
	struct pc_entry *e = 0, *own = 0;
	const int nw = ways(n);
	for (int way = 0; way < nw && !e; way++) {
		struct pc_entry *o = slot(kh, n, way);
		int st = probe_slot(o, key, n);
		if (st == 0) e = o;
		else if (st == 2) own = o;
	}
	if (!e) e = own ? own : slot(kh, n, nw - 1 - (int)(kh & 1));
	uint32_t s = __atomic_load_n(&e->seq, __ATOMIC_RELAXED);
	if (s & 1u) return;
	if (!__atomic_compare_exchange_n(&e->seq, &s, s + 1u, 0,
					 __ATOMIC_ACQ_REL, __ATOMIC_RELAXED))
		return;
	union pc_entry_words local;
	memset(&local, 0, sizeof local);
	local.e.klen = (uint8_t)n;
	local.e.rlen = same ? (uint8_t)SAME : (uint8_t)rn;
	local.e.flags = (uint8_t)flags;
	local.e.names = names.n;
	for (unsigned i = 0; i < names.n; i++) local.e.id[i] = names.id[i];
	local.e.gen = gen;
	memcpy(local.e.data, key, n);
	if (!same) memcpy(local.e.data + n, res, rn);
	local.e.sum = entry_sum(kh, res, rn, gen, flags, &names);
	pc_write_payload(e, &local);
	uint32_t next = s + 2u;
	if (next == 0) next = 2u;
	__atomic_store_n(&e->seq, next, __ATOMIC_RELEASE);
}

void tawcroot_pathcache_bump(const char *path)
{
	if (!g_tab) return;
	size_t n = tawc_strlen(path);
	while (n > 0 && path[n - 1] == '/') n--;
	size_t s = n;
	while (s > 0 && path[s - 1] != '/') s--;
	struct pc_header *h = header();
	__atomic_fetch_add(&h->now, 1, __ATOMIC_SEQ_CST);
	__atomic_fetch_add(&h->name[name_id(path + s, n - s)], 1,
			   __ATOMIC_SEQ_CST);
}

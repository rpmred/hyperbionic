// Compile as one translation unit to give the cache a private, in-memory
// table and exercise torn reads without changing the engine's public API.
#include "pathcache.c"

static uint32_t view;
static struct pc_entry table[SLOTS];

uint32_t tawcroot_view_seq(void) { return view; }
uint64_t tawcroot_view_hash(uint64_t (*h)(const char *, size_t, uint64_t))
{
    return h("root", 4, view);
}

#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)
int main(void)
{
    g_tab = table;
    header()->gen = 1;
    const char key[] = "usr/include/file.c";
    const size_t n = sizeof("usr/include") - 1;
    char out[64] = "unchanged";
    int flags, same;
    struct tawcroot_pc_names names = {0};
    tawcroot_pathcache_put(key, n, 0, view, 0, key, n, TAWCROOT_PC_PLAIN);
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, &names, &same) == (long)n);
    CHECK(same && names.n == 2 && flags == TAWCROOT_PC_PLAIN);
    CHECK(!memcmp(out, "unchanged", 10));
    CHECK(tawcroot_pathcache_get(key, n, out, sizeof out, &flags, 0) == (long)n);
    CHECK(!memcmp(out, "usr/include", n+1));
    CHECK(tawcroot_pathcache_lookup(key, n, out, n, &flags, 0, &same) == -1 && !same);
    struct pc_entry *e = slot(hash(key, n, salt()), n, 0);
    e->sum ^= 1;
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == -1 && !same);
    e->sum ^= 1;
    tawcroot_pathcache_bump("usr/include/");
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == -1 && !same);
    tawcroot_pathcache_put(key, n, 0, view, 0, key, n, 0);
    CHECK(tawcroot_pathcache_get(key, n, out, sizeof out, &flags, 0) == -1);
    tawcroot_pathcache_put(key, n, tawcroot_pathcache_now(), view, 0, "opt/headers", 11, 0);
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == 11);
    CHECK(!same && !memcmp(out, "opt/headers", 12));
    view += 2;
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == -1 && !same);
    return 0;
}

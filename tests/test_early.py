"""Archive index validation and lock-free pathcache concurrency tests."""

import json
import subprocess as sp
import tarfile
import tempfile
import unittest
from pathlib import Path

import elf
import layout
from build import OUT, TREE
from inputs import ROOT

EARLY = ROOT / "diagnostics/early"


class Archive(unittest.TestCase):
    def setUp(self):
        self.idx = {
            "bin": ["l", 0o777, "usr/bin"],
            "usr": ["d", 0o755],
            "usr/bin": ["d", 0o755],
            "usr/bin/sh": ["l", 0o777, "../bin/dash"],
            "usr/bin/dash": ["f", 0o755, 9],
            "shell": ["l", 0o777, "/bin/sh"],
            "cycle": ["l", 0o777, "cycle"],
        }

    def test_links_and_errors(self):
        for path in ("/shell", "/bin/sh", "/../usr//bin/./sh"):
            self.assertEqual(layout.resolve(self.idx, path), "usr/bin/dash")
        with self.assertRaises(NotADirectoryError):
            layout.resolve(self.idx, "/shell/")
        with self.assertRaises(NotADirectoryError):
            layout.resolve(self.idx, "/shell/..")
        for path in ("/cycle", "bin/sh", "/bin/\x00"):
            with self.assertRaises(ValueError):
                layout.resolve(self.idx, path)
        with self.assertRaises(FileNotFoundError):
            layout.resolve(self.idx, "/bin/new")
        self.idx["usr/bin/new"] = ["f", 0o755, 1]
        self.assertEqual(layout.resolve(self.idx, "/bin/new"), "usr/bin/new")

    def test_modes_and_empty_elf(self):
        entry = tarfile.TarInfo("usr")
        entry.type = tarfile.DIRTYPE
        entry.mode = 0o40755
        self.assertEqual(layout.describe(entry), self.idx["usr"])
        entry.type = tarfile.LNKTYPE
        with self.assertRaises(ValueError):
            layout.describe(entry)
        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / "empty"
            empty.touch()
            with self.assertRaisesRegex(ValueError, "empty ELF"):
                elf.inspect(empty, "unused")

    def test_manifest_size_and_providers(self):
        snapshot = json.loads((OUT / "layout.json").read_bytes())
        manifest = json.loads((OUT / "assets/manifest.json").read_bytes())
        self.assertEqual(snapshot["image"], manifest["image"])
        self.assertEqual(snapshot["version"], 1)
        self.assertEqual(
            manifest["size"],
            sum(e[2] for e in snapshot["files"].values() if e[0] == "f"),
        )
        deps = snapshot["programs"]
        for path, obj in deps.items():
            self.assertEqual(layout.resolve(snapshot["files"], "/" + path), path)
            self.assertLessEqual(set(obj["needed"]), obj["providers"].keys())
            self.assertLessEqual(set(obj["providers"].values()), deps.keys())


class PathCacheConcurrency(unittest.TestCase):
    def test_seqlock_and_multithreaded_stress(self):
        engine = ROOT / "vendor/tawcroot"
        stress = r"""
#include <fcntl.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "pathcache.c"

static uint32_t view;
static struct pc_entry table[SLOTS];
static atomic_int stop;
static atomic_int errors;

long tawcroot_raw_syscall(long nr, long a, long b, long c, long d, long e, long f)
{
    (void)nr; (void)a; (void)b; (void)c; (void)d; (void)e; (void)f;
    return -1;
}
long tawcroot_fd_reserve_inherit(int fd) { return fd; }
long tawcroot_fd_adopt(int fd) { return fd; }
long tawc_str_append(char *dst, size_t cap, size_t *pos, const char *src)
{
    size_t n = strlen(src);
    if (*pos + n + 1 > cap) return -1;
    memcpy(dst + *pos, src, n + 1);
    *pos += n;
    return 0;
}
size_t tawc_strlen(const char *s) { return strlen(s); }
uint32_t tawcroot_view_seq(void) { return __atomic_load_n(&view, __ATOMIC_ACQUIRE); }
uint64_t tawcroot_view_hash(uint64_t (*h)(const char *, size_t, uint64_t))
{
    return h("root", 4, tawcroot_view_seq());
}

static const char *keys[] = {
    "usr/include/c++/14",
    "usr/lib/aarch64-linux-gnu",
    "opt/node/lib/node_modules",
    "opt/go/src/go/doc",
};
static const char *vals[] = {
    "usr/include/c++/14",
    "opt/alt/lib/aarch64-linux-gnu",
    "opt/node/lib/node_modules",
    "opt/go/src/go/doc",
};

static void *writer(void *arg)
{
    int id = *(int *)arg;
    for (int i = 0; i < 40000; i++) {
        int idx = (i + id) & 3;
        const char *k = keys[idx];
        const char *v = vals[idx];
        uint32_t now = tawcroot_pathcache_now();
        tawcroot_pathcache_put(k, strlen(k), now, tawcroot_view_seq(), 0,
                               v, strlen(v), TAWCROOT_PC_PLAIN);
        if ((i & 1023) == 0) tawcroot_pathcache_bump("opt/alt/");
    }
    return 0;
}

static void *reader(void *arg)
{
    (void)arg;
    char out[256];
    int flags, same;
    while (!atomic_load(&stop)) {
        for (int idx = 0; idx < 4; idx++) {
            const char *k = keys[idx];
            const char *v = vals[idx];
            memset(out, 0x5a, sizeof out);
            long r = tawcroot_pathcache_lookup(k, strlen(k), out, sizeof out,
                                               &flags, 0, &same);
            if (r >= 0) {
                const char *got = same ? k : out;
                if ((size_t)r != strlen(v) || memcmp(got, v, (size_t)r) != 0 ||
                    flags != TAWCROOT_PC_PLAIN) {
                    atomic_fetch_add(&errors, 1);
                    return 0;
                }
            }
        }
    }
    return 0;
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

    /* Odd seq (active writer) must always miss. */
    struct pc_entry *e = slot(hash(key, n, salt()), n, 0);
    uint32_t saved = e->seq;
    e->seq = saved | 1u;
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == -1);
    e->seq = saved;
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == (long)n);

    /* Short snapshots must bound lengths before copying, even if a writer
       changed the lengths during the read. Include the last partial word. */
    union pc_entry_words tmp;
    struct pc_entry test = { .seq = 2, .klen = 7, .rlen = TAWCROOT_PC_DATA - 7 };
    memset(test.data, 'x', sizeof test.data);
    CHECK(pc_read_entry(&tmp, &test) && !memcmp(tmp.e.data, test.data, sizeof test.data));
    test.rlen++;
    CHECK(!pc_read_entry(&tmp, &test));
    test.rlen = SAME;
    test.klen = TAWCROOT_PC_DATA + 1;
    CHECK(!pc_read_entry(&tmp, &test));
    test.klen = 7;
    memset(&tmp, 0, sizeof tmp);
    CHECK(pc_read_entry(&tmp, &test) && tmp.e.data[6] == 'x' && tmp.e.data[8] == 0);

    /* Corrupted checksum must miss. */
    e->sum ^= 1;
    CHECK(tawcroot_pathcache_lookup(key, n, out, sizeof out, &flags, 0, &same) == -1);
    e->sum ^= 1;

    pthread_t wt[4], rt[4];
    int ids[4] = {0, 1, 2, 3};
    for (int i = 0; i < 4; i++) pthread_create(&rt[i], 0, reader, 0);
    for (int i = 0; i < 4; i++) pthread_create(&wt[i], 0, writer, &ids[i]);
    for (int i = 0; i < 4; i++) pthread_join(wt[i], 0);
    atomic_store(&stop, 1);
    for (int i = 0; i < 4; i++) pthread_join(rt[i], 0);
    CHECK(atomic_load(&errors) == 0);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as td:
            inc = Path(td) / "stub"
            inc.mkdir(parents=True)
            (inc / "raw_sys.h").write_text(
                "#pragma once\n"
                "#include <stddef.h>\n"
                "#include <stdint.h>\n"
                "#define TAWC_SYS_fstat 80\n"
                "long tawcroot_raw_syscall(long,long,long,long,long,long,long);\n"
                "#define TAWC_RAW(nr,a,b,c,d,e,f) tawcroot_raw_syscall((nr),(a),(b),(c),(d),(e),(f))\n"
                "static inline long tawc_openat(int d,const char*p,int f,int m){(void)d;(void)p;(void)f;(void)m;return -1;}\n"
                "static inline long tawc_close(int fd){(void)fd;return 0;}\n"
                "static inline long tawc_ftruncate(int fd,long s){(void)fd;(void)s;return 0;}\n"
                "static inline long tawc_mmap(void*a,size_t l,int p,int f,int fd,long o){(void)a;(void)l;(void)p;(void)f;(void)fd;(void)o;return -1;}\n"
                "static inline long tawc_munmap(void*a,size_t l){(void)a;(void)l;return 0;}\n"
            )
            (inc / "tawc_uapi.h").write_text("#pragma once\n")
            src = Path(td) / "stress.c"
            exe = Path(td) / "stress"
            src.write_text(stress)
            sp.run(
                [
                    "cc",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-pthread",
                    "-I",
                    inc,
                    "-I",
                    engine / "include",
                    "-I",
                    engine / "src",
                    src,
                    "-o",
                    exe,
                ],
                check=True,
            )
            sp.run([exe], check=True)

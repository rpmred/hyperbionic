// Same thread and executable. The dynamically linked main executable's
// inline Linux syscall follows the signal route. libc can use the shim.
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

static long query(int libc, int fd, const char *path, int flags, struct statx *out)
{
    if (libc) {
        long ret = syscall(SYS_statx, fd, path, flags, STATX_BASIC_STATS, out);
        return ret == -1 ? -errno : ret;
    }
    register long x0 asm("x0") = fd;
    register const char *x1 asm("x1") = path;
    register long x2 asm("x2") = flags;
    register long x3 asm("x3") = STATX_BASIC_STATS;
    register struct statx *x4 asm("x4") = out;
    register long x8 asm("x8") = SYS_statx;
    asm volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x8) : "memory", "cc");
    return x0;
}

static long now(void)
{
    struct timespec t;
    assert(!clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t));
    return t.tv_sec * 1000000000L + t.tv_nsec;
}

int main(int argc, char **argv)
{
    (void)argv;
    const char *names[] = {"", "node_modules/webpack/package.json",
                            "node_modules/webpack/package.json.js"};
    int f = open(names[1], O_RDONLY);
    assert(f >= 0);
    int count = argc > 1 ? 1 : 4096;
    for (int op = 0; op < 3; op++) {
        struct statx ref;
        int fd = op ? AT_FDCWD : f;
        int flags = op ? 0 : AT_EMPTY_PATH;
        long expected = op == 2 ? -ENOENT : 0;
        assert(query(0, fd, names[op], flags, &ref) == expected);
        for (int i = 0; i < (count == 1 ? 1 : 9); i++) {
            long ns[2];
            for (int j = 0; j < 2; j++) {
                int libc = (i & 1) ^ j;
                long start = now();
                for (int k = 0; k < count; k++) {
                    struct statx sx;
                    assert(query(libc, fd, names[op], flags, &sx) == expected);
                    if (!expected)
                        assert(sx.stx_ino == ref.stx_ino && sx.stx_size == ref.stx_size &&
                               sx.stx_uid == 0 && sx.stx_gid == 0);
                }
                ns[libc] = (now() - start) / count;
            }
            if (i) printf("%d %ld %ld\n", op, ns[0], ns[1]);
        }
    }
    assert(!close(f));
}

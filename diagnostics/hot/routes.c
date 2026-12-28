// Linux arm64. Compare two entry paths for the same operations on the same
// thread. Trace each arm separately before interpreting untraced CPU time.
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

static long direct(long nr, long a, long b, long c, long d)
{
    register long x0 asm("x0") = a, x1 asm("x1") = b;
    register long x2 asm("x2") = c, x3 asm("x3") = d;
    register long x8 asm("x8") = nr;
    asm volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory", "cc");
    return x0;
}

static long now(void)
{
    struct timespec t;
    assert(!clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t));
    return t.tv_sec * 1000000000L + t.tv_nsec;
}

static long arm(int libc, int op, int fd, const struct stat *ref, int n)
{
    const char *path = op == 3 ? "/etc/fixture.hb-absent" : "/etc/fixture";
    int flags = O_RDONLY | O_CLOEXEC;
    long start = now();
    for (int i = 0; i < n; ++i) {
        struct stat st;
        if (op == 0) {
            int f = libc ? openat(AT_FDCWD, path, flags) :
                    direct(SYS_openat, AT_FDCWD, (long)path, flags, 0);
            assert(f >= 0 && !close(f));
            continue;
        }
        long ret;
        if (op == 1)
            ret = libc ? fstat(fd, &st) : direct(SYS_fstat, fd, (long)&st, 0, 0);
        else
            ret = libc ? fstatat(AT_FDCWD, path, &st, 0) :
                    direct(SYS_newfstatat, AT_FDCWD, (long)path, (long)&st, 0);
        if (op == 3) {
            assert((libc ? (ret == -1 && errno == ENOENT) : ret == -ENOENT));
        } else {
            assert(!ret && st.st_ino == ref->st_ino && st.st_size == ref->st_size &&
                   st.st_uid == ref->st_uid && st.st_gid == ref->st_gid);
        }
    }
    return (now() - start) / n;
}

int main(int argc, char **argv)
{
    const char *names[] = {"openat+close", "fstat", "newfstatat", "missing"};
    int fd = open("/etc/fixture", O_RDONLY);
    struct stat ref;
    assert(fd >= 0 && !fstat(fd, &ref) && ref.st_size == 12);
    for (int op = 0; op < 4; ++op) {
        if (argc > 1) {
            arm(argv[1][0] == 'l', op, fd, &ref, 16);
            continue;
        }
        for (int i = 0; i < 9; ++i) {
            long ns[2];
            for (int j = 0; j < 2; ++j) {
                int libc = (i & 1) ^ j;
                ns[libc] = arm(libc, op, fd, &ref, 4096);
            }
            if (i) printf("[\"%s\",%ld,%ld]\n", names[op], ns[0], ns[1]);
        }
    }
    assert(!close(fd));
}

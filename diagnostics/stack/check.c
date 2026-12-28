// Exercise a Linux syscall wrapper with a guard page directly below SP.
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

extern void invoke(long *frame, int candidate);
static int fd;
static volatile sig_atomic_t handled;

static long *guard(void)
{
    size_t page = sysconf(_SC_PAGESIZE);
    char *m = mmap(NULL, 2 * page, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(m != MAP_FAILED && !mprotect(m + page, page, PROT_READ | PROT_WRITE));
    stack_t ss = {.ss_size = 65536, .ss_sp = malloc(65536)};
    assert(ss.ss_sp && !sigaltstack(&ss, NULL));
    return (long *)(m + page);
}

static long query(long *frame, int candidate, long nr, long a, long b, long c)
{
    frame[1] = nr;
    frame[2] = a;
    frame[3] = b;
    frame[4] = c;
    frame[5] = frame[6] = frame[7] = 0;
    invoke(frame, candidate);
    if (frame[10]) return -frame[10];
    assert(frame[9] == b);
    return frame[8];
}

static void nested(int sig)
{
    (void)sig;
    static _Alignas(16) long frame[11];
    struct stat s;
    if (query(frame, 1, SYS_fstat, fd, (long)&s, 0) || s.st_size != 12)
        _exit(70);
    handled++;
}

static void *load(void *arg)
{
    (void)arg;
    long *frame = guard();
    struct stat s;
    for (int i = 0; i < 2048; ++i)
        assert(!query(frame, 1, SYS_fstat, fd, (long)&s, 0) && s.st_size == 12);
    return NULL;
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
    long *frame = guard();
    const char *path = "/etc/fixture";
    struct stat s;
    fd = open(path, O_RDONLY);
    assert(fd >= 0);
    sigset_t set, before, after;
    sigemptyset(&set);
    sigaddset(&set, SIGUSR2);
    assert(!pthread_sigmask(SIG_BLOCK, &set, NULL));
    assert(!pthread_sigmask(SIG_SETMASK, NULL, &before));
    for (int arm = 0; arm < 2; ++arm) {
        assert(query(frame, arm, SYS_getpid, 0, 0, 0) == getpid());
        assert(query(frame, arm, SYS_fstat, -1, 1, 0) == -EBADF);
        assert(query(frame, arm, SYS_fstat, fd, 1, 0) == -EFAULT);
        assert(query(frame, arm, SYS_openat, AT_FDCWD, 1, O_RDONLY) == -EFAULT);
        assert(query(frame, arm, SYS_newfstatat, AT_FDCWD, (long)"absent", (long)&s) == -ENOENT);
    }
    const long ops[] = {SYS_fstat, SYS_openat, SYS_newfstatat};
    int count = argc > 1 ? 1 : 2048;
    for (int op = 0; op < 3; ++op) {
        for (int pair = 0; pair < (argc > 1 ? 1 : 9); ++pair) {
            long ns[2];
            for (int j = 0; j < 2; ++j) {
                int arm = j ^ (pair & 1);
                long start = now();
                for (int k = 0; k < count; ++k) {
                    long rv = query(frame, arm, ops[op], op ? AT_FDCWD : fd,
                                    op ? (long)path : (long)&s, op == 2 ? (long)&s : 0);
                    if (op == 1) assert(rv >= 0 && !close(rv));
                    else assert(!rv && !s.st_uid && !s.st_gid && s.st_size == 12);
                }
                ns[arm] = (now() - start) / count;
            }
            if (pair) printf("[%ld,%ld,%ld]\n", ops[op], ns[0], ns[1]);
        }
    }
    if (argc == 1) {
        struct sigaction action = {.sa_handler = nested, .sa_flags = SA_ONSTACK};
        assert(!sigaction(SIGUSR1, &action, NULL));
        pthread_t threads[16];
        for (int i = 0; i < 16; ++i) assert(!pthread_create(&threads[i], NULL, load, NULL));
        assert(!raise(SIGUSR1) && handled == 1);
        for (int i = 0; i < 16; ++i) assert(!pthread_join(threads[i], NULL));
    }
    assert(!pthread_sigmask(SIG_SETMASK, NULL, &after));
    assert(sigismember(&before, SIGUSR2) && sigismember(&after, SIGUSR2));
    assert(!sigismember(&after, SIGUSR1));
    assert(!close(fd));
    puts("guard=ok");
}

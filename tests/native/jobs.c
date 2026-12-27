// The job API on a device, from a shell: Linux jobs started by the engine that stays, what
// happens when that one can't be used, and what a start costs.
//   jobs LIBS WORKSPACE OTHER [ROUNDS]
// LIBS: libtawcroot.so, libprobe.so (development.c). Both workspaces: rootfs/bin/{probe,kept},
// rootfs/tree and direct/, made by `probe setup`. `kept` is tests/engine's static_kept.
#include "../../host/job.c"

#include <dirent.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/stat.h>

int hb_control(const hb_request*, hb_result*);

static const char *libs, *space, *other;
static char* environment[] = {"PATH=/bin", "HOME=/", NULL};
static hb_result result;

#define CHECK(x)                                                       \
    do {                                                               \
        if (!(x)) {                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #x);        \
            printf("  exit %d signal %d error %d cleanup %d: %s%s\n",  \
                   result.exit_code, result.signal, result.error,      \
                   result.cleanup_error, result.output[0], result.output[1]); \
            exit(1);                                                   \
        }                                                              \
    } while (0)

static hb_job* start(const char* workspace, unsigned timeout_ms, char* const argv[]) {
    hb_request q = {HB_API_VERSION, HB_LINUX, libs, workspace, argv, environment, timeout_ms};
    hb_job* job;
    int e = hb_start(&q, &job);
    if (e) {
        printf("FAIL start: %d\n", e);
        exit(1);
    }
    return job;
}

static int finish(hb_job* job) {
    CHECK(!hb_wait(job, &result));
    int kept = job->kept;
    CHECK(!hb_close(job));
    CHECK(!result.error && !result.cleanup_error);
    return kept;
}

#define RUN(workspace, ...) finish(start(workspace, 10000, (char*[]){__VA_ARGS__, NULL}))

static int open_fds(void) {
    DIR* d = opendir("/proc/self/fd");
    int n = 0;
    while (readdir(d)) n++;
    closedir(d);
    return n;
}

static void wait_ready(hb_job* job) {
    while (!job->result.size[0]) CHECK(!hb_poll(job, 50));
}

static void check(void) {
    for (int i = 0; i < 40; i++) {
        CHECK(RUN(space, "/bin/probe", "walk", "/tree"));
        CHECK(result.exit_code == 0 && !strcmp(result.output[0], "files=256\n"));
    }
    const int fds = open_fds();
    CHECK(RUN(space, "/bin/kept", "report", "an argument"));
    CHECK(result.exit_code == 42 && strstr(result.output[0], "\n3\nan argument\nPATH=/bin\n"));
    CHECK(RUN(space, "/bin/missing") && result.exit_code == 127);
    CHECK(strstr(result.output[1], "/bin/missing"));
    CHECK(RUN(space, "/bin/kept", "fds") && result.exit_code == 103);

    // Two at once, one cancelled and one out of time.
    char* wait[] = {"/bin/kept", "wait", NULL};
    hb_job *a = start(space, 60000, wait), *b = start(space, 300, wait);
    wait_ready(a);
    CHECK(finish(b) && result.timed_out && result.signal == SIGTERM);
    CHECK(!hb_poll(a, 0));

    // Another image meanwhile: the usual way. Afterwards: its own.
    CHECK(!RUN(other, "/bin/kept", "fds") && result.exit_code == 103);
    CHECK(!hb_cancel(a));
    CHECK(finish(a) && result.cancelled && result.signal == SIGTERM);
    pid_t before = keeper.pid;
    CHECK(RUN(other, "/bin/kept", "fds") && result.exit_code == 103);
    CHECK(keeper.pid != before && kill(before, 0) && errno == ESRCH);
    CHECK(RUN(space, "/bin/kept", "fds") && result.exit_code == 103);

    // It dies, alone and while a job runs, which goes on.
    kill(keeper.pid, SIGKILL);
    CHECK(RUN(space, "/bin/kept", "fds") && result.exit_code == 103);
    a = start(space, 60000, wait);
    wait_ready(a);
    kill(keeper.pid, SIGKILL);
    CHECK(!RUN(space, "/bin/kept", "fds") && result.exit_code == 103);
    CHECK(!hb_poll(a, 0) && !hb_cancel(a) && finish(a) && result.signal == SIGTERM);
    CHECK(RUN(space, "/bin/kept", "fds") && result.exit_code == 103);

    // Another image in the same place.
    char image[PATH_MAX], away[PATH_MAX], from[PATH_MAX], to[PATH_MAX];
    snprintf(image, sizeof(image), "%s/rootfs", space);
    snprintf(away, sizeof(away), "%s/away", space);
    CHECK(!rename(image, away) && !mkdir(image, 0700));
    static const char* const parts[] = {"bin", "tree", "dev", "proc"};
    for (int i = 0; i < 4; i++) {
        snprintf(from, sizeof(from), "%s/%s", away, parts[i]);
        snprintf(to, sizeof(to), "%s/%s", image, parts[i]);
        CHECK(!rename(from, to));
    }
    before = keeper.pid;
    CHECK(RUN(space, "/bin/probe", "walk", "/tree") && result.exit_code == 0);
    CHECK(keeper.pid != before && !rmdir(away));

    // A program that is too much for one request.
    static char long_one[3000];
    memset(long_one, 'x', sizeof(long_one) - 1);
    char* many[HB_MAX_ARGS + 1] = {"/bin/kept", "fds"};
    for (int i = 2; i < HB_MAX_ARGS; i++) many[i] = long_one;
    CHECK(!finish(start(space, 10000, many)) && result.exit_code == 103);
    CHECK(open_fds() == fds);

    // The app dies: so does what it runs.
    int tell[2];
    CHECK(!pipe2(tell, O_CLOEXEC) && !prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0));
    fflush(stdout);
    pid_t app = fork();
    if (!app) {
        keeper.pid = 0;
        a = start(space, 60000, wait);
        wait_ready(a);
        pid_t pids[2] = {a->kept ? a->pid : 0, keeper.pid};
        (void)!write(tell[1], pids, sizeof(pids));
        kill(getpid(), SIGKILL);
    }
    pid_t pids[2];
    CHECK(read(tell[0], pids, sizeof(pids)) == sizeof(pids) && pids[0]);
    int status;
    CHECK(waitpid(app, &status, 0) == app);
    CHECK(waitpid(pids[0], &status, 0) == pids[0] && WTERMSIG(status) == SIGKILL);
    CHECK(waitpid(pids[1], &status, 0) == pids[1] && status == 0);
    puts("all as it should be");
}

static double us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e6 + t.tv_nsec / 1e3;
}

static int order(const void* a, const void* b) {
    double x = *(const double*)a, y = *(const double*)b;
    return (x > y) - (x < y);
}

// The control, a start the usual way and one by the engine that stays, taking turns.
static void timing(int rounds, char* what, int expected) {
    static double t[3][1000];
    char tree[PATH_MAX];
    snprintf(tree, sizeof(tree), "%s/rootfs/tree", space);
    char* direct[] = {"libprobe.so", what, tree, NULL};
    char* linux_[] = {"/bin/probe", what, "/tree", NULL};
    if (strcmp(what, "walk")) direct[2] = linux_[2] = NULL;
    CHECK(finish(start(space, 10000, linux_)));
    for (int i = -3; i < rounds; i++)
        for (int k = 0; k < 3; k++) {
            int way = (i + 3 + k) % 3;
            hb_request q = {HB_API_VERSION, HB_DIRECT, libs, space, direct, environment, 10000};
            memset(&result, 0, sizeof(result));
            double from = us();
            if (!way) {
                CHECK(!hb_control(&q, &result));
            } else {
                char image = keeper.cwd[0];
                if (way == 1) keeper.jobs++, keeper.cwd[0] = 0;  // It is busy elsewhere.
                hb_job* job = start(space, 10000, linux_);
                if (way == 1) keeper.jobs--, keeper.cwd[0] = image;
                CHECK(finish(job) == (way == 2));
            }
            double took = us() - from;
            CHECK(result.exit_code == expected);
            if (i >= 0) t[way][i] = took;
        }
    static const char* const names[] = {"control", "usual start", "engine that stays"};
    for (int way = 0; way < 3; way++) {
        qsort(t[way], (size_t)rounds, sizeof(double), order);
        double m = t[way][rounds / 2], p = t[way][rounds * 95 / 100];
        double m0 = t[0][rounds / 2], p0 = t[0][rounds * 95 / 100];
        printf("%-6s %-18s median %6.2f ms (%+6.2f, %+6.1f%%)  p95 %6.2f ms (%+6.2f, %+6.1f%%)\n",
               what, names[way], m / 1e3, (m - m0) / 1e3, 100 * (m / m0 - 1), p / 1e3,
               (p - p0) / 1e3, 100 * (p / p0 - 1));
    }
}

int main(int argc, char** argv) {
    if (argc < 4) return 2;
    setvbuf(stdout, NULL, _IOLBF, 0);
    libs = argv[1], space = argv[2], other = argv[3];
    if (argc == 4) {
        check();
        return 0;
    }
    const int rounds = atoi(argv[4]);
    if (rounds < 1 || rounds > 1000) return 2;
    timing(rounds, "child", 42);
    timing(rounds, "walk", 0);
    timing(rounds, "tree", 0);
    return 0;
}

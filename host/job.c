#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#include "adapter.h"
#include "hyperbionic.h"

struct hb_job {
    pid_t pid;
    int out[2], pidfd, done, terminating, kept;
    int64_t deadline;
    atomic_int cancel;
    hb_result result;
};

static int64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

// `socket`: for a kept engine, as its fd 3; else -1.
static int spawn(hb_command* c, char* const env[], const int w[2], int socket, pid_t* pid) {
    posix_spawnattr_t attr;
    posix_spawn_file_actions_t actions;
    int e = posix_spawnattr_init(&attr);
    if (e) return -e;
    if ((e = posix_spawn_file_actions_init(&actions))) {
        posix_spawnattr_destroy(&attr);
        return -e;
    }
    sigset_t empty, defaults;
    sigemptyset(&empty);
    sigemptyset(&defaults);
    sigaddset(&defaults, SIGPIPE);
    sigaddset(&defaults, SIGTERM);
    sigaddset(&defaults, SIGCHLD);
#define TRY(expr)                   \
    do {                            \
        if ((e = (expr))) goto end; \
    } while (0)
    // Without USEVFORK the whole app process would be copied for each job.
    TRY(posix_spawnattr_setflags(
        &attr, POSIX_SPAWN_USEVFORK | POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGMASK |
                   POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_CLOEXEC_DEFAULT));
    TRY(posix_spawnattr_setpgroup(&attr, 0));
    TRY(posix_spawnattr_setsigmask(&attr, &empty));
    TRY(posix_spawnattr_setsigdefault(&attr, &defaults));
    TRY(posix_spawn_file_actions_addchdir_np(&actions, c->cwd));
    TRY(posix_spawn_file_actions_addopen(&actions, 0, "/dev/null", O_RDONLY, 0));
    TRY(posix_spawn_file_actions_adddup2(&actions, w[0], 1));
    TRY(posix_spawn_file_actions_adddup2(&actions, w[1], 2));
    if (socket >= 0) TRY(posix_spawn_file_actions_adddup2(&actions, socket, 3));
    TRY(posix_spawn(pid, c->tool, &actions, &attr, c->args, env));
end:
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attr);
    return -e;
#undef TRY
}

// The Linux engine sets itself up before it can run a program, and part of that
// interrupts every core of the phone. One that stays (vendor/tawcroot/include/keep.h)
// does so once and then starts a job per request. The jobs are our children all the same.
// It is for one image at a time, and any trouble with it means a start the usual way.
static struct {
    pthread_mutex_t lock;
    pid_t pid;    // 0: there is none
    int fd, null, jobs;
    char tool[PATH_MAX], cwd[PATH_MAX];
} keeper = {.lock = PTHREAD_MUTEX_INITIALIZER, .fd = -1, .null = -1};

static void keeper_stop(void) {
    if (!keeper.pid) return;
    close(keeper.fd);  // It ends by itself.
    while (waitpid(keeper.pid, NULL, 0) < 0 && errno == EINTR) {
    }
    keeper.pid = 0;
    keeper.fd = -1;
}

static int keeper_start(const hb_command* c, char* const env[]) {
    static hb_command k;
    memcpy(k.tool, c->tool, PATH_MAX);
    memcpy(k.cwd, c->cwd, PATH_MAX);
    // The engine's own arguments end with "--", then come the job's.
    size_t n = 0;
    k.args[n++] = k.tool;
    k.args[n++] = "-k";
    k.args[n++] = "3";
    for (size_t i = 1; strcmp(c->args[i], "--"); i++) k.args[n++] = c->args[i];
    k.args[n] = NULL;
    if (keeper.null < 0) keeper.null = open("/dev/null", O_RDWR | O_CLOEXEC);
    int ends[2];
    if (keeper.null < 0 || socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, ends))
        return -errno;
    const int quiet[2] = {keeper.null, keeper.null};
    int e = spawn(&k, env, quiet, ends[1], &keeper.pid);
    close(ends[1]);
    if (e) {
        close(ends[0]);
        keeper.pid = 0;
        return e;
    }
    keeper.fd = ends[0];
    memcpy(keeper.tool, c->tool, PATH_MAX);
    memcpy(keeper.cwd, c->cwd, PATH_MAX);
    return 0;
}

// The pid, or -errno.
static int keeper_ask(const hb_command* c, char* const env[], const int w[2]) {
    static char message[96 * 1024];
    uint32_t count[2] = {0, 0};
    size_t n = sizeof(count), first = 0;
    while (strcmp(c->args[first++], "--")) {
    }
    char* const* const lists[2] = {c->args + first, env};
    for (int i = 0; i < 2; i++)
        for (; lists[i][count[i]]; count[i]++) {
            size_t size = strlen(lists[i][count[i]]) + 1;
            if (size > sizeof(message) - n) return -E2BIG;
            memcpy(message + n, lists[i][count[i]], size);
            n += size;
        }
    memcpy(message, count, sizeof(count));
    const int fds[3] = {keeper.null, w[0], w[1]};
    union {
        struct cmsghdr header;
        char room[CMSG_SPACE(sizeof(fds))];
    } control = {.header = {.cmsg_len = CMSG_LEN(sizeof(fds)),
                            .cmsg_level = SOL_SOCKET,
                            .cmsg_type = SCM_RIGHTS}};
    memcpy(CMSG_DATA(&control.header), fds, sizeof(fds));
    struct iovec data = {message, n};
    struct msghdr m = {.msg_iov = &data,
                       .msg_iovlen = 1,
                       .msg_control = &control,
                       .msg_controllen = sizeof(control.room)};
    if (sendmsg(keeper.fd, &m, MSG_NOSIGNAL) != (ssize_t)n) return -EPIPE;
    int32_t answer;
    ssize_t got;
    do got = recv(keeper.fd, &answer, sizeof(answer), 0);
    while (got < 0 && errno == EINTR);
    return got == sizeof(answer) ? answer : -EPIPE;
}

// Whether the job was started this way.
static int start_kept(const hb_command* c, char* const env[], const int w[2], pid_t* pid) {
    int answer = -EPIPE;
    pthread_mutex_lock(&keeper.lock);
    for (int attempt = 0; attempt < 2 && answer < 0; attempt++) {
        int ours = keeper.pid && !strcmp(keeper.cwd, c->cwd) && !strcmp(keeper.tool, c->tool);
        // One that is of no use to this job: for another image, for one that has been
        // replaced, or dead. Its end is that of its jobs.
        if (!ours || attempt) {
            if (keeper.pid && keeper.jobs) break;
            keeper_stop();
            if (keeper_start(c, env)) break;
        }
        answer = keeper_ask(c, env, w);
        if (answer == -E2BIG || answer == -EINVAL || answer == -EAGAIN) break;
    }
    if (answer > 0) {
        keeper.jobs++;
        *pid = answer;
    }
    pthread_mutex_unlock(&keeper.lock);
    return answer > 0;
}

static void kept_done(void) {
    pthread_mutex_lock(&keeper.lock);
    keeper.jobs--;
    pthread_mutex_unlock(&keeper.lock);
}

int hb_start_fd(const hb_request* request, int output_fd, hb_job** out) {
    if (!out) return -EINVAL;
    *out = NULL;
    hb_command command;
    int rc = hb_command_init(request, &command);
    if (rc) return rc;
    hb_job* job = calloc(1, sizeof(*job));
    if (!job) return -ENOMEM;
    int writes[2] = {-1, -1};
    int own_writes = output_fd < 0;
    job->out[0] = job->out[1] = -1;
    atomic_init(&job->cancel, 0);
    job->result.exit_code = -1;
    job->deadline = now() + request->timeout_ms;
    if (own_writes) {
        for (int i = 0; i < 2; i++) {
            int f[2];
            if (pipe2(f, O_CLOEXEC)) {
                rc = -errno;
                goto end;
            }
            job->out[i] = f[0];
            writes[i] = f[1];
            if (fcntl(f[0], F_SETFL, O_NONBLOCK)) {
                rc = -errno;
                goto end;
            }
        }
    } else {
        writes[0] = output_fd;
        writes[1] = output_fd;
    }
    job->kept = request->route == HB_LINUX &&
                start_kept(&command, request->env, writes, &job->pid);
    if (!job->kept) rc = spawn(&command, request->env, writes, -1, &job->pid);
    if (!rc) {
        job->pidfd = syscall(SYS_pidfd_open, job->pid, 0);
        // Older devices can still be polled with waitpid.
        *out = job;
    }
end:
    if (own_writes) {
        for (int i = 0; i < 2; i++) {
            if (writes[i] >= 0) close(writes[i]);
            if (rc && job->out[i] >= 0) close(job->out[i]);
        }
    }
    if (rc) free(job);
    return rc;
}

int hb_start(const hb_request* request, hb_job** out) {
    return hb_start_fd(request, -1, out);
}

static int spawn_pty(hb_command* c, char* const env[], const char* slave_path, pid_t* pid) {
    posix_spawnattr_t attr;
    posix_spawn_file_actions_t actions;
    int e = posix_spawnattr_init(&attr);
    if (e) return -e;
    if ((e = posix_spawn_file_actions_init(&actions))) {
        posix_spawnattr_destroy(&attr);
        return -e;
    }
    sigset_t empty, defaults;
    sigemptyset(&empty);
    sigemptyset(&defaults);
    sigaddset(&defaults, SIGPIPE);
    sigaddset(&defaults, SIGTERM);
    sigaddset(&defaults, SIGCHLD);
    sigaddset(&defaults, SIGINT);
    sigaddset(&defaults, SIGQUIT);
    sigaddset(&defaults, SIGHUP);
    sigaddset(&defaults, SIGWINCH);
    sigaddset(&defaults, SIGTSTP);
#define TRY_PTY(expr)               \
    do {                            \
        if ((e = (expr))) goto end; \
    } while (0)
    // POSIX_SPAWN_SETSID makes the child a session leader (pgid == pid), so opening
    // slave_path without O_NOCTTY assigns it as the controlling terminal (/dev/tty).
    TRY_PTY(posix_spawnattr_setflags(
        &attr, POSIX_SPAWN_SETSID | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF |
                   POSIX_SPAWN_CLOEXEC_DEFAULT));
    TRY_PTY(posix_spawnattr_setsigmask(&attr, &empty));
    TRY_PTY(posix_spawnattr_setsigdefault(&attr, &defaults));
    TRY_PTY(posix_spawn_file_actions_addchdir_np(&actions, c->cwd));
    TRY_PTY(posix_spawn_file_actions_addopen(&actions, 0, slave_path, O_RDWR, 0));
    TRY_PTY(posix_spawn_file_actions_adddup2(&actions, 0, 1));
    TRY_PTY(posix_spawn_file_actions_adddup2(&actions, 0, 2));
    TRY_PTY(posix_spawn(pid, c->tool, &actions, &attr, c->args, env));
end:
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attr);
    return -e;
#undef TRY_PTY
}

int hb_pty_resize(int master_fd, uint16_t cols, uint16_t rows) {
    if (master_fd < 0) return -EINVAL;
    struct winsize ws;
    memset(&ws, 0, sizeof(ws));
    ws.ws_col = cols ? cols : 80;
    ws.ws_row = rows ? rows : 24;
    return ioctl(master_fd, TIOCSWINSZ, &ws) < 0 ? -errno : 0;
}

int hb_start_pty(const hb_request* request, uint16_t cols, uint16_t rows, int* master_fd_out,
                 hb_job** out) {
    if (!out || !master_fd_out) return -EINVAL;
    *out = NULL;
    *master_fd_out = -1;
    hb_command command;
    int rc = hb_command_init(request, &command);
    if (rc) return rc;
    int master = posix_openpt(O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (master < 0) return -errno;
    char slave_path[64];
    if (grantpt(master) != 0 || unlockpt(master) != 0 ||
        ptsname_r(master, slave_path, sizeof(slave_path)) != 0) {
        rc = -errno;
        close(master);
        return rc ? rc : -EIO;
    }
    (void)hb_pty_resize(master, cols, rows);
    hb_job* job = calloc(1, sizeof(*job));
    if (!job) {
        close(master);
        return -ENOMEM;
    }
    job->out[0] = job->out[1] = -1;
    atomic_init(&job->cancel, 0);
    job->result.exit_code = -1;
    job->deadline = now() + request->timeout_ms;
    rc = spawn_pty(&command, request->env, slave_path, &job->pid);
    if (rc) {
        close(master);
        free(job);
        return rc;
    }
    job->pidfd = syscall(SYS_pidfd_open, job->pid, 0);
    *master_fd_out = master;
    *out = job;
    return 0;
}

static void drain(hb_job* job, int i) {
    hb_result* r = &job->result;
    char buf[4096];
    for (int pass = 0; pass < 64 && job->out[i] >= 0; pass++) {
        ssize_t n = read(job->out[i], buf, sizeof(buf));
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 && errno == EAGAIN) return;
        if (n <= 0) {
            if (n && !r->error) r->error = -errno;
            close(job->out[i]);
            job->out[i] = -1;
            return;
        }
        size_t count = (size_t)n;
        if (count > HB_STREAM_LIMIT - r->size[i]) {
            r->truncated[i] = 1;
            count = HB_STREAM_LIMIT - r->size[i];
        }
        memcpy(r->output[i] + r->size[i], buf, count);
        r->size[i] += count;
    }
}

int hb_cancel(hb_job* job) {
    if (!job) return -EINVAL;
    atomic_store(&job->cancel, 1);
    return 0;
}

static void signal_group(hb_job* j, int sig) {
    if (kill(-j->pid, sig) && errno != ESRCH) j->result.cleanup_error = -errno;
}

int hb_poll(hb_job* j, int timeout_ms) {
    if (!j || timeout_ms < 0) return -EINVAL;
    if (j->done) return 1;
    hb_result* r = &j->result;
    int64_t left = j->deadline - now();
    if (!j->terminating && (atomic_load(&j->cancel) || left <= 0)) {
        j->terminating = 1;
        r->timed_out = left <= 0;
        r->cancelled = !r->timed_out;
        signal_group(j, SIGTERM);
        left = 500;
        j->deadline = now() + left;
    } else if (j->terminating && left <= 0) {
        signal_group(j, SIGKILL);
        j->deadline = now() + 500;
        left = 500;
    }
    struct pollfd fds[] = {{j->out[0], POLLIN, 0}, {j->out[1], POLLIN, 0}, {j->pidfd, POLLIN, 0}};
    int delay = timeout_ms < 50 ? timeout_ms : 50;
    if (delay > left) delay = (int)left;
    if (j->pidfd < 0 && delay > 5) delay = 5;
    if (poll(fds, 3, delay) < 0 && errno != EINTR) {
        r->error = -errno;
        hb_cancel(j);
    }
    drain(j, 0);
    drain(j, 1);
    siginfo_t info = {0};
    int ready = waitid(P_PID, (id_t)j->pid, &info, WEXITED | WNOHANG | WNOWAIT);
    if ((ready < 0 && errno == EINTR) || (!ready && !info.si_pid)) return 0;
    if (ready < 0) {
        r->error = -errno;
        r->cleanup_error = r->error;
    } else {
        // Keep the leader unreaped while signaling any remaining group members.
        // No destructive operation may target a numeric process group after wait.
        signal_group(j, SIGKILL);
        int status;
        pid_t got;
        do got = waitpid(j->pid, &status, 0);
        while (got < 0 && errno == EINTR);
        if (got < 0)
            r->error = r->cleanup_error = -errno;
        else {
            if (WIFEXITED(status)) r->exit_code = WEXITSTATUS(status);
            if (WIFSIGNALED(status)) r->signal = WTERMSIG(status);
            for (int us = 100, k = 0; k < 56 && !kill(-j->pid, 0); k++) {
                usleep((useconds_t)us);
                if (us < 10000) us = us * 2 < 10000 ? us * 2 : 10000;
            }
            if (!kill(-j->pid, 0) || errno != ESRCH) r->cleanup_error = -EBUSY;
        }
    }
    for (int i = 0; i < 2; i++) {
        drain(j, i);
        if (j->out[i] >= 0) r->cleanup_error = -EBUSY;
    }
    if (j->kept) kept_done();
    j->done = 1;
    return 1;
}

int hb_wait(hb_job* job, hb_result* out) {
    if (!job || !out) return -EINVAL;
    while (!hb_poll(job, 50)) {
    }
    *out = job->result;
    return 0;
}

int hb_close(hb_job* job) {
    if (!job) return 0;
    if (!job->done) return -EBUSY;
    for (int i = 0; i < 2; i++)
        if (job->out[i] >= 0) close(job->out[i]);
    if (job->pidfd >= 0) close(job->pidfd);
    free(job);
    return 0;
}

int hb_ready(const hb_job* job) {
    return job && job->result.size[0] >= 6 && !memcmp(job->result.output[0], "ready\n", 6);
}

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "adapter.h"
#include "hyperbionic.h"

struct hb_job {
    pid_t pid;
    int out[2], pidfd, done, terminating;
    int64_t deadline;
    atomic_int cancel;
    hb_result result;
};

static int64_t now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int spawn(hb_command* c, char* const env[], int w[2], pid_t* pid) {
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
    TRY(posix_spawn(pid, c->tool, &actions, &attr, c->args, env));
end:
    posix_spawn_file_actions_destroy(&actions);
    posix_spawnattr_destroy(&attr);
    return -e;
#undef TRY
}

int hb_start(const hb_request* request, hb_job** out) {
    if (!out) return -EINVAL;
    *out = NULL;
    hb_command command;
    int rc = hb_command_init(request, &command);
    if (rc) return rc;
    hb_job* job = calloc(1, sizeof(*job));
    if (!job) return -ENOMEM;
    int writes[2] = {-1, -1};
    job->out[0] = job->out[1] = -1;
    atomic_init(&job->cancel, 0);
    job->result.exit_code = -1;
    job->deadline = now() + request->timeout_ms;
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
    rc = spawn(&command, request->env, writes, &job->pid);
    if (!rc) {
        job->pidfd = syscall(SYS_pidfd_open, job->pid, 0);
        // Older devices can still be polled with waitpid.
        *out = job;
    }
end:
    for (int i = 0; i < 2; i++) {
        if (writes[i] >= 0) close(writes[i]);
        if (rc && job->out[i] >= 0) close(job->out[i]);
    }
    if (rc) free(job);
    return rc;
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

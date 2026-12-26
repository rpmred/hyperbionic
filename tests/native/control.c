// Bare launch for a fixed short-output trusted control, independent of the job API.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

#include "hyperbionic.h"

int hb_control(const hb_request* req, hb_result* r) {
    if (!req->argv[0] || strcmp(req->argv[0], "libprobe.so")) return -EINVAL;
    char path[PATH_MAX], cwd[PATH_MAX];
    if (snprintf(path, sizeof(path), "%s/libprobe.so", req->libs) >= PATH_MAX ||
        snprintf(cwd, sizeof(cwd), "%s/direct", req->workspace) >= PATH_MAX)
        return -ENAMETOOLONG;
    char* argv[] = {path, req->argv[1], req->argv[2], NULL};
    int pipefd[2];
    if (pipe2(pipefd, O_CLOEXEC | O_NONBLOCK)) return -errno;
    pid_t pid;
    posix_spawn_file_actions_t actions;
    int e = posix_spawn_file_actions_init(&actions);
    if (!e) {
        e = posix_spawn_file_actions_addchdir_np(&actions, cwd);
        if (!e) e = posix_spawn_file_actions_adddup2(&actions, pipefd[1], 1);
        if (!e) e = posix_spawn_file_actions_adddup2(&actions, pipefd[1], 2);
        if (!e) e = posix_spawn(&pid, path, &actions, NULL, argv, req->env);
        posix_spawn_file_actions_destroy(&actions);
    }
    close(pipefd[1]);
    if (e) {
        close(pipefd[0]);
        return -e;
    }
    int fd = syscall(SYS_pidfd_open, pid, 0);
    if (fd < 0)
        e = errno;
    else {
        struct pollfd p = {fd, POLLIN, 0};
        int n;
        do n = poll(&p, 1, req->timeout_ms);
        while (n < 0 && errno == EINTR);
        if (n <= 0) e = n ? errno : ETIMEDOUT;
        close(fd);
    }
    if (e) kill(pid, SIGKILL);
    int status;
    while (waitpid(pid, &status, 0) < 0)
        if (errno != EINTR) {
            e = errno;
            break;
        }
    if (!e) {
        if (WIFEXITED(status)) r->exit_code = WEXITSTATUS(status);
        if (WIFSIGNALED(status)) r->signal = WTERMSIG(status);
        ssize_t n = read(pipefd[0], r->output[0], HB_STREAM_LIMIT);
        if (n < 0)
            e = errno;
        else
            r->size[0] = n;
    }
    close(pipefd[0]);
    return -e;
}

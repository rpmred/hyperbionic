// Fixed trusted fixtures only. Each candidate runs outside the host process.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "shroot.h"

static char *const envp[] = {"PATH=/system/bin", "LANG=C", NULL};

static long long millis(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

// A single thread reaps each job. Wait for the guest readiness marker before
// testing cancellation, rather than cancelling an arbitrary startup phase.
static int finish_job(shroot_job *job, int ready_fd) {
    struct pollfd p = { .fd = shroot_job_fd(job), .events = POLLIN };
    struct shroot_result r = {0};
    long long due = millis() + 30000;
    int cancelled = 0, timeout = 0, status;
    for (;;) {
        status = shroot_job_wait(job, 1, &r);
        if (status != -EAGAIN) break;
        if (ready_fd >= 0 && !cancelled) {
            char marker[6];
            if (pread(ready_fd, marker, 6, 0) == 6 && !memcmp(marker, "ready\n", 6)) {
                cancelled = !shroot_job_cancel(job);
                if (cancelled) due = millis() + 3000;
            }
        }
        if (millis() > due) {
            if (!timeout) shroot_job_cancel(job);
            else shroot_job_signal(job, SIGKILL);
            if (++timeout > 2) _exit(124); // Fail this dedicated pilot process.
            due = millis() + 2000;
        }
        int n = poll(&p, 1, ready_fd >= 0 ? 20 : 1000);
        if (n < 0 && errno != EINTR) due = 0;
    }
    if (status) return status;
    int closed = shroot_job_close(job);
    if (closed) return closed;
    if (timeout) return -ETIMEDOUT;
    if (r.error) return r.error;
    if (ready_fd >= 0)
        return cancelled && (r.signal == SIGTERM || r.exit_code == 128 + SIGTERM) ? 0 : -EPROTO;
    return r.signal ? 128 + r.signal : r.exit_code;
}

static int spawn_probe(char *const args[], char *const env[], int log, int cancel) {
    posix_spawn_file_actions_t actions;
    int e = posix_spawn_file_actions_init(&actions);
    if (e) return -e;
    pid_t pid;
    e = posix_spawn_file_actions_adddup2(&actions, log, 1);
    if (!e) e = posix_spawn_file_actions_adddup2(&actions, log, 2);
    if (!e) e = posix_spawn(&pid, args[0], &actions, NULL, args, env);
    posix_spawn_file_actions_destroy(&actions);
    if (e) return -e;
    int fd = syscall(SYS_pidfd_open, pid, 0);
    int status, error = fd < 0 ? -errno : 0;
    int sent = 0;
    if (!error) {
        struct pollfd p = { .fd = fd, .events = POLLIN };
        long long due = millis() + 30000;
        for (;;) {
            if (cancel && !sent) {
                char marker[6];
                if (pread(log, marker, 6, 0) == 6 && !memcmp(marker, "ready\n", 6)) {
                    if (kill(pid, SIGTERM)) { error = -errno; break; }
                    sent = 1;
                    due = millis() + 3000;
                }
            }
            int left = (int)(due - millis());
            if (left <= 0) { error = -ETIMEDOUT; break; }
            int n = poll(&p, 1, cancel && !sent && left > 20 ? 20 : left);
            if (n > 0) break;
            if (n < 0 && errno != EINTR) { error = -errno; break; }
        }
        close(fd);
    }
    if (error) kill(pid, SIGKILL);
    while (waitpid(pid, &status, 0) < 0) if (errno != EINTR) return -errno;
    if (error) return error;
    if (cancel) return sent && WIFSIGNALED(status) && WTERMSIG(status) == SIGTERM ? 0 : -EPROTO;
    return WIFSIGNALED(status) ? 128 + WTERMSIG(status) : WEXITSTATUS(status);
}

static int submit(const char *libs, const char *data, const char *mode, int backend, int log) {
    char image[PATH_MAX], archive[PATH_MAX], store[PATH_MAX], probe[PATH_MAX], files[PATH_MAX];
#define PATH_TO(dest, base, tail) if (snprintf(dest,sizeof(dest),"%s/" tail,base)>=(int)sizeof(dest)) return -ENAMETOOLONG
    PATH_TO(probe, libs, "libhbprobe.so");
    PATH_TO(files, data, "tree");
    if (backend == 0) {
        char *direct[] = {probe, (char *)mode, files, NULL};
        return spawn_probe(direct, envp, log, 0);
    }
    const char *test[] = {"/usr/bin/probe", mode, "/tmp/tree", NULL};
    const char *hello[] = {"/usr/bin/hello", NULL};
    const char *go[] = {"/usr/bin/readgo", NULL};
    const char *cc[] = {"/usr/bin/tcc", "/work/answer.c", "-o", "/work/answer", NULL};
    const char *answer[] = {"/work/answer", NULL};
    const char *missing[] = {"/work/not-present", NULL};
    const char *const *args = !strcmp(mode,"hello") ? hello :
        !strcmp(mode,"go") ? go : !strcmp(mode,"compile") ? cc :
        !strcmp(mode,"answer") ? answer : !strcmp(mode,"missing") ? missing : test;
    char *const vars[] = {"LANG=C", "LC_ALL=C", "GOMAXPROCS=2", NULL};
    if (backend == 2) {
        char runtime[PATH_MAX], root[PATH_MAX];
        PATH_TO(runtime, libs, "libtawcroot.so");
        PATH_TO(root, data, "rootfs");
        char *cmd[10] = {runtime, "-r", root, "--"};
        for (size_t i = 0; args[i]; i++) {
            if (i + 5 >= sizeof(cmd)/sizeof(*cmd)) return -E2BIG;
            cmd[i + 4] = (char *)args[i];
        }
        return spawn_probe(cmd, vars, log, !strcmp(mode, "wait"));
    }
    if (backend != 1) return -EINVAL;
    PATH_TO(image, data, "image");
    PATH_TO(archive, data, "rootfs.tar");
    PATH_TO(store, data, "store");
#undef PATH_TO
    shroot_context *ctx = NULL;
    shroot_store *s = NULL;
    shroot_job *job = NULL;
    char temp[PATH_MAX];
    if (snprintf(temp, sizeof(temp), "TMPDIR=%s", data) >= (int)sizeof(temp)) return -ENAMETOOLONG;
    char *const worker_env[] = {"PATH=/system/bin", "LANG=C", temp, NULL};
    struct shroot_io io = {-1, log, log, worker_env};
    if (strcmp(shroot_version(),"1.2.0")) return -EPROTO;
    int rc = shroot_context_open(libs, &ctx);
    if (rc) return rc;
    if (!strcmp(mode, "import")) {
        rc = shroot_import_archive(ctx, SHROOT_ROOTFS, archive, image, &io, &job);
    } else if (!strcmp(mode, "clone")) {
        rc = shroot_store_open(ctx, image, &s);
        if (!rc) rc = shroot_clone(s, store, &io, &job);
    } else {
        struct shroot_launch_options opts = {
            .kind = SHROOT_EXEC, .arguments = args, .environment = (const char *const *)vars, .cwd = "/"
        };
        rc = shroot_store_open(ctx, store, &s);
        if (!rc) rc = shroot_launch(s, &opts, &io, &job);
    }
    if (!rc) rc = finish_job(job, !strcmp(mode, "wait") ? log : -1);
    shroot_store_close(s);
    shroot_context_close(ctx);
    return rc;
}

JNIEXPORT jint JNICALL Java_dev_hyperbionic_pilot_Pilot_invoke(
    JNIEnv *env, jclass type, jstring libs, jstring data, jstring mode, jint backend, jint fd) {
    (void)type;
    const char *lib = (*env)->GetStringUTFChars(env, libs, NULL);
    const char *dir = lib ? (*env)->GetStringUTFChars(env, data, NULL) : NULL;
    const char *op = dir ? (*env)->GetStringUTFChars(env, mode, NULL) : NULL;
    int rc = op ? submit(lib,dir,op,backend,fd) : -ENOMEM;
    if (op) (*env)->ReleaseStringUTFChars(env,mode,op);
    if (dir) (*env)->ReleaseStringUTFChars(env,data,dir);
    if (lib) (*env)->ReleaseStringUTFChars(env,libs,lib);
    return rc;
}

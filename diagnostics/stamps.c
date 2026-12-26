// Diagnostic DSO only. The service runs one job at a time on its worker thread.
#define _GNU_SOURCE
#include <errno.h>
#include <jni.h>
#include <spawn.h>
#include <sys/wait.h>
#include <time.h>

static _Thread_local jlong started, spawned, reaped, cpu;

static _Thread_local int use_vfork;
JNIEXPORT void JNICALL Java_dev_hyperbionic_cost_RuntimeService_strategy(
    JNIEnv *env, jclass type, jboolean fast) {
  (void)env;
  (void)type;
  use_vfork = fast;
}
static jlong stamp(clockid_t clock) {
  struct timespec t;
  if (clock_gettime(clock, &t))
    return 0;
  return (jlong)t.tv_sec * 1000000000 + t.tv_nsec;
}

int __real_posix_spawn(pid_t *, const char *,
                       const posix_spawn_file_actions_t *,
                       const posix_spawnattr_t *, char *const[], char *const[]);
int __wrap_posix_spawn(pid_t *pid, const char *path,
                       const posix_spawn_file_actions_t *actions,
                       const posix_spawnattr_t *attr, char *const argv[],
                       char *const env[]) {
  cpu = stamp(CLOCK_THREAD_CPUTIME_ID);
  started = stamp(CLOCK_BOOTTIME);
  // Use Bionic's public spawn flag. All file actions, signal masks and group
  // settings stay intact.
  int rc;
  if (!use_vfork) {
    rc = __real_posix_spawn(pid, path, actions, attr, argv, env);
  } else {
    posix_spawnattr_t local;
    short flags = 0;
    if (attr) {
      local = *attr; // Bionic's opaque pointer, exclusively owned by this
                     // invocation
      rc = posix_spawnattr_getflags(attr, &flags);
    } else {
      rc = posix_spawnattr_init(&local);
    }
    if (rc)
      return rc;
    rc = posix_spawnattr_setflags(&local, flags | POSIX_SPAWN_USEVFORK);
    if (!rc)
      rc = __real_posix_spawn(pid, path, actions, &local, argv, env);
    if (attr)
      posix_spawnattr_setflags(&local, flags);
    else
      posix_spawnattr_destroy(&local);
  }
  spawned = stamp(CLOCK_BOOTTIME);
  cpu = stamp(CLOCK_THREAD_CPUTIME_ID) - cpu;
  return rc;
}

pid_t __real_waitpid(pid_t, int *, int);
pid_t __wrap_waitpid(pid_t pid, int *status, int flags) {
  pid_t rc = __real_waitpid(pid, status, flags);
  int err = errno;
  if (rc > 0)
    reaped = stamp(CLOCK_BOOTTIME);
  errno = err;
  return rc;
}

JNIEXPORT jlongArray JNICALL
Java_dev_hyperbionic_cost_RuntimeService_times(JNIEnv *env, jclass type) {
  (void)type;
  jlong values[] = {started, spawned, reaped, cpu};
  jlongArray result = (*env)->NewLongArray(env, 4);
  if (result)
    (*env)->SetLongArrayRegion(env, result, 0, 4, values);
  started = spawned = reaped = cpu = 0;
  return result;
}

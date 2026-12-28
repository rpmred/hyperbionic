#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "hyperbionic.h"

#define MAX_ACTIVE_JOBS 16

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct {
    hb_job* job;
    jlong token;
} active[MAX_ACTIVE_JOBS];

static void register_job(hb_job* job, jlong token) {
    pthread_mutex_lock(&lock);
    for (int i = 0; i < MAX_ACTIVE_JOBS; i++) {
        if (!active[i].job) {
            active[i].job = job;
            active[i].token = token;
            break;
        }
    }
    pthread_mutex_unlock(&lock);
}

static void unregister_job(hb_job* job) {
    pthread_mutex_lock(&lock);
    for (int i = 0; i < MAX_ACTIVE_JOBS; i++) {
        if (active[i].job == job) {
            active[i].job = NULL;
            active[i].token = 0;
            break;
        }
    }
    pthread_mutex_unlock(&lock);
}

JNIEXPORT void JNICALL Java_dev_hyperbionic_lab_RuntimeService_interrupt(JNIEnv* env, jclass type,
                                                                         jlong token) {
    (void)env;
    (void)type;
    pthread_mutex_lock(&lock);
    for (int i = 0; i < MAX_ACTIVE_JOBS; i++) {
        if (active[i].job && active[i].token == token) hb_cancel(active[i].job);
    }
    pthread_mutex_unlock(&lock);
}

static int strings(JNIEnv* env, jobjectArray a, char** dest) {
    jsize n = (*env)->GetArrayLength(env, a);
    if (n > HB_MAX_ARGS) return -E2BIG;
    for (jsize i = 0; i < n; i++) {
        jstring value = (jstring)(*env)->GetObjectArrayElement(env, a, i);
        if (!value) return -EINVAL;
        const char* s = (*env)->GetStringUTFChars(env, value, NULL);
        if (!s) return -ENOMEM;
        dest[i] = strdup(s);
        (*env)->ReleaseStringUTFChars(env, value, s);
        (*env)->DeleteLocalRef(env, value);
        if (!dest[i]) return -ENOMEM;
    }
    return 0;
}

int hb_control(const hb_request*, hb_result*);

JNIEXPORT jint JNICALL Java_dev_hyperbionic_lab_RuntimeService_execute(
    JNIEnv* env, jclass type, jlong token, jint route, jobjectArray config, jobjectArray args,
    jobjectArray vars, jint timeout, jboolean cancel_ready, jintArray status,
    jbyteArray stdout_data, jbyteArray stderr_data) {
    (void)type;
    char *cfg[HB_MAX_ARGS + 1] = {0}, *argv[HB_MAX_ARGS + 1] = {0}, *envp[HB_MAX_ARGS + 1] = {0};
    hb_result* r = calloc(1, sizeof(*r));
    if (!r) return -ENOMEM;
    r->exit_code = -1;
    hb_job* job = NULL;
    int rc = strings(env, config, cfg);
    if (!rc) rc = strings(env, args, argv);
    if (!rc) rc = strings(env, vars, envp);
    hb_request req = {HB_API_VERSION, route, cfg[0], cfg[1], argv, envp, (unsigned)timeout};
    if (!rc && route == 0)
        rc = hb_control(&req, r);
    else if (!rc) {
        rc = hb_start(&req, &job);
        if (!rc) {
            register_job(job, token);
            if (cancel_ready) {
                while (!hb_poll(job, 20) && !hb_ready(job)) {
                }
                if (hb_ready(job)) hb_cancel(job);
            }
            rc = hb_wait(job, r);
            unregister_job(job);
            int closed = hb_close(job);
            if (!rc) rc = closed;
        }
    }
    for (int i = 0; i < HB_MAX_ARGS; i++) {
        free(cfg[i]);
        free(argv[i]);
        free(envp[i]);
    }
    if (!(*env)->ExceptionCheck(env)) {
        jint fields[] = {r->exit_code,     r->signal,        r->cancelled,
                         r->timed_out,     r->cleanup_error, (jint)r->size[0],
                         (jint)r->size[1], r->truncated[0],  r->truncated[1]};
        (*env)->SetIntArrayRegion(env, status, 0, 9, fields);
        (*env)->SetByteArrayRegion(env, stdout_data, 0, fields[5], (jbyte*)r->output[0]);
        (*env)->SetByteArrayRegion(env, stderr_data, 0, fields[6], (jbyte*)r->output[1]);
    }
    if (!rc) rc = r->error;
    free(r);
    return rc;
}

/* Stream merged stdout+stderr directly into caller-provided `output_fd`,
 * closing `output_fd` immediately after spawn so the read end sees EOF once
 * the child and its descendants finish. Works for both HB_DIRECT and HB_LINUX. */
JNIEXPORT jint JNICALL Java_dev_hyperbionic_lab_RuntimeService_executeStream(
    JNIEnv* env, jclass type, jlong token, jint route, jobjectArray config, jobjectArray args,
    jobjectArray vars, jint timeout, jint output_fd, jintArray status) {
    (void)type;
    char *cfg[HB_MAX_ARGS + 1] = {0}, *argv[HB_MAX_ARGS + 1] = {0}, *envp[HB_MAX_ARGS + 1] = {0};
    hb_result* r = calloc(1, sizeof(*r));
    if (!r) {
        if (output_fd >= 0) close(output_fd);
        return -ENOMEM;
    }
    r->exit_code = -1;
    hb_job* job = NULL;
    int rc = strings(env, config, cfg);
    if (!rc) rc = strings(env, args, argv);
    if (!rc) rc = strings(env, vars, envp);
    hb_request req = {HB_API_VERSION, route, cfg[0], cfg[1], argv, envp, (unsigned)timeout};
    if (!rc) {
        rc = hb_start_fd(&req, output_fd, &job);
    }
    if (output_fd >= 0) close(output_fd);
    if (!rc) {
        register_job(job, token);
        rc = hb_wait(job, r);
        unregister_job(job);
        int closed = hb_close(job);
        if (!rc) rc = closed;
    }
    for (int i = 0; i < HB_MAX_ARGS; i++) {
        free(cfg[i]);
        free(argv[i]);
        free(envp[i]);
    }
    if (!(*env)->ExceptionCheck(env)) {
        jint fields[] = {r->exit_code, r->signal, r->cancelled, r->timed_out, r->cleanup_error};
        (*env)->SetIntArrayRegion(env, status, 0, 5, fields);
    }
    if (!rc) rc = r->error;
    free(r);
    return rc;
}

JNIEXPORT jint JNICALL Java_dev_hyperbionic_lab_RuntimeService_startPty(
    JNIEnv* env, jclass type, jlong token, jint route, jobjectArray config, jobjectArray args,
    jobjectArray vars, jint timeout, jint cols, jint rows, jintArray out_fd_and_err) {
    (void)type;
    char *cfg[HB_MAX_ARGS + 1] = {0}, *argv[HB_MAX_ARGS + 1] = {0}, *envp[HB_MAX_ARGS + 1] = {0};
    hb_job* job = NULL;
    int master_fd = -1;
    int rc = strings(env, config, cfg);
    if (!rc) rc = strings(env, args, argv);
    if (!rc) rc = strings(env, vars, envp);
    hb_request req = {HB_API_VERSION, route, cfg[0], cfg[1], argv, envp, (unsigned)timeout};
    if (!rc) {
        uint16_t c = (cols > 0 && cols <= 1000) ? (uint16_t)cols : 80;
        uint16_t r = (rows > 0 && rows <= 1000) ? (uint16_t)rows : 24;
        rc = hb_start_pty(&req, c, r, &master_fd, &job);
    }
    for (int i = 0; i < HB_MAX_ARGS; i++) {
        free(cfg[i]);
        free(argv[i]);
        free(envp[i]);
    }
    if (!rc) {
        int slot = -1;
        pthread_mutex_lock(&lock);
        for (int i = 0; i < MAX_ACTIVE_JOBS; i++) {
            if (!active[i].job) {
                active[i].job = job;
                active[i].token = token;
                slot = i;
                break;
            }
        }
        pthread_mutex_unlock(&lock);
        if (slot < 0) {
            hb_cancel(job);
            hb_result tmp;
            (void)hb_wait(job, &tmp);
            (void)hb_close(job);
            if (master_fd >= 0) close(master_fd);
            master_fd = -1;
            rc = -EAGAIN;
        }
    }
    if (!(*env)->ExceptionCheck(env)) {
        jint out_vals[2] = {master_fd, rc};
        (*env)->SetIntArrayRegion(env, out_fd_and_err, 0, 2, out_vals);
    } else if (master_fd >= 0) {
        close(master_fd);
    }
    return rc;
}

JNIEXPORT jint JNICALL Java_dev_hyperbionic_lab_RuntimeService_resizePty(
    JNIEnv* env, jclass type, jint master_fd, jint cols, jint rows) {
    (void)env;
    (void)type;
    uint16_t c = (cols > 0 && cols <= 1000) ? (uint16_t)cols : 80;
    uint16_t r = (rows > 0 && rows <= 1000) ? (uint16_t)rows : 24;
    return hb_pty_resize(master_fd, c, r);
}

JNIEXPORT void JNICALL Java_dev_hyperbionic_lab_RuntimeService_cancelPty(
    JNIEnv* env, jclass type, jlong token) {
    Java_dev_hyperbionic_lab_RuntimeService_interrupt(env, type, token);
}

JNIEXPORT jint JNICALL Java_dev_hyperbionic_lab_RuntimeService_waitAndClosePty(
    JNIEnv* env, jclass type, jlong token, jintArray status) {
    (void)type;
    hb_job* job = NULL;
    pthread_mutex_lock(&lock);
    for (int i = 0; i < MAX_ACTIVE_JOBS; i++) {
        if (active[i].job && active[i].token == token) {
            job = active[i].job;
            break;
        }
    }
    pthread_mutex_unlock(&lock);
    if (!job) return -EINVAL;
    hb_result* r = calloc(1, sizeof(*r));
    if (!r) return -ENOMEM;
    r->exit_code = -1;
    int rc = hb_wait(job, r);
    // Unregister under mutex BEFORE closing/freeing so concurrent cancelPty can never UAF.
    unregister_job(job);
    int closed = hb_close(job);
    if (!rc) rc = closed;
    if (!(*env)->ExceptionCheck(env)) {
        jint fields[] = {r->exit_code, r->signal, r->cancelled, r->timed_out, r->cleanup_error};
        (*env)->SetIntArrayRegion(env, status, 0, 5, fields);
    }
    if (!rc) rc = r->error;
    free(r);
    return rc;
}

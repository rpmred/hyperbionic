#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hyperbionic.h"

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static hb_job* running;
static jlong running_id;

JNIEXPORT void JNICALL Java_dev_hyperbionic_lab_RuntimeService_interrupt(JNIEnv* env, jclass type,
                                                                         jlong token) {
    (void)env;
    (void)type;
    pthread_mutex_lock(&lock);
    if (running && running_id == token) hb_cancel(running);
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
            pthread_mutex_lock(&lock);
            running = job;
            running_id = token;
            pthread_mutex_unlock(&lock);
            if (cancel_ready) {
                while (!hb_poll(job, 20) && !hb_ready(job)) {
                }
                if (hb_ready(job)) hb_cancel(job);
            }
            rc = hb_wait(job, r);
            pthread_mutex_lock(&lock);
            running = NULL;
            pthread_mutex_unlock(&lock);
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

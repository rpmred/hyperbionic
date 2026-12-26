#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <sqlite3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "hb_features.h"

static void* reader(void* unused) {
    (void)unused;
    for (int k = 0; k < 128; k++) {
        char buf[4];
        int fd = open("fixture", O_RDONLY);
        if (fd < 0 || read(fd, buf, 4) != 4 || memcmp(buf, "test", 4) || close(fd)) return (void*)1;
    }
    return NULL;
}
static int database(int reopen) {
    sqlite3* db;
    sqlite3_stmt* stmt;
    if (sqlite3_open("direct.db", &db)) return 4;
    if (!reopen && sqlite3_exec(db,
                                "begin; create table if not exists t(n); delete from t;"
                                "insert into t values(40),(2); commit;",
                                NULL, NULL, NULL))
        return 5;
    if (sqlite3_prepare_v2(db, "select sum(n) from t", -1, &stmt, NULL) ||
        sqlite3_step(stmt) != SQLITE_ROW || sqlite3_column_int(stmt, 0) != 42)
        return 6;
    sqlite3_finalize(stmt);
    if (sqlite3_close(db)) return 7;
    puts("sqlite=42");
    return 0;
}
static void on_term(int sig) {
    (void)sig;
    while (wait(NULL) < 0 && errno == EINTR) {
    }
    _exit(143);
}
int main(int argc, char** argv) {
    if (argc < 2) return 1;
    if (!strcmp(argv[1], "plugin") && argc == 3) {
        void* h = dlopen(argv[2], RTLD_NOW | RTLD_LOCAL);
        if (!h) {
            fprintf(stderr, "%s", dlerror());
            return 2;
        }
        int (*answer)(void) = (int (*)(void))dlsym(h, "answer");
        if (!answer || answer() != 42 || dlclose(h)) return 3;
        puts("plugin=42");
    } else if (!strcmp(argv[1], "sqlite"))
        return database(0);
    else if (!strcmp(argv[1], "reopen"))
        return database(1);
    else if (!strcmp(argv[1], "read")) {
        int f = open("fixture", O_CREAT | O_TRUNC | O_WRONLY, 0600);
        if (f < 0 || write(f, "test", 4) != 4 || close(f)) return 8;
        pthread_t threads[8];
        for (int i = 0; i < 8; i++)
            if (pthread_create(&threads[i], NULL, reader, NULL)) return 9;
        for (int i = 0; i < 8; i++) {
            void* ret;
            if (pthread_join(threads[i], &ret) || ret) return 10;
        }
        puts("reads=1024");
    } else if (!strcmp(argv[1], "grandchild")) {
        pid_t child = fork();
        if (child < 0) return 11;
        if (!child)
            for (;;) pause();
        signal(SIGTERM, on_term);
        puts("ready");
        fflush(stdout);
        for (;;) pause();
    } else if (!strcmp(argv[1], "timeout")) {
        signal(SIGTERM, SIG_IGN);
        for (;;) pause();
    } else if (!strcmp(argv[1], "streams")) {
        char b[4096];
        memset(b, 'x', sizeof(b));
        for (int i = 0; i < 32; i++) {
            if (write(1, b, sizeof(b)) != sizeof(b) || write(2, b, sizeof(b)) != sizeof(b))
                return 12;
        }
    } else if (!strcmp(argv[1], "features")) {
        printf("page=%ld spawn=%d getrandom=%d shm_open=%d argp=%d\n", sysconf(_SC_PAGESIZE),
               HB_HAVE_POSIX_SPAWN, HB_HAVE_GETRANDOM, HB_HAVE_SHM_OPEN, HB_HAVE_ARGP);
    } else
        return 13;
    return 0;
}

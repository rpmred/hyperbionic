// Alternate build of the fixed Android probe for separating setup and in-process costs.
#define main original_main
#include "original.c"
#undef main
#include <time.h>

static int64_t nanos(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) _exit(80);
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static void launch(char *const cmd[], int expected) {
    pid_t pid = fork();
    if (pid < 0) _exit(81);
    if (!pid) {
        if (!cmd) _exit(expected);
        execv(cmd[0], cmd);
        _exit(126);
    }
    int w;
    if (waitpid(pid, &w, 0) != pid || !WIFEXITED(w) || WEXITSTATUS(w) != expected)
        _exit(82);
}

static int timing(char *self, const char *dir) {
    char *child[] = {self, "child", NULL};
    int64_t start = nanos();
    for (int i = 0; i < 8; i++) launch(NULL, 42);
    int64_t a = nanos();
    launch(child, 42);
    int64_t b = nanos();
    for (int i = 0; i < 8; i++) launch(child, 42);
    int64_t c = nanos();
    for (int i = 0; i < 8; i++) if (files(dir, 0)) return 83;
    int64_t d = nanos();
    printf("fork8=%lld exec1=%lld exec8=%lld walk8=%lld\n",
           (long long)(a-start), (long long)(b-a), (long long)(c-b), (long long)(d-c));
    return 0;
}

static void source(const char *path, const char *text) {
    FILE *f = fopen(path, "w");
    if (!f || fputs(text, f) < 0 || fclose(f)) _exit(84);
}

static int build_test(int reopen) {
    if (chdir("/work")) return 85;
    if (!reopen) {
        unlink("linked.c");
        unlink("base.c");
        source("base.c", "int base(void){return 20;}");
        if (link("base.c", "linked.c")) return 86;
    }
    struct stat s, t;
    if (lstat("base.c",&s) || lstat("linked.c",&t) || !S_ISREG(s.st_mode)
            || s.st_dev != t.st_dev || s.st_ino != t.st_ino || s.st_nlink != 2) return 87;
    if (reopen) {
        launch((char *[]){"/work/program", NULL}, 42);
        launch((char *[]){"/work/load", NULL}, 57);
        return 0;
    }
    source("driver.c", "int base(void); int main(void){return base()+21;}");
    char *cc = "/usr/bin/tcc";
    char *compile[] = {cc, "-c", "driver.c", "-o", "driver.o", NULL};
    char *link_cmd[] = {cc, "driver.o", "base.o", "-o", "program", NULL};
    char *run[] = {"/work/program", NULL};
    launch((char *[]){cc, "-c", "linked.c", "-o", "base.o", NULL}, 0);
    launch(compile, 0);
    launch(link_cmd, 0);
    launch(run, 41);
    source("driver.c", "int base(void); int main(void){return base()+22;}");
    launch(compile, 0);
    launch(link_cmd, 0);
    launch(run, 42);
    source("plugin.c", "int value(void){return 57;}");
    source("load.c", "void *dlopen(const char*,int); void *dlsym(void*,const char*);"
           "int main(void){void *h=dlopen(\"/work/plugin.so\",2); if(!h)return 91;"
           "int (*f)(void)=dlsym(h,\"value\"); return f?f():92;}");
    launch((char *[]){cc, "-shared", "plugin.c", "-o", "plugin.so", NULL}, 0);
    launch((char *[]){cc, "load.c", "-o", "load", NULL}, 0);
    launch((char *[]){"/work/load", NULL}, 57);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 3 && !strcmp(argv[1], "phases")) return timing(argv[0], argv[2]);
    if (argc == 3 && !strcmp(argv[1], "buildtest")) return build_test(0);
    if (argc == 3 && !strcmp(argv[1], "reopen")) return build_test(1);
    return original_main(argc, argv);
}

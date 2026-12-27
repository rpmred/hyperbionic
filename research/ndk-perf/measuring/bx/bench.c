// bench starts N PROGRAM [ARGS]: median time to start and finish a program. bench paths: time per call.
#define _GNU_SOURCE
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }
static int compare(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
int main(int argc, char **argv) {
    if (strcmp(argv[1], "starts") == 0) {
        int n = atoi(argv[2]); double *t = malloc(n * sizeof *t);
        for (int i = 0; i < n; ++i) {
            double start = now(); pid_t pid; int status;
            if (posix_spawn(&pid, argv[3], NULL, NULL, argv + 3, environ) != 0) return 1;
            waitpid(pid, &status, 0); if (status != 0) return 2;
            t[i] = now() - start;
        }
        qsort(t, n, sizeof *t, compare); printf("%.1f\n", t[n / 2]); return 0;
    }
    struct stat s; const char *paths[] = {"/usr/bin/true", ".", "/usr/share/none"};
    for (int p = 0; p < 3; ++p) {
        double best = 1e9;
        for (int r = 0; r < 9; ++r) { double start = now(); for (int i = 0; i < 20000; ++i) stat(paths[p], &s); double t = (now() - start) / 20; if (t < best) best = t; }
        printf("%.0f ", best);
    }
    puts(""); return 0;
}

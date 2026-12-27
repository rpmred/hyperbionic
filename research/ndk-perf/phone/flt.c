// flt <n> <cmd...>: page faults, user and system time per run, medians
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
int main(int c, char **v) { int n = atoi(v[1]); static double m[4][500]; posix_spawn_file_actions_t a; posix_spawn_file_actions_init(&a); posix_spawn_file_actions_addopen(&a, 1, "/dev/null", O_WRONLY, 0);
  for (int i = 0; i < n; i++) { pid_t p; int st; struct rusage r; if (posix_spawn(&p, v[2], &a, 0, v + 2, environ)) return 1; wait4(p, &st, 0, &r); if (st) return 2;
    m[0][i] = r.ru_minflt; m[1][i] = r.ru_majflt; m[2][i] = r.ru_utime.tv_sec * 1e6 + r.ru_utime.tv_usec; m[3][i] = r.ru_stime.tv_sec * 1e6 + r.ru_stime.tv_usec; }
  for (int k = 0; k < 4; k++) qsort(m[k], n, 8, cmp); printf("minor faults %.0f, major %.0f, user %.0f us, system %.0f us\n", m[0][n/2], m[1][n/2], m[2][n/2], m[3][n/2]); return 0; }

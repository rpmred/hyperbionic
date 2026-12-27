// ts N cmd...: medians in us of the gaps between the engine's timestamps (18-byte lines on its stderr)
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static unsigned long tick(void) { unsigned long t; __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(t)); return t; }
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
int main(int c, char **v) { int n = atoi(v[1]), np = 0; unsigned long hz; __asm__("mrs %0, cntfrq_el0" : "=r"(hz)); static double g[200][1000]; char seq[200];
  for (int r = 0; r < n; r++) { int p[2]; if (pipe(p)) return 1; posix_spawn_file_actions_t a; posix_spawn_file_actions_init(&a); posix_spawn_file_actions_adddup2(&a, p[1], 2); posix_spawn_file_actions_addclose(&a, p[0]);
    unsigned long t = tick(); pid_t k; if (posix_spawn(&k, v[2], &a, 0, v + 2, environ)) return 2; close(p[1]); int st; waitpid(k, &st, 0); unsigned long e = tick(); if (st && WEXITSTATUS(st) != 42) return 3;
    static char b[65536]; int m = 0, q; while ((q = read(p[0], b + m, sizeof b - m)) > 0) m += q; close(p[0]); posix_spawn_file_actions_destroy(&a); np = m / 18;
    for (int i = 0; i <= np; i++) { unsigned long x = i < np ? strtoul(b + i * 18 + 1, 0, 16) : e; if (i < np) seq[i] = b[i * 18]; g[i][r] = (x - t) * 1e6 / hz; t = x; } }
  double sum = 0; for (int i = 0; i <= np; i++) { qsort(g[i], n, 8, cmp); sum += g[i][n / 2]; printf("%c..%c %.0f  ", i ? seq[i - 1] : '<', i < np ? seq[i] : '>', g[i][n / 2]); } printf("| sum %.0f\n", sum); return 0; }

// zb <rounds> <name> <native...> --next <engine...> ...: takes turns; median, p95 in us, and both over the first one
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
int main(int c, char **v) {
  int rounds = atoi(v[1]), n = 0; char **cmd[8]; static double t[8][2000]; cmd[n++] = v + 3;
  for (int i = 3; i < c; ++i) if (!strcmp(v[i], "--next")) { v[i] = 0; cmd[n++] = v + i + 1; }
  posix_spawn_file_actions_t a; posix_spawn_file_actions_init(&a);
  posix_spawn_file_actions_addopen(&a, 1, "/dev/null", O_WRONLY, 0);
  for (int r = -2; r < rounds; ++r) for (int j = 0; j < n; ++j) {
    int i = (j + (r + 2)) % n, st; pid_t p; double s = now();
    if (posix_spawn(&p, cmd[i][0], &a, 0, cmd[i], environ)) { perror("spawn"); return 1; }
    waitpid(p, &st, 0); double e = now() - s; if (st) { printf("%s: command %d failed: %x\n", v[2], i, st); return 1; }
    if (r >= 0) t[i][r] = e;
  }
  int q = (rounds * 95 + 99) / 100 - 1; double m0 = 0, p0 = 0;
  for (int i = 0; i < n; ++i) { qsort(t[i], rounds, 8, cmp); double m = t[i][rounds / 2], p = t[i][q]; if (!i) m0 = m, p0 = p;
    printf("%-8s %d: median %8.0f (+%6.0f, %+6.1f%%)  p95 %8.0f (+%6.0f, %+6.1f%%)\n", v[2], i, m, m - m0, (m / m0 - 1) * 100, p, p - p0, (p / p0 - 1) * 100); }
  return 0;
}

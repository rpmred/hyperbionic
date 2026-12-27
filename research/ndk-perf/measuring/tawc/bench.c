// bench <rounds> <name> <command A...> -- <command B...> ...: runs commands in turn, prints the medians in ms.
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
int main(int c, char **v) {
  int rounds = atoi(v[1]), n = 0; char **cmd[8]; static double t[8][400];
  cmd[n++] = v + 3;
  for (int i = 3; i < c; ++i) if (!strcmp(v[i], "--next")) { v[i] = 0; cmd[n++] = v + i + 1; }
  posix_spawn_file_actions_t a; posix_spawn_file_actions_init(&a);
  posix_spawn_file_actions_addopen(&a, 1, "/dev/null", O_WRONLY, 0);
  if (!getenv("SHOW")) posix_spawn_file_actions_addopen(&a, 2, "/dev/null", O_WRONLY, 0);
  for (int r = -1; r < rounds; ++r) for (int k = 0; k < n; ++k) {
    int i = r & 1 ? n - 1 - k : k, st; pid_t p; double s = now();
    if (posix_spawn(&p, cmd[i][0], &a, 0, cmd[i], environ)) { perror("spawn"); return 1; }
    waitpid(p, &st, 0); double e = now() - s; if (st) { printf("%s: command %d failed: %x\n", v[2], i, st); return 1; }
    if (r >= 0) t[i][r] = e;
  }
  printf("%-22s", v[2]);
  for (int i = 0; i < n; ++i) { qsort(t[i], rounds, 8, cmp); printf(" %9.2f (%.2f-%.2f)", t[i][rounds / 2], t[i][rounds / 4], t[i][rounds * 3 / 4]); }
  puts(""); return 0;
}

#include "guest_runtime/warm_start.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include <limits.h>
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s (%s)\n", __LINE__, #x, strerror(errno)); return 1; } } while (0)
int main(int c, char **v) {
  (void)c; const char *env[] = {"X=1", NULL};
  const char *plain[] = {v[2], NULL}, *loader[] = {"/lib/ld-linux-aarch64.so.1", v[2], NULL};
  const char *const *commands[] = {plain, loader}; char text[PATH_MAX + 200], want[PATH_MAX + 200], cwd[PATH_MAX];
  for (int k = 0; k < 2; ++k) {
    CHECK(chdir("/") == 0); warm_program *w = warm_program_create(commands[k], env, v[1]); CHECK(w);
    const char *directories[] = {"/", "/usr/share", v[3]};
    for (int i = 0; i < 300; ++i) {
      CHECK(chdir(directories[i % 3]) == 0 && getcwd(cwd, sizeof cwd)); int p[2]; CHECK(pipe(p) == 0);
      const char *arguments[] = {"/a/name", "two words", "", NULL}, *variables[] = {"A=1", NULL}; int fds[3] = {0, p[1], 2}; pid_t pid;
      int s = warm_program_start(w, arguments, variables, fds, &pid); CHECK(s >= 0); close(p[1]); size_t n = 0; ssize_t g;
      while ((g = read(p[0], text + n, sizeof text - 1 - n)) > 0) n += (size_t)g; text[n] = 0; close(p[0]); int status = warm_program_wait(s);
      snprintf(want, sizeof want, "%s|name|/a/name|two words||A=1|\n", cwd); if (strcmp(text, want) || status != 3 << 8) { printf("FAIL %d: %x %s", i, status, text); return 1; }
    }
    CHECK(mkdir("/tmp/gone", 0700) == 0 && chdir("/tmp/gone") == 0 && rmdir("/tmp/gone") == 0); int fds[3] = {0, 1, 2}; const char *a[] = {"x", NULL};
    CHECK(warm_program_start(w, a, env, fds, NULL) == -1 && errno == ENOENT); warm_program_destroy(w);
  }
  puts("600 warm starts as expected"); return 0;
}

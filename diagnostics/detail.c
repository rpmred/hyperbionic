// Fixed workloads only. Run the exact same static binary on both routes.
#define _GNU_SOURCE
#include <dirent.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define CHECK(x)                                                               \
  do {                                                                         \
    if (!(x)) {                                                                \
      perror(#x);                                                              \
      _exit(80);                                                               \
    }                                                                          \
  } while (0)
typedef long long ns;
static ns now(void) {
  struct timespec t;
  CHECK(clock_gettime(CLOCK_BOOTTIME, &t) == 0);
  return (ns)t.tv_sec * 1000000000 + t.tv_nsec;
}
static void children(char *target) {
  for (int i = 0; i < 8; i++) {
    pid_t pid = fork();
    CHECK(pid >= 0);
    if (!pid) {
      if (target)
        execl(target, target, "child", (char *)0);
      _exit(target ? 81 : 42);
    }
    int status;
    CHECK(waitpid(pid, &status, 0) == pid && WIFEXITED(status) &&
          WEXITSTATUS(status) == 42);
  }
}
enum op { LIST, STAT, OPEN, READ, FDSTAT, PREAD, CWDSTAT, CWDOPEN, NOPS };
static void files(int op, int dir, int fd, char names[][16]) {
  if (op == LIST) {
    DIR *d = opendir(".");
    CHECK(d);
    int n = 0;
    struct dirent *e;
    while ((e = readdir(d)))
      if (e->d_name[0] != '.')
        n++;
    CHECK(closedir(d) == 0 && n == 256);
    return;
  }
  for (int i = 0; i < 256; i++) {
    char data[4];
    struct stat st;
    int base = (op == CWDSTAT || op == CWDOPEN) ? AT_FDCWD : dir;
    if (op == STAT || op == CWDSTAT) {
      CHECK(fstatat(base, names[i], &st, 0) == 0 && st.st_size == 4);
    } else if (op == FDSTAT) {
      CHECK(fstat(fd, &st) == 0 && st.st_size == 4);
    } else if (op == PREAD) {
      CHECK(pread(fd, data, 4, 0) == 4 && !memcmp(data, "abcd", 4));
    } else {
      int f = openat(base, names[i], O_RDONLY);
      CHECK(f >= 0);
      if (op == READ)
        CHECK(read(f, data, 4) == 4 && !memcmp(data, "abcd", 4));
      CHECK(close(f) == 0);
    }
  }
}

int main(int argc, char **argv) {
  ns start = now();
  CHECK(argc == 4);
  int order = atoi(argv[3]);
  ns times[NOPS];
  char names[256][16];
  for (int i = 0; i < 256; i++)
    snprintf(names[i], sizeof(names[i]), "%03d.txt", i);
  CHECK(chdir(argv[1]) == 0);
  int dir = open(".", O_DIRECTORY | O_RDONLY);
  int fd = openat(dir, names[0], O_RDONLY);
  CHECK(dir >= 0 && fd >= 0);
  for (int i = 0; i < NOPS; i++) {
    int op = (i + order) % NOPS;
    ns before = now();
    files(op, dir, fd, names);
    times[op] = now() - before;
  }
  CHECK(close(fd) == 0 && close(dir) == 0);
  ns child[2];
  for (int i = 0; i < 2; i++) {
    int op = (i + order) % 2;
    ns before = now();
    children(op ? argv[2] : NULL);
    child[op] = now() - before;
  }
  ns end = now();
  printf("%lld %lld", start, end);
  for (int i = 0; i < NOPS; i++)
    printf(" %lld", times[i]);
  printf(" %lld %lld\n", child[0], child[1]);
  return 0;
}

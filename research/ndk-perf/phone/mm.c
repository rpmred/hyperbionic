// does PR_SET_MM_MAP work unprivileged, what does it cost, and what does cmdline say after
#include <fcntl.h>
#include <linux/prctl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
static double us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }
extern char etext, edata, __executable_start; extern char **environ;
int main(int c, char **v) { unsigned size = 0; int r = prctl(PR_SET_MM, PR_SET_MM_MAP_SIZE, &size, 0, 0); printf("size: %d errno %d -> %u, ours %zu\n", r, errno, size, sizeof(struct prctl_mm_map));
  uint64_t brk = syscall(SYS_brk, 0); char **e = environ; while (*e) e++; char *end = e[-1] + strlen(e[-1]) + 1;
  struct prctl_mm_map m = { .start_code = (uintptr_t)&__executable_start, .end_code = (uintptr_t)&etext, .start_data = (uintptr_t)&etext, .end_data = (uintptr_t)&edata, .start_brk = brk, .brk = brk, .start_stack = (uintptr_t)v, .arg_start = (uintptr_t)v[2], .arg_end = (uintptr_t)v[c - 1] + strlen(v[c - 1]) + 1, .env_start = (uintptr_t)environ[0], .env_end = (uintptr_t)end, .exe_fd = -1 };
  double t = us(); r = prctl(PR_SET_MM, PR_SET_MM_MAP, &m, sizeof m, 0); t = us() - t; printf("map: %d errno %d, %.1f us, brk moved %ld\n", r, r ? errno : 0, t, (long)(syscall(SYS_brk, 0) - brk));
  char b[256]; int f = open("/proc/self/cmdline", O_RDONLY), n = read(f, b, 256); printf("cmdline %d:", n); for (int i = 0; i < n; i++) putchar(b[i] ? b[i] : '|'); puts(""); return 0; }

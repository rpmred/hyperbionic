// mix <seconds> <callers> <computers> <pause in µs>: how much callers (fstatat, the call that programs make most) and computing processes get done.
#define _GNU_SOURCE
#include <fcntl.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static void compute(double seconds, volatile long *count) {
  for (double end = now() + seconds; now() < end; ++*count) for (volatile int i = 0; i < 2000; ++i) {}
}
int main(int argc, char **argv) {
  if (argc < 5) { cpu_set_t m; sched_getaffinity(0, sizeof(m), &m); printf("%d cores\n", CPU_COUNT(&m)); return 0; }
  double seconds = atof(argv[1]); int callers = atoi(argv[2]), all = callers + atoi(argv[3]); double pause = atof(argv[4]) / 1e6;
  volatile long *counts = mmap(0, 65536, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
  for (int i = 0; i < all; ++i) if (fork() == 0) {
    volatile long *count = counts + i * 64;
    if (i >= callers) compute(seconds, count);
    else for (double end = now() + seconds; now() < end; ++*count) {
      struct stat s; fstatat(AT_FDCWD, "/usr/share/zoneinfo", &s, 0);
      volatile long unused = 0; if (pause > 0) compute(pause, &unused);
    }
    _exit(0);
  }
  while (wait(0) > 0) {}
  long calls = 0, computed = 0; for (int i = 0; i < all; ++i) *(i < callers ? &calls : &computed) += counts[i * 64];
  printf("%.0f %.0f\n", calls / seconds, computed / seconds);
}

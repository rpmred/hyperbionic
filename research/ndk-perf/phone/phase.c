// phase DIR ROUNDS [fd|rel|abs]: us for 256 files, per kind of call, first pass and later passes in one process
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }
int main(int c, char **v) { int d = open(v[1], O_RDONLY | O_DIRECTORY), n = atoi(v[2]); char name[300], b[8]; int m = v[3][0]; if (m == 'r' && chdir(v[1])) return 9; if (m != 'f') d = AT_FDCWD; struct stat st;
  for (int k = 0; k < n; k++) { double t[4] = {0}; for (int i = 0; i < 256; i++) { if (m == 'a') snprintf(name, 300, "%s/%03d.txt", v[1], i); else snprintf(name, 300, "%03d.txt", i); double a = now(); if (fstatat(d, name, &st, AT_SYMLINK_NOFOLLOW)) return 1; double e = now(); t[0] += e - a;
      int f = openat(d, name, O_RDONLY); if (f < 0) return 2; a = now(); t[1] += a - e; if (read(f, b, 8) < 1) return 3; e = now(); t[2] += e - a; close(f); a = now(); t[3] += a - e; }
    printf("%.0f %.0f %.0f %.0f ", t[0], t[1], t[2], t[3]); }
  puts(""); return 0; }

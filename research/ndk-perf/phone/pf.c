// pf FILE: us per page fault, 1 MB shared mapping, 128 pages touched in a scattered order, median of 31 fresh mappings
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
static void go(const char *what, int fd, int flags, int write, int sync, int populate) {
  double t[31], m[31]; for (int k = 0; k < 31; k++) { if (sync) fdatasync(fd); double s0 = now();
    volatile char *p = mmap(0, 1 << 20, PROT_READ | PROT_WRITE, flags, fd, 0); if (p == MAP_FAILED) { puts("mmap"); return; }
    if (populate) madvise((void *)p, 1 << 20, populate);
    double s = now(); m[k] = s - s0; for (int i = 0; i < 128; i++) { volatile char *q = p + (i * 97 % 256) * 4096 + 8; if (write) *q = k; else (void)*q; } t[k] = (now() - s) / 128; munmap((void *)p, 1 << 20); }
  qsort(t, 31, 8, cmp); qsort(m, 31, 8, cmp); printf("  %-42s %6.2f us a page, mapping %6.1f us\n", what, t[15], m[15]); }
int main(int c, char **v) { int f = open(v[1], O_RDWR | O_CREAT, 0600); char z[4096] = {1}; for (int i = 0; i < 256; i++) if (write(f, z, 4096) != 4096) return 1;
  int m = syscall(SYS_memfd_create, "x", 1); for (int i = 0; i < 256; i++) if (write(m, z, 4096) != 4096) return 1;
  go("file, read", f, MAP_SHARED, 0, 0, 0); go("file, write, pages dirty already", f, MAP_SHARED, 1, 0, 0); go("file, write, pages clean", f, MAP_SHARED, 1, 1, 0);
  go("file, write after populating for writing", f, MAP_SHARED, 1, 0, 23); go("file, write after populating for reading", f, MAP_SHARED, 1, 0, 22);
  go("memfd, read", m, MAP_SHARED, 0, 0, 0); go("memfd, write", m, MAP_SHARED, 1, 0, 0); go("memfd, write after populating for writing", m, MAP_SHARED, 1, 0, 23);
  go("private memory, write", -1, MAP_PRIVATE | MAP_ANONYMOUS, 1, 0, 0); unlink(v[1]); return 0; }

// micro DIR: ns per call, best of 15 batches; raw kernel calls and what libc does with a file
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e9 + t.tv_nsec; }
#define T(name, n, ...) do { double b = 1e18; for (int k = 0; k < 15; k++) { double s = now(); for (int i = 0; i < n; i++) { __VA_ARGS__; } double e = (now() - s) / n; if (e < b) b = e; } printf(" %s %.0f", name, b); } while (0)
int main(int c, char **v) {
  if (chdir(v[1])) return 1; struct stat st; char buf[64]; int d = open(".", O_RDONLY | O_DIRECTORY), f = open("000.txt", O_RDONLY); if (f < 0) f = open("0", O_RDONLY);
  T("getppid", 5000, syscall(SYS_getppid)); T("close(-1)", 5000, close(-1)); T("lseek", 5000, lseek(d, 0, SEEK_CUR)); T("read0", 5000, read(f, buf, 0));
  T("fstat", 3000, fstat(d, &st)); T("fstatat", 2000, fstatat(d, v[2], &st, AT_SYMLINK_NOFOLLOW));
  T("open+close", 2000, { int x = openat(d, v[2], O_RDONLY); if (x < 0) return 3; close(x); });
  puts(""); return 0; }

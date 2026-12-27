// inside DIR: the scored walk, timed from inside: us from main to opendir done, listing, stats, opens, reads, closes, the rest of the loop, closedir
#include <dirent.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
static inline uint64_t T(void) { uint64_t t; __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(t)); return t; }
int main(int c, char **v) { uint64_t hz, s = T(), a = s, b, t[8] = {0}; __asm__("mrs %0, cntfrq_el0" : "=r"(hz)); int n = 0;
#define P(i) (b = T(), t[i] += b - a, a = b)
  DIR *d = opendir(v[1]); if (!d) return 1; P(0);
  for (struct dirent *e; (e = readdir(d)); P(6)) { P(1); if (e->d_name[0] == '.') continue; struct stat st; if (fstatat(dirfd(d), e->d_name, &st, 0) || st.st_size != 4) return 2; P(2);
    char x[4]; int f = openat(dirfd(d), e->d_name, O_RDONLY); if (f < 0) return 3; P(3); if (read(f, x, 4) != 4) return 4; P(4); if (close(f)) return 5; P(5); n++; }
  P(1); closedir(d); P(7); for (int i = 0; i < 8; i++) printf("%.0f ", t[i] * 1e6 / hz); printf("%.0f\n", (a - s) * 1e6 / hz); return n != 256; }

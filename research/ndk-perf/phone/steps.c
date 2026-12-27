// steps N FILTER PROGRAM: exec itself N times, installing a filter of FILTER instructions first, then PROGRAM
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
extern char **environ;
int main(int c, char **v) { int n = atoi(v[1]), f = atoi(v[2]);
  if (f) { static struct sock_filter p[512]; int i = 0; p[i++] = (struct sock_filter){0x20, 0, 0, f & 1 ? 8 : 0}; for (; i < f - 1; i++) p[i] = (struct sock_filter){0x15, 0, 0, 1000 + i}; p[i++] = (struct sock_filter){6, 0, 0, SECCOMP_RET_ALLOW};
    struct sock_fprog g = {i, p}; prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0); if (syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER, 0, &g)) return 1; }
  if (n) { char b[8]; snprintf(b, 8, "%d", n - 1); execve(v[0], (char *[]){v[0], b, "0", v[3], 0}, environ); }
  execve(v[3], v + 3, environ); return 9; }

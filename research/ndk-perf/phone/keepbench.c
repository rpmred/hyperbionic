// keepbench N ENGINE ROOT WORKDIR native-argv... -- guest-argv...: a program natively, by the engine, and by a kept engine, taking turns; us from the request to the end of the wait
#define _GNU_SOURCE
#include <fcntl.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;
static double us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e6 + t.tv_nsec / 1e3; }
static int cmp(const void *a, const void *b) { double x = *(double *)a, y = *(double *)b; return (x > y) - (x < y); }
static pid_t spawn(char **v, int sock) { posix_spawnattr_t a; posix_spawnattr_init(&a); posix_spawnattr_setflags(&a, POSIX_SPAWN_USEVFORK | POSIX_SPAWN_SETPGROUP); posix_spawnattr_setpgroup(&a, 0);
  posix_spawn_file_actions_t f; posix_spawn_file_actions_init(&f); if (sock >= 0) posix_spawn_file_actions_adddup2(&f, sock, 9); pid_t p; int e = posix_spawn(&p, v[0], &f, &a, v, environ); posix_spawn_file_actions_destroy(&f); posix_spawnattr_destroy(&a); return e ? -e : p; }
static int ask(int s, char **v, int null) { static char m[65536]; uint32_t q[2] = {0, 0}; size_t n = 8; for (; v[q[0]]; q[0]++) n = stpcpy(m + n, v[q[0]]) + 1 - m; for (; environ[q[1]]; q[1]++) n = stpcpy(m + n, environ[q[1]]) + 1 - m; memcpy(m, q, 8);
  struct iovec i = {m, n}; union { struct cmsghdr h; char r[CMSG_SPACE(12)]; } c; struct msghdr h = {.msg_iov = &i, .msg_iovlen = 1, .msg_control = &c, .msg_controllen = CMSG_SPACE(12)}; c.h.cmsg_level = SOL_SOCKET; c.h.cmsg_type = SCM_RIGHTS; c.h.cmsg_len = CMSG_LEN(12); int f[3] = {null, null, null}; memcpy(CMSG_DATA(&c.h), f, 12);
  if (sendmsg(s, &h, 0) < 0) return -1; int32_t a; return recv(s, &a, 4, 0) == 4 ? a : -2; }
int main(int c, char **v) { int n = atoi(v[1]); char *engine = v[2], *root = v[3]; static double t[3][2000]; char **nat = v + 5, **g = nat; while (strcmp(*g, "--")) g++; *g++ = 0;
  if (chdir(root)) return 1; char *kept = getenv("KEPT") ? getenv("KEPT") : engine; char *e[64] = {engine, "-r", root, "-b", "/dev:/dev", "-b", "/proc:/proc", "--"}, *k[] = {kept, "-k", "9", "-r", root, "-b", "/dev:/dev", "-b", "/proc:/proc", 0}; for (int i = 0; g[i]; i++) e[8 + i] = g[i];
  int out = dup(1), null = open("/dev/null", O_RDWR), s[2]; for (int i = 0; i < 3; i++) if (i != 2) dup2(null, i); if (socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, s)) return 1; pid_t keep = spawn(k, s[1]); close(s[1]); if (keep < 0) return 2;
  for (int i = -3; i < n; i++) for (int j = 0; j < 3; j++) { int w = (i + 3 + j) % 3, st; double b = us(); pid_t p = w == 0 ? spawn(nat, -1) : w == 1 ? spawn(e, -1) : ask(s[0], g, null); if (p <= 0) { dprintf(out, "start %d: %d\n", w, p); return 3; }
      if (waitpid(p, &st, 0) != p) { dprintf(out, "wait %d\n", w); return 4; } if (i >= 0) t[w][i] = us() - b; if (!WIFEXITED(st) || (WEXITSTATUS(st) && WEXITSTATUS(st) != 42)) { dprintf(out, "status %d: %x\n", w, st); return 5; } }
  close(s[0]); int st; waitpid(keep, &st, 0); const char *nm[] = {"native", "engine", "kept"}; double m0 = 0, p0 = 0; for (int w = 0; w < 3; w++) { qsort(t[w], n, 8, cmp); double m = t[w][n / 2], p = t[w][n * 95 / 100]; if (!w) m0 = m, p0 = p; dprintf(out, "  %-7s median %6.0f (%+6.0f, %+6.1f%%)  p95 %6.0f (%+6.0f, %+6.1f%%)\n", nm[w], m, m - m0, 100 * (m / m0 - 1), p, p - p0, 100 * (p / p0 - 1)); }
  dprintf(out, "  keeper's status %x\n", st); return 0; }

// count <program...>: ptrace it and its children; per system call number how often, and signals by number
#include <elf.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/uio.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <unistd.h>
#include <asm/ptrace.h>
static int calls[1024], trapped[1024], sig[65], in[1 << 22 >> 3];
int main(int c, char **v) {
  pid_t p = fork(); int st;
  if (!p) { ptrace(PTRACE_TRACEME, 0, 0, 0); raise(SIGSTOP); execv(v[1], v + 1); _exit(127); }
  waitpid(p, &st, 0); ptrace(PTRACE_SETOPTIONS, p, 0, PTRACE_O_TRACESYSGOOD | PTRACE_O_TRACEFORK | PTRACE_O_TRACEVFORK | PTRACE_O_TRACECLONE | PTRACE_O_TRACEEXEC);
  ptrace(PTRACE_SYSCALL, p, 0, 0); int left = 1;
  while (left) { pid_t t = waitpid(-1, &st, __WALL); if (t < 0) break; long pass = 0;
    if (WIFEXITED(st) || WIFSIGNALED(st)) { if (t == p) left = 0; continue; }
    int s = WSTOPSIG(st);
    if (s == (SIGTRAP | 0x80)) { struct user_pt_regs r; struct iovec i = {&r, sizeof r};
      struct { __u8 op, pad[3]; __u32 arch; __u64 ip, sp, nr, a[6]; __u64 x[4]; } info;
      if (ptrace(0x420e, t, sizeof info, &info) > 0 && info.op == 1 && info.nr < 1024) calls[info.nr]++; (void)i;
    } else if (st >> 16) { } else if (s == SIGSTOP) { } else { if (s < 65) sig[s]++; pass = s;
      if (s == SIGSYS) { siginfo_t si; ptrace(PTRACE_GETSIGINFO, t, 0, &si); if (si.si_syscall < 1024) trapped[si.si_syscall]++; } }
    ptrace(PTRACE_SYSCALL, t, 0, pass); }
  int n = 0, tr = 0; for (int i = 0; i < 1024; i++) n += calls[i], tr += trapped[i];
  fprintf(stderr, "%d calls, %d traps |", n, tr); for (int k = 0; k < 12; k++) { int b = 0; for (int i = 1; i < 1024; i++) if (calls[i] > calls[b]) b = i; if (!calls[b]) break; fprintf(stderr, " %d:%d", b, calls[b]); calls[b] = 0; }
  fprintf(stderr, " | trapped"); for (int i = 0; i < 1024; i++) if (trapped[i]) fprintf(stderr, " %d:%d", i, trapped[i]); fprintf(stderr, "\n"); return 0; }

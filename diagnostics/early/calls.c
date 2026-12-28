// Linux ARM64. Count syscall entries and delivered SIGSYS for our own
// workload, including its threads and descendants. Never time a traced run.
#define _GNU_SOURCE
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ptrace.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
#include <linux/ptrace.h>
#include <fcntl.h>

static void fail(const char *what) {
    perror(what);
    exit(125);
}

static long trace(int op, pid_t pid, long arg, long data) {
    long result = ptrace(op, pid, arg, data);
    if (result < 0 && errno != ESRCH) fail("ptrace");
    return result;
}

static unsigned long count[512], traps[512], routes[3][512];
static int marked;

static void print_counts(const unsigned long *values) {
    int first = 1;
    putchar('{');
    for (int i = 0; i < 512; i++) {
        if (!values[i]) continue;
        printf("%s\"%d\":%lu", first ? "" : ",", i, values[i]);
        first = 0;
    }
    putchar('}');
}

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    pid_t root = fork();
    if (root < 0) fail("fork");
    if (!root) {
        trace(PTRACE_TRACEME, 0, 0, 0);
        raise(SIGSTOP);
        execvp(argv[1], argv + 1);
        fail("exec");
    }
    int status, result = 125;
    if (waitpid(root,&status,0) != root || !WIFSTOPPED(status)) fail("wait");
    trace(PTRACE_SETOPTIONS, root, 0, PTRACE_O_TRACESYSGOOD|PTRACE_O_EXITKILL|
          PTRACE_O_TRACEFORK|PTRACE_O_TRACECLONE|PTRACE_O_TRACEVFORK|PTRACE_O_TRACEEXEC);
    trace(PTRACE_SYSCALL,root,0,0);
    long tasks = 1, empty_flag = 0;
    for (;;) {
        pid_t pid = waitpid(-1, &status, __WALL);
        if (pid < 0) {
            if (errno == EINTR) continue;
            if (errno == ECHILD) break;
            fail("waitpid");
        }
        if (!WIFSTOPPED(status)) {
            if (pid == root && WIFEXITED(status)) result = WEXITSTATUS(status);
            continue;
        }
        int sig = WSTOPSIG(status);
        unsigned event = (unsigned)status >> 16;
        if (event) {
            if (event == PTRACE_EVENT_CLONE || event == PTRACE_EVENT_FORK ||
                event == PTRACE_EVENT_VFORK) tasks++;
            sig = 0;
        } else if (sig == (SIGTRAP|128)) {
            struct ptrace_syscall_info sc = {0};
            if (trace(PTRACE_GET_SYSCALL_INFO,pid,sizeof(sc),(long)&sc) > 0 &&
                sc.op == PTRACE_SYSCALL_INFO_ENTRY && sc.entry.nr < 512) {
                if (sc.entry.nr == SYS_getpid && sc.entry.args[0] == 0x484250415448UL &&
                    sc.entry.args[1] < 512 && sc.entry.args[2] < 3) {
                    marked = 1;
                    routes[sc.entry.args[2]][sc.entry.args[1]]++;
                } else {
                    count[sc.entry.nr]++;
                }
                if (sc.entry.nr == SYS_statx && (sc.entry.args[2] & AT_EMPTY_PATH))
                    empty_flag++;
            }
            sig = 0;
        } else if (sig == SIGSYS) {
            siginfo_t si = {0};
            if (trace(PTRACE_GETSIGINFO,pid,0,(long)&si) == 0 &&
                (unsigned)si.si_syscall < 512) traps[si.si_syscall]++;
        } else if (sig == SIGSTOP) {
            sig = 0; // initial stops of the auto-attached tasks
        }
        trace(PTRACE_SYSCALL,pid,0,sig);
    }
    printf("{\"exit\":%d,\"tasks\":%ld,\"statx_empty_flag\":%ld,\"entries\":",result,tasks,empty_flag);
    print_counts(count);
    printf(",\"sigsys\":");
    print_counts(traps);
    if (marked) {
        printf(",\"quick\":"); print_counts(routes[0]);
        printf(",\"handler\":"); print_counts(routes[1]);
        printf(",\"trapFallback\":"); print_counts(routes[2]);
    }
    puts("}");
    return result;
}

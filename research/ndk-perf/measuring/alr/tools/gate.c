/* Installs a filter that traps what Android's app filter traps, then runs a program. */
#define _GNU_SOURCE
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stddef.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
#include "blocked.h"
int main(int c,char**v){ (void)c; static struct sock_filter f[600]; int n=0;
 f[n++]=(struct sock_filter)BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr));
 for(size_t i=0;i<sizeof blocked/4;i++){f[n++]=(struct sock_filter)BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,blocked[i],0,1);f[n++]=(struct sock_filter)BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_TRAP);}
 f[n++]=(struct sock_filter)BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW);
 struct sock_fprog p={n,f}; if(prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)||syscall(SYS_seccomp,SECCOMP_SET_MODE_FILTER,0,&p)){perror("filter");return 1;}
 execv(v[1],v+1); perror(v[1]); return 1;}

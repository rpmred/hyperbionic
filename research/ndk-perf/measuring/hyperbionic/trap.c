// What one trapped call costs: kernel call alone, trap round trip alone, and the calls a handler makes.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>
static double now(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return t.tv_sec*1e9+t.tv_nsec; }
static void on(int s, siginfo_t*i, void*u){ (void)s;(void)i; ((ucontext_t*)u)->uc_mcontext.regs[0]=7; }
static int cmp(const void*a,const void*b){ double x=*(double*)a,y=*(double*)b; return x<y?-1:x>y; }
#define T(name, ...) do{ double r[41]; for(int k=0;k<41;k++){ double a=now(); for(int i=0;i<500;i++){ __VA_ARGS__; } r[k]=(now()-a)/500; } qsort(r,41,8,cmp); printf("%-44s %7.0f ns (%.0f-%.0f)\n",name,r[20],r[2],r[38]); }while(0)
int main(int c,char**v){
  char buf[4096]; struct stat st; struct { char b[256]; } sx; int fd=open("/data/local/tmp/gr-tawc/root",O_PATH|O_DIRECTORY); setvbuf(stdout,0,_IOLBF,0); int f=open("/system/lib64/libc++.so",O_RDONLY);
  char src[416]={1}; struct iovec l={buf,416},r={src,416}; pid_t me=getpid(); uint64_t set=~0ull,old;
  T("getppid", syscall(SYS_getppid));
  T("fstat", syscall(SYS_fstat,f,&st));
  T("fstatat, 4 folders deep", syscall(SYS_newfstatat,fd,"usr/lib/python3.13/json/decoder.py",&st,0));
  T("readlinkat of a folder, 1 deep", syscall(SYS_readlinkat,fd,"usr",buf,4096));
  T("readlinkat of a folder, 4 deep", syscall(SYS_readlinkat,fd,"usr/lib/python3.13/json",buf,4096));
  T("statx of a folder, 4 deep", syscall(SYS_statx,fd,"usr/lib/python3.13/json",0,0x901,&sx));
  T("process_vm_readv, 416 bytes", syscall(SYS_process_vm_readv,me,&l,1,&r,1,0));
  T("rt_sigprocmask pair", (syscall(SYS_rt_sigprocmask,SIG_SETMASK,&set,&old,8),syscall(SYS_rt_sigprocmask,SIG_SETMASK,&old,0,8)));
  T("readlink /proc/self/fd/N", syscall(SYS_readlinkat,AT_FDCWD,"/proc/self/fd/3",buf,4096));
  T("openat + close", close(syscall(SYS_openat,fd,"usr/lib/python3.13/json/decoder.py",O_RDONLY|O_CLOEXEC)));
  stack_t ss={.ss_sp=malloc(65536),.ss_size=65536}; if(c>1) sigaltstack(&ss,0);
  struct sigaction sa={.sa_sigaction=on,.sa_flags=SA_SIGINFO|SA_ONSTACK}; sigfillset(&sa.sa_mask); sigaction(SIGSYS,&sa,0);
  struct sock_filter p[]={ BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr)), BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,SYS_getsid,0,1), BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_TRAP|1), BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW)};
  struct sock_fprog g={4,p}; prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0); if(prctl(PR_SET_SECCOMP,2,&g)) perror("seccomp");
  if(syscall(SYS_getsid,0)!=7) puts("not trapped");
  T("getppid with the filter", syscall(SYS_getppid));
  T("trapped call, empty handler", syscall(SYS_getsid,0));
  // Replacing the instruction of one call site: private copy of its page.
  size_t n=4096; char*m=mmap(0,n*41,PROT_READ|PROT_EXEC,MAP_PRIVATE,f,0); if(m!=MAP_FAILED){ double x[41]; for(int k=0;k<41;k++){ char*q=m+k*n; volatile char z=q[0]; (void)z; double a=now(); char t[4096]; memcpy(t,q,n); void*w=mmap(q,n,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED,-1,0); if(w!=q)break; memcpy(q,t,n); if(mprotect(q,n,PROT_READ|PROT_EXEC)){ printf("mprotect exec: %s\n",strerror(errno)); break;} __builtin___clear_cache(q,q+n); x[k]=now()-a; } qsort(x,41,8,cmp); printf("%-44s %7.0f ns (%.0f-%.0f)\n","replace one code page",x[20],x[2],x[38]); }
}

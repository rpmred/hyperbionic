/* vs N prog args...: starts prog N times with vfork+exec, prints microseconds per start */
#define _GNU_SOURCE
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
extern char **environ;
int main(int c,char**v){(void)c;int n=atoi(v[1]);struct timespec a,b;clock_gettime(CLOCK_MONOTONIC,&a);for(int i=0;i<n;i++){pid_t p;int s;if(posix_spawn(&p,v[2],0,0,v+2,environ))return 1;waitpid(p,&s,0);if(s)return 2;}clock_gettime(CLOCK_MONOTONIC,&b);printf("%.1f\n",((b.tv_sec-a.tv_sec)*1e9+b.tv_nsec-a.tv_nsec)/1e3/n);return 0;}

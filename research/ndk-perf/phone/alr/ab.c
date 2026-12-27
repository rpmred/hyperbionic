/* ab ROUNDS SETUP_A CMD_A SETUP_B CMD_B...: alternates, each through sh -c; prints median [min-max] in ms */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static double now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec*1e3+t.tv_nsec/1e6;}
static int cmp(const void*a,const void*b){double x=*(double*)a,y=*(double*)b;return (x>y)-(x<y);}
static int run(const char*c){pid_t p=fork();if(!p){int n=open("/dev/null",O_RDWR);dup2(n,0);dup2(n,1);dup2(n,2);execl("/system/bin/sh","sh","-c",c,(char*)0);_exit(127);}int s;waitpid(p,&s,0);return s;}
int main(int c,char**v){int r=atoi(v[1]),k=(c-2)/2;static double t[8][200];
 for(int i=-1;i<r;i++)for(int j=0;j<k;j++){int q=(i&1)?k-1-j:j;if(run(v[2+q*2]))printf("setup failed\n");double a=now();int s=run(v[3+q*2]);double b=now()-a;if(s)printf("status %x: %s\n",s,v[3+q*2]);if(i>=0)t[q][i]=b;}
 for(int j=0;j<k;j++){qsort(t[j],r,8,cmp);printf(" %8.1f [%.1f-%.1f]",t[j][r/2],t[j][0],t[j][r-1]);}printf("  %.3f\n",t[k-1][r/2]/t[0][r/2]);}

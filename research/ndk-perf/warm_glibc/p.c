#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <unistd.h>
extern char **environ;
int main(int c, char **v) { char d[4096]; printf("%s|%s|", getcwd(d, sizeof d), program_invocation_short_name); for (int i = 0; i < c; ++i) printf("%s|", v[i]); for (char **e = environ; *e; ++e) printf("%s|", *e); puts(""); return c; }

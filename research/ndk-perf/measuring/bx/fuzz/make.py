"""Cuts the path functions out of both versions so they can be compared on this Mac."""
import re, sys
def cut(path, tag):
    s = open(path).read()
    a = s.index("static const char *inotify_sysctl_value"); b = s.index("static int shm_guest_path")
    first = s[a:b]
    c = s.find("/* The redirected directories");
    if c < 0: c = s.index("/* Redirect Linux FHS paths into")
    second = s[c:s.index("static const char *redirect_symlink_target")]
    body = first + second
    body = body.replace("bionicx_redirect_path", "redirect_" + tag)
    for name in ("inotify_sysctl_value","redirect_inotify_sysctl","redirect_etc_shells","redirect_proc_stat","is_dev_shm_dir","apply_dev_shm_mode","redirect_dev_shm","may_redirect"):
        body = re.sub(r"\b%s\b" % name, name + "_" + tag, body)
    return body
print('''#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
static const char *ROOT, *TMP;
static const char *bionicx_captured_rootfs(void) { return ROOT; }
static const char *bionicx_captured_tmpdir(void) { return TMP; }
static const char *bionicx_getenv(const char *n) { (void)n; return NULL; }
''')
print(cut(sys.argv[1], "old")); print(cut(sys.argv[2], "new"))
print(r'''
static unsigned long checked, redirected, failed_both;
static void compare(const char *p) {
    static char a[PATH_MAX], b[PATH_MAX];
    errno = 0; const char *x = redirect_old(p, a); int ex = x ? 0 : errno;
    errno = 0; const char *y = redirect_new(p, b); int ey = y ? 0 : errno;
    int same = ex == ey && (x == NULL) == (y == NULL) && (x == p) == (y == p) && (x == NULL || strcmp(x, y) == 0);
    if (!same) { printf("DIFFERENT for %.80s: %.80s | %.80s\n", p, x ? x : "NULL", y ? y : "NULL"); exit(1); }
    ++checked; if (x == NULL) ++failed_both; else if (x != p) ++redirected;
}
int main(int argc, char **argv) {
    (void)argc;
    const char *words[] = {"usr","etc","tmp","run","var","opt","bin","sbin","dev","proc","shm","sys","fs","inotify","stat","shells","max_user_watches","max_user_instances","max_queued_events","us","usrx","home","data","lib","","..",".","a","resolv.conf","binx","s","sbi","t"};
    int n = sizeof words / sizeof *words;
    const char *settings[][2] = {{argv[1], argv[2]}, {NULL, argv[2]}, {argv[1], NULL}, {NULL, NULL}, {"relative", "relative"}};
    for (int s = 0; s < 5; ++s) {
        ROOT = settings[s][0]; TMP = settings[s][1];
        srandom(7);
        compare(""); compare("/");
        for (int i = 0; i < n; ++i) for (int j = 0; j < n; ++j) { char p[200];
            snprintf(p, 200, "/%s", words[i]); compare(p); snprintf(p, 200, "%s/%s", words[i], words[j]); compare(p);
            snprintf(p, 200, "/%s/%s", words[i], words[j]); compare(p); snprintf(p, 200, "//%s/%s", words[i], words[j]); compare(p); }
        for (int i = 0; i < 200000; ++i) { char p[400]; int k = 0, d = 1 + random() % 6; p[0] = 0;
            for (int j = 0; j < d; ++j) k += snprintf(p + k, sizeof p - k, "%s%s", j || random() % 8 ? "/" : "", words[random() % n]);
            if (random() % 5 == 0) snprintf(p + k, sizeof p - k, "/"); compare(p); }
        const char *heads[] = {"/usr/", "/tmp/", "/run/", "/etc/", "/dev/shm/", "/home/"};
        for (int h = 0; h < 6; ++h) for (int len = PATH_MAX - 200; len < PATH_MAX + 5; ++len) { static char p[PATH_MAX + 50];
            memset(p, 'x', len); memcpy(p, heads[h], strlen(heads[h])); p[len] = 0; compare(p); }
    }
    printf("%lu paths, %lu redirected, %lu refused as too long, all the same\n", checked, redirected, failed_both); return 0;
}''')

#include <dlfcn.h>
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

static const char *inotify_sysctl_value_old(const char *name) {
    if (strcmp(name, "max_user_watches") == 0) return "65536\n";
    if (strcmp(name, "max_user_instances") == 0) return "128\n";
    if (strcmp(name, "max_queued_events") == 0) return "16384\n";
    return NULL;
}

/* Android has no /proc/sys/fs/inotify sysctls. Chromium FilePathWatcher reads
 * max_user_watches and otherwise disables the explorer/git file watcher. */
static const char *redirect_inotify_sysctl_old(const char *path,
                                           char buffer[PATH_MAX]) {
    if (path == NULL || strncmp(path, "/proc/sys/fs/inotify/", 21) != 0)
        return NULL;
    const char *name = path + 21;
    const char *value = inotify_sysctl_value_old(name);
    if (value == NULL || strchr(name, '/') != NULL) return NULL;
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (tmp == NULL || tmp[0] != '/') return path;
    char directory[PATH_MAX];
    if (snprintf(directory, PATH_MAX, "%s/inotify-sysctl", tmp) >= PATH_MAX ||
            snprintf(buffer, PATH_MAX, "%s/%s", directory, name) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_mkdir)(const char *, mode_t);
    static int (*real_open)(const char *, int, ...);
    static int (*real_stat)(const char *, struct stat *);
    if (real_mkdir == NULL) real_mkdir = dlsym(RTLD_NEXT, "mkdir");
    if (real_open == NULL) real_open = dlsym(RTLD_NEXT, "open");
    if (real_stat == NULL) real_stat = dlsym(RTLD_NEXT, "stat");
    struct stat info;
    if (real_stat(buffer, &info) == 0) return buffer;
    if (real_mkdir(directory, 0700) != 0 && errno != EEXIST) return path;
    int fd = real_open(buffer, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return errno == EEXIST ? buffer : path;
    size_t length = strlen(value);
    ssize_t wrote = write(fd, value, length);
    close(fd);
    if (wrote != (ssize_t)length) return path;
    return buffer;
}

/* VS Code reads /etc/shells then fs.watch()s dirname. Android /bin is
 * /system/bin (mode o+x only), so watch("/bin") returns EACCES. Point
 * login shells at the real rootfs paths instead. */
static const char *redirect_etc_shells_old(const char *path, char buffer[PATH_MAX]) {
    static const char *const shells[] = {
        "/bin/sh", "/usr/bin/sh", "/bin/bash", "/usr/bin/bash",
        "/bin/rbash", "/usr/bin/rbash", "/usr/bin/dash"
    };
    if (path == NULL || strcmp(path, "/etc/shells") != 0) return NULL;
    const char *root = bionicx_captured_rootfs();
    if (root == NULL) root = bionicx_getenv("BIONICX_ROOTFS");
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (root == NULL || root[0] != '/' || tmp == NULL || tmp[0] != '/')
        return NULL;
    if (snprintf(buffer, PATH_MAX, "%s/etc-shells", tmp) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_open)(const char *, int, ...);
    static int (*real_stat)(const char *, struct stat *);
    if (real_open == NULL) real_open = dlsym(RTLD_NEXT, "open");
    if (real_stat == NULL) real_stat = dlsym(RTLD_NEXT, "stat");
    struct stat info;
    if (real_stat(buffer, &info) == 0) return buffer;
    int fd = real_open(buffer, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return errno == EEXIST ? buffer : NULL;
    int ok = 1;
    for (size_t i = 0; i < sizeof(shells) / sizeof(shells[0]); ++i) {
        char line[PATH_MAX];
        int n = snprintf(line, sizeof(line), "%s%s\n", root, shells[i]);
        if (n < 0 || n >= (int)sizeof(line) ||
                write(fd, line, (size_t)n) != n) {
            ok = 0;
            break;
        }
    }
    close(fd);
    return ok ? buffer : NULL;
}

/* Android app UIDs cannot read /proc/stat. VS Code's cpuUsage.sh (and
 * `code --status`) then dies with division by zero. Rewrite a growing idle
 * counter so two samples in one script have a non-zero total delta. */
static const char *redirect_proc_stat_old(const char *path, char buffer[PATH_MAX]) {
    if (path == NULL || strcmp(path, "/proc/stat") != 0) return NULL;
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (tmp == NULL || tmp[0] != '/') return path;
    if (snprintf(buffer, PATH_MAX, "%s/proc-stat", tmp) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_open)(const char *, int, ...);
    if (real_open == NULL) real_open = dlsym(RTLD_NEXT, "open");
    int fd = real_open(buffer, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) return path;
    static unsigned long ticks;
    unsigned long idle = 1000000UL + (unsigned long)time(NULL) + ++ticks * 10UL;
    char text[256];
    int length = snprintf(text, sizeof(text),
            "cpu  0 0 0 %lu 0 0 0 0 0 0\n"
            "cpu0 0 0 0 %lu 0 0 0 0 0 0\n"
            "intr 0\nctxt 0\nbtime 0\nprocesses 1\n"
            "procs_running 1\nprocs_blocked 0\nsoftirq 0\n",
            idle, idle);
    ssize_t wrote = length > 0 ? write(fd, text, (size_t)length) : -1;
    close(fd);
    if (wrote != (ssize_t)length) return path;
    return buffer;
}

/* Android has no /dev/shm. Feishu libmonitor uses Boost.Interprocess there
 * (sticky-bit check + shm files). glibc shm_open also targets /dev/shm via
 * an internal open that bypasses LD_PRELOAD. */
static int is_dev_shm_dir_old(const char *path) {
    return path != NULL && (strcmp(path, "/dev/shm") == 0 ||
            strcmp(path, "/dev/shm/") == 0);
}

static void apply_dev_shm_mode_old(const char *path, mode_t *mode) {
    if (!is_dev_shm_dir_old(path) || mode == NULL) return;
    *mode |= S_ISVTX | 0777;
}

static const char *redirect_dev_shm_old(const char *path, char buffer[PATH_MAX]) {
    if (path == NULL || (strcmp(path, "/dev/shm") != 0 &&
            strncmp(path, "/dev/shm/", 9) != 0))
        return NULL;
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (tmp == NULL || tmp[0] != '/') return path;
    char directory[PATH_MAX];
    if (snprintf(directory, PATH_MAX, "%s/dev-shm", tmp) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_mkdir)(const char *, mode_t);
    static int (*real_chmod)(const char *, mode_t);
    if (real_mkdir == NULL) real_mkdir = dlsym(RTLD_NEXT, "mkdir");
    if (real_chmod == NULL) real_chmod = dlsym(RTLD_NEXT, "chmod");
    if (real_mkdir(directory, 01777) != 0 && errno != EEXIST) return path;
    (void)real_chmod(directory, 01777);
    if (snprintf(buffer, PATH_MAX, "%s%s", directory, path + 8) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    return buffer;
}

/* Redirect Linux FHS paths into app-private Android directories. */
const char *redirect_old(const char *path, char buffer[PATH_MAX]) {
    if (path == NULL) return NULL;
    const char *inotify = redirect_inotify_sysctl_old(path, buffer);
    if (inotify != NULL) return inotify;
    const char *proc_stat = redirect_proc_stat_old(path, buffer);
    if (proc_stat != NULL) return proc_stat;
    const char *shells = redirect_etc_shells_old(path, buffer);
    if (shells != NULL) return shells;
    const char *dev_shm = redirect_dev_shm_old(path, buffer);
    if (dev_shm != NULL) return dev_shm;
    const char *target = NULL;
    const char *suffix = NULL;
    if (strcmp(path, "/tmp") == 0 || strncmp(path, "/tmp/", 5) == 0) {
        target = bionicx_captured_tmpdir();
        if (target == NULL) target = bionicx_getenv("BIONICX_TMPDIR");
        if (target == NULL || target[0] != '/') return path;
        suffix = path + 4;
    } else if (strcmp(path, "/run") == 0 || strncmp(path, "/run/", 5) == 0) {
        target = bionicx_captured_tmpdir();
        if (target == NULL) target = bionicx_getenv("BIONICX_TMPDIR");
        if (target == NULL || target[0] != '/') return path;
        suffix = path;
    } else if (strcmp(path, "/usr") == 0 || strncmp(path, "/usr/", 5) == 0 ||
            strcmp(path, "/bin") == 0 || strncmp(path, "/bin/", 5) == 0 ||
            strcmp(path, "/sbin") == 0 || strncmp(path, "/sbin/", 6) == 0 ||
            strcmp(path, "/etc") == 0 || strncmp(path, "/etc/", 5) == 0 ||
            strcmp(path, "/opt") == 0 || strncmp(path, "/opt/", 5) == 0 ||
            strcmp(path, "/var") == 0 || strncmp(path, "/var/", 5) == 0) {
        target = bionicx_captured_rootfs();
        if (target == NULL) target = bionicx_getenv("BIONICX_ROOTFS");
        if (target == NULL || target[0] != '/') return path;
        suffix = path;
    } else {
        return path;
    }
    int count = snprintf(buffer, PATH_MAX, "%s%s", target, suffix);
    if (count < 0 || count >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    return buffer;
}


static const char *inotify_sysctl_value_new(const char *name) {
    if (strcmp(name, "max_user_watches") == 0) return "65536\n";
    if (strcmp(name, "max_user_instances") == 0) return "128\n";
    if (strcmp(name, "max_queued_events") == 0) return "16384\n";
    return NULL;
}

/* Android has no /proc/sys/fs/inotify sysctls. Chromium FilePathWatcher reads
 * max_user_watches and otherwise disables the explorer/git file watcher. */
static const char *redirect_inotify_sysctl_new(const char *path,
                                           char buffer[PATH_MAX]) {
    if (path == NULL || strncmp(path, "/proc/sys/fs/inotify/", 21) != 0)
        return NULL;
    const char *name = path + 21;
    const char *value = inotify_sysctl_value_new(name);
    if (value == NULL || strchr(name, '/') != NULL) return NULL;
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (tmp == NULL || tmp[0] != '/') return path;
    char directory[PATH_MAX];
    if (snprintf(directory, PATH_MAX, "%s/inotify-sysctl", tmp) >= PATH_MAX ||
            snprintf(buffer, PATH_MAX, "%s/%s", directory, name) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_mkdir)(const char *, mode_t);
    static int (*real_open)(const char *, int, ...);
    static int (*real_stat)(const char *, struct stat *);
    if (real_mkdir == NULL) real_mkdir = dlsym(RTLD_NEXT, "mkdir");
    if (real_open == NULL) real_open = dlsym(RTLD_NEXT, "open");
    if (real_stat == NULL) real_stat = dlsym(RTLD_NEXT, "stat");
    struct stat info;
    if (real_stat(buffer, &info) == 0) return buffer;
    if (real_mkdir(directory, 0700) != 0 && errno != EEXIST) return path;
    int fd = real_open(buffer, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return errno == EEXIST ? buffer : path;
    size_t length = strlen(value);
    ssize_t wrote = write(fd, value, length);
    close(fd);
    if (wrote != (ssize_t)length) return path;
    return buffer;
}

/* VS Code reads /etc/shells then fs.watch()s dirname. Android /bin is
 * /system/bin (mode o+x only), so watch("/bin") returns EACCES. Point
 * login shells at the real rootfs paths instead. */
static const char *redirect_etc_shells_new(const char *path, char buffer[PATH_MAX]) {
    static const char *const shells[] = {
        "/bin/sh", "/usr/bin/sh", "/bin/bash", "/usr/bin/bash",
        "/bin/rbash", "/usr/bin/rbash", "/usr/bin/dash"
    };
    if (path == NULL || strcmp(path, "/etc/shells") != 0) return NULL;
    const char *root = bionicx_captured_rootfs();
    if (root == NULL) root = bionicx_getenv("BIONICX_ROOTFS");
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (root == NULL || root[0] != '/' || tmp == NULL || tmp[0] != '/')
        return NULL;
    if (snprintf(buffer, PATH_MAX, "%s/etc-shells", tmp) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_open)(const char *, int, ...);
    static int (*real_stat)(const char *, struct stat *);
    if (real_open == NULL) real_open = dlsym(RTLD_NEXT, "open");
    if (real_stat == NULL) real_stat = dlsym(RTLD_NEXT, "stat");
    struct stat info;
    if (real_stat(buffer, &info) == 0) return buffer;
    int fd = real_open(buffer, O_WRONLY | O_CREAT | O_EXCL, 0600);
    if (fd < 0) return errno == EEXIST ? buffer : NULL;
    int ok = 1;
    for (size_t i = 0; i < sizeof(shells) / sizeof(shells[0]); ++i) {
        char line[PATH_MAX];
        int n = snprintf(line, sizeof(line), "%s%s\n", root, shells[i]);
        if (n < 0 || n >= (int)sizeof(line) ||
                write(fd, line, (size_t)n) != n) {
            ok = 0;
            break;
        }
    }
    close(fd);
    return ok ? buffer : NULL;
}

/* Android app UIDs cannot read /proc/stat. VS Code's cpuUsage.sh (and
 * `code --status`) then dies with division by zero. Rewrite a growing idle
 * counter so two samples in one script have a non-zero total delta. */
static const char *redirect_proc_stat_new(const char *path, char buffer[PATH_MAX]) {
    if (path == NULL || strcmp(path, "/proc/stat") != 0) return NULL;
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (tmp == NULL || tmp[0] != '/') return path;
    if (snprintf(buffer, PATH_MAX, "%s/proc-stat", tmp) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_open)(const char *, int, ...);
    if (real_open == NULL) real_open = dlsym(RTLD_NEXT, "open");
    int fd = real_open(buffer, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) return path;
    static unsigned long ticks;
    unsigned long idle = 1000000UL + (unsigned long)time(NULL) + ++ticks * 10UL;
    char text[256];
    int length = snprintf(text, sizeof(text),
            "cpu  0 0 0 %lu 0 0 0 0 0 0\n"
            "cpu0 0 0 0 %lu 0 0 0 0 0 0\n"
            "intr 0\nctxt 0\nbtime 0\nprocesses 1\n"
            "procs_running 1\nprocs_blocked 0\nsoftirq 0\n",
            idle, idle);
    ssize_t wrote = length > 0 ? write(fd, text, (size_t)length) : -1;
    close(fd);
    if (wrote != (ssize_t)length) return path;
    return buffer;
}

/* Android has no /dev/shm. Feishu libmonitor uses Boost.Interprocess there
 * (sticky-bit check + shm files). glibc shm_open also targets /dev/shm via
 * an internal open that bypasses LD_PRELOAD. */
static int is_dev_shm_dir_new(const char *path) {
    return path != NULL && (strcmp(path, "/dev/shm") == 0 ||
            strcmp(path, "/dev/shm/") == 0);
}

static void apply_dev_shm_mode_new(const char *path, mode_t *mode) {
    if (!is_dev_shm_dir_new(path) || mode == NULL) return;
    *mode |= S_ISVTX | 0777;
}

static const char *redirect_dev_shm_new(const char *path, char buffer[PATH_MAX]) {
    if (path == NULL || (strcmp(path, "/dev/shm") != 0 &&
            strncmp(path, "/dev/shm/", 9) != 0))
        return NULL;
    const char *tmp = bionicx_captured_tmpdir();
    if (tmp == NULL) tmp = bionicx_getenv("BIONICX_TMPDIR");
    if (tmp == NULL || tmp[0] != '/') return path;
    char directory[PATH_MAX];
    if (snprintf(directory, PATH_MAX, "%s/dev-shm", tmp) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    static int (*real_mkdir)(const char *, mode_t);
    static int (*real_chmod)(const char *, mode_t);
    if (real_mkdir == NULL) real_mkdir = dlsym(RTLD_NEXT, "mkdir");
    if (real_chmod == NULL) real_chmod = dlsym(RTLD_NEXT, "chmod");
    if (real_mkdir(directory, 01777) != 0 && errno != EEXIST) return path;
    (void)real_chmod(directory, 01777);
    if (snprintf(buffer, PATH_MAX, "%s%s", directory, path + 8) >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    return buffer;
}

/* The redirected directories, including those of the functions above. */
static int may_redirect_new(const char *path) {
    static const char *const directories[] = {
        "/usr", "/etc", "/tmp", "/run", "/var", "/opt", "/bin", "/sbin",
        "/dev", "/proc"
    };
    if (path[0] != '/') return 0;
    for (size_t i = 0; i < sizeof(directories) / sizeof(directories[0]); ++i) {
        const char *directory = directories[i] + 1;
        const char *cursor = path + 1;
        while (*directory != '\0' && *cursor == *directory) {
            ++cursor;
            ++directory;
        }
        if (*directory == '\0') return *cursor == '/' || *cursor == '\0';
    }
    return 0;
}

/* Redirect Linux FHS paths into app-private Android directories. */
const char *redirect_new(const char *path, char buffer[PATH_MAX]) {
    if (path == NULL) return NULL;
    if (!may_redirect_new(path)) return path;
    const char *inotify = redirect_inotify_sysctl_new(path, buffer);
    if (inotify != NULL) return inotify;
    const char *proc_stat = redirect_proc_stat_new(path, buffer);
    if (proc_stat != NULL) return proc_stat;
    const char *shells = redirect_etc_shells_new(path, buffer);
    if (shells != NULL) return shells;
    const char *dev_shm = redirect_dev_shm_new(path, buffer);
    if (dev_shm != NULL) return dev_shm;
    const char *target = NULL;
    const char *suffix = NULL;
    if (strcmp(path, "/tmp") == 0 || strncmp(path, "/tmp/", 5) == 0) {
        target = bionicx_captured_tmpdir();
        if (target == NULL) target = bionicx_getenv("BIONICX_TMPDIR");
        if (target == NULL || target[0] != '/') return path;
        suffix = path + 4;
    } else if (strcmp(path, "/run") == 0 || strncmp(path, "/run/", 5) == 0) {
        target = bionicx_captured_tmpdir();
        if (target == NULL) target = bionicx_getenv("BIONICX_TMPDIR");
        if (target == NULL || target[0] != '/') return path;
        suffix = path;
    } else if (strcmp(path, "/usr") == 0 || strncmp(path, "/usr/", 5) == 0 ||
            strcmp(path, "/bin") == 0 || strncmp(path, "/bin/", 5) == 0 ||
            strcmp(path, "/sbin") == 0 || strncmp(path, "/sbin/", 6) == 0 ||
            strcmp(path, "/etc") == 0 || strncmp(path, "/etc/", 5) == 0 ||
            strcmp(path, "/opt") == 0 || strncmp(path, "/opt/", 5) == 0 ||
            strcmp(path, "/var") == 0 || strncmp(path, "/var/", 5) == 0) {
        target = bionicx_captured_rootfs();
        if (target == NULL) target = bionicx_getenv("BIONICX_ROOTFS");
        if (target == NULL || target[0] != '/') return path;
        suffix = path;
    } else {
        return path;
    }
    size_t target_length = strlen(target);
    size_t suffix_length = strlen(suffix);
    if (target_length + suffix_length >= PATH_MAX) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    memcpy(buffer, target, target_length);
    memcpy(buffer + target_length, suffix, suffix_length + 1);
    return buffer;
}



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
}

// One identical, static Linux/ARM64 executable for both measurement paths.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static int files(const char *dir, int prepare) {
    if (prepare && mkdir(dir, 0700) && errno != EEXIST) return 1;
    DIR *tree = opendir(dir);
    if (!tree) return 2;
    int count = 0;
    if (prepare) {
        for (int i = 0; i < 256; i++) {
            char name[16];
            snprintf(name, sizeof(name), "%03d.txt", i);
            int fd = openat(dirfd(tree), name, O_WRONLY | O_CREAT | O_TRUNC, 0600);
            if (fd < 0 || write(fd, "abcd", 4) != 4 || close(fd)) return 3;
        }
    }
    for (struct dirent *e; (e = readdir(tree)); ) {
        if (e->d_name[0] == '.') continue;
        struct stat st;
        if (fstatat(dirfd(tree), e->d_name, &st, 0) || st.st_size != 4) return 4;
        char data[4];
        int fd = openat(dirfd(tree), e->d_name, O_RDONLY);
        if (fd < 0 || read(fd, data, 4) != 4 || memcmp(data,"abcd",4) || close(fd)) return 5;
        count++;
    }
    closedir(tree);
    printf("files=%d\n", count);
    return count == 256 ? 0 : 6;
}

int main(int argc, char **argv) {
    if (argc < 2) return 10;
    if (!strcmp(argv[1], "child")) return 42;
    if (!strcmp(argv[1], "wait")) {
        puts("ready");
        fflush(stdout);
        for (;;) pause();
    }
    if (!strcmp(argv[1], "cpu")) {
        uint32_t x = 42;
        for (int i = 0; i < 25000000; i++) {
            x ^= x << 13;
            x ^= x >> 17;
            x ^= x << 5;
        }
        printf("cpu=%u\n", x);
        return 0;
    }
    if (!strcmp(argv[1], "tree")) {
        for (int i = 0; i < 8; i++) {
            pid_t pid = fork();
            if (pid < 0) return 11;
            if (!pid) {
                execl(argv[0], argv[0], "child", (char *)NULL);
                _exit(12);
            }
            int status;
            if (waitpid(pid, &status, 0) != pid || !WIFEXITED(status) || WEXITSTATUS(status) != 42) return 13;
        }
        puts("children=8");
        return 0;
    }
    if (argc == 3 && (!strcmp(argv[1], "setup") || !strcmp(argv[1], "walk")))
        return files(argv[2], !strcmp(argv[1], "setup"));
    return 14;
}

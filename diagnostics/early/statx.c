// Exercise the variadic libc syscall wrapper and the general handler on
// identical guest paths. Include mutations, fd reuse and hardlink counts.
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

static int query(int fd, const char *path, int flags, struct statx *sx)
{
    return syscall(SYS_statx, fd, path, flags, STATX_BASIC_STATS | STATX_MNT_ID, sx);
}

static void check(int fd, const char *path, int flags, unsigned links)
{
    struct statx sx;
    struct stat ref;
    assert(!query(fd, path, flags, &sx));
    assert(!fstatat(fd, path, &ref, flags));
    assert(sx.stx_uid == 0 && sx.stx_gid == 0);
    assert((sx.stx_mask & (STATX_UID | STATX_GID)) == (STATX_UID | STATX_GID));
    assert(sx.stx_mode == ref.st_mode && sx.stx_ino == ref.st_ino);
    assert(sx.stx_size == (unsigned long long)ref.st_size);
    assert(sx.stx_nlink == links && ref.st_nlink == links);
}

int main(void)
{
    char dir[] = "/tmp/statx-XXXXXX";
    assert(mkdtemp(dir) && !chdir(dir));
    int d = open(".", O_DIRECTORY);
    assert(d >= 0);
    assert(!mkdir("sub", 0700));
    int f = open("sub/a", O_CREAT | O_RDWR, 0600);
    assert(f >= 0 && write(f, "abc", 3) == 3);
    struct statx sx;
    for (int i = 0; i < 32; ++i) {
        check(d, "sub/a", 0, 1);
        check(f, "", AT_EMPTY_PATH, 1);
        assert(query(d, "sub/b", 0, &sx) < 0 && errno == ENOENT);
    }
    assert(query(d, "sub/a/", 0, &sx) < 0 && errno == ENOTDIR);
    assert(query(d, "sub/a", 0, (void *)1) < 0 && errno == EFAULT);
    assert(query(-1, "", AT_EMPTY_PATH, &sx) < 0 && errno == EBADF);
    assert(!symlink("a", "sub/b"));
    check(d, "sub/b", AT_SYMLINK_NOFOLLOW, 1);
    check(d, "sub/b", 0, 1);
    assert(!unlink("sub/b") && !link("sub/a", "sub/b"));
    check(d, "sub/a", AT_SYMLINK_NOFOLLOW, 2);
    check(d, "sub/b", 0, 2);
    int linkfd = open("sub/b", O_RDONLY);
    assert(linkfd >= 0 && dup2(linkfd, f) == f);
    check(f, "", AT_EMPTY_PATH, 2);
    assert(!unlink("sub/a"));
    check(f, "", AT_EMPTY_PATH, 1);
    assert(!rename("sub", "other") && !mkdir("sub", 0700));
    assert(query(d, "sub/b", 0, &sx) < 0 && errno == ENOENT);
    check(d, "other/b", 0, 1);
    assert(!close(f) && !close(d) && !close(linkfd));
    assert(!unlink("other/b") && !rmdir("sub") && !rmdir("other"));
    assert(!chdir("/") && !rmdir(dir));
    puts("statx=ok");
}

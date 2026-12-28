// Forward glibc host lookups to this job's Android service. No global DNS server.
#include <errno.h>
#include <netdb.h>
#include <nss.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

#define MAX_ADDRS 16

static int transfer(int fd, void *data, size_t size, int writing) {
    unsigned char *p = data;
    while (size) {
        ssize_t n = writing ? send(fd, p, size, MSG_NOSIGNAL) : recv(fd, p, size, 0);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            return -1;
        p += n;
        size -= n;
    }
    return 0;
}

// A length-prefixed ASCII name, then a count and length-prefixed IP addresses.
static int lookup(int fd, const struct sockaddr_un *peer, socklen_t len, const char *name,
                  int width, unsigned char *addresses) {
    struct timeval limit = {.tv_sec = 10};
    unsigned char packet[256], count;
    packet[0] = strlen(name);
    memcpy(packet + 1, name, packet[0]);
    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof limit) ||
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof limit) ||
        connect(fd, (const struct sockaddr *)peer, len) ||
        transfer(fd, packet, 1 + packet[0], 1) || transfer(fd, &count, 1, 0) || count > MAX_ADDRS)
        return -1;
    int n = 0;
    for (int i = 0; i < count; i++) {
        unsigned char size;
        if (transfer(fd, &size, 1, 0) || (size != 4 && size != 16) || transfer(fd, packet, size, 0))
            return -1;
        if (size == width)
            memcpy(addresses + width * n++, packet, width);
    }
    return n;
}

enum nss_status _nss_hb_gethostbyname2_r(const char *name, int af, struct hostent *out,
                                          char *buf, size_t len, int *err, int *herr) {
    const char *socket_name = getenv("HB_RESOLVER");
    struct sockaddr_un peer = {.sun_family = AF_UNIX};
    if (!socket_name || !*socket_name || strlen(socket_name) >= sizeof peer.sun_path ||
        (af != AF_INET && af != AF_INET6)) {
        *herr = NO_RECOVERY;
        *err = ENOENT;
        return NSS_STATUS_UNAVAIL;
    }
    size_t size = strlen(name);
    if (!size || size > 254) {
        *herr = HOST_NOT_FOUND;
        *err = ENOENT;
        return NSS_STATUS_NOTFOUND;
    }
    size_t slen = strlen(socket_name);
    memcpy(peer.sun_path + 1, socket_name, slen);
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    int width = af == AF_INET ? 4 : 16;
    unsigned char addresses[MAX_ADDRS * 16];
    int n = -1;
    if (fd >= 0) {
        n = lookup(fd, &peer, offsetof(struct sockaddr_un, sun_path) + 1 + slen, name, width, addresses);
        close(fd);
    }
    if (n <= 0) {
        *herr = n ? TRY_AGAIN : HOST_NOT_FOUND;
        *err = n ? EAGAIN : ENOENT;
        return n ? NSS_STATUS_TRYAGAIN : NSS_STATUS_NOTFOUND;
    }
    // glibc owns the result buffer. Reuse the list terminator as the empty alias list.
    size_t pad = -(uintptr_t)buf % sizeof(char *);
    if (pad + (n + 1) * sizeof(char *) + n * width + size + 1 > len) {
        *err = ERANGE;
        *herr = NETDB_INTERNAL;
        return NSS_STATUS_TRYAGAIN;
    }
    char **list = (char **)(buf + pad);
    char *data = (char *)(list + n + 1);
    memcpy(data, addresses, n * width);
    for (int i = 0; i < n; i++)
        list[i] = data + i * width;
    list[n] = NULL;
    *out = (struct hostent){.h_name = memcpy(data + n * width, name, size + 1),
                            .h_aliases = list + n, .h_addrtype = af,
                            .h_length = width, .h_addr_list = list};
    return NSS_STATUS_SUCCESS;
}

enum nss_status _nss_hb_gethostbyname_r(const char *name, struct hostent *out, char *buf,
                                         size_t len, int *err, int *herr) {
    return _nss_hb_gethostbyname2_r(name, AF_INET, out, buf, len, err, herr);
}

#include "adapter.h"

#include <errno.h>
#include <stdio.h>
#include <string.h>

int hb_command_init(const hb_request* req, hb_command* cmd) {
    if (!req || req->version != HB_API_VERSION || !req->argv || !req->argv[0] || !req->env ||
        !req->workspace || !req->libs || req->workspace[0] != '/' || req->libs[0] != '/' ||
        !req->timeout_ms || req->timeout_ms > (req->route == HB_LINUX ? 86400000U : 600000U))
        return -EINVAL;
    memset(cmd, 0, sizeof(*cmd));
    const char* entry = req->argv[0];
    size_t i = 0, n = 0;
    while (req->argv[n])
        if (++n > HB_MAX_ARGS) return -E2BIG;
    if (req->route == HB_DIRECT) {
        if (strncmp(entry, "lib", 3) || strchr(entry, '/') || strlen(entry) < 7 ||
            strcmp(entry + strlen(entry) - 3, ".so"))
            return -EINVAL;
        if (snprintf(cmd->tool, PATH_MAX, "%s/%s", req->libs, entry) >= PATH_MAX ||
            snprintf(cmd->cwd, PATH_MAX, "%s/direct", req->workspace) >= PATH_MAX)
            return -ENAMETOOLONG;
        cmd->args[i++] = cmd->tool;
        for (size_t j = 1; j < n; j++) cmd->args[i++] = req->argv[j];
    } else if (req->route == HB_LINUX) {
        if (*entry != '/' || strstr(entry, "/../")) return -EINVAL;
        if (snprintf(cmd->tool, PATH_MAX, "%s/libtawcroot.so", req->libs) >= PATH_MAX ||
            snprintf(cmd->cwd, PATH_MAX, "%s/rootfs", req->workspace) >= PATH_MAX)
            return -ENAMETOOLONG;
        char* prefix[] = {cmd->tool, "-r", cmd->cwd, "-b", "/dev:/dev", "-b", "/proc:/proc",
                          "-b", "/sys:/sys", "--"};
        for (size_t j = 0; j < sizeof(prefix) / sizeof(*prefix); j++) cmd->args[i++] = prefix[j];
        for (size_t j = 0; j < n; j++) cmd->args[i++] = req->argv[j];
    } else
        return -ENOTSUP;
    return 0;
}

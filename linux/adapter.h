#pragma once
#include "hyperbionic.h"
#include <limits.h>
typedef struct {
    char tool[PATH_MAX], cwd[PATH_MAX];
    char *args[HB_MAX_ARGS + 10];
} hb_command;
int hb_command_init(const hb_request *, hb_command *);

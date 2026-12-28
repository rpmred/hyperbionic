#ifndef HYPERBIONIC_H
#define HYPERBIONIC_H
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#define HB_API_VERSION 1
#define HB_MAX_ARGS 128
#define HB_STREAM_LIMIT 16384

typedef enum { HB_DIRECT = 1, HB_LINUX = 2 } hb_route;
typedef struct hb_job hb_job;
typedef struct {
    uint32_t version;
    hb_route route;
    const char *libs, *workspace;
    char* const* argv;
    char* const* env;
    unsigned timeout_ms;
} hb_request;

typedef struct {
    int error, exit_code, signal, cancelled, timed_out, cleanup_error;
    size_t size[2];
    int truncated[2];
    char output[2][HB_STREAM_LIMIT + 1];
} hb_result;

/* The caller owns configuration until start returns. Each job has one poll/wait
 * owner. Cancel may run concurrently. Close only after all users have returned.
 * Error returns are negative errno. The job owns the two bounded capture pipes. */
int hb_start(const hb_request*, hb_job**);
int hb_start_fd(const hb_request*, int output_fd, hb_job**);
int hb_start_pty(const hb_request*, uint16_t cols, uint16_t rows, int* master_fd_out, hb_job**);
int hb_pty_resize(int master_fd, uint16_t cols, uint16_t rows);
int hb_poll(hb_job*, int timeout_ms);
int hb_ready(const hb_job*);
int hb_cancel(hb_job*);
int hb_wait(hb_job*, hb_result*);
int hb_close(hb_job*);
#endif

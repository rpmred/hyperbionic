#define _GNU_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static int released;

static void global(struct wl_registry *r, uint32_t id, const char *name) {
    if (!strcmp(name, "wl_compositor"))
        compositor = wl_registry_bind(r, id, &wl_compositor_interface, 1);
    if (!strcmp(name, "wl_shm"))
        shm = wl_registry_bind(r, id, &wl_shm_interface, 1);
}
static void added(void *data, struct wl_registry *r, uint32_t id, const char *name, uint32_t v) {
    global(r, id, name);
}
static void release(void *data, struct wl_buffer *buffer) { released = 1; }

int main(int argc, char **argv) {
    assert(argc == 2);
    struct wl_display *d = wl_display_connect_to_fd(atoi(argv[1]));
    assert(d);
    struct wl_registry *registry = wl_display_get_registry(d);
    const struct wl_registry_listener events = {.global=added};
    wl_registry_add_listener(registry, &events, NULL);
    assert(wl_display_roundtrip(d) >= 0 && shm && compositor);
    enum { W=512, H=320, N=4*W*H };
    int fd = memfd_create("hb-wayland", MFD_CLOEXEC);
    assert(fd >= 0 && ftruncate(fd, N) == 0);
    uint32_t *pixels = mmap(NULL, N, PROT_READ|PROT_WRITE, MAP_SHARED, fd, 0);
    assert(pixels != MAP_FAILED);
    // Color bars with a reversed lower band expose flips and channel swaps.
    const uint32_t colors[] = {0xfff8f6ea,0xffffc44c,0xff55dbce,0xff4bb883,
                               0xffc475ed,0xffef5348,0xff436bf1,0xff171825};
    for (int y=0;y<H;y++) for (int x=0;x<W;x++)
        pixels[y*W+x] = colors[y<240 ? x/64 : 7-x/64];
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, N);
    struct wl_buffer *buffer = wl_shm_pool_create_buffer(pool, 0, W,H,W*4,WL_SHM_FORMAT_XRGB8888);
    const struct wl_buffer_listener listener = {.release=release};
    wl_buffer_add_listener(buffer, &listener, NULL);
    struct wl_surface *surface = wl_compositor_create_surface(compositor);
    wl_surface_attach(surface, buffer, 0, 0);
    wl_surface_commit(surface);
    while (!released) assert(wl_display_dispatch(d) >= 0);
    wl_display_disconnect(d);
    return 0;
}

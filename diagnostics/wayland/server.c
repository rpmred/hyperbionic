// One surface for the paired wl_shm probe only. No shell, window manager or input.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <wayland-server.h>

static struct wl_resource *pending;
static int delivered;

static void attach(struct wl_client *c, struct wl_resource *s,
                   struct wl_resource *buffer, int32_t x, int32_t y) {
    assert(!pending && buffer && !x && !y);
    pending = buffer;
}

static void commit(struct wl_client *c, struct wl_resource *s) {
    struct wl_shm_buffer *b = wl_shm_buffer_get(pending);
    assert(b && wl_shm_buffer_get_format(b) == WL_SHM_FORMAT_XRGB8888);
    int32_t header[] = {wl_shm_buffer_get_width(b), wl_shm_buffer_get_height(b)};
    assert(header[0] == 512 && header[1] == 320 && wl_shm_buffer_get_stride(b) == 2048);
    wl_shm_buffer_begin_access(b);
    const uint32_t *p = wl_shm_buffer_get_data(b);
    assert(fwrite(header, sizeof header, 1, stdout) == 1);
    assert(fwrite(p, 4, 512 * 320, stdout) == 512 * 320);
    wl_shm_buffer_end_access(b);
    wl_buffer_send_release(pending);
    delivered++;
}

static void create(struct wl_client *c, struct wl_resource *r, uint32_t id) {
    static const struct wl_surface_interface methods = {.attach=attach, .commit=commit};
    struct wl_resource *surface = wl_resource_create(c, &wl_surface_interface, 1, id);
    assert(surface);
    wl_resource_set_implementation(surface, &methods, NULL, NULL);
}

static void bind_compositor(struct wl_client *c, void *data, uint32_t version, uint32_t id) {
    static const struct wl_compositor_interface methods = {.create_surface=create};
    struct wl_resource *r = wl_resource_create(c, &wl_compositor_interface, 1, id);
    assert(r);
    wl_resource_set_implementation(r, &methods, NULL, NULL);
}

int main(int argc, char **argv) {
    assert(argc == 2);
    struct wl_display *d = wl_display_create();
    assert(d && wl_display_init_shm(d) == 0);
    assert(wl_global_create(d, &wl_compositor_interface, 1, NULL, bind_compositor));
    assert(wl_client_create(d, atoi(argv[1])));
    while (!delivered) {
        assert(wl_event_loop_dispatch(wl_display_get_event_loop(d), 5000) == 0);
        wl_display_flush_clients(d);
    }
    wl_display_destroy_clients(d);
    wl_display_destroy(d);
    return 0;
}

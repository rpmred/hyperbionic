// Compile with the NDK and engine flags. Link against the actual Android
// objects for parsing, comparing headers and copying the result.
#include "loader_elf.h"
#include "tawc_string.h"
#include "prepared.h"

uint64_t plan_loop(const unsigned char *buf, size_t n, size_t page, int use, int count) {
    struct tawc_loader_image out;
    volatile uint64_t observable = 0;
    for (int i = 0; i < count; ++i) {
        const struct tawc_loader_image *img = use ? prepared(buf, n, page) : 0;
        if (!img) {
            if (tawc_loader_parse_ehdr(buf, n, &out) || out.e_phoff != 64 ||
                tawc_loader_parse_phdrs(buf + 64, n - 64, page, &out))
                return 0;
            img = &out;
        }
        observable += img->addr_max;
    }
    return observable;
}

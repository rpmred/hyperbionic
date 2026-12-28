// Differential and timing test of the generated table. No timed I/O.
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <assert.h>
#include "loader_elf.h"
#include "prepared.h"

static long parse(const unsigned char *buf, size_t n, size_t page,
                  struct tawc_loader_image *out)
{
    if (tawc_loader_parse_ehdr(buf, n, out) || out->e_phoff != 64) return -1;
    return tawc_loader_parse_phdrs(buf + 64, n - 64, page, out);
}

static double run(const unsigned char *buf, size_t n, size_t page, int use)
{
    extern uint64_t plan_loop(const unsigned char *, size_t, size_t, int, int);
    clock_t start = clock();
    assert(plan_loop(buf, n, page, use, 50000));
    return 1e9 * (clock() - start) / CLOCKS_PER_SEC / 50000;
}

int main(int argc, char **argv)
{
    assert(argc > 1);
    for (int i = 1; i < argc; ++i) {
        _Alignas(8) unsigned char buf[1024];
        FILE *f = fopen(argv[i], "rb");
        assert(f);
        size_t n = fread(buf, 1, sizeof buf, f);
        fclose(f);
        struct tawc_loader_image a = {0};
        for (size_t page = 4096; page <= 16384; page *= 4) {
            assert(!parse(buf, n, page, &a));
            const struct tawc_loader_image *b = prepared(buf, n, page);
            if (!b) {
                printf("miss %s\n",argv[i]);
                continue;
            }
            assert(!memcmp(&a, b, sizeof a));
            size_t end = a.e_phoff + a.e_phnum * a.e_phentsize;
            assert(!prepared(buf, end-1, page));
            assert(!prepared(buf, n, 8192));
            for (size_t j = 0; j < end; j++) {
                buf[j] ^= 1;
                assert(!prepared(buf, n, page));
                buf[j] ^= 1;
            }
            for (int order=0; order<2; ++order) {
                double first=run(buf,n,page,order);
                double second=run(buf,n,page,!order);
                printf("%s %zu %.1f %.1f\n",argv[i],page,
                       order?second:first,order?first:second);
            }
        }
    }
}

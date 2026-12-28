/* Exercise the exact matcher on the installed tool's executable section. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "shim_section.h"

int main(void)
{
    size_t cap = 16u << 20;
    uint8_t *f = malloc(cap);
    assert(f);
    size_t bytes = fread(f, 1, cap, stdin);
    assert(feof(stdin) && bytes >= 80 && bytes % 4 == 0);
    struct shdr sh[2] = {{.type = 1, .flags = 4, .size = bytes}};
    uint64_t site = stack_site(f, sh, 1, 0, bytes);
    assert(site >= 28 && site <= bytes - 52);
    uint32_t *body = (uint32_t *)(f + site - 28);
    assert(stack_wrapper(body, 7, 20));
    assert(!stack_wrapper(body, 7, 19));
    assert(!stack_wrapper(body + 1, 6, 19));
    for (int i = 0; i < 20; i++) {
        body[i] ^= 1;
        assert(!stack_wrapper(body, 7, 20));
        body[i] ^= 1;
    }
    sh[1] = sh[0];
    assert(stack_site(f, sh, 2, 0, bytes) == UINT64_MAX);
    assert(!stack_site(f, sh, 1, 1, bytes));
    assert(!stack_site(f, sh, 1, 0, bytes - 1));
    sh[0].flags = 0;
    assert(!stack_site(f, sh, 1, 0, bytes));
    sh[0] = sh[1];
    sh[0].size = UINT64_MAX;
    assert(!stack_site(f, sh, 1, 0, bytes));
    sh[0].offset = UINT64_MAX - 3;
    assert(!stack_site(f, sh, 1, 0, bytes));
    free(f);
}

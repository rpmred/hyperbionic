// Host-side emitter. Use the actual loader parser at both supported page
// sizes. Emit fields, never host struct bytes, padding or pointer values.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "loader_elf.h"

#define FIELD(x) printf("." #x "=%lluULL,", (unsigned long long)p->x)
static void segment(const struct tawc_loader_seg *p)
{
    printf("{");
    FIELD(vaddr_lo); FIELD(vaddr_filehi); FIELD(vaddr_memhi);
    FIELD(file_offset); FIELD(file_size); FIELD(bss_partial_lo);
    FIELD(bss_partial_hi); FIELD(bss_anon_lo); FIELD(bss_anon_hi);
    FIELD(prot); FIELD(p_vaddr); FIELD(p_filesz); FIELD(p_memsz);
    FIELD(p_offset); FIELD(p_flags);
    printf("},\n");
}

static void image(const struct tawc_loader_image *p)
{
    printf("{");
    FIELD(e_type); FIELD(e_machine); FIELD(e_entry); FIELD(e_phoff);
    FIELD(e_phentsize); FIELD(e_phnum); FIELD(n_loads);
    FIELD(addr_min); FIELD(addr_max); FIELD(max_align);
    FIELD(interp_present); FIELD(interp_offset); FIELD(interp_size);
    FIELD(phdr_present); FIELD(phdr_vaddr); FIELD(phdr_filesz);
    printf(".loads={\n");
    for (unsigned i = 0; i < p->n_loads; ++i)
        segment(&p->loads[i]);
    printf("}}");
}

int main(int argc, char **argv)
{
    puts("static const struct tawc_loader_image *prepared(const void *buf,"
         " size_t n, size_t page) {\n"
         "if (n < 64 || (page != 4096 && page != 16384)) return 0;\n"
         "uint64_t entry; memcpy(&entry, (const char *)buf + 24, 8);");
    for (int i = 1; i < argc; ++i) {
        FILE *f = fopen(argv[i], "rb");
        if (!f) return 1;
        _Alignas(8) unsigned char head[1024];
        size_t n = fread(head, 1, sizeof head, f);
        if (ferror(f) || fclose(f)) return 1;
        struct tawc_loader_image small, large;
        if (tawc_loader_parse_ehdr(head, n, &small) ||
            small.e_machine != TAWC_EM_AARCH64 ||
            small.e_phoff != sizeof(tawc_elf64_ehdr)) return 1;
        size_t end = small.e_phoff + small.e_phnum * sizeof(tawc_elf64_phdr);
        if (end > n) continue;  // out-of-line headers use the normal reader
        large = small;
        if (tawc_loader_parse_phdrs(head + 64, end - 64, 4096, &small) ||
            tawc_loader_parse_phdrs(head + 64, end - 64, 16384, &large))
            continue;
        printf("if (entry == %lluULL && n >= %zu) {\n"
               "static const unsigned char expected[] = {",
               (unsigned long long)small.e_entry, end);
        for (size_t j = 0; j < end; j++) printf("%u,", head[j]);
        puts("};\nif (!memcmp(buf, expected, sizeof expected)) {");
        printf("static const struct tawc_loader_image layout[] = {");
        image(&small);
        printf(",\n");
        image(&large);
        puts("};\nreturn &layout[page == 16384]; }}");
    }
    puts("return 0; }");
    return ferror(stdout) != 0;
}

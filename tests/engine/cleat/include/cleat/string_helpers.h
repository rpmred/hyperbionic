#pragma once
#include <stc/cstr.h>
typedef struct { const char *ref, *end; csview line; } lines_sv_iter;
static inline void lines_set(lines_sv_iter *i, const char *p) { if (!p || p >= i->end) { i->ref = 0; return; } const char *e = memchr(p, '\n', i->end - p); i->ref = p; i->line = (csview){ p, (e ? e : i->end) - p }; }
static inline lines_sv_iter lines_sv_begin(csview v) { lines_sv_iter i = { 0, v.buf + v.size, { 0, 0 } }; lines_set(&i, v.buf); return i; }
static inline void lines_sv_next(lines_sv_iter *i) { lines_set(i, i->line.buf + i->line.size + 1); }

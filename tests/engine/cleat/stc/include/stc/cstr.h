#pragma once
#include <stddef.h>
#include <string.h>
typedef ptrdiff_t isize;
typedef struct { const char *buf; size_t size; } csview;
typedef struct { char *p; size_t n; } cstr;
typedef struct { const char **v; size_t n; } VecStr;
#define c_NPOS ((isize)-1)
#define c_sv(lit) ((csview){ (lit), sizeof(lit) - 1 })
cstr cstr_from_fmt(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
void cstr_append_sv(cstr *, csview);
void cstr_drop(cstr *);
static inline cstr cstr_init(void) { return (cstr){ 0, 0 }; }
static inline const char *cstr_str(const cstr *s) { return s->p ? s->p : ""; }
static inline csview cstr_sv(const cstr *s) { return (csview){ cstr_str(s), s->n }; }
static inline size_t cstr_size(const cstr *s) { return s->n; }
static inline csview csview_from_n(const char *p, size_t n) { return (csview){ p, n }; }
static inline csview csview_from(const char *p) { return (csview){ p, strlen(p) }; }
static inline isize csview_find(csview v, const char *x) { const char *r = memmem(v.buf, v.size, x, strlen(x)); return r ? r - v.buf : c_NPOS; }
static inline csview csview_slice(csview v, size_t a, size_t b) { return (csview){ v.buf + a, b - a }; }
static inline csview csview_trim_whitespace(csview v) { while (v.size && strchr(" \t\r\n", v.buf[0])) v.buf++, v.size--; while (v.size && strchr(" \t\r\n", v.buf[v.size - 1])) v.size--; return v; }
VecStr vec_str_init(void);
void vec_str_push(VecStr *, const char *);
VecStr vec_from(size_t n, const char *const *);
#define c_init(kind, ...) ({ const char *const list_[] = __VA_ARGS__; vec_from(sizeof list_ / sizeof *list_, list_); })

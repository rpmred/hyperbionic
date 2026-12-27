#pragma once
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stc/cstr.h>
typedef struct TestCtx { int fails; } TestCtx;
typedef void test_impl(TestCtx *, void const *);
extern TestCtx *cur_ctx;
void register_test(csview mod, csview name, test_impl *f, void (*drop)(void *), void *data);
void register_test_problem(csview mod, csview name, cstr msg);
csview test_module_from_file(const char *file);
void fail_at(TestCtx *c, const char *file, int line, const char *fmt, ...) __attribute__((format(printf, 4, 5)));
#define test(name) \
	static void test_##name(TestCtx *, void const *); \
	__attribute__((constructor)) static void reg_##name(void) { \
		register_test(test_module_from_file(__FILE__), c_sv(#name), test_##name, 0, 0); } \
	static void test_##name([[maybe_unused]] TestCtx *test_ctx, [[maybe_unused]] void const *test_data_)
#define register_dynamic_tests __attribute__((constructor)) static void reg_dynamic(void)
#define test_fail_message(...) fail_at(test_ctx, __FILE__, __LINE__, __VA_ARGS__)
#define test_int_eq(a, b) do { long long a_ = (long long)(a), b_ = (long long)(b); \
	if (a_ != b_) fail_at(test_ctx, __FILE__, __LINE__, "%s = %lld, want %s = %lld", #a, a_, #b, b_); } while (0)
#define test_true(a) do { if (!(a)) fail_at(test_ctx, __FILE__, __LINE__, "not true: %s", #a); } while (0)
#define test_false(a) do { if (a) fail_at(test_ctx, __FILE__, __LINE__, "not false: %s", #a); } while (0)
#define test_ptr_eq(a, b) test_true((void *)(a) == (void *)(b))
#define test_nonnull(a) test_true((a) != 0)
#define test_null(a) test_true((a) == 0)
#define test_str_eq(a, b) do { const char *a_ = (a), *b_ = (b); \
	if (!a_ || !b_ || strcmp(a_, b_)) fail_at(test_ctx, __FILE__, __LINE__, "%s = \"%.300s\", want \"%.300s\"", #a, a_ ? a_ : "(null)", b_ ? b_ : "(null)"); } while (0)

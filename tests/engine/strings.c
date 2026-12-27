/* The engine's own memory and string routines against libc's: every length and
 * alignment up to 80, overlaps, and strings that end at the end of a page. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

void *t_memcpy(void *, const void *, size_t);
void *t_memmove(void *, const void *, size_t);
void *t_memset(void *, int, size_t);
int t_memcmp(const void *, const void *, size_t);
size_t tawc_strlen(const char *);
long tawc_str_append(char *, size_t, size_t *, const char *);

#define CHECK(x) do { if (!(x)) { printf("wrong at line %d\n", __LINE__); return 1; } } while (0)
static int sign(int v) { return (v > 0) - (v < 0); }

int main(void)
{
	static unsigned char a[256], b[256], from[256];
	for (int i = 0; i < 256; i++) from[i] = (unsigned char)(i * 37 + 1);
	for (size_t n = 0; n <= 80; n++)
		for (size_t s = 0; s < 17; s++)
			for (size_t d = 0; d < 17; d++) {
				memset(a, 0xee, sizeof a);
				memset(b, 0xee, sizeof b);
				CHECK(t_memcpy(a + d, from + s, n) == a + d);
				memcpy(b + d, from + s, n);
				CHECK(!memcmp(a, b, sizeof a));
				memcpy(a, from, sizeof a);
				memcpy(b, from, sizeof b);
				CHECK(t_memmove(a + d, a + s, n) == a + d);
				memmove(b + d, b + s, n);
				CHECK(!memcmp(a, b, sizeof a));
				CHECK(t_memset(a + d, 0x1c5, n) == a + d);
				memset(b + d, 0xc5, n);
				CHECK(!memcmp(a, b, sizeof a));
				memcpy(a + d, from, n);
				memcpy(b + s, from, n);
				CHECK(t_memcmp(a + d, b + s, n) == 0);
				for (size_t i = 0; i < n; i++) {
					a[d + i] ^= 0x80;
					CHECK(sign(t_memcmp(a + d, b + s, n)) == sign(memcmp(a + d, b + s, n)));
					a[d + i] ^= 0x80;
				}
			}
	size_t page = (size_t)getpagesize();
	char *m = mmap(0, 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
	CHECK(m != MAP_FAILED && !mprotect(m + page, page, PROT_NONE));
	for (size_t n = 0; n <= 80; n++) {
		char *s = m + page - n - 1, out[100], want[100];
		for (int fill = 1; fill < 256; fill += 127) {
			memset(s, fill, n);
			s[n] = 0;
			CHECK(tawc_strlen(s) == n);
			for (size_t cap = 0; cap < 100; cap++) {
				size_t at = cap / 3, pos = at;
				memset(out, 'x', sizeof out);
				memset(want, 'x', sizeof want);
				long e = tawc_str_append(out, cap, &pos, s);
				if (at + n + 1 <= cap) {
					memcpy(want + at, s, n + 1);
					CHECK(e == 0 && pos == at + n);
				} else {
					if (at < cap) want[at] = 0;
					CHECK(e < 0 && pos == at);
				}
				CHECK(!memcmp(out, want, sizeof out));
			}
		}
	}
	puts("strings ok");
}

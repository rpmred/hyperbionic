#define _GNU_SOURCE
#include <fcntl.h>
#include <cleat/test.h>
#include <errno.h>
#include <poll.h>
#include <regex.h>
#include <signal.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static struct t { char *mod, *name; test_impl *f; void *data; cstr problem; } *ts; static size_t nt;
static char *vdup(csview v) { return strndup(v.buf, v.size); }
static struct t *add(csview m, csview n) { ts = realloc(ts, (nt + 1) * sizeof *ts); ts[nt] = (struct t){ vdup(m), vdup(n), 0, 0, { 0, 0 } }; return &ts[nt++]; }
void register_test(csview m, csview n, test_impl *f, void (*d)(void *), void *x) { (void)d; struct t *t = add(m, n); t->f = f; t->data = x; }
void register_test_problem(csview m, csview n, cstr msg) { add(m, n)->problem = msg; }
csview test_module_from_file(const char *f) { const char *b = strrchr(f, '/'); b = b ? b + 1 : f; if (!strncmp(b, "test_", 5)) b += 5; const char *e = strrchr(b, '.'); return (csview){ b, e ? (size_t)(e - b) : strlen(b) }; }
void fail_at(TestCtx *c, const char *f, int l, const char *fmt, ...) { va_list a; va_start(a, fmt); c->fails++; if (c->fails < 6) { dprintf(1, "    %s:%d: ", f, l); vdprintf(1, fmt, a); dprintf(1, "\n"); } va_end(a); }
cstr cstr_from_fmt(const char *fmt, ...) { va_list a; va_start(a, fmt); cstr s; int n = vasprintf(&s.p, fmt, a); s.n = n; va_end(a); return s; }
void cstr_append_sv(cstr *s, csview v) { s->p = realloc(s->p, s->n + v.size + 1); memcpy(s->p + s->n, v.buf, v.size); s->n += v.size; s->p[s->n] = 0; }
void cstr_drop(cstr *s) { free(s->p); *s = (cstr){ 0, 0 }; }
VecStr vec_str_init(void) { return (VecStr){ 0, 0 }; }
void vec_str_push(VecStr *v, const char *s) { v->v = realloc(v->v, (v->n + 2) * sizeof *v->v); v->v[v->n++] = s; v->v[v->n] = 0; }
VecStr vec_from(size_t n, const char *const *l) { VecStr v = { 0, 0 }; for (size_t i = 0; i < n; i++) vec_str_push(&v, l[i]); return v; }
FILE *stdout_, *stderr_; __attribute__((constructor(101))) static void std_(void) { stdout_ = stdout; stderr_ = stderr; }
#include <cleat/subproc.h>
FailableResult run_subproc(SubprocArgs a) {
	int p[2][2]; cstr s[2] = { { 0, 0 }, { 0, 0 } };
	for (int i = 0; i < 2; i++) if (pipe2(p[i], O_CLOEXEC)) abort();
	fflush(0); pid_t c = fork();
	if (!c) { for (int i = 0; i < 2; i++) dup2(p[i][1], i + 1); execvp(a.vec_cmd.v[0], (char **)a.vec_cmd.v); _exit(127); }
	for (int i = 0; i < 2; i++) close(p[i][1]);
	for (int open = 2; open;) { struct pollfd f[2] = { { p[0][0], POLLIN, 0 }, { p[1][0], POLLIN, 0 } }; poll(f, 2, -1);
		for (int i = 0; i < 2; i++) if (f[i].revents) { char b[65536]; ssize_t n = read(p[i][0], b, sizeof b); if (n > 0) cstr_append_sv(&s[i], (csview){ b, n }); else { close(p[i][0]); p[i][0] = -1; open--; } } }
	int st; while (waitpid(c, &st, 0) < 0 && errno == EINTR); int rc = WIFEXITED(st) ? WEXITSTATUS(st) : -WTERMSIG(st);
	if (a.exit_code) *a.exit_code = rc;
	if (a.stdout_) *a.stdout_ = s[0]; if (a.stderr_) *a.stderr_ = s[1]; return 0; }
int main(int argc, char **argv) {
	int bad = 0, run = 0; int part = 0, of = 1; if (getenv("PART")) sscanf(getenv("PART"), "%d/%d", &part, &of);
	regex_t r; if (argc > 1 && !argv[1][0]) argc = 1; if (argc > 1 && regcomp(&r, argv[1], REG_EXTENDED | REG_NOSUB)) return 2;
	setvbuf(((FILE *)(stdin)), 0, _IONBF, 0);
	for (size_t i = 0; i < nt; i++) { struct t *t = &ts[i]; char full[600]; snprintf(full, sizeof full, "%s::%s", t->mod, t->name);
		if ((int)(i % of) != part || (argc > 1 && regexec(&r, full, 0, 0, 0))) continue;
		run++; if (t->problem.p) { dprintf(1, "FAIL %s\n    %.3000s\n", full, t->problem.p); bad++; continue; }
		pid_t c = fork(); if (!c) { setpgid(0, 0); alarm(300); TestCtx x = { 0 }; t->f(&x, t->data); fflush(0); _exit(x.fails ? 1 : 0); }
		int st; while (waitpid(c, &st, 0) < 0 && errno == EINTR); kill(-c, SIGKILL);
		if (st) { dprintf(1, "FAIL %s (%s %d)\n", full, WIFSIGNALED(st) ? "signal" : "exit", WIFSIGNALED(st) ? WTERMSIG(st) : WEXITSTATUS(st)); bad++; } }
	dprintf(1, "ran %d failed %d\n", run, bad); return bad != 0; }

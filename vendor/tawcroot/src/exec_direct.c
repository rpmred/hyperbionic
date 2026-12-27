/* The new image's half of include/exec_direct.h. Runs on the initial stack,
 * below what the guest will get. */

#include <stddef.h>
#include <stdint.h>

#include "dispatch.h"
#include "exec_direct.h"
#include "handler.h"
#include "io.h"
#include "ipc.h"
#include "loader_elf.h"
#include "loader_exec.h"
#include "loader_jump.h"
#include "loader_map.h"
#include "loader_stack.h"
#include "path_scratch.h"
#include "pathcache.h"
#include "proctitle.h"
#include "raw_sys.h"
#include "shim.h"
#include "sigalt.h"
#include "signal_shadow.h"
#include "tawc_string.h"
#include "usercopy.h"
#include "stack_budget.h"

TAWCROOT_FRAME_CAP_EXEMPT

#define SIGSYS_BIT (1ULL << (31 - 1))
#define FAIL(code) tawc_exit_group(code)

uint64_t tawcroot_exec_dev;

void tawcroot_text_put(char *out, const void *in, size_t n)
{
	const uint8_t *p = (const uint8_t *)in;
	while (n > 0) {
		size_t k = n < 7 ? n : 7;
		uint8_t hi = 0x80;
		for (size_t i = 0; i < k; i++) {
			hi |= (uint8_t)((p[i] >> 7) << i);
			out[1 + i] = (char)(p[i] | 0x80);
		}
		out[0] = (char)hi;
		out += k + 1; p += k; n -= k;
	}
}

void tawcroot_text_get(void *out, const char *in, size_t n)
{
	uint8_t *p = (uint8_t *)out;
	while (n > 0) {
		size_t k = n < 7 ? n : 7;
		uint8_t hi = (uint8_t)in[0];
		for (size_t i = 0; i < k; i++)
			p[i] = (uint8_t)((in[1 + i] & 0x7f) |
					 ((hi >> i) & 1) << 7);
		in += k + 1; p += k; n -= k;
	}
}

int tawcroot_exec_direct_is_child(char *const *envp, size_t envc)
{
	return envc > 0 && envp[envc - 1][0] == TAWCROOT_EXEC_DIRECT_MARK[0] &&
	       tawc_starts_with(envp[envc - 1], TAWCROOT_EXEC_DIRECT_MARK);
}

static struct tawcroot_exec_direct g_st;

/* What src/hot.order puts between these is what every exec writes, with
 * the first path scratch slots used before it and the first trap's stack
 * after it: one call instead of a page fault each. */
static char g_hot_begin[16], g_hot_end[16];
#define HOT_BEFORE (2 * sizeof(struct tawcroot_path_scratch))

static void populate(void)
{
	uintptr_t page = tawcroot_host_page_size();
	uintptr_t lo = (uintptr_t)g_hot_begin, hi = (uintptr_t)g_hot_end;
	if (hi < lo || hi - lo > 64 * 1024) return;
	lo = (lo - HOT_BEFORE) & ~(page - 1);
	hi = (hi + TAWC_SIGALT_SLOT + page - 1) & ~(page - 1);
	(void)TAWC_RAW(TAWC_SYS_madvise, (long)lo, (long)(hi - lo),
		       23 /* MADV_POPULATE_WRITE */, 0, 0, 0);
}

static const char *load(int fd, uintptr_t *below,
			struct tawc_loader_placement *pl)
{
	static _Alignas(16) uint8_t pbuf[TAWC_LOADER_PHDR_MAX];
	static struct tawc_loader_image img;
	if (tawc_loader_read_image(fd, tawcroot_host_page_size(), pbuf, &img) != 0 ||
	    img.e_machine != TAWC_EM_HOST ||
	    tawc_loader_map_below(&img, fd, *below, pl) != 0 ||
	    pl->phdr_addr == 0)
		return "";
	if (*below && img.e_type == TAWC_ET_DYN) *below = pl->base;
	tawc_close(fd);
	return 0;
}

void tawcroot_exec_direct_child(int argc, char **argv, char **envp,
				size_t envc, void *auxv)
{
	populate();
	const char *const text = envp[envc - 1] + TAWCROOT_EXEC_DIRECT_MARK_LEN;
	tawcroot_text_get(&g_st, text, sizeof g_st);
	const uint32_t ns = g_st.n_strings;
	if (ns < 4 || (ns & 1) || ns > envc) FAIL(82);
	char **const ours = envp + (envc - ns);
	const char *path = ours[TAWC_ED_PATH];
	tawcroot_exec_dev = g_st.exec_dev;

	struct tawc_loader_aux_entry *aux = auxv;
	char *self = 0;
	for (; aux->a_type != TAWC_AT_NULL; aux++)
		if (aux->a_type == TAWC_AT_EXECFN)
			self = (char *)(uintptr_t)aux->a_val;
	if (!self) FAIL(82);
	/* It is the topmost string. */
	tawc_stack_end = ((uintptr_t)self | (TAWC_GUEST_PAGE - 1)) + 1;

	tawc_usercopy_works = 1;
	if (!tawcroot_view_adopt(&g_st.view,
				 (const char *const *)ours + TAWC_ED_VIEW))
		FAIL(91);
	tawcroot_linkstore_adopt(ours[TAWC_ED_STORE], &g_st.store);
	uintptr_t below = tawcroot_pathcache_adopt(g_st.cache_fd);
	if (!below) tawcroot_path_memoize_well_known();
	tawcroot_shim_adopt(g_st.shim_fd);
	tawcroot_dispatch_init();
	if (tawcroot_install_handler() != 0) FAIL(94);
	tawcroot_adopt_self_and_exe(self, ours[TAWC_ED_EXE]);
	if (!ours[TAWC_ED_EXE][0]) tawcroot_set_guest_exe(g_st.exe_fd, path);

	stack_t none = { .ss_flags = SS_DISABLE };
	tawc_sigalt_ensure(&none, tawc_sigalt_apply_kernel);
	{
		uint64_t mask = g_st.sigmask & ~SIGSYS_BIT;
		const int blocked = mask != g_st.sigmask;
		if (tawc_sigshadow_unusual(mask, blocked))
			tawc_sigshadow_mask_set(
				(int)TAWC_RAW(TAWC_SYS_gettid, 0, 0, 0, 0, 0, 0),
				mask, blocked);
		(void)TAWC_RAW(TAWC_SYS_rt_sigprocmask, 2 /* SIG_SETMASK */,
			       (long)&mask, 0, 8, 0, 0);
	}
	tawcroot_identity_load(&g_st.identity);
	tawcroot_ipc_set_key(g_st.ipc_key_dev, g_st.ipc_key_ino);
	if (g_st.ipc_fd >= 0) tawcroot_ipc_after_exec(g_st.ipc_fd);

	/* ld.so first, on top, as the kernel would have it. */
	struct tawc_loader_placement exe, ld = { 0 };
	if (g_st.interp_fd >= 0 && load(g_st.interp_fd, &below, &ld)) FAIL(69);
	if (load(g_st.exe_fd, &below, &exe)) FAIL(68);
	tawcroot_proctitle_comm(path);

	/* AT_EXECFN: the guest's path, over ours if it fits. */
	static char execfn[4096];
	size_t pl = tawc_strlen(path) + 1, sl = tawc_strlen(self) + 1;
	char *fn = pl <= sl ? self : execfn;
	if (pl > sl && pl > sizeof execfn) FAIL(82);
	memcpy(fn, path, pl);
	if (fn == self) memset(self + pl, 0, sl - pl);

	for (aux = auxv; aux->a_type != TAWC_AT_NULL; aux++) {
		uint64_t v;
		switch (aux->a_type) {
		case TAWC_AT_PHDR:   v = exe.phdr_addr; break;
		case TAWC_AT_PHENT:  v = exe.phentsize; break;
		case TAWC_AT_PHNUM:  v = exe.phnum; break;
		case TAWC_AT_ENTRY:  v = exe.entry; break;
		case TAWC_AT_BASE:   v = ld.base; break;
		case TAWC_AT_UID:    v = g_st.identity.ruid; break;
		case TAWC_AT_EUID:   v = g_st.identity.euid; break;
		case TAWC_AT_GID:    v = g_st.identity.rgid; break;
		case TAWC_AT_EGID:   v = g_st.identity.egid; break;
		case TAWC_AT_SECURE: v = 0; break;
		case TAWC_AT_EXECFN: v = (uint64_t)(uintptr_t)fn; break;
		default: continue;
		}
		aux->a_val = v;
	}

	/* Our strings go: blanked, then argc, argv and envp moved up over
	 * their slots. An even number, so sp stays 16-aligned. */
	char *lo = ours[0];
	char *hi = envp[envc - 1] + tawc_strlen(envp[envc - 1]);
	memset(lo, 0, (size_t)(hi - lo));
	uintptr_t *sp = (uintptr_t *)argv - 1;
	memmove(sp + ns, sp,
		((size_t)argc + 2 + (envc - ns)) * sizeof(uintptr_t));
	tawc_loader_jump((uintptr_t)(sp + ns),
			 g_st.interp_fd >= 0 ? ld.entry : exe.entry);
}

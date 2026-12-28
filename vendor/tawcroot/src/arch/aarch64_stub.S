/* aarch64 raw syscall stub + program entry.
 *
 * Mirror of x86_64_stub.S — see that file for the contract on each
 * exported symbol (tawcroot_raw_syscall{,_insn,_ret}, _start) and why
 * the labels are positioned exactly where they are.
 *
 * AAPCS64 args: x0..x7 + stack
 * Linux aarch64 syscall: x8 (nr), x0..x5 (args)
 *
 * tawcroot_raw_syscall(nr, a, b, c, d, e, f):
 *   x0 = nr   x1 = a    x2 = b    x3 = c
 *   x4 = d    x5 = e    x6 = f
 * Shift order: nr first (frees x0), then args 1..5, finally f from x6
 * into x5. Each move clobbers a register only after its previous use.
 */

#include "handoff_nr.h"
#ifdef TAWC_STACK_CALLS
#include <asm/unistd.h>
#endif

	.text

	.global tawcroot_raw_syscall
	.hidden tawcroot_raw_syscall
	.type   tawcroot_raw_syscall, %function
tawcroot_raw_syscall:
	mov     x8, x0               /* nr  -> x8                            */
	mov     x0, x1               /* a   -> x0                            */
	mov     x1, x2               /* b   -> x1                            */
	mov     x2, x3               /* c   -> x2                            */
	mov     x3, x4               /* d   -> x3                            */
	mov     x4, x5               /* e   -> x4                            */
	mov     x5, x6               /* f   -> x5                            */
	.global tawcroot_raw_syscall_insn
	.hidden tawcroot_raw_syscall_insn
tawcroot_raw_syscall_insn:
	svc     #0
	.global tawcroot_raw_syscall_ret
	.hidden tawcroot_raw_syscall_ret
tawcroot_raw_syscall_ret:
	ret
	.size tawcroot_raw_syscall, .-tawcroot_raw_syscall

	/* The same as the guest would: from an address that traps. */
	.global tawcroot_trapping_syscall
	.hidden tawcroot_trapping_syscall
	.type   tawcroot_trapping_syscall, %function
tawcroot_trapping_syscall:
	mov     x8, x0
	mov     x0, x1
	mov     x1, x2
	mov     x2, x3
	mov     x3, x4
	mov     x4, x5
	mov     x5, x6
	svc     #0
	ret
	.size tawcroot_trapping_syscall, .-tawcroot_trapping_syscall

	/* Handoff trampoline: see the x86_64 twin. The result stays in
	 * x0, which the kernel's seccomp rollback leaves in place for the
	 * marker trap. */
	.global tawcroot_handoff_insn
	.hidden tawcroot_handoff_insn
	.type   tawcroot_handoff_insn, %function
tawcroot_handoff_insn:
	svc     #0
	.global tawcroot_handoff_ret
	.hidden tawcroot_handoff_ret
tawcroot_handoff_ret:
	mov     x8, #TAWC_HANDOFF_MARKER_NR
	svc     #0
	.global tawcroot_handoff_marker_ret
	.hidden tawcroot_handoff_marker_ret
tawcroot_handoff_marker_ret:
	brk     #0
	.size tawcroot_handoff_insn, .-tawcroot_handoff_insn

	/* clone3 as clone(2), in guest context (syscalls_ipc.c). The guest's
	 * registers but x0..x4 and x8 (the call), x16 (signals the child
	 * must reset, bit sig - 1) and x17 (the guest's PC after its svc:
	 * `ret`, not `br`, so BTI pages take it). The child is on its own
	 * stack, or a vfork child on the shared one, below SP either way. */
	.global tawcroot_clone3_insn
	.hidden tawcroot_clone3_insn
	.type   tawcroot_clone3_insn, %function
tawcroot_clone3_insn:
	svc     #0
	cbnz    x0, 1f
	cbz     x16, 1f
	stp     x17, x30, [sp, #-144]!
	stp     x1, x2, [sp, #16]
	stp     x3, x4, [sp, #32]
	stp     x5, x6, [sp, #48]
	stp     x7, x8, [sp, #64]
	stp     x9, x10, [sp, #80]
	stp     x11, x12, [sp, #96]
	stp     x13, x14, [sp, #112]
	str     x15, [sp, #128]
	mov     x0, x16
	bl      tawcroot_reset_signals
	ldr     x15, [sp, #128]
	ldp     x13, x14, [sp, #112]
	ldp     x11, x12, [sp, #96]
	ldp     x9, x10, [sp, #80]
	ldp     x7, x8, [sp, #64]
	ldp     x5, x6, [sp, #48]
	ldp     x3, x4, [sp, #32]
	ldp     x1, x2, [sp, #16]
	ldp     x17, x30, [sp], #144
	mov     x0, xzr
1:	ret     x17
	.size tawcroot_clone3_insn, .-tawcroot_clone3_insn

#ifdef TAWC_STACK_CALLS
	/* Entry from the stack-argument syscall wrapper in shim.c. Its
	 * x0..x5 are about to be loaded, x8 is the number, x5 points back
	 * into the stub. There is NO space below guest SP. Never call C or
	 * switch SP with guest signals open. Never wait for another thread.
	 * An interrupted claim abandoned by longjmp, or a fork from another
	 * thread, can lose a slot. Exhaustion takes the original svc. */
	.bss
	.balign 64
.Lslots:
	.skip   8 * 16384
	.section .rodata
	.balign 8
.Lblocked:
	.quad   ~(1 << 30)            /* leave SIGSYS available */
	.text
	.global tawcroot_stack_call
	.hidden tawcroot_stack_call
	.type   tawcroot_stack_call, %function
tawcroot_stack_call:
	cmp     x8, #__NR_openat
	b.eq    0f
	cmp     x8, #__NR_newfstatat
	b.eq    0f
	cmp     x8, #__NR_fstat
	b.eq    0f
	cmp     xzr, xzr
	ret     x5
0:
	adrp    x4, .Lslots
	add     x4, x4, :lo12:.Lslots
	mov     w2, #8
	mov     w3, #1
1:	ldaxr   w0, [x4]
	cbnz    w0, 2f
	stxr    w1, w3, [x4]
	cbz     w1, 3f
2:	add     x4, x4, #16384
	subs    w2, w2, #1
	b.ne    1b
	clrex
	ret     x5                    /* Z set: reload arguments and trap */
3:	/* Header at the foot of the slot. Keep everything needed for
	 * restoration off the guest stack, including the saved mask. */
	stp     x30, x5, [x4, #16]
	mov     x0, sp
	stp     x8, x0, [x4, #32]
	mov     x0, #2                /* SIG_SETMASK */
	adrp    x1, .Lblocked
	add     x1, x1, :lo12:.Lblocked
	add     x2, x4, #8
	mov     x3, #8
	mov     x8, #__NR_rt_sigprocmask
	bl      tawcroot_raw_syscall_insn
	cbnz    x0, 5f
	/* x6..x18 must survive the C ABI. x19..x29 are callee-saved. */
	stp     x6, x7, [x4, #48]
	stp     x9, x10, [x4, #64]
	stp     x11, x12, [x4, #80]
	stp     x13, x14, [x4, #96]
	stp     x15, x16, [x4, #112]
	stp     x17, x18, [x4, #128]
	/* Preserve the inputs even if the kernel writes over an argument. */
	ldp     x0, x1, [sp, #16]
	ldp     x2, x3, [sp, #32]
	stp     x0, x1, [x4, #160]
	stp     x2, x3, [x4, #176]
	ldp     x0, x1, [sp, #48]
	stp     x0, x1, [x4, #192]
	ldr     x0, [x4, #32]
	str     x0, [x4, #152]
	add     x0, x4, #152
	add     sp, x4, #16384
	mov     x1, xzr
	bl      tawcroot_dispatch_call
	sub     x4, sp, #16384
	str     x0, [x4, #144]
	ldr     x0, [x4, #40]
	mov     sp, x0
	ldp     x6, x7, [x4, #48]
	ldp     x9, x10, [x4, #64]
	ldp     x11, x12, [x4, #80]
	ldp     x13, x14, [x4, #96]
	ldp     x15, x16, [x4, #112]
	ldp     x17, x18, [x4, #128]
	mov     x0, #2
	add     x1, x4, #8
	mov     x2, xzr
	mov     x3, #8
	mov     x8, #__NR_rt_sigprocmask
	bl      tawcroot_raw_syscall_insn
	/* Valid saved mask. As in by_handler, restore before returning. */
	ldr     x0, [x4, #144]
	mov     x1, #0x8000000000000000
	add     x1, x1, #1            /* TAWCROOT_RV_TRAP */
	cmp     x0, x1
	ldp     x1, x2, [x4, #168]
	b       6f
5:	cmp     xzr, xzr
6:	ldp     x30, x5, [x4, #16]
	ldr     x8, [x4, #32]
	/* x3/x4 are reloaded by the stub. Release only after leaving SP. */
	stlr    wzr, [x4]
	ret     x5
	.size tawcroot_stack_call, .-tawcroot_stack_call
#endif

	/* fastcall.h: from a shim's stubs. x30 is the way back, x16/x17 are
	 * on the stack, and all but x0 must be as an svc leaves it. */
	.global tawcroot_fast_ld
	.hidden tawcroot_fast_ld
	.type   tawcroot_fast_ld, %function
tawcroot_fast_ld:
	mov     x17, #1
	b       2f
	.size tawcroot_fast_ld, .-tawcroot_fast_ld
	.global tawcroot_fast
	.hidden tawcroot_fast
	.type   tawcroot_fast, %function
tawcroot_fast:
	mov     x17, xzr
2:	lsr     x16, x8, #9          /* TAWC_FAST_NRS */
	cbnz    x16, 5f
	adrp    x16, tawcroot_fast_nr
	add     x16, x16, :lo12:tawcroot_fast_nr
	ldrb    w16, [x16, x8]
	cbz     w16, 5f
	stp     x29, x30, [sp, #-160]!
	mov     x29, sp
	stp     x0, x1, [sp, #16]
	stp     x2, x3, [sp, #32]
	stp     x4, x5, [sp, #48]
	stp     x6, x7, [sp, #64]
	stp     x8, x9, [sp, #80]
	stp     x10, x11, [sp, #96]
	stp     x12, x13, [sp, #112]
	stp     x14, x15, [sp, #128]
	mrs     x16, nzcv
	str     x16, [sp, #144]
	add     x0, sp, #16
	mov     x1, x17
	bl      tawcroot_fast_call
	ldr     x16, [sp, #144]
	msr     nzcv, x16
	mov     x17, x1
	cbnz    x17, 3f
	ldr     x0, [sp, #16]
3:	ldr     x1, [sp, #24]
	ldp     x2, x3, [sp, #32]
	ldp     x4, x5, [sp, #48]
	ldp     x6, x7, [sp, #64]
	ldp     x8, x9, [sp, #80]
	ldp     x10, x11, [sp, #96]
	ldp     x12, x13, [sp, #112]
	ldp     x14, x15, [sp, #128]
	ldp     x29, x30, [sp], #160
	cbnz    x17, 4f
5:	ldp     x16, x17, [sp], #16
	svc     #0                   /* not an allowlisted address */
	ret
4:	ldp     x16, x17, [sp], #16
	ret
	.size tawcroot_fast, .-tawcroot_fast

	/* A function call, in and out: only x0..x7, x17 and x30 matter. */
	.global tawcroot_fast_cancel
	.hidden tawcroot_fast_cancel
	.type   tawcroot_fast_cancel, %function
tawcroot_fast_cancel:
	lsr     x9, x1, #9
	cbnz    x9, 1f
	adrp    x9, tawcroot_fast_nr
	add     x9, x9, :lo12:tawcroot_fast_nr
	ldrb    w9, [x9, x1]
	cbz     w9, 1f
	ldr     w9, [x0]
	tbnz    w9, #3, 1f           /* TCB_CANCELED_BIT */
	stp     x29, x30, [sp, #-176]!
	mov     x29, sp
	stp     x2, x3, [sp, #16]
	stp     x4, x5, [sp, #32]
	stp     x6, x7, [sp, #48]
	str     x1, [sp, #80]        /* r[8] */
	stp     x0, x17, [sp, #160]
	add     x0, sp, #16
	mov     x1, xzr
	bl      tawcroot_fast_call
	cbnz    x1, 2f
	ldp     x0, x17, [sp, #160]
	ldr     x1, [sp, #80]
	ldp     x2, x3, [sp, #16]
	ldp     x4, x5, [sp, #32]
	ldp     x6, x7, [sp, #48]
	ldp     x29, x30, [sp], #176
1:	br      x17
2:	ldp     x29, x30, [sp], #176
	ret
	.size tawcroot_fast_cancel, .-tawcroot_fast_cancel

	/* tawcroot_raw_syscall_off_stack(nr, a, b, release) — see
	 * raw_sys.h and the x86_64 twin. The stub's `ret` goes through
	 * x30, so SP just has to point somewhere off the altstack; this
	 * function never touches the stack at all, so the `release` byte
	 * can be zeroed anywhere before the syscall. */
	.global tawcroot_raw_syscall_off_stack
	.hidden tawcroot_raw_syscall_off_stack
	.type   tawcroot_raw_syscall_off_stack, %function
tawcroot_raw_syscall_off_stack:
	mov     x9, sp
	mov     x10, x30
	mov     x8, x0
	mov     x0, x1
	mov     x1, x2
	cbz     x3, 1f
	stlrb   wzr, [x3]
1:	adrp    x11, .Loff_stack_sp
	add     x11, x11, :lo12:.Loff_stack_sp
	mov     sp, x11
	adr     x30, 2f
	b       tawcroot_raw_syscall_insn
2:	mov     sp, x9
	ret     x10
	.size tawcroot_raw_syscall_off_stack, .-tawcroot_raw_syscall_off_stack

	.section .rodata
	.balign 16
.Loff_stack_sp:
	.quad   0, 0
	.text

	/* Initial stack (sp on entry):
	 *   [sp+0]   argc
	 *   [sp+8]   argv[0]
	 *   ...
	 * AAPCS requires sp 16-byte aligned, which the kernel guarantees.
	 * Frame-pointer (x29) and link-register (x30) are zeroed for stack
	 * unwinder sanity.
	 */
	.global _start
	.hidden _start
	.type   _start, %function
_start:
	mov     x29, xzr
	mov     x30, xzr
	ldr     x0, [sp]             /* argc                                 */
	add     x1, sp, #8           /* argv                                 */
	bl      tawcroot_main
	/* If tawcroot_main returns, exit_group(0) hard. */
	mov     x8, #94              /* SYS_exit_group                       */
	mov     x0, xzr
	svc     #0
	brk     #0
	.size _start, .-_start

	/* rt_sigaction(SA_RESTORER) trampoline: arm64's setup_return
	 * returns through sa_restorer when SA_RESTORER is set (the vDSO
	 * one only otherwise), so this is what runs after the handler.
	 * rt_sigreturn is never trapped. */
	.global tawcroot_sigreturn_trampoline
	.hidden tawcroot_sigreturn_trampoline
	.type   tawcroot_sigreturn_trampoline, %function
tawcroot_sigreturn_trampoline:
	mov     x8, #139             /* SYS_rt_sigreturn                       */
	svc     #0
	brk     #0                    /* unreachable                            */
	.size tawcroot_sigreturn_trampoline, .-tawcroot_sigreturn_trampoline

	.section .note.GNU-stack,"",%progbits

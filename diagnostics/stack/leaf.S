/* Same syscall twice. Moving one load makes the control ineligible. */
.text
.global invoke
.type invoke, %function
invoke:
    stp x19,x30,[sp,#-16]!
    mov x19,sp
    mov sp,x0
    cbz x1,1f
    bl leaf
    b 2f
1:  bl control
2:  mov sp,x19
    ldp x19,x30,[sp],#16
    ret

.macro wrapper name, eligible
.p2align 4
.type \name, %function
\name:
    ldr x8,[sp,#8]
    ldr x0,[sp,#16]
.if \eligible
    ldr x1,[sp,#24]
    ldr x2,[sp,#32]
.else
    ldr x2,[sp,#32]
    ldr x1,[sp,#24]
.endif
    ldr x3,[sp,#40]
    ldr x4,[sp,#48]
    ldr x5,[sp,#56]
    svc #0
    cmn x0,#4095
    b.lo 1f
    mov x4,#-1
    str x4,[sp,#64]
    str xzr,[sp,#72]
    neg x0,x0
    str x0,[sp,#80]
    ret
1:  str x0,[sp,#64]
    str x1,[sp,#72]
    str xzr,[sp,#80]
    ret
.endm
wrapper leaf,1
wrapper control,0
.section .note.GNU-stack,"",%progbits

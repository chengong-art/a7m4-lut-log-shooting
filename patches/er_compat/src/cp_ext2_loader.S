/*
 * Shared CP 32 KB Permanent RX Expansion Loader (0x02AF8000..0x02B00000)
 * for Latest XC 60489debb + Phase 10 Cine EI + ER M20 + ER M18 on Sony ILCE-7M4 (6.02).
 *
 * Lives in 0x01045D00..0x01045DF0 (already mapped RX attr=14 by XC cp_boot.S 0x01044000..0x01046000).
 *
 * 1. cp_ext2_boot_copy (ARM, pre-MMU cold boot, chained from XC k60_data_boot_helper 0x010441CC
 *    `bx lr` -> `b 0x01045D00`, with r10 = 0x00128000, r0=0, r1=0x400, r6=[r4,#0x170], lr=0x1086E4):
 *      - Copies 32 KB (0x8000) from ROM file 0x00F44000 (r10 + 0x00F24000) to carved-out
 *        top of SOLID DRAM PA/VA 0x02AF8000 (r10 + 0x029D0000; 0x00D6EEB4 shrunk 0x029D8000 -> 0x029D0000).
 *      - Cleans D-cache lines on 0x02AF8000..0x02B00000 before MMU enable & secondary core release.
 *      - Restores all registers & APSR untouched and returns via `bx lr` to 0x001086E4.
 *
 * 2. cp_ext2_post_mmu_init (ARM, hooked at 0x00574D30 `BL 0x005788D0`, single core, IRQs off):
 *      - Calls stock 0x005788D0.
 *      - Calls SOLID mmu_map 0x005821C8(0x0147A2A8, 0x02AF8000, 0x8000, 0x02AF8000, 0x0F, 1, -1)
 *        to map 0x02AF8000..0x02B00000 permanently RX (AP=7, XN=0) before any RTOS task starts.
 *      - 0x02AF8000..0x02AFBFFF (16 KB) -> ER M20 Waveform V2 CP
 *      - 0x02AFC000..0x02AFFFFF (16 KB) -> ER M18 LCD Display Calibration CP
 */
.syntax unified
.arch armv7-a
.arm

.section .text.cp_ext2_loader,"ax",%progbits
.balign 4

.global cp_ext2_boot_copy
.type cp_ext2_boot_copy,%function
cp_ext2_boot_copy:
    push    {r0-r5, lr}
    mrs     r4, apsr
    /* Copy 32 KB (0x8000) from ROM file 0x00F44000 (r10+0x00F24000) to PA 0x02AF8000 (r10+0x029D0000). */
    ldr     r0, =0x00f24000
    add     r0, r0, r10
    ldr     r1, =0x029d0000
    add     r1, r1, r10
    mov     r5, r1
    add     r2, r1, #0x8000
1:  ldr     r3, [r0], #4
    str     r3, [r1], #4
    cmp     r1, r2
    blo     1b
    /* Clean D-cache lines before MMU enable & secondary core release. */
    mov     r0, r5
2:  mcr     p15, 0, r0, c7, c10, 1
    add     r0, r0, #32
    cmp     r0, r2
    blo     2b
    dsb     sy
    msr     apsr_nzcvqg, r4
    pop     {r0-r5, lr}
    bx      lr

.balign 4
.global cp_ext2_post_mmu_init
.type cp_ext2_post_mmu_init,%function
cp_ext2_post_mmu_init:
    push    {r0-r3, r12, lr}
    ldr     r12, =0x005788d0
    blx     r12
    sub     sp, sp, #16
    mov     r0, #0x0f               /* attr = RX (AP=7, XN=0) */
    str     r0, [sp, #0]
    mov     r0, #1
    str     r0, [sp, #4]
    mvn     r0, #0
    str     r0, [sp, #8]
    ldr     r0, =0x0147a2a8         /* SOLID MMU context */
    ldr     r1, =0x02af8000         /* VA */
    mov     r2, #0x8000             /* 32 KB */
    mov     r3, r1                  /* PA = VA */
    ldr     r12, =0x005821c8        /* SOLID mmu_map */
    blx     r12
    add     sp, sp, #16
    pop     {r0-r3, r12, pc}
.ltorg
.section .note.GNU-stack,"",%progbits

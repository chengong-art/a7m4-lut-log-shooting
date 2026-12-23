/*
 * M18 Display Color Calibration CP bridges & trampolines for Latest XC 60489debb.
 *
 * Bridges (40 B in .text.dcal_bridges @ 0x01045E80..0x01045FFF, within XC's mapped RX tail):
 *   - 0x003042E8 -> dcal_cmd4000_main_bridge -> dcal_cmd4000_main_tramp -> stock 0x003042EC|1
 *   - 0x0030C414 -> dcal_cmd4000_pre_bridge  -> dcal_cmd4000_pre_tramp  -> stock 0x0030C418|1
 *   - 0x00AC25E2 -> dcal_vph_rgb_gain_bridge -> dcal_vph_rgb_gain_tramp (passes r4=disp)
 *   - 0x004C06EC -> dcal_vph_mtx2_bridge     -> dcal_vph_mtx2_tramp     (passes r4=disp)
 *   - 0x004C06FC -> dcal_vph_gamma_bridge    -> dcal_vph_gamma_tramp    (passes r4=disp)
 *
 * Trampolines + dcal_cp.c live at 0x02AFC000..0x02AFFFFF (mapped RX by shared cp_ext2_loader).
 */
.syntax unified
.arch armv7-a
.thumb

.section .text.dcal_bridges,"ax",%progbits
.balign 4

.global dcal_cmd4000_main_bridge
.type dcal_cmd4000_main_bridge,%function
.thumb_func
dcal_cmd4000_main_bridge:
    ldr.w pc, 1f
    .balign 4
1:  .word dcal_cmd4000_main_tramp

.global dcal_cmd4000_pre_bridge
.type dcal_cmd4000_pre_bridge,%function
.thumb_func
dcal_cmd4000_pre_bridge:
    ldr.w pc, 1f
    .balign 4
1:  .word dcal_cmd4000_pre_tramp

.global dcal_vph_rgb_gain_bridge
.type dcal_vph_rgb_gain_bridge,%function
.thumb_func
dcal_vph_rgb_gain_bridge:
    ldr.w pc, 1f
    .balign 4
1:  .word dcal_vph_rgb_gain_tramp

.global dcal_vph_mtx2_bridge
.type dcal_vph_mtx2_bridge,%function
.thumb_func
dcal_vph_mtx2_bridge:
    ldr.w pc, 1f
    .balign 4
1:  .word dcal_vph_mtx2_tramp

.global dcal_vph_gamma_bridge
.type dcal_vph_gamma_bridge,%function
.thumb_func
dcal_vph_gamma_bridge:
    ldr.w pc, 1f
    .balign 4
1:  .word dcal_vph_gamma_tramp

.section .text.dcal_tramps,"ax",%progbits
.balign 4

/* Stock 0x003042E8 prologue: f0 b5 03 af = push {r4, r5, r6, r7, lr}; add r7, sp, #12 */
.global dcal_cmd4000_main_tramp
.type dcal_cmd4000_main_tramp,%function
.thumb_func
dcal_cmd4000_main_tramp:
    push {r0, r1, r2, r3, ip, lr}
    bl dcal_is_req
    cbz r0, .Ldcal_main_chain
    ldr r0, [sp, #0]
    bl dcal_handle_cmd4000
    add sp, sp, #20
    pop {pc}
.Ldcal_main_chain:
    pop {r0, r1, r2, r3, ip, lr}
    push {r4, r5, r6, r7, lr}
    add r7, sp, #12
    ldr.w pc, 1f
    .balign 4
1:  .word 0x003042ED

/* Stock 0x0030C414 prologue: f0 b5 03 af = push {r4, r5, r6, r7, lr}; add r7, sp, #12 */
.global dcal_cmd4000_pre_tramp
.type dcal_cmd4000_pre_tramp,%function
.thumb_func
dcal_cmd4000_pre_tramp:
    push {r0, r1, r2, r3, ip, lr}
    bl dcal_is_req
    cbz r0, .Ldcal_pre_chain
    movs r0, #0
    add sp, sp, #20
    pop {pc}
.Ldcal_pre_chain:
    pop {r0, r1, r2, r3, ip, lr}
    push {r4, r5, r6, r7, lr}
    add r7, sp, #12
    ldr.w pc, 1f
    .balign 4
1:  .word 0x0030C419

/* 0x00AC25E2: bl 0x00AC7B6E(r0=R, r1=G, r2=B, r3=phys_ch), r4=logical_disp */
.global dcal_vph_rgb_gain_tramp
.type dcal_vph_rgb_gain_tramp,%function
.thumb_func
dcal_vph_rgb_gain_tramp:
    push {r4, lr}
    sub sp, sp, #8
    str r4, [sp, #0]
    bl dcal_hook_rgb_gain
    add sp, sp, #8
    pop {r4, pc}

/* 0x004C06EC: bl 0x00AC7BC0(r0=mtx9, r1=phys_ch), r4=logical_disp */
.global dcal_vph_mtx2_tramp
.type dcal_vph_mtx2_tramp,%function
.thumb_func
dcal_vph_mtx2_tramp:
    push {r4, lr}
    mov r2, r4
    bl dcal_hook_mtx2
    pop {r4, pc}

/* 0x004C06FC: bl 0x00AC7CC0(r0=gam49x3, r1=phys_ch), r4=logical_disp */
.global dcal_vph_gamma_tramp
.type dcal_vph_gamma_tramp,%function
.thumb_func
dcal_vph_gamma_tramp:
    push {r4, lr}
    mov r2, r4
    bl dcal_hook_gamma
    pop {r4, pc}

/*
 * M18 Display Color Calibration AP assembly hooks for Latest XC 60489debb (AArch64 PIC/ASLR-safe).
 * Zero relocations, pure Cortex-A53 ARMv8.0, zero overlap with Latest XC / Cine EI / ER C1 / ER M20.
 */
    .text
    .balign 4

/* 1. Menu commit bypass @ stock 0x01c155e0 (replaces `ldr x0, [x19]`):
 *    Skip stock PRM 0x809 (VF HDR Display) 0x01c0a2dc + 0x0256dee8 commit side effects
 *    when x20 == leaf_0x42c (0x05933850); jump directly to 0x01c15604 (calls port_dcal_menu_commit). */
    .global port_dcal_menu_commit_bypass
    .type port_dcal_menu_commit_bypass, %function
port_dcal_menu_commit_bypass:
    adrp x16, dcal_menu_leaf_va
    add  x16, x16, :lo12:dcal_menu_leaf_va
    cmp  x20, x16
    b.eq 1f
    ldr  x0, [x19]
    b    dcal_menu_commit_orig_ret
1:
    b    dcal_menu_commit_skip_ret
    .size port_dcal_menu_commit_bypass, .-port_dcal_menu_commit_bypass

/* 2. ap_infra_exec_wait (0x035ed6e0) sync serialization hooks (ER 6.12 deadlock fix):
 *    - 0x035ed798 (replaces `cbz x22, #0x35ed858`): lock dcal_infra_sync_mtx before RB-tree insert.
 *    - 0x035ed8e4 (replaces `bl #0x183b730`): unlock dcal_infra_sync_mtx after stock mutex unlock. */
    .global port_dcal_infra_sync_enter
    .type port_dcal_infra_sync_enter, %function
port_dcal_infra_sync_enter:
    cbz  x22, 1f
    adrp x0, dcal_infra_sync_mtx
    add  x0, x0, :lo12:dcal_infra_sync_mtx
    adrp x16, stock_mutex_lock_183b6d4
    add  x16, x16, :lo12:stock_mutex_lock_183b6d4
    blr  x16
    b    infra_sync_enter_cont
1:
    b    infra_sync_skip_rbtree
    .size port_dcal_infra_sync_enter, .-port_dcal_infra_sync_enter

    .global port_dcal_infra_sync_exit
    .type port_dcal_infra_sync_exit, %function
port_dcal_infra_sync_exit:
    stp  x29, x30, [sp, #-32]!
    mov  x29, sp
    adrp x16, stock_unique_lock_dtor_183b730
    add  x16, x16, :lo12:stock_unique_lock_dtor_183b730
    blr  x16
    cbz  x22, 1f
    adrp x8, dcal_infra_sync_mtx
    add  x8, x8, :lo12:dcal_infra_sync_mtx
    str  x8, [sp, #16]
    add  x0, sp, #16
    adrp x16, stock_unique_lock_dtor_183b730
    add  x16, x16, :lo12:stock_unique_lock_dtor_183b730
    blr  x16
1:
    ldp  x29, x30, [sp], #32
    ret
    .size port_dcal_infra_sync_exit, .-port_dcal_infra_sync_exit

/* 3. Sony CMD 0x4000 epilogue @ 0x035f8e44 (replaces `ldp x19, x20, [sp, #0x10]`):
 *    At 0x035f8e44, w0 == 0 iff CP replied 0x0000f000 (CP_REPLY_OK).
 *    When w0 == 0, triggers dcal_on_cp_reply_ok() (starts 50Hz worker if needed + ap_dcal_on_cp_ready),
 *    then replays the exact stock 3-instruction epilogue. */
    .global port_dcal_cp_cmd4000_post
    .type port_dcal_cp_cmd4000_post, %function
port_dcal_cp_cmd4000_post:
    cbnz w0, 1f
    stp  x29, x30, [sp, #-32]!
    mov  x29, sp
    str  x0, [sp, #16]
    bl   dcal_on_cp_reply_ok
    ldr  x0, [sp, #16]
    ldp  x29, x30, [sp], #32
1:
    ldp  x19, x20, [sp, #0x10]
    ldp  x29, x30, [sp], #0x50
    ret
    .size port_dcal_cp_cmd4000_post, .-port_dcal_cp_cmd4000_post

    .bss
    .balign 8
    .global dcal_infra_sync_mtx
dcal_infra_sync_mtx:
    .space 64

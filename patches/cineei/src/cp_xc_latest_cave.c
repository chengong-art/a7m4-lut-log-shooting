#include <stdint.h>

/* Rebased Latest XC (60489debb, CPAPP-B.BIN sha256 9a1a0e03...) addresses */
#define CP_LOCK_MTX_ADDR          0x00549F50u /* ARM mode (bit0=0) */
#define CP_UNLOCK_MTX_ADDR        0x00549908u /* ARM mode (bit0=0) */
#define XC_UIPC_CTL_ADDR          0x01567621u /* Thumb mode (bit0=1) */
#define XC_BYPASS_HOOK_ADDR       0x01567475u /* Thumb mode (bit0=1) */
#define XC_MMIO_WRITE_ADDR        0x01564B4Du /* Thumb mode (bit0=1) */
#define XC_SH1100_OK_ADDR         0x01564C6Du /* Thumb mode (bit0=1) */
#define XC_HANDLE_TO_CH_ADDR      0x01564CD9u /* Thumb mode (bit0=1): NEW ABI returns ch (0..6, or 8 on err) */

#define CP_DESIRED_EI_PACKED      ((volatile uint32_t *)0x010FE668u) /* snapshot+0x98 atomic (1<<31)|ei */
#define CP_DESIRED_EI_DIAG_VAL    ((volatile uint32_t *)0x010FE66Cu) /* snapshot+0x9C diag mirror */
#define CP_DESIRED_DISP_MODE      ((volatile uint32_t *)0x010FF168u) /* snapshot+0xB98 (0=PPLUT/REC, !=0=DisplayLUT) */
#define CP_MLUT_FW_STATE          ((volatile uint32_t *)0x01451B0Cu)
#define CP_MLUT_EI_CACHE_LEGACY   ((volatile uint32_t *)0x01451B14u)
#define CP_MLUT_BASE_CACHE_LEGACY ((volatile uint32_t *)0x01451B18u)
/* Relocated off 0x01567FC0 (now XC A7M4_CP_MLUT_VEF_MASK_VA)! */
#define CP_MLUT_VEF_MASK          ((volatile uint32_t *)0x01567FC0u) /* bits [3:0] = active VEF playback ch 0..3 */
#define CP_MLUT_EI_DIAG           ((volatile uint32_t *)0x01567F60u)
#define CP_MLUT_DIAG5             ((volatile uint32_t *)0x01567FE4u)

static const uint8_t k60_mlut_ch_mask[7] = { 1u, 2u, 4u, 8u, 15u, 3u, 12u };

static inline uint32_t is_vef_playback_ch(uint32_t ch) {
    if (ch > 6u) {
        return 0u;
    }
    uint32_t m = k60_mlut_ch_mask[ch];
    return (((*CP_MLUT_VEF_MASK) & m) == m) ? 1u : 0u;
}

typedef struct {
    uint32_t valid;
    uint32_t eff_ei;
    uint32_t eff_base;
} ch_ei_cache_t;

/* 7 channels * 12 bytes = 84 bytes in zeroed high-cave RAM (0x01567F00..0x01567F54) */
#define CP_CH_CACHE ((volatile ch_ei_cache_t *)0x01567F00u)

typedef int (*fn_mtx_t)(uint32_t mtx_id);
typedef void (*fn_uipc_t)(const uint32_t *msg);
typedef void (*fn_bypass_t)(uint32_t *bypass_out4, uint32_t ch, const void *cfg);
typedef void (*fn_mmio_t)(uint32_t ch, uint32_t reg_off, uint32_t val);
typedef uint32_t (*fn_sh1100_t)(uint32_t ch);
typedef uint32_t (*fn_h2ch_t)(const uint32_t *handle_ptr);

static inline void dmb_sy(void) { __asm__ volatile("dmb sy" ::: "memory"); }
static inline void dsb_sy(void) { __asm__ volatile("dsb sy" ::: "memory"); }

static uint32_t udiv32(uint32_t num, uint32_t den) {
    uint32_t q = 0;
    uint32_t r = 0;
    for (int i = 31; i >= 0; --i) {
        r = (r << 1) | ((num >> (uint32_t)i) & 1u);
        if (r >= den) {
            r -= den;
            q |= (1u << (uint32_t)i);
        }
    }
    return q;
}

static void sync_cache_after_write(uint32_t ch, uint32_t eff_ei, uint32_t eff_base) {
    if (ch <= 3u) {
        CP_CH_CACHE[ch].valid = 1u;
        CP_CH_CACHE[ch].eff_ei = eff_ei;
        CP_CH_CACHE[ch].eff_base = eff_base;
        CP_CH_CACHE[4].valid = 0u;
        CP_CH_CACHE[(ch < 2u) ? 5u : 6u].valid = 0u;
    } else if (ch == 4u) {
        for (uint32_t i = 0u; i <= 6u; ++i) {
            CP_CH_CACHE[i].valid = 1u;
            CP_CH_CACHE[i].eff_ei = eff_ei;
            CP_CH_CACHE[i].eff_base = eff_base;
        }
    } else if (ch == 5u) {
        CP_CH_CACHE[0].valid = 1u; CP_CH_CACHE[0].eff_ei = eff_ei; CP_CH_CACHE[0].eff_base = eff_base;
        CP_CH_CACHE[1].valid = 1u; CP_CH_CACHE[1].eff_ei = eff_ei; CP_CH_CACHE[1].eff_base = eff_base;
        CP_CH_CACHE[5].valid = 1u; CP_CH_CACHE[5].eff_ei = eff_ei; CP_CH_CACHE[5].eff_base = eff_base;
        CP_CH_CACHE[4].valid = 0u;
    } else if (ch == 6u) {
        CP_CH_CACHE[2].valid = 1u; CP_CH_CACHE[2].eff_ei = eff_ei; CP_CH_CACHE[2].eff_base = eff_base;
        CP_CH_CACHE[3].valid = 1u; CP_CH_CACHE[3].eff_ei = eff_ei; CP_CH_CACHE[3].eff_base = eff_base;
        CP_CH_CACHE[6].valid = 1u; CP_CH_CACHE[6].eff_ei = eff_ei; CP_CH_CACHE[6].eff_base = eff_base;
        CP_CH_CACHE[4].valid = 0u;
    }
    dmb_sy();
}

static void invalidate_cache_ch(uint32_t ch) {
    if (ch <= 3u) {
        CP_CH_CACHE[ch].valid = 0u;
        CP_CH_CACHE[4].valid = 0u;
        CP_CH_CACHE[(ch < 2u) ? 5u : 6u].valid = 0u;
    } else if (ch == 4u) {
        for (uint32_t i = 0u; i <= 6u; ++i) {
            CP_CH_CACHE[i].valid = 0u;
        }
    } else if (ch == 5u) {
        CP_CH_CACHE[0].valid = 0u;
        CP_CH_CACHE[1].valid = 0u;
        CP_CH_CACHE[4].valid = 0u;
        CP_CH_CACHE[5].valid = 0u;
    } else if (ch == 6u) {
        CP_CH_CACHE[2].valid = 0u;
        CP_CH_CACHE[3].valid = 0u;
        CP_CH_CACHE[4].valid = 0u;
        CP_CH_CACHE[6].valid = 0u;
    }
    dmb_sy();
}

static void write_mlut_gain_ch_sync(
    uint32_t ch, uint32_t ei, uint32_t base_iso, uint32_t legacy_ei, uint32_t legacy_base
) {
    fn_mmio_t mmio_write = (fn_mmio_t)XC_MMIO_WRITE_ADDR;
    uint32_t orig_ei = ei;
    uint32_t orig_base = base_iso;
    uint32_t shift = 0;

    while (ei >= 0x00400000u && shift < 12u) {
        ei >>= 1;
        shift++;
    }

    uint32_t g = udiv32(ei << 9, base_iso);
    while (g >= 0x2000u && shift < 12u) {
        g >>= 1;
        shift++;
    }
    if (g >= 0x2000u) {
        g = 0x1FFFu;
    }
    if (g == 0u) {
        g = 1u;
    }

    uint32_t s = (shift + 3u) & 0xFu;
    uint32_t s_pack = s | (s << 8) | (s << 16);
    uint32_t g_pair = g | (g << 16);

    mmio_write(ch, 0x300u, 0u);
    mmio_write(ch, 0x304u, s_pack);
    mmio_write(ch, 0x308u, 0u);
    mmio_write(ch, 0x30Cu, 0u);
    mmio_write(ch, 0x310u, 0u);
    mmio_write(ch, 0x314u, g_pair);
    mmio_write(ch, 0x318u, g);
    mmio_write(ch, 0x31Cu, 0x7FFFu); /* Matches Latest XC MLUT_EIGAIN_REG_THRU */
    mmio_write(ch, 0x320u, 0u);
    mmio_write(ch, 0x324u, 0u);
    mmio_write(ch, 0x300u, 1u);

    sync_cache_after_write(ch, orig_ei, orig_base);
    *CP_MLUT_EI_CACHE_LEGACY = legacy_ei;
    *CP_MLUT_BASE_CACHE_LEGACY = legacy_base;
}

static void clear_desired_ei_locked(void) {
    fn_mtx_t lock_mtx = (fn_mtx_t)CP_LOCK_MTX_ADDR;
    fn_mtx_t unlock_mtx = (fn_mtx_t)CP_UNLOCK_MTX_ADDR;
    if (lock_mtx(30u) == 0) {
        *CP_DESIRED_EI_DIAG_VAL = 0u;
        dmb_sy();
        *CP_DESIRED_EI_PACKED = 0u;
        dsb_sy();
        *CP_MLUT_EI_DIAG = 0u;
        unlock_mtx(30u);
    }
}

/* Entry 1 (CP-1 target @ 0x01045898): Task 160 'LUT1' UIPC dispatcher wrapper */
__attribute__((section(".text.entry_uipc"), used, noinline))
void k60_mlut_uipc_ctl_ei_wrap_v2(const uint32_t *msg) {
    if (!msg) {
        return;
    }
    uint32_t op = msg[1];
    if (op == 4u) {
        uint32_t d5 = *CP_MLUT_DIAG5;
        d5 = ((d5 + 1u) & 0x00FFFFFFu) | (4u << 24);
        *CP_MLUT_DIAG5 = d5;

        fn_mtx_t lock_mtx = (fn_mtx_t)CP_LOCK_MTX_ADDR;
        fn_mtx_t unlock_mtx = (fn_mtx_t)CP_UNLOCK_MTX_ADDR;
        if (lock_mtx(30u) != 0) {
            return;
        }
        uint32_t en = msg[2];
        uint32_t ei = msg[3];
        uint32_t packed = 0u;
        uint32_t diag_ei = 0u;
        if (en == 1u && ei != 0u && ei <= 0xFFFFu) {
            packed = 0x80000000u | ei;
            diag_ei = ei;
        }
        *CP_DESIRED_EI_DIAG_VAL = diag_ei;
        dmb_sy();
        *CP_DESIRED_EI_PACKED = packed;
        dsb_sy();
        *CP_MLUT_EI_DIAG = packed;
        unlock_mtx(30u);
        return;
    }

    if ((op == 2u && msg[2] == 0u) ||
        (op == 1u && msg[11] != 0u && msg[6] == 0u && (msg[5] - 12u) <= 3u)) {
        clear_desired_ei_locked();
    }

    ((fn_uipc_t)XC_UIPC_CTL_ADDR)(msg);
}

/* Entry 2 (CP-4 target @ 0x0104581C): overflow/underflow-safe ddl_VfxSetMlutEIGain replacement */
__attribute__((section(".text.entry_gain"), used, noinline))
int k60_mlut_ei_gain_v2(uint32_t ei, uint32_t base_iso, const uint32_t *handle_ptr) {
    uint32_t ch = ((fn_h2ch_t)XC_HANDLE_TO_CH_ADDR)(handle_ptr);
    if (ch > 6u || ei == 0u || base_iso == 0u) {
        return 1;
    }
    if (((fn_sh1100_t)XC_SH1100_OK_ADDR)(ch) == 0u) {
        invalidate_cache_ch(ch);
        return 8;
    }

    uint32_t eff_ei = ei;
    uint32_t eff_base = base_iso;
    uint32_t leg_ei = ei;
    uint32_t leg_base = base_iso;
    /* Preserve XC playback EI gain when all target channel(s) are owned by VEF playback
     * (A7M4_CP_MLUT_VEF_MASK_VA @ 0x01567FC0), while strictly forcing 1.0x unity on live
     * shooting PPLUT/REC (*CP_DESIRED_DISP_MODE == 0 && !VEF). */
    if (*CP_DESIRED_DISP_MODE == 0u && !is_vef_playback_ch(ch)) {
        eff_ei = 1u;
        eff_base = 1u;
        leg_ei = 0u;
        leg_base = 1u;
    }

    write_mlut_gain_ch_sync(ch, eff_ei, eff_base, leg_ei, leg_base);
    return 0;
}

/* Entry 3 (CP-5 target @ 0x01045840): k60_mlut_bypass_hook wrapper enforcing out0/REC unity isolation */
__attribute__((section(".text.entry_bypass"), used, noinline))
void k60_mlut_bypass_hook_v2(uint32_t *bypass_out4, uint32_t ch, const void *cfg) {
    ((fn_bypass_t)XC_BYPASS_HOOK_ADDR)(bypass_out4, ch, cfg);

    if (bypass_out4 != 0 && ch <= 6u && (bypass_out4[0] & 3u) == 0u && !is_vef_playback_ch(ch)) {
        volatile ch_ei_cache_t *c = &CP_CH_CACHE[ch];
        if (!(c->valid == 1u && c->eff_ei == 1u && c->eff_base == 1u)) {
            if (((fn_sh1100_t)XC_SH1100_OK_ADDR)(ch) != 0u) {
                write_mlut_gain_ch_sync(ch, 1u, 1u, 0u, 1u);
            } else {
                invalidate_cache_ch(ch);
            }
        }
    }
}

/* Entry 4 (CP-6 target @ 0x00458C1A): SetVfxMlutParam per-channel cache + base_iso==0 + REC guard */
__attribute__((section(".text.entry_set"), used, noinline))
int k60_set_mlut_ei_v2(const uint32_t *handle_ptr, const uint32_t *param_ptr) {
    if (*CP_MLUT_FW_STATE != 2u) {
        return 0;
    }
    uint32_t ch = ((fn_h2ch_t)XC_HANDLE_TO_CH_ADDR)(handle_ptr);
    if (ch > 6u) {
        return 1;
    }

    uint32_t snap_disp = param_ptr[1];
    uint32_t ei        = param_ptr[4];
    uint32_t base_iso  = param_ptr[5];
    uint32_t live_disp = *CP_DESIRED_DISP_MODE;

    if (snap_disp == 0u || live_disp == 0u) {
        ei = 0u;
    }

    uint32_t eff_ei;
    uint32_t eff_base;
    if (ei == 0u) {
        eff_ei = 1u;
        eff_base = 1u;
    } else {
        if (base_iso == 0u) {
            return 0;
        }
        eff_ei = ei;
        eff_base = base_iso;
    }

    volatile ch_ei_cache_t *c = &CP_CH_CACHE[ch];
    if (c->valid == 1u && c->eff_ei == eff_ei && c->eff_base == eff_base) {
        return 0;
    }

    if (((fn_sh1100_t)XC_SH1100_OK_ADDR)(ch) == 0u) {
        invalidate_cache_ch(ch);
        *CP_MLUT_EI_CACHE_LEGACY = 0u;
        *CP_MLUT_BASE_CACHE_LEGACY = eff_base;
        return 8;
    }

    write_mlut_gain_ch_sync(ch, eff_ei, eff_base, (ei == 0u) ? 0u : ei, (base_iso == 0u) ? 1u : base_iso);
    return 0;
}

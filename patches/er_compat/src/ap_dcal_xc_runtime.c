/*
 * M18 Display Color Calibration standalone AP runtime glue for Latest XC 60489debb.
 * - Starts lean 50 Hz worker thread via dlsym(pthread_create/nanosleep) + enables DCAL.
 * - Hooks Mpr_Init (0x03609c70), CMD 0x4000 CP-ready epilogue (0x035f8e44), and
 *   UI/Sys event dispatch wrappers to propagate EV_POWER_ON/EV_POWER_OFF -> ap_dcal_on_power_on().
 * - Provides freestanding memcpy.
 */
#include <stddef.h>
#include <stdint.h>

extern void    *dlsym_plt(void *, const char *);
extern int      previous_mpr_init_plt(const void *);
extern void     ap_dcal_stage0_enable(void);
extern void     ap_dcal_stage0_poll(void);
extern void     ap_dcal_on_cp_ready(void);
extern void     ap_dcal_on_power_on(void);
extern uint32_t port_dcal_ui_dispatch_event(void *screen_mgr, void *ev, uint32_t w2, uint32_t w3);
extern uint32_t port_dcal_ui_dispatch_event_sys(void *screen_mgr, void *ev, uint32_t w2, uint32_t w3);

typedef struct { int64_t seconds, nanoseconds; } dcal_timespec64_t;
typedef int (*dcal_pthread_create_fn)(unsigned long *, const void *, void *(*)(void *), void *);
typedef int (*dcal_nanosleep_fn)(const dcal_timespec64_t *, dcal_timespec64_t *);

static dcal_nanosleep_fn g_dcal_sleep;
static unsigned long     g_dcal_thread;
static uint32_t          g_dcal_started;

void *memcpy(void *dst, const void *src, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (size_t i = 0; i < n; i++)
        d[i] = s[i];
    return dst;
}

static void *dcal_tick_worker(void *unused) {
    (void)unused;
    const dcal_timespec64_t delay = { 0, 20000000 }; /* 20 ms = 50 Hz */
    dcal_nanosleep_fn sleep_fn = __atomic_load_n(&g_dcal_sleep, __ATOMIC_ACQUIRE);
    for (;;) {
        sleep_fn(&delay, 0);
        ap_dcal_stage0_poll();
    }
    return 0;
}

void dcal_ensure_worker_started(void) {
    uint32_t expected = 0u;
    if (!__atomic_compare_exchange_n(&g_dcal_started, &expected, 1u, 0,
                                     __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return;
    dcal_pthread_create_fn create = (dcal_pthread_create_fn)dlsym_plt(0, "pthread_create");
    dcal_nanosleep_fn sleep_fn = (dcal_nanosleep_fn)dlsym_plt(0, "nanosleep");
    if (!create || !sleep_fn) {
        __atomic_store_n(&g_dcal_started, 0u, __ATOMIC_RELEASE);
        return;
    }
    __atomic_store_n(&g_dcal_sleep, sleep_fn, __ATOMIC_RELEASE);
    if (create(&g_dcal_thread, 0, dcal_tick_worker, 0) != 0) {
        __atomic_store_n(&g_dcal_started, 0u, __ATOMIC_RELEASE);
        return;
    }
    ap_dcal_stage0_enable();
    __atomic_store_n(&g_dcal_started, 2u, __ATOMIC_RELEASE);
}

int port_dcal_mpr_init(const void *input) {
    dcal_ensure_worker_started();
    return previous_mpr_init_plt(input);
}

void dcal_on_cp_reply_ok(void) {
    dcal_ensure_worker_started();
    ap_dcal_on_cp_ready();
}

static inline void dcal_note_power_event(const void *ev) {
    if (!ev) return;
    uint32_t ev_type = *(const uint32_t *)((const uint8_t *)ev + 0u);
    uint32_t ev_id   = *(const uint32_t *)((const uint8_t *)ev + 8u);
    if (ev_type == 0u && (ev_id == 0x020f0004u || ev_id == 0x020f0005u)) {
        if (ev_id == 0x020f0004u)
            dcal_ensure_worker_started();
        ap_dcal_on_power_on();
    }
}

uint32_t port_dcal_ui_dispatch_event_wrap(void *screen_mgr, void *ev, uint32_t w2, uint32_t w3) {
    dcal_note_power_event(ev);
    return port_dcal_ui_dispatch_event(screen_mgr, ev, w2, w3);
}

uint32_t port_dcal_ui_dispatch_event_sys_wrap(void *screen_mgr, void *ev, uint32_t w2, uint32_t w3) {
    dcal_note_power_event(ev);
    return port_dcal_ui_dispatch_event_sys(screen_mgr, ev, w2, w3);
}

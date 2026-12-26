// MicroPythonの netrelay モジュール（土台側）。中継の判断は .mpy のエンジンに任せる
#include "py/runtime.h"
#include "py/mphal.h"
#include "lwip/netif.h"
#include "lwip/dns.h"
#include "lwip/pbuf.h"
#include "lwip/sys.h"
#include "lib/cyw43-driver/src/cyw43.h"
#include "hardware/watchdog.h"
#include "relay_api.h"

#define RELAY_STA (&cyw43_state.netif[CYW43_ITF_STA])
#define RELAY_AP (&cyw43_state.netif[CYW43_ITF_AP])
#define RADIO_READY() cyw43_ll_can_send(&cyw43_state.cyw43_ll)
#include "glue.h"

// 致命的なエラーのとき、場所を残して再起動する（scratch 0～3 は再起動しても残る）
#define MARK 0x4a494841
void __attribute__((used)) jihanki_fault(uint32_t *sp) {
    watchdog_hw->scratch[0] = MARK;
    bool ok = (uintptr_t)sp >= 0x20000000 && (uintptr_t)sp < 0x20081fe0;
    watchdog_hw->scratch[1] = ok ? sp[6] : 0;       // 落ちた場所
    watchdog_hw->scratch[2] = ok ? sp[5] : 0;       // 呼び出し元
    watchdog_hw->scratch[3] = (uint32_t)sp;
    watchdog_reboot(0, 0, 10);
    for (;;) { }
}
void __attribute__((naked)) isr_hardfault(void) {
    __asm volatile ("tst lr, #4\nite eq\nmrseq r0, msp\nmrsne r0, psp\n"
        "mov r2, #0\nmsr msplim, r2\nldr r1, =0x20081000\nmov sp, r1\nb jihanki_fault\n.ltorg\n");
}

// Pythonだけの再起動のとき。エンジンのメモリが消えるので、先に切り離す
void jihanki_relay_stop(void) {
    MICROPY_PY_LWIP_ENTER
    api = NULL;
    q_clear();
    MICROPY_PY_LWIP_EXIT
}

static mp_obj_t nr_install(mp_obj_t addr) {
    const relay_api_t *a = (const relay_api_t *)(uintptr_t)mp_obj_get_int_truncated(addr);
    if (a && a->abi != RELAY_ABI) mp_raise_ValueError(MP_ERROR_TEXT("engine abi"));
    MICROPY_PY_LWIP_ENTER
    q_clear();
    beat_ms = sys_now();
    api = a;
    MICROPY_PY_LWIP_EXIT
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(nr_install_obj, nr_install);

static mp_obj_t nr_beat(void) {
    beat_ms = sys_now();
    MICROPY_PY_LWIP_ENTER
    jihanki_drain();
    MICROPY_PY_LWIP_EXIT
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(nr_beat_obj, nr_beat);

static mp_obj_t nr_stats(void) {
    mp_obj_t v[5] = { mp_obj_new_int_from_uint(st_fwd), mp_obj_new_int_from_uint(st_drop), mp_obj_new_int_from_uint(st_shed), MP_OBJ_NEW_SMALL_INT(st_qmax), MP_OBJ_NEW_SMALL_INT(qn) };
    return mp_obj_new_tuple(5, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(nr_stats_obj, nr_stats);

static mp_obj_t nr_crashed(void) {      // 前回の致命的なエラー (場所, 呼び出し元, スタック) か None
    if (watchdog_hw->scratch[0] != MARK) return mp_const_none;
    mp_obj_t v[3];
    for (int i = 0; i < 3; i++) v[i] = mp_obj_new_int_from_uint(watchdog_hw->scratch[i + 1]);
    watchdog_hw->scratch[0] = 0;
    return mp_obj_new_tuple(3, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(nr_crashed_obj, nr_crashed);

static const mp_rom_map_elem_t tbl[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_netrelay) },
    { MP_ROM_QSTR(MP_QSTR_install), MP_ROM_PTR(&nr_install_obj) },
    { MP_ROM_QSTR(MP_QSTR_beat), MP_ROM_PTR(&nr_beat_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&nr_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_crashed), MP_ROM_PTR(&nr_crashed_obj) },
    { MP_ROM_QSTR(MP_QSTR_VERSION), MP_ROM_INT(1) },
};
static MP_DEFINE_CONST_DICT(globals, tbl);
const mp_obj_module_t mp_module_netrelay = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_netrelay, mp_module_netrelay);

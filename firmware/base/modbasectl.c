// 土台の切り替え。RP2350のブートROMの機能を使う
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mperrno.h"
#include "boot/picoboot_constants.h"
#include "pico/bootrom.h"
#include "hardware/sync.h"
#include "hardware/structs/watchdog.h"
#include "hardware/flash.h"
#include "hardware/watchdog.h"
#include "rp2_flash.h"

static mp_obj_t bc_info(void) {         // (今の区画, 起動の種類, お試しの状態)
    boot_info_t b;
    if (!rom_get_boot_info(&b)) mp_raise_OSError(MP_EIO);
    mp_obj_t v[3] = { MP_OBJ_NEW_SMALL_INT(b.partition), MP_OBJ_NEW_SMALL_INT(b.boot_type), MP_OBJ_NEW_SMALL_INT(b.tbyb_and_update_info) };
    return mp_obj_new_tuple(3, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(bc_info_obj, bc_info);

// SDKの rom_explicit_buy は、CPU1の準備が済んでいないと何もせず -4 を返すので使わない。
// 高速読み出しモードのままだとフラッシュが命令を聞かないので、先に抜けてからROMを呼ぶ。
// フラッシュが読めない間に動くので、RAMに置く。CPU1は起動前 (early) なので止まっている
static int __no_inline_not_in_flash_func(buy_now)(rom_explicit_buy_fn buy, rom_connect_internal_flash_fn connect,
    rom_flash_exit_xip_fn leave, rom_flash_flush_cache_fn flush, uint8_t *work) {
    __compiler_memory_barrier();
    connect();
    leave();
    int r = buy(work, 4096);
    flush();                        // ROMは普通の読み出しモードに戻して返る
    __compiler_memory_barrier();
    return r;
}

static mp_obj_t bc_buy(void) {          // お試し中の土台を採用する。16秒以内に呼ばないと前の土台に戻る
    uint8_t *work = m_new(uint8_t, 4096 + 4);
    rom_explicit_buy_fn buy = (rom_explicit_buy_fn)rom_func_lookup(ROM_FUNC_EXPLICIT_BUY);
    rom_connect_internal_flash_fn connect = (rom_connect_internal_flash_fn)rom_func_lookup(ROM_FUNC_CONNECT_INTERNAL_FLASH);
    rom_flash_exit_xip_fn leave = (rom_flash_exit_xip_fn)rom_func_lookup(ROM_FUNC_FLASH_EXIT_XIP);
    rom_flash_flush_cache_fn flush = (rom_flash_flush_cache_fn)rom_func_lookup(ROM_FUNC_FLASH_FLUSH_CACHE);
    uint32_t s = save_and_disable_interrupts();
    int r = buy_now(buy, connect, leave, flush, (uint8_t *)(((uintptr_t)work + 3) & ~3u));
    uint8_t tx[2] = {0x05, 0}, rx[2];
    flash_do_cmd(tx, rx, 2);            // 状態を読むだけ。終わるときに高速読み出しへ戻してくれる
    restore_interrupts(s);
    rp2_flash_set_timing();
    m_del(uint8_t, work, 4096 + 4);
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_0(bc_buy_obj, bc_buy);

// お試し中なら時間切れを延ばす。そうでなければ、見張りタイマーを止める。
// 起動プログラムの再起動はタイマーで行われ、「動作中」の印が再起動のあとも残る。
// そのまま load に書くと、また動きだして約16秒ごとに再起動してしまう。
static void feed_or_stop(void) {
    boot_info_t b;
    if (rom_get_boot_info(&b) && (b.tbyb_and_update_info & 1)) watchdog_hw->load = 0xffffff;
    else hw_clear_bits(&watchdog_hw->ctrl, WATCHDOG_CTRL_ENABLE_BITS);
}

static mp_obj_t bc_feed(void) {
    feed_or_stop();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(bc_feed_obj, bc_feed);

static mp_obj_t bc_try(mp_obj_t off) {  // その場所の土台を試しに起動する
    int r = rom_reboot(REBOOT2_FLAG_REBOOT_TYPE_FLASH_UPDATE | REBOOT2_FLAG_NO_RETURN_ON_SUCCESS, 50, XIP_BASE + mp_obj_get_int(off), 0);
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(bc_try_obj, bc_try);

static const mp_rom_map_elem_t tbl[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_basectl) },
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&bc_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_buy), MP_ROM_PTR(&bc_buy_obj) },
    { MP_ROM_QSTR(MP_QSTR_feed), MP_ROM_PTR(&bc_feed_obj) },
    { MP_ROM_QSTR(MP_QSTR_boot), MP_ROM_PTR(&bc_try_obj) },
    { MP_ROM_QSTR(MP_QSTR_NUMBER), MP_ROM_INT(JIHANKI_BASE) },
};
static MP_DEFINE_CONST_DICT(globals, tbl);
const mp_obj_module_t mp_module_basectl = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_basectl, mp_module_basectl);

#if JIHANKI_BROKEN
// 「戻る機能」の試験用。わざと起動しない
static void __attribute__((constructor)) broken(void) { for (;;) { __asm volatile ("nop"); } }
#endif

// Pythonから使うコントローラー。中身はpad_core.h（決まりごと）とpad_bt.h（無線）
// 5ミリ秒ごとの割り込みで動くので、画面や保存で忙しくても、入力の長さは変わらない
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mperrno.h"
#ifdef JPAD_HOST                 // パソコンでOSを試すとき。無線の代わりに、つながったことにするだけの相手を置く
#include "pad_host.h"
#else
#include "shared/runtime/softtimer.h"
#include "lib/cyw43-driver/src/cyw43.h"
#include "pico/time.h"
#include "pad_bt.h"
#include "pico/btstack_hci_transport_cyw43.h"

static uint32_t pad_ms(void) { return to_ms_since_boot(get_absolute_time()); }
#define LOCK do { CYW43_THREAD_ENTER } while (0)
#define FREE do { CYW43_THREAD_EXIT } while (0)
#define HOST_TICK

// ---- BTstackの時計と順番待ち。全部、割り込み(PendSV)の中で動かす
static btstack_linked_list_t bt_timers;
static void rl_init(void) { bt_timers = NULL; btstack_run_loop_base_init(); }
static void rl_set(btstack_timer_source_t *t, uint32_t ms) { t->timeout = pad_ms() + ms + 1; }
static void rl_add(btstack_timer_source_t *t) {
    btstack_linked_item_t **n = &bt_timers;
    for (; *n; n = &(*n)->next) {
        if ((btstack_timer_source_t *)*n == t) return;
        if (btstack_time_delta(t->timeout, ((btstack_timer_source_t *)*n)->timeout) < 0) break;
    }
    t->item.next = *n; *n = &t->item;
}
static bool rl_del(btstack_timer_source_t *t) { return btstack_linked_list_remove(&bt_timers, (btstack_linked_item_t *)t); }
static void rl_poll(void) { btstack_run_loop_base_poll_data_sources(); }
static const btstack_run_loop_t bt_loop = { rl_init, btstack_run_loop_base_add_data_source, btstack_run_loop_base_remove_data_source, btstack_run_loop_base_enable_data_source_callbacks, btstack_run_loop_base_disable_data_source_callbacks, rl_set, rl_add, rl_del, NULL, NULL, pad_ms, rl_poll, NULL, NULL };

static soft_timer_entry_t beat;
static bool beating, bt_open;
static volatile uint32_t beats;
static void on_beat(soft_timer_entry_t *e) {
    (void)e; beats++;
    uint32_t now = pad_ms();
    if (bt_open) while (bt_timers) {
        btstack_timer_source_t *t = (btstack_timer_source_t *)bt_timers;
        if (btstack_time_delta(t->timeout, now) > 0) break;
        btstack_linked_list_pop(&bt_timers); t->process(t);
    }
    if (bt_open) bt_tick(now); else pad_tick(&pad, now);
}

#endif

static pad_raw_t waves;           // 振動の波

MP_REGISTER_ROOT_POINTER(mp_obj_t jpad_prog);

static mp_obj_t jp_begin(void) {                // 電源を入れてから1回。soft resetのあとも呼び直せる
    LOCK; if (!beating) { memset(&pad, 0, sizeof pad); pad.raw = &waves; beating = true; } pad_halt(&pad, WHY_NONE); FREE;
    MP_STATE_PORT(jpad_prog) = mp_const_none;
    soft_timer_static_init(&beat, SOFT_TIMER_MODE_PERIODIC, 5, on_beat);
    soft_timer_reinsert(&beat, 5);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(jp_begin_obj, jp_begin);

static mp_obj_t jp_bt(size_t na, const mp_obj_t *a) {        // bt(鍵か None)。無線の準備。初めてのときだけ1秒ほどかかる
    if (na && a[0] != mp_const_none) {
        mp_buffer_info_t b; mp_get_buffer_raise(a[0], &b, MP_BUFFER_READ);
        if (b.len != 23) mp_raise_ValueError(NULL);
        const uint8_t *k = b.buf; memcpy(bt.peer, k, 6); memcpy(bt.key, k + 6, 16); bt.type = k[22]; bt.has_key = true;
    }
    if (bt_open) return mp_const_true;
    LOCK;
    btstack_memory_init(); btstack_run_loop_init(&bt_loop);
    hci_init(hci_transport_cyw43_instance(), NULL);
    bt_setup(); bt.up = true; bt.link = LINK_OFF; gap_connectable_control(0); gap_discoverable_control(0);
    int r = hci_power_control(HCI_POWER_ON);
    cyw43_hal_get_mac(0, pad.addr); pad.addr[0] = 0x7c; pad.addr[1] = 0xbb; pad.addr[2] = 0x8a;
    hci_set_bd_addr(pad.addr);
    bt_open = r == 0;
    FREE;
    return mp_obj_new_bool(bt_open);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(jp_bt_obj, 0, 1, jp_bt);

static mp_obj_t jp_link(mp_obj_t how) {         // 0=切る 1=新しくつなぐ（60秒だけ見える） 2=前のSwitchへつなぐ
    int h = mp_obj_get_int(how); bool ok = bt_open && bt.ready;
    if (!ok) return mp_const_false;
    LOCK;
    if (h == 0) { pad_halt(&pad, WHY_LINK); if (bt.cid) hid_device_disconnect(bt.cid); bt.want = false; if (bt.link == LINK_TRY) bt_drop(); bt.link = LINK_OFF; bt.wait_until = 0; gap_discoverable_control(0); gap_connectable_control(0); }
    else if (bt.link != LINK_ON) {
        gap_connectable_control(1);
        if (h == 1) { bt.want = false; if (bt.link == LINK_TRY) bt_drop(); bt.has_key = false; bt.link = LINK_WAIT; gap_discoverable_control(1); bt.wait_until = pad_ms() + 60000; }
        else if (bt.link == LINK_TRY) ok = true;           // もう呼んでいる
        else if (bt.has_key) ok = bt_call();
        else ok = false;
    }
    FREE;
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_1(jp_link_obj, jp_link);

static mp_obj_t jp_key(void) {                  // 保存しておく鍵。まだ無ければNone
    if (!bt.has_key) return mp_const_none;
    uint8_t k[23]; LOCK; memcpy(k, bt.peer, 6); memcpy(k + 6, bt.key, 16); k[22] = bt.type; FREE;
    return mp_obj_new_bytes(k, 23);
}
static MP_DEFINE_CONST_FUN_OBJ_0(jp_key_obj, jp_key);

static mp_obj_t jp_allow(mp_obj_t on) { LOCK; bool r = pad_allow(&pad, mp_obj_is_true(on), pad_ms()); FREE; return mp_obj_new_bool(r); }
static MP_DEFINE_CONST_FUN_OBJ_1(jp_allow_obj, jp_allow);
static mp_obj_t jp_stop(void) { LOCK; pad_estop(&pad); FREE; return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_0(jp_stop_obj, jp_stop);
static mp_obj_t jp_reset(void) { LOCK; pad_clear(&pad); pad.mode = PAD_IDLE; pad.why = WHY_NONE; FREE; return mp_const_none; }   // 緊急停止を解く。使うのはアプリの手動操作だけ
static MP_DEFINE_CONST_FUN_OBJ_0(jp_reset_obj, jp_reset);
static mp_obj_t jp_feed(void) { LOCK; pad.alive_until = pad_ms() + 4000; FREE; return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_0(jp_feed_obj, jp_feed);
static mp_obj_t jp_halt(void) { LOCK; uint8_t m = pad.mode; pad_clear(&pad); pad.mode = m; FREE; return mp_const_none; }       // マクロなどをやめる。許可はそのまま
static MP_DEFINE_CONST_FUN_OBJ_0(jp_halt_obj, jp_halt);

static mp_obj_t jp_live(size_t na, const mp_obj_t *a) {      // live(ボタン, 左x, 左y, 右x, 右y, 有効なミリ秒)
    pad_in_t in; in.btn = mp_obj_get_int(a[0]) & 0xffffff;
    for (int i = 0; i < 4; i++) { int v = mp_obj_get_int(a[1 + i]); if (v < -100 || v > 100) mp_raise_ValueError(NULL); in.s[i] = v; }
    int ms = mp_obj_get_int(a[5]); if (ms < 10 || ms > PAD_MAX_HOLD) mp_raise_ValueError(NULL);
    LOCK; bool r = pad_live(&pad, &in, pad_ms(), ms); FREE;
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(jp_live_obj, 6, 6, jp_live);
static mp_obj_t jp_turbo(mp_obj_t b, mp_obj_t h) { int v = mp_obj_get_int(h); if (v < 20 || v > 2000) mp_raise_ValueError(NULL); LOCK; pad.turbo = mp_obj_get_int(b); pad.half = v; FREE; return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_2(jp_turbo_obj, jp_turbo);
static mp_obj_t jp_play(mp_obj_t prog, mp_obj_t loops) {
    mp_buffer_info_t b; mp_get_buffer_raise(prog, &b, MP_BUFFER_READ);
    int l = mp_obj_get_int(loops); if (l < 1) mp_raise_ValueError(NULL);
    LOCK; bool r = pad_play(&pad, b.buf, b.len, l, pad_ms()); if (r) MP_STATE_PORT(jpad_prog) = prog; FREE;
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(jp_play_obj, jp_play);

static mp_obj_t jp_state(void) {    // (許可, 理由, つながり, 無線の準備, 送った数, プレイヤー, ボタン, (スティック), 実行中, 手順, 残り回数, 刻み, (くり返しの残り), 覚えた振動の数)
    HOST_TICK;
    static pad_t p; LOCK; p = pad; uint8_t l = bt.link; bool rdy = bt.ready; FREE;
    mp_obj_t s[4]; for (int i = 0; i < 4; i++) s[i] = MP_OBJ_NEW_SMALL_INT(p.out.s[i]);
    mp_obj_t w[PAD_NEST]; for (int i = 0; i < p.sp; i++) w[i] = mp_obj_new_int_from_uint(p.st[i].left);
    mp_obj_t v[14] = { MP_OBJ_NEW_SMALL_INT(p.mode), MP_OBJ_NEW_SMALL_INT(p.why), MP_OBJ_NEW_SMALL_INT(l), mp_obj_new_bool(rdy), mp_obj_new_int_from_uint(p.sent), MP_OBJ_NEW_SMALL_INT(p.player),
        MP_OBJ_NEW_SMALL_INT(p.out.btn), mp_obj_new_tuple(4, s), mp_obj_new_bool(p.run), mp_obj_new_int_from_uint(p.i), mp_obj_new_int_from_uint(p.loops), mp_obj_new_int_from_uint(beats), mp_obj_new_tuple(p.sp, w), mp_obj_new_int_from_uint(p.feels) };
    return mp_obj_new_tuple(14, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(jp_state_obj, jp_state);

static mp_obj_t jp_felt(mp_obj_t from) {     // felt(n): n番目より後の振動 [(番号, 何ミリ秒前, 長さ, 強さ, 高い音, 低い音)]
    uint32_t n = mp_obj_get_int(from); static pad_t p; LOCK; p = pad; uint32_t t = pad_ms(); FREE;
    if (p.feels > PAD_FEELS && n < p.feels - PAD_FEELS) n = p.feels - PAD_FEELS;
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (; n < p.feels; n++) {
        pad_feel_t *f = &p.feel[n % PAD_FEELS];
        mp_obj_t v[6] = { mp_obj_new_int_from_uint(n + 1), mp_obj_new_int_from_uint(t - f->t), MP_OBJ_NEW_SMALL_INT(f->ms), MP_OBJ_NEW_SMALL_INT(f->lv), MP_OBJ_NEW_SMALL_INT(f->hf), MP_OBJ_NEW_SMALL_INT(f->lf) };
        mp_obj_list_append(l, mp_obj_new_tuple(6, v));
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_1(jp_felt_obj, jp_felt);
static mp_obj_t jp_raw(mp_obj_t from) {      // raw(n): n番目より後の振動の波。(いくつ目まで, いまの時刻の下16ビット, 10バイトずつ[時刻2, 届いた8])
    uint32_t n = mp_obj_get_int(from); LOCK; uint32_t e = waves.n, t = pad_ms(); FREE;
    if (n > e || e - n > PAD_RAWS) n = e > PAD_RAWS ? e - PAD_RAWS : 0;
    vstr_t v; vstr_init_len(&v, (e - n) * 10);
    LOCK; if (waves.n - n > PAD_RAWS) { FREE; vstr_clear(&v); mp_raise_OSError(MP_EAGAIN); }
    for (uint32_t k = n; k < e; k++) memcpy(v.buf + (k - n) * 10, waves.d[k % PAD_RAWS], 10);
    FREE; mp_obj_t o[3] = { mp_obj_new_int_from_uint(e), MP_OBJ_NEW_SMALL_INT(t & 0xffff), mp_obj_new_bytes_from_vstr(&v) };
    return mp_obj_new_tuple(3, o);
}
static MP_DEFINE_CONST_FUN_OBJ_1(jp_raw_obj, jp_raw);
static mp_obj_t jp_color(mp_obj_t c) {       // color(本体・ボタン・左・右の色を12バイトで)。次につないだときに、Switchが読む
    mp_buffer_info_t b; mp_get_buffer_raise(c, &b, MP_BUFFER_READ); if (b.len != 12) mp_raise_ValueError(NULL);
    LOCK; memcpy(pad.col, b.buf, 12); pad.colored = true; FREE; return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(jp_color_obj, jp_color);

#define F(n) { MP_ROM_QSTR(MP_QSTR_##n), MP_ROM_PTR(&jp_##n##_obj) }
static const mp_rom_map_elem_t tbl[] = { { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_jpad) }, F(begin), F(bt), F(link), F(key), F(allow), F(stop), F(reset), F(feed), F(halt), F(live), F(turbo), F(play), F(state), F(felt), F(raw), F(color) };
static MP_DEFINE_CONST_DICT(globals, tbl);
const mp_obj_module_t mp_module_jpad = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_jpad, mp_module_jpad);

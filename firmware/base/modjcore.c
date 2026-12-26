// OSの芯。サーボは割り込みで動かし（最優先）、ブラックボックスは再起動しても残るメモリに書く
#include "py/runtime.h"
#include <string.h>
#include "py/mphal.h"
#include "py/unicode.h"
#include "hardware/clocks.h"
#include "hardware/gpio.h"
#include "hardware/irq.h"
#include "hardware/pwm.h"
#include "hardware/sync.h"
#include "hardware/timer.h"
#include "pico/platform.h"
#include "pico/time.h"
#include "servo_core.h"

#define SERVOS 3
static uint8_t pins[SERVOS], sensor;
static bool ready;
static volatile servo_job_t job;
static servo_dead_t dead[SERVOS];
static int alarm_no = -1;               // 2つ目のタイマー(TIMER1)の番号。サーボ専用にして、ほかの部品と取り合わない

static box_t box __attribute__((section(".uninitialized_data.jcore")));
static box_t old;                       // 前の起動の分
static bool box_on;

static inline uint32_t ms_now(void) { return to_ms_since_boot(get_absolute_time()); }

static void out(int n, int us) {
    pwm_set_gpio_level(pins[n], us < 0 ? 0 : us);
}

static volatile uint32_t ticks;
static void tick(void) {
    timer1_hw->intr = 1u << alarm_no;
    timer1_hw->alarm[alarm_no] = timer1_hw->timerawl + 5000;      // 次は5ミリ秒後
    ticks++;
    uint32_t now = ms_now();
    if (job.run) out(job.n, servo_step((servo_job_t *)&job, now, gpio_get(sensor)));
    for (int n = 0; n < SERVOS; n++) {
        if (servo_expired(&dead[n], now) && !(job.run && job.n == n)) out(n, 0);
    }
}

static void tune(void) {                // 1目盛りを1マイクロ秒、20ミリ秒で1回にする
    float div = clock_get_hz(clk_sys) / 1000000.0f;
    for (int n = 0; n < SERVOS; n++) {
        uint s = pwm_gpio_to_slice_num(pins[n]);
        pwm_set_clkdiv(s, div);
        pwm_set_wrap(s, 19999);
    }
}

static mp_obj_t jc_init(mp_obj_t p_in, mp_obj_t s_in) {
    size_t n; mp_obj_t *p;
    mp_obj_get_array(p_in, &n, &p);
    if (n != SERVOS) mp_raise_ValueError(NULL);
    ready = false;
    sensor = mp_obj_get_int(s_in);
    job.run = false;
    for (int i = 0; i < SERVOS; i++) {
        pins[i] = mp_obj_get_int(p[i]);
        dead[i].armed = false;
        pwm_set_gpio_level(pins[i], 0);
        gpio_set_function(pins[i], GPIO_FUNC_PWM);
    }
    tune();
    for (int i = 0; i < SERVOS; i++) pwm_set_enabled(pwm_gpio_to_slice_num(pins[i]), true);
    if (alarm_no < 0) {
        alarm_no = timer_hardware_alarm_claim_unused(timer1_hw, false);
        if (alarm_no < 0) return mp_const_false;
        uint irq = timer_hardware_alarm_get_irq_num(timer1_hw, alarm_no);
        irq_set_exclusive_handler(irq, tick);
        irq_set_priority(irq, 0x40);            // 画面や通信（0x80より後ろ）より先に動く
        hw_set_bits(&timer1_hw->inte, 1u << alarm_no);
        irq_set_enabled(irq, true);
    }
    timer1_hw->alarm[alarm_no] = timer1_hw->timerawl + 5000;
    ready = true;
    return mp_obj_new_bool(ready);
}
static MP_DEFINE_CONST_FUN_OBJ_2(jc_init_obj, jc_init);

static mp_obj_t jc_tune(void) { tune(); return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_0(jc_tune_obj, jc_tune);

static int servo_no(mp_obj_t o) {
    int n = mp_obj_get_int(o);
    if (!ready || n < 0 || n >= SERVOS) mp_raise_ValueError(NULL);
    return n;
}
static int pulse(mp_obj_t o) {
    int v = mp_obj_get_int(o);
    if (v && (v < 500 || v > 2400)) mp_raise_ValueError(NULL);
    return v;
}

static mp_obj_t jc_set(mp_obj_t n_in, mp_obj_t us_in, mp_obj_t ms_in) {     // 動かす。msたったら、だれも何もしなくても力を抜く
    int n = servo_no(n_in), us = pulse(us_in), ms = mp_obj_get_int(ms_in);
    if (ms < 1 || ms > 10000) mp_raise_ValueError(NULL);
    uint32_t s = save_and_disable_interrupts();
    if (job.run && job.n == n) job.run = false;
    dead[n].until = ms_now() + ms;
    dead[n].armed = us != 0;
    out(n, us);
    restore_interrupts(s);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(jc_set_obj, jc_set);

static mp_obj_t jc_push(size_t na, const mp_obj_t *a) {     // push(n, 開く, 真ん中, 開く時間, 戻す時間, 落ち着く時間, 見張るか, 待つ時間)
    int n = servo_no(a[0]), from = pulse(a[1]), to = pulse(a[2]);
    int hold = mp_obj_get_int(a[3]), ramp = mp_obj_get_int(a[4]), settle = mp_obj_get_int(a[5]), tail = mp_obj_get_int(a[7]);
    if (!from || !to || hold < 0 || hold > 5000 || ramp < 20 || ramp > 5000 || settle < 0 || settle > 3000 || tail < 0 || tail > 10000) mp_raise_ValueError(NULL);
    if (job.run) return mp_const_false;
    uint32_t s = save_and_disable_interrupts();
    job.n = n; job.from = from; job.to = to; job.hold = hold; job.ramp = ramp; job.settle = settle; job.tail = tail;
    job.watch = mp_obj_is_true(a[6]); job.clear = job.dropped = false; job.drop_ms = -1; job.t0 = ms_now();
    dead[n].armed = false;
    job.run = true;
    restore_interrupts(s);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(jc_push_obj, 8, 8, jc_push);

static mp_obj_t jc_state(void) {        // (動いているか, 落ちたか, 落ちるまでのミリ秒)
    mp_obj_t v[3] = { mp_obj_new_bool(job.run), mp_obj_new_bool(job.dropped), mp_obj_new_int(job.drop_ms) };
    return mp_obj_new_tuple(3, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(jc_state_obj, jc_state);

static mp_obj_t jc_ticks(void) { return mp_obj_new_int_from_uint(ticks); }     // 割り込みが動いているか確かめる用
static MP_DEFINE_CONST_FUN_OBJ_0(jc_ticks_obj, jc_ticks);

static mp_obj_t jc_level(mp_obj_t n_in) {   // 今出している信号（確かめる用）
    int n = servo_no(n_in);
    uint g = pins[n];
    uint32_t cc = pwm_hw->slice[pwm_gpio_to_slice_num(g)].cc;
    return MP_OBJ_NEW_SMALL_INT(pwm_gpio_to_channel(g) ? cc >> 16 : cc & 0xffff);
}
static MP_DEFINE_CONST_FUN_OBJ_1(jc_level_obj, jc_level);

static void box_start(void) {
    if (box_on) return;
    box_on = true;
    uint32_t boots = 0;
    if (box_ok(&box)) { old = box; boots = box.boots + 1; for (int i = 0; i < BOX_N; i++) old.row[i].s[BOX_W - 1] = 0; }
    box_clear(&box, boots);
}

static mp_obj_t jc_put(mp_obj_t s_in) {
    size_t n; const char *s = mp_obj_str_get_data(s_in, &n);
    box_start();
    box_put(&box, ms_now(), s, n);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(jc_put_obj, jc_put);

static mp_obj_t jc_at(mp_obj_t n_in) { box.at = mp_obj_get_int(n_in); return mp_const_none; }     // 今どの仕事をしているか
static MP_DEFINE_CONST_FUN_OBJ_1(jc_at_obj, jc_at);

static mp_obj_t jc_last(void) {         // 前の起動の記録 (続けて動いている回数, していた仕事, [(ミリ秒, できごと)])
    box_start();
    if (!box_ok(&old)) return mp_const_none;
    mp_obj_t l = mp_obj_new_list(0, NULL);
    uint32_t from = old.next > BOX_N ? old.next - BOX_N : 0;
    for (uint32_t i = from; i < old.next; i++) {
        const box_row_t *r = &old.row[i % BOX_N];
        size_t n = strlen(r->s);
        if (!utf8_check((const byte *)r->s, n)) continue;
        mp_obj_t t[2] = { mp_obj_new_int_from_uint(r->ms), mp_obj_new_str(r->s, n) };
        mp_obj_list_append(l, mp_obj_new_tuple(2, t));
    }
    mp_obj_t v[3] = { mp_obj_new_int_from_uint(old.boots), mp_obj_new_int_from_uint(old.at), l };
    return mp_obj_new_tuple(3, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(jc_last_obj, jc_last);

static const mp_rom_map_elem_t tbl[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_jcore) },
    { MP_ROM_QSTR(MP_QSTR_init), MP_ROM_PTR(&jc_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_tune), MP_ROM_PTR(&jc_tune_obj) },
    { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&jc_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_push), MP_ROM_PTR(&jc_push_obj) },
    { MP_ROM_QSTR(MP_QSTR_state), MP_ROM_PTR(&jc_state_obj) },
    { MP_ROM_QSTR(MP_QSTR_ticks), MP_ROM_PTR(&jc_ticks_obj) },
    { MP_ROM_QSTR(MP_QSTR_level), MP_ROM_PTR(&jc_level_obj) },
    { MP_ROM_QSTR(MP_QSTR_put), MP_ROM_PTR(&jc_put_obj) },
    { MP_ROM_QSTR(MP_QSTR_at), MP_ROM_PTR(&jc_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_last), MP_ROM_PTR(&jc_last_obj) },
};
static MP_DEFINE_CONST_DICT(globals, tbl);
const mp_obj_module_t mp_module_jcore = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_jcore, mp_module_jcore);

// 中継エンジン。natmodとして .mpy にし、Wi-Fi更新で届ける
#include "py/dynruntime.h"
#include "../relay_api.h"
#include "../engine_core.h"

// .mpyの中からは標準関数を呼べないので自前で用意する
void *__attribute__((optimize("no-tree-loop-distribute-patterns"))) memset(void *d, int c, size_t n) {
    for (uint8_t *p = d; n--;) *p++ = (uint8_t)c;
    return d;
}
void *__attribute__((optimize("no-tree-loop-distribute-patterns"))) memcpy(void *d, const void *s, size_t n) {
    uint8_t *p = d;
    for (const uint8_t *q = s; n--;) *p++ = *q++;
    return d;
}

napt_t *N;       // Python側の bytearray を借りる（GCはPythonが参照を持って守る）
relay_api_t table;

static int packet(uint8_t *ip, int have, int from_ap, uint32_t ms, const relay_env_t *e) {
    napt_t *n = N;
    if (!n) return 0;
    n->ap = e->ap;
    n->sta = e->sta;
    n->stamask = e->mask;
    n->dns = e->dns;
    return from_ap ? napt_out(n, ip, have, ms) : napt_in(n, ip, have, ms);
}

static mp_obj_t size(void) { return mp_obj_new_int(sizeof(napt_t)); }
static MP_DEFINE_CONST_FUN_OBJ_0(size_obj, size);

static mp_obj_t begin(mp_obj_t buf) {       // 作業場所を渡すと、土台に渡す番地を返す
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_RW);
    if (b.len < sizeof(napt_t) || ((uintptr_t)b.buf & 3)) mp_raise_ValueError("buffer");
    memset(b.buf, 0, sizeof(napt_t));
    N = b.buf;
    table.abi = RELAY_ABI;
    table.packet = packet;
    return mp_obj_new_int_from_uint((uintptr_t)&table);
}
static MP_DEFINE_CONST_FUN_OBJ_1(begin_obj, begin);

static mp_obj_t allow(mp_obj_t ip, mp_obj_t yes) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(ip, &b, MP_BUFFER_READ);
    if (b.len != 4 || !N) return mp_const_false;
    napt_allow(N, n_ip(b.buf), mp_obj_is_true(yes));
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_2(allow_obj, allow);

static mp_obj_t stats(mp_obj_t ms) {
    uint32_t t = mp_obj_get_int(ms), n = 0;
    for (int i = 0; N && i < NAPT_N; i++) n += N->e[i].proto && ((t - N->e[i].t) & 0x3fffffff) < n_life(&N->e[i]);
    mp_obj_t v[3] = { mp_obj_new_int(n), mp_obj_new_int_from_uint(N ? N->bytes : 0), mp_obj_new_int_from_uint(N ? N->drops : 0) };
    return mp_obj_new_tuple(3, v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(stats_obj, stats);

mp_obj_t mpy_init(mp_obj_fun_bc_t *self, size_t n_args, size_t n_kw, mp_obj_t *args) {
    MP_DYNRUNTIME_INIT_ENTRY
    mp_store_global(MP_QSTR_size, MP_OBJ_FROM_PTR(&size_obj));
    mp_store_global(MP_QSTR_begin, MP_OBJ_FROM_PTR(&begin_obj));
    mp_store_global(MP_QSTR_allow, MP_OBJ_FROM_PTR(&allow_obj));
    mp_store_global(MP_QSTR_stats, MP_OBJ_FROM_PTR(&stats_obj));
    MP_DYNRUNTIME_INIT_EXIT
}

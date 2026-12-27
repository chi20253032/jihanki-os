// 画面を送る芯。ファイルを読んで通信へ渡すところを、全部C言語で回す。
// 送れるだけ送ったらすぐ戻るので、送っている間もほかの人の画面や販売は待たされない
#include "py/runtime.h"
#include "py/stream.h"
#include "py/mperrno.h"

#define CHUNK 4096
#define TURN 8                          // 1回に進む回数。ここで必ず戻り、順番をゆずる

typedef struct {
    mp_obj_base_t base;
    mp_obj_t file, sock;
    uint8_t *buf;
    uint32_t at, len;
    bool eof;
} pump_t;

static mp_obj_t pump_make(const mp_obj_type_t *type, size_t na, size_t nk, const mp_obj_t *a) {
    mp_arg_check_num(na, nk, 2, 2, false);
    mp_get_stream_raise(a[0], MP_STREAM_OP_READ);
    mp_get_stream_raise(a[1], MP_STREAM_OP_WRITE);
    pump_t *p = mp_obj_malloc(pump_t, type);
    p->file = a[0]; p->sock = a[1]; p->buf = m_new(uint8_t, CHUNK);
    p->at = p->len = 0; p->eof = false;
    return MP_OBJ_FROM_PTR(p);
}

// 送った大きさ。0=今は送れない（少し待つ）、-1=全部送り終わった
static mp_obj_t pump_go(mp_obj_t self) {
    pump_t *p = MP_OBJ_TO_PTR(self);
    const mp_stream_p_t *r = mp_get_stream(p->file), *w = mp_get_stream(p->sock);
    int err = 0;
    mp_int_t sent = 0;
    for (int n = 0; n < TURN; n++) {
        if (p->at == p->len) {
            if (p->eof) return MP_OBJ_NEW_SMALL_INT(sent ? sent : -1);
            mp_uint_t k = r->read(p->file, p->buf, CHUNK, &err);
            if (k == MP_STREAM_ERROR) mp_raise_OSError(err);
            p->at = 0; p->len = k;
            if (!k) { p->eof = true; continue; }
        }
        mp_uint_t k = w->write(p->sock, p->buf + p->at, p->len - p->at, &err);
        if (k == MP_STREAM_ERROR) {
            if (mp_is_nonblocking_error(err)) break;
            mp_raise_OSError(err);
        }
        if (!k) break;
        p->at += k; sent += k;
    }
    return MP_OBJ_NEW_SMALL_INT(sent);
}
static MP_DEFINE_CONST_FUN_OBJ_1(pump_go_obj, pump_go);

static const mp_rom_map_elem_t pump_tbl[] = { { MP_ROM_QSTR(MP_QSTR_go), MP_ROM_PTR(&pump_go_obj) } };
static MP_DEFINE_CONST_DICT(pump_dict, pump_tbl);
MP_DEFINE_CONST_OBJ_TYPE(pump_type, MP_QSTR_Pump, MP_TYPE_FLAG_NONE, make_new, pump_make, locals_dict, &pump_dict);

static const mp_rom_map_elem_t tbl[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_jsend) },
    { MP_ROM_QSTR(MP_QSTR_Pump), MP_ROM_PTR(&pump_type) },
};
static MP_DEFINE_CONST_DICT(globals, tbl);
const mp_obj_module_t mp_module_jsend = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_jsend, mp_module_jsend);

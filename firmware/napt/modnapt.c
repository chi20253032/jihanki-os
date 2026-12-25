// MicroPythonの napt モジュール。lwIPの受信口で中継を行う
#include "py/runtime.h"
#include "py/mphal.h"
#include "lwip/netif.h"
#include "lwip/dns.h"
#include "lwip/pbuf.h"
#include "lwip/sys.h"
#include "lib/cyw43-driver/src/cyw43.h"
#include "napt_core.h"

static napt_t N;
static volatile bool on;

int jihanki_ip4_input(struct pbuf *p, struct netif *in) {
    struct netif *sta = &cyw43_state.netif[CYW43_ITF_STA], *ap = &cyw43_state.netif[CYW43_ITF_AP];
    if (in == ap && !on) return 0;
    if (!on || (in != sta && in != ap)) return 0;
    N.ap = ip_2_ip4(&ap->ip_addr)->addr;
    N.sta = netif_is_up(sta) ? ip_2_ip4(&sta->ip_addr)->addr : 0;
    N.stamask = ip_2_ip4(&sta->netmask)->addr;
    const ip_addr_t *d = dns_getserver(0);
    N.dns = d && IP_IS_V4(d) ? ip_2_ip4(d)->addr : 0;
    int r = in == ap ? napt_out(&N, p->payload, p->len, sys_now()) : napt_in(&N, p->payload, p->len, sys_now());
    if (r == NAPT_LOCAL) return 0;
    if (r == NAPT_FWD) {
        uint8_t *ip = p->payload;
        uint16_t len = ip[2] << 8 | ip[3];
        if (len <= p->tot_len) {
            pbuf_realloc(p, len);           // イーサネットの詰め物を外す
            ip4_addr_t to;
            memcpy(&to.addr, ip + 16, 4);
            struct netif *o = in == ap ? sta : ap;
            o->output(o, p, &to);
        }
    }
    pbuf_free(p);
    return 1;
}

static mp_obj_t napt_start(void) {
    MICROPY_PY_LWIP_ENTER
    memset(&N, 0, sizeof N);
    on = true;
    MICROPY_PY_LWIP_EXIT
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(napt_start_obj, napt_start);

static mp_obj_t napt_clear(void) {
    MICROPY_PY_LWIP_ENTER
    memset(N.ok, 0, sizeof N.ok);
    memset(N.e, 0, sizeof N.e);
    MICROPY_PY_LWIP_EXIT
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(napt_clear_obj, napt_clear);

static mp_obj_t napt_allow_(mp_obj_t ip, mp_obj_t yes) {
    ip4_addr_t a;
    if (!ip4addr_aton(mp_obj_str_get_str(ip), &a)) return mp_const_false;
    MICROPY_PY_LWIP_ENTER
    napt_allow(&N, a.addr, mp_obj_is_true(yes));
    MICROPY_PY_LWIP_EXIT
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_2(napt_allow_obj, napt_allow_);

static mp_obj_t napt_stats(void) {
    uint32_t n = 0, t = sys_now();
    for (int i = 0; i < NAPT_N; i++) n += N.e[i].proto && t - N.e[i].t < n_life(&N.e[i]);
    mp_obj_t v[3] = { mp_obj_new_int_from_uint(n), mp_obj_new_int_from_uint(N.bytes), mp_obj_new_int_from_uint(N.drops) };
    return mp_obj_new_tuple(3, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(napt_stats_obj, napt_stats);

static const mp_rom_map_elem_t tbl[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_napt) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&napt_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&napt_clear_obj) },
    { MP_ROM_QSTR(MP_QSTR_allow), MP_ROM_PTR(&napt_allow_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&napt_stats_obj) },
};
static MP_DEFINE_CONST_DICT(globals, tbl);
const mp_obj_module_t mp_module_napt = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&globals };
MP_REGISTER_MODULE(MP_QSTR_napt, mp_module_napt);

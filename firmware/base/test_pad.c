// コントローラーの芯と無線を、パソコンで試す。にせの無線部品と、にせのSwitchを相手にする
// gcc -g -fsanitize=address,undefined -I base/bt -I $BT/src ... （tests/pad.sh）
#include <assert.h>
#include <stdio.h>
#include "pad_bt.h"
static uint32_t T = 1000; static uint32_t pad_ms(void) { return T; }
static int N; static void ok(bool v, const char *s) { if (!v) { printf("NG %s\n", s); exit(1); } N++; printf("OK %s\n", s); }

// ---- 時計
static btstack_linked_list_t tm; static void r0(void) { tm = NULL; btstack_run_loop_base_init(); }
static void rs(btstack_timer_source_t *t, uint32_t ms) { t->timeout = T + ms + 1; }
static void ra(btstack_timer_source_t *t) { btstack_linked_list_add(&tm, &t->item); }
static bool rd(btstack_timer_source_t *t) { return btstack_linked_list_remove(&tm, &t->item); }
static void rp(void) {}
static const btstack_run_loop_t loop = { r0, btstack_run_loop_base_add_data_source, btstack_run_loop_base_remove_data_source, btstack_run_loop_base_enable_data_source_callbacks, btstack_run_loop_base_disable_data_source_callbacks, rs, ra, rd, NULL, NULL, pad_ms, rp, NULL, NULL };

// ---- にせの無線部品
static void (*up)(uint8_t, uint8_t *, uint16_t);
typedef struct { uint8_t type, d[1100]; int n; } pk_t; static pk_t Q[64]; static int qh, qt;
static void put(uint8_t type, const void *d, int n) { pk_t *k = &Q[qt++ % 64]; assert(qt - qh < 64); k->type = type; memcpy(k->d, d, n); k->n = n; }
static uint8_t seen_cod[3], seen_name[16], scan, seen_addr[6]; static int cod_before_scan = -1; static bool encrypted, key_sent;
static const uint8_t SW[6] = { 0x98, 0xB6, 0xE9, 1, 2, 3 }; static uint8_t SWr[6];
static uint8_t acl_in[64][300]; static int acl_len[64], ah, at;
static void cc(uint16_t op, const uint8_t *p, int n) { uint8_t e[260] = { HCI_EVENT_COMMAND_COMPLETE, n + 3, 1, op, op >> 8 }; memcpy(e + 5, p, n); put(HCI_EVENT_PACKET, e, n + 5); }
static void cs(uint16_t op) { uint8_t e[] = { HCI_EVENT_COMMAND_STATUS, 4, 0, 1, op, op >> 8 }; put(HCI_EVENT_PACKET, e, 6); }
static int t_open(void) { return 0; }
static void t_init(const void *c) { (void)c; }
static void t_reg(void (*h)(uint8_t, uint8_t *, uint16_t)) { up = h; }
static int t_can(uint8_t t) { (void)t; return 1; }
static int t_send(uint8_t type, uint8_t *p, int n) {
    static uint8_t sent[] = { HCI_EVENT_TRANSPORT_PACKET_SENT, 0 };
    if (type == HCI_COMMAND_DATA_PACKET) {
        uint16_t op = p[0] | p[1] << 8; uint8_t r[80] = { 0 };
        if (op == 0x1001) { r[1] = 9; r[5] = 9; r[3] = 0x31; r[4] = 1; cc(op, r, 9); }
        else if (op == 0x1002) { memset(r + 1, 0xff, 64); cc(op, r, 65); }
        else if (op == 0x1003) { memset(r + 1, 0xff, 8); r[5] = 0xdf; cc(op, r, 9); }
        else if (op == 0x1005) { r[1] = 0xfd; r[2] = 3; r[3] = 64; r[4] = 8; cc(op, r, 8); }
        else if (op == 0x1009) { memcpy(r + 1, "\x11\x22\x33\x8a\xbb\x7c", 6); cc(op, r, 7); }
        else if (op == 0x0c24) { memcpy(seen_cod, p + 3, 3); cc(op, r, 1); }
        else if (op == 0x0c13) { memcpy(seen_name, p + 3, 15); cc(op, r, 1); }
        else if (op == 0x0c1a) { scan = p[3]; if (scan && cod_before_scan < 0) cod_before_scan = seen_cod[0] == 0x08 && seen_cod[1] == 0x25; cc(op, r, 1); }
        else if (op == 0x0409) { cs(op); uint8_t e[13] = { HCI_EVENT_CONNECTION_COMPLETE, 11, 0, 0x0b, 0 }; memcpy(e + 5, SWr, 6); e[11] = 1; put(HCI_EVENT_PACKET, e, 13); }
        else if (op == 0x0405) { cs(op); uint8_t e[13] = { HCI_EVENT_CONNECTION_COMPLETE, 11, 0, 0x0b, 0 }; memcpy(e + 5, SWr, 6); e[11] = 1; put(HCI_EVENT_PACKET, e, 13); }
        else if (op == 0x041b) { cs(op); uint8_t e[13] = { HCI_EVENT_READ_REMOTE_SUPPORTED_FEATURES_COMPLETE, 11, 0, 0x0b, 0 }; memset(e + 5, 0xff, 8); e[9] = 0xdf; put(HCI_EVENT_PACKET, e, 13); }
        else if (op == 0x041c) { cs(op); uint8_t e[15] = { HCI_EVENT_READ_REMOTE_EXTENDED_FEATURES_COMPLETE, 13, 0, 0x0b, 0, p[5], 2 }; e[7] = 1; put(HCI_EVENT_PACKET, e, 15); }
        else if (op == 0x0411) { cs(op); uint8_t e[] = { HCI_EVENT_AUTHENTICATION_COMPLETE, 3, 0, 0x0b, 0 }; put(HCI_EVENT_PACKET, e, 5); }
        else if (op == 0x0413) { cs(op); encrypted = true; uint8_t e[] = { HCI_EVENT_ENCRYPTION_CHANGE, 4, 0, 0x0b, 0, 1 }; put(HCI_EVENT_PACKET, e, 6); }
        else if (op == 0x1408) { r[1] = 0x0b; r[3] = 16; cc(op, r, 4); }
        else if (op == 0x0406) { cs(op); uint8_t e[] = { HCI_EVENT_DISCONNECTION_COMPLETE, 4, 0, 0x0b, 0, 0x16 }; put(HCI_EVENT_PACKET, e, 6); }
        else if (op == 0x040b) { key_sent = true; memcpy(r + 1, p + 3, 6); cc(op, r, 7); }
        else if (op == 0x0c35) { }          // 受け取った数の知らせ。返事はいらない
        else if (op == 0x042b || op == 0x042c || op == 0x040c) { memcpy(r + 1, p + 3, 6); cc(op, r, 7); }
        else if ((op >> 10) == 0x3f) cc(op, r, 1);
        else if ((op >> 10) == 1 || (op >> 10) == 2) cs(op);
        else cc(op, r, 1);
        if (op == 0xfc01) memcpy(seen_addr, p + 3, 6);
    } else if (type == HCI_ACL_DATA_PACKET) {
        assert(n < 300); memcpy(acl_in[at % 64], p, n); acl_len[at++ % 64] = n;
        uint8_t e[] = { HCI_EVENT_NUMBER_OF_COMPLETED_PACKETS, 5, 1, 0x0b, 0, 1, 0 }; put(HCI_EVENT_PACKET, e, 7);
    }
    up(HCI_EVENT_PACKET, sent, 2);
    return 0;
}
static const hci_transport_t fake = { "FAKE", t_init, t_open, t_open, t_reg, t_can, t_send, NULL, NULL, NULL };
static void turn(int ms) {
    for (int k = 0; k < ms; k += 5) {
        T += 5;
        while (qh != qt) { pk_t *q = &Q[qh++ % 64]; static uint8_t b[1300]; memcpy(b + 64, q->d, q->n); up(q->type, b + 64, q->n); }
        for (int g = 0; g < 20; g++) {
            btstack_timer_source_t *d = NULL;
            for (btstack_linked_item_t *i = tm; i; i = i->next) if ((int32_t)(T - ((btstack_timer_source_t *)i)->timeout) >= 0) { d = (btstack_timer_source_t *)i; break; }
            if (!d) break; rd(d); d->process(d);
        }
        bt_tick(T);
    }
}
// ---- にせのSwitch
static uint8_t sid = 1; static uint16_t ctl_r, int_r, sdp_r;
static void acl(uint16_t cid, const void *d, int n) { uint8_t b[600] = { 0x0b, 0x20, n + 4, (n + 4) >> 8, n, n >> 8, cid, cid >> 8 }; memcpy(b + 8, d, n); put(HCI_ACL_DATA_PACKET, b, n + 8); }
static void sig(uint8_t code, const void *d, int n) { uint8_t b[60] = { code, sid++, n, n >> 8 }; memcpy(b + 4, d, n); acl(1, b, n + 4); }
static uint8_t *take(uint16_t cid, int *n) { while (ah != at) { uint8_t *p = acl_in[ah % 64]; int L = acl_len[ah++ % 64]; if ((p[6] | p[7] << 8) == cid) { *n = L - 8; return p + 8; } } return NULL; }
static uint16_t open_ch(uint16_t psm, uint16_t mine) {
    uint8_t q[] = { psm, psm >> 8, mine, mine >> 8 }; sig(2, q, 4); uint16_t rem = 0; bool cfg = false;
    for (int k = 0; k < 60; k++) { turn(20); int n; uint8_t *p; while ((p = take(1, &n))) {
        if (p[0] == 3 && !(p[8] | p[9]) ) { rem = p[4] | p[5] << 8; uint8_t c[] = { rem, rem >> 8, 0, 0 }; sig(4, c, 4); }
        if (p[0] == 4) { uint8_t c[10] = { 5, p[1], 6, 0, rem, rem >> 8, 0, 0, 0, 0 }; acl(1, c, 10); cfg = true; }
        if (p[0] == 5 && cfg && rem) return rem; } }
    return cfg ? rem : 0;
}
static uint8_t *ask(uint8_t cmd, const void *a, int an, int total) {
    static uint8_t keep[60]; uint8_t b[60] = { 0xa2, 1, 5, 0, 1, 0x40, 0x40, 0, 1, 0x40, 0x40, cmd }; memcpy(b + 12, a, an); ah = at; acl(int_r, b, total); 
    for (int k = 0; k < 20; k++) { turn(5); int n; uint8_t *p; while ((p = take(0x71, &n))) if (p[0] == 0xa1 && p[1] == 0x21) { assert(n == 50); memcpy(keep, p, 50); return keep; } } return NULL;
}
static uint8_t *report(void) { ah = at; for (int k = 0; k < 20; k++) { turn(5); int n; uint8_t *p = take(0x71, &n); if (p && p[1] == 0x30) return p; } return NULL; }

int main(void) {
    for (int i = 0; i < 6; i++) SWr[i] = SW[5 - i];
    // 決まりごと
    pad_t p = { 0 }; pad_in_t in = { 8, { 100, 0, 0, 0 } }; uint32_t t = 0xfffffff0u;       // 時計が1周するところでも同じ
    ok(!pad_live(&p, &in, t, 500), "待機では、入力を受け付けない"); ok(pad_allow(&p, true, t) && pad_live(&p, &in, t, 500), "許可にすると受け付ける");
    pad_tick(&p, t + 5); ok(p.out.btn == 8 && p.out.s[0] == 100, "入力がそのまま出る"); pad_tick(&p, t + 505); ok(!p.out.btn && !p.out.s[0] && p.mode == PAD_IDLE && p.why == WHY_LOST, "0.5秒途絶えたら、全部はなして待機に戻る（時計が1周しても）");
    pad_allow(&p, true, 0); pad_live(&p, &in, 0, 60000); pad_tick(&p, 4001); ok(!p.out.btn && p.why == WHY_HUNG && p.mode == PAD_IDLE, "OSが固まったら、C言語だけで止める");
    const uint8_t prog[] = { 50,0, 8,0,0, 0,0,0,0,  30,0, 0,0,0, 0,0,0,0,  0xd0,7, 0,0,0x40, 100,0,0,0 }; pad_allow(&p, true, 0);
    ok(!pad_play(&p, prog, 10, 1, 0) && !pad_play(&p, prog, 27, 0, 0), "形のおかしいマクロは断る"); ok(pad_play(&p, prog, 27, 2, 0) && !pad_live(&p, &in, 0, 100), "マクロの間は、手の入力を混ぜない");
    int a = 0, l = 0; for (uint32_t k = 0; k < 4200; k += 5) { p.alive_until = k + 4000; pad_tick(&p, k); a += p.out.btn == 8; l += p.out.btn == 0x400000 && p.out.s[0] == 100; } ok(a == 20 && l == 800 && !p.run && p.mode == PAD_ALLOW && p.why == WHY_DONE && !p.out.btn, "マクロは長さどおりに2回くり返し、終わったら全部はなす");
    pad_play(&p, prog, 27, 9, 0); pad_estop(&p); pad_tick(&p, 10); ok(!p.out.btn && !p.run && !pad_allow(&p, true, 10) && !pad_allow(&p, false, 10) && p.mode == PAD_ESTOP, "緊急停止は、許可の命令では解けない");
    p.mode = PAD_IDLE; pad_allow(&p, true, 0); in.btn = 8; pad_live(&p, &in, 0, 2000); p.turbo = 8; p.half = 50; a = 0; bool was = false; for (uint32_t k = 0; k < 1000; k += 5) { pad_tick(&p, k); bool d = p.out.btn & 8; a += d && !was; was = d; } ok(a == 10, "連射は、1秒に10回");
    {   // くり返しの命令、振動、押し抜け
        const uint8_t q[] = { 0,0,1,3,0,0,0,0,0,  0,0,1,2,0,0,0,0,0,  20,0,8,0,0,0,0,0,0,  20,0,0,0,0,0,0,0,0,  0,0,2,0,0,0,0,0,0,  30,0,0,0,0,0,0,0,0,  0,0,2,0,0,0,0,0,0 };
        pad_t g = { 0 }; pad_allow(&g, true, 0); ok(!pad_play(&g, q, 9, 1, 0) && !pad_play(&g, q + 36, 9, 1, 0) && !pad_play(&g, q, 63 - 9, 1, 0), "対にならないくり返しは断る"); ok(pad_play(&g, q, 63, 2, 0), "くり返しの中のくり返し");
        int up = 0, len = 0; bool w = false; uint32_t k = 0; for (; k < 2000 && (k == 0 || g.run); k += 5) { g.alive_until = k + 4000; pad_tick(&g, k); bool d = g.out.btn == 8; up += d && !w; len += d; w = d; }
        ok(up == 12 && len == 48 && k >= 660 && k <= 670 && g.why == WHY_DONE, "3回×2回×全体2回で12回押し、時間も合う");
        const uint8_t n[] = { 50,0,8,0,0,0,0,0,0,  100,0,0,0,0,0,0,0,0,  0,0,3,30,40,0,0,0,0,  50,0,1,0,0,0,0,0,0 }, big[8] = { 0,0x79,0x40,0x40, 0,1,0x40,0x40 }, no[8] = { 0,1,0x40,0x40, 0,1,0x40,0x40 };
        pad_play(&g, n, 36, 1, 5000); for (k = 5000; k < 5300 && g.run; k += 5) { g.alive_until = k + 4000; pad_tick(&g, k); pad_rumble(&g, no, k); } ok(!g.run && g.why == WHY_CALM && g.i == 2 && g.mode == PAD_ALLOW, "来るはずの振動が来なければ止まり、場所が分かる");
        pad_play(&g, n, 36, 1, 6000); for (k = 6000; k < 6400 && g.run; k += 5) { g.alive_until = k + 4000; pad_tick(&g, k); if (k > 6060 && k < 6120 && k % 15 == 0) pad_rumble(&g, big, k); } ok(g.why == WHY_DONE && g.feels == 1 && g.feel[0].lv == 60, "振動が来れば進む。続いた振動は1つに数える");
        uint8_t a4[18]; memcpy(a4, n + 9, 18); a4[11] = 4; pad_play(&g, a4, 18, 1, 7000); for (k = 7000; k < 7300 && g.run; k += 5) { g.alive_until = k + 4000; if (k == 7050 || k == 7065 || k == 7080 || k == 7095) pad_rumble(&g, big, k); pad_tick(&g, k); } ok(g.why == WHY_FELT, "来てはいけない振動で止まる");
        g.feels = 0xffffffffu - 10; for (int z = 0; z < 60; z++) pad_rumble(&g, big, 9000 + z * 100); ok(g.feels == 49, "振動の数が一周しても壊れない");
        static pad_raw_t rw; g = (pad_t){ 0 }; g.raw = &rw; for (k = 0; k < 90; k += 15) pad_rumble(&g, no, k); ok(!rw.n, "静かな間は、波を残さない"); for (; k < 1200; k += 15) pad_rumble(&g, k < 600 ? big : k < 900 ? n + 1 : no, k);
        ok(rw.n >= 5 && rw.n <= 10 && !memcmp(rw.d[0] + 2, big, 8) && rw.d[0][0] == 90 && !memcmp(rw.d[(rw.n - 1)] + 2, no, 8), "振動の波が、届いた形と時刻のまま残る"); rw.n = 0xffffffffu; pad_rumble(&g, big, 9999); ok(rw.n > PAD_RAWS, "波の数が一周しても壊れない");
        const uint8_t o[] = { 50,0,8,0,0,0,0,0,0, 50,0,0,0,0,0,0,0,0 }; g = (pad_t){ 0 }; g.track = true; pad_allow(&g, true, 0); pad_play(&g, o, 18, 1, 0); len = 0; for (k = 0; k < 900 && g.run; k += 5) { g.alive_until = k + 4000; pad_tick(&g, k); if (g.out.btn) len++; if (k >= 400) g.sent += k % 15 == 0; }
        ok(len >= 80 && len <= 87 && g.why == WHY_DONE, "電波が0.4秒止まっても、Aは抜けずに送ってから進む");
        g.sent = 0; pad_play(&g, o, 18, 1, 0); for (k = 0; k < 5000 && g.run; k += 5) { g.alive_until = k + 4000; pad_tick(&g, k); } ok(!g.run && k < 2300, "送れないままでも、止まったきりにはならない");
    }
    uint8_t r[49]; p.out.s[0] = 100; p.out.s[1] = -100; pad_std(&p, r, 0, false); ok((r[5] | (r[6] & 15) << 8) == 0xe00 && (r[6] >> 4 | r[7] << 4) == 0x200, "スティックの端の値");
    uint16_t c0 = pad_spi(0x6040) | (pad_spi(0x6041) & 15) << 8, m0 = pad_spi(0x603d) | (pad_spi(0x603e) & 15) << 8; ok(c0 == 0x800 && m0 == 0x600, "中の記録と、スティックの範囲が合っている");

    // 無線
    btstack_memory_init(); btstack_run_loop_init(&loop); hci_init(&fake, NULL); bt_setup(); bt.up = true; hci_power_control(HCI_POWER_ON); turn(3000);
    ok(bt.ready, "無線の準備ができる"); ok(!strcmp((char *)seen_name, "Pro Controller") && seen_cod[0] == 0x08 && seen_cod[1] == 0x25 && !seen_cod[2], "名前と種類");
    ok(!(scan & 1), "頼むまでは、まわりから見えない"); gap_connectable_control(1); gap_discoverable_control(1); bt.link = LINK_WAIT; bt.wait_until = T + 60000; turn(100); ok(scan == 3 && cod_before_scan == 1, "つなぐときだけ見える。種類は、見える前に決まっている（Switch 2の条件）");
    { uint8_t e[12] = { HCI_EVENT_CONNECTION_REQUEST, 10 }; memcpy(e + 2, SWr, 6); e[9] = 0x25; e[11] = 1; put(HCI_EVENT_PACKET, e, 12); } turn(200);
    { uint8_t e[11] = { HCI_EVENT_IO_CAPABILITY_RESPONSE, 9 }; memcpy(e + 2, SWr, 6); e[8] = 1; e[10] = 4; put(HCI_EVENT_PACKET, e, 11); uint8_t q[8] = { HCI_EVENT_IO_CAPABILITY_REQUEST, 6 }; memcpy(q + 2, SWr, 6); put(HCI_EVENT_PACKET, q, 8); turn(50);
      uint8_t k[25] = { HCI_EVENT_LINK_KEY_NOTIFICATION, 23 }; memcpy(k + 2, SWr, 6); for (int i = 0; i < 16; i++) k[8 + i] = i * 3; k[24] = 4; put(HCI_EVENT_PACKET, k, 25); turn(50); ok(bt.has_key && !memcmp(bt.peer, SW, 6), "相手の鍵を覚える");
      encrypted = true; uint8_t c[] = { HCI_EVENT_ENCRYPTION_CHANGE, 4, 0, 0x0b, 0, 1 }; put(HCI_EVENT_PACKET, c, 6); turn(100); }
    sdp_r = open_ch(1, 0x61); ok(sdp_r, "Switchが、機能の一覧を聞ける");
    { const uint8_t q[] = { 6, 0, 1, 0, 0x0f, 0x35, 3, 0x19, 0x11, 0x24, 1, 0, 0x35, 5, 0x0a, 0, 0, 0xff, 0xff, 0 }; ah = at; acl(sdp_r, q, sizeof q); turn(200); int n; uint8_t *z = take(0x61, &n); bool f = false; for (int i = 0; z && i + 8 < n; i++) f |= !memcmp(z + i, "\x05\x01\x09\x05\xA1\x01", 6); ok(z && z[0] == 7 && f, "一覧に、コントローラーの説明が入っている"); }
    ctl_r = open_ch(0x11, 0x70); int_r = open_ch(0x13, 0x71); turn(200); ok(ctl_r && int_r && bt.link == LINK_ON, "Switchがつないでくると、つながる");
    pad.addr[0] = 0x7c;
    uint8_t *q = ask(2, "", 0, 50); ok(q && q[14] == 0x82 && q[15] == 2 && q[18] == 3 && q[20] == 0x7c, "「だれ？」に、Proコントローラーと答える");
    const uint8_t rd6050[] = { 0x50, 0x60, 0, 0, 13 }; q = ask(0x10, rd6050, 5, 50); ok(q && q[14] == 0x90 && q[16] == 0x50 && q[17] == 0x60 && q[20] == 13 && q[21] == 0x1a && q[33] == 0xff, "中の記録を読ませる");
    q = ask(3, "\x30", 1, 50); ok(q && q[14] == 0x80 && q[15] == 3, "送り方を決める"); q = ask(0x40, "\1", 1, 38); ok(q && q[15] == 0x40, "長さがちがう問い合わせにも答える（Switch 2の備え）"); q = ask(0x30, "\1", 1, 50); ok(q && pad.player == 1, "何番目のコントローラーか覚える"); q = ask(0x77, "", 0, 50); ok(q && q[14] == 0x80 && q[15] == 0x77, "知らない問い合わせにも、返事をする");
    q = report(); ok(q && q[4] == 0 && q[14] == 0x75, "何もしなければ、何も押していない"); pad_allow(&pad, true, T); in = (pad_in_t){ 8, { 0, 100, 0, 0 } }; pad_live(&pad, &in, T, 300); turn(30); q = report(); ok(q && q[4] == 8 && (q[8] >> 4 | q[9] << 4) == 0xe00, "Aと上が、Switchに届く");
    turn(400); q = report(); ok(q && q[4] == 0 && pad.mode == PAD_IDLE, "途絶えたら、はなしたことがSwitchに届く");
    uint32_t s0 = pad.sent; turn(1500); ok(pad.sent - s0 > 60 && pad.sent - s0 < 110, "1秒に50〜70回送る"); 
    { uint8_t v[12] = { 0xa2, 0x10, 0, 0, 0x79, 0x40, 0x40, 0, 1, 0x40, 0x40 }; uint32_t f = pad.feels; acl(int_r, v, 11); turn(20); ok(pad.feels == f + 1, "振動の知らせを受け取る"); }
    pad_allow(&pad, true, T); pad_play(&pad, prog, 27, 100, T); turn(50); { uint8_t e[] = { HCI_EVENT_DISCONNECTION_COMPLETE, 4, 0, 0x0b, 0, 8 }; put(HCI_EVENT_PACKET, e, 6); } turn(100); ok(bt.link == LINK_WAIT && !pad.run && pad.mode == PAD_IDLE && pad.why == WHY_LINK, "切れたらマクロを止め、待機に戻る。勝手に再開しない");
    ah = at; key_sent = false; ok(bt_call() && bt.link == LINK_TRY, "前のSwitchへ、自分からつなぎに行ける"); turn(100); { uint8_t e[8] = { HCI_EVENT_LINK_KEY_REQUEST, 6 }; memcpy(e + 2, SWr, 6); put(HCI_EVENT_PACKET, e, 8); } turn(100); ok(key_sent, "覚えた鍵で、ペアリングなしでつなぐ");
    turn(5000); ok(bt.link == LINK_TRY && bt_line(), "返事を待つ"); turn(8000); ok(bt.link == LINK_WAIT && !bt_line() && !bt.cid, "12秒返事が無ければ、線ごと切って待機に戻る。呼んだまま固まらない");
    ok(bt_call(), "もう一度呼べる"); turn(100); { uint8_t e[8] = { HCI_EVENT_LINK_KEY_REQUEST, 6 }; memcpy(e + 2, SWr, 6); put(HCI_EVENT_PACKET, e, 8); } turn(100); ok(bt_line() != NULL, "線がつながる");
    bt.link = LINK_WAIT; bt.cid = 0; ok(bt_call() && bt.want, "前の線が残っていたら、切ってから呼ぶ"); turn(300); ok(!bt.want && bt.link == LINK_TRY && bt.cid && bt_line(), "切れたあと、自分で呼び直している");
    { uint8_t e[8] = { HCI_EVENT_LINK_KEY_REQUEST, 6 }; memcpy(e + 2, SWr, 6); put(HCI_EVENT_PACKET, e, 8); uint8_t c[] = { HCI_EVENT_ENCRYPTION_CHANGE, 4, 0, 0x0b, 0, 1 }; put(HCI_EVENT_PACKET, c, 6); } turn(100);
    ctl_r = open_ch(0x11, 0x70); int_r = open_ch(0x13, 0x71); turn(300); ok(bt.link == LINK_ON && report(), "切れたあとでも、またつながって入力が届く");
    pad_estop(&pad); turn(3000); ok(bt.link == LINK_ON && report(), "緊急停止しても、つながりは続く"); pad_clear(&pad); pad.mode = PAD_IDLE; ok(pad_allow(&pad, true, T), "解除すれば、また操作できる");
    bt.ask = true; bt.ask_at = T; turn(5); bt.ask = true; bt.ask_at = T - 5000; turn(100); ok(bt.link == LINK_WAIT && pad.mode == PAD_IDLE, "送れなくなったら、つながったふりをやめる"); turn(300); ok(!bt_line(), "線も切れている");
    printf("\n無線とコントローラーの芯: 全部OK（%d項目）\n", N);
}

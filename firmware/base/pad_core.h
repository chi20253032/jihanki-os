// コントローラーの芯。何を送るかをここだけで決める。通信の種類やPicoの部品には関係しないので、パソコンでも試せる
// 決まり: 「操作許可」のときだけ入力を出す。知らせが途絶えたら、必ず全部はなして待機に戻る
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

enum { PAD_IDLE = 0, PAD_ALLOW = 1, PAD_ESTOP = 2 };
enum { WHY_NONE = 0, WHY_LOST = 1, WHY_HUNG = 2, WHY_LINK = 3, WHY_DONE = 4, WHY_STOP = 5 };
#define PAD_STEP 9              // 1手順: 長さ2 ボタン3 スティック4（-100〜100）
#define PAD_MAX_HOLD 60000      // 同じ手順を続けてよい上限（ミリ秒）

typedef struct { uint32_t btn; int8_t s[4]; } pad_in_t;
typedef struct {
    uint8_t mode, why;
    pad_in_t live, out;
    uint32_t live_until, alive_until;   // この時刻までに知らせが無ければ止める
    uint32_t turbo; uint16_t half;      // 連射するボタンと、押す時間（＝はなす時間）
    const uint8_t *prog; uint32_t n, i; // マクロ
    uint32_t t0, loops; bool run, live_on;
    // Switchへの返事
    uint8_t addr[6], player, vib; bool imu, vib_on;
    uint32_t sent;
} pad_t;

static inline bool pad_past(uint32_t now, uint32_t t) { return (int32_t)(now - t) >= 0; }
static inline void pad_clear(pad_t *p) { memset(&p->live, 0, sizeof p->live); memset(&p->out, 0, sizeof p->out); p->run = p->live_on = false; p->prog = 0; p->turbo = 0; }
static inline void pad_halt(pad_t *p, uint8_t why) { pad_clear(p); p->why = why; if (p->mode == PAD_ALLOW) p->mode = PAD_IDLE; }
static inline void pad_estop(pad_t *p) { pad_clear(p); p->mode = PAD_ESTOP; p->why = WHY_STOP; }

static inline bool pad_allow(pad_t *p, bool on, uint32_t now) {      // 緊急停止からは、直接は許可にできない
    if (p->mode == PAD_ESTOP) return false;
    if (!on) { pad_clear(p); p->mode = PAD_IDLE; return true; }
    if (p->mode != PAD_ALLOW) pad_clear(p);
    p->mode = PAD_ALLOW; p->why = WHY_NONE; p->alive_until = now + 4000;
    return true;
}
static inline bool pad_live(pad_t *p, const pad_in_t *in, uint32_t now, uint32_t ms) {
    if (p->mode != PAD_ALLOW || p->run) return false;
    p->live = *in; p->live_until = now + ms; p->live_on = true;
    return true;
}
static inline bool pad_play(pad_t *p, const uint8_t *prog, uint32_t len, uint32_t loops, uint32_t now) {
    if (p->mode != PAD_ALLOW || !len || len % PAD_STEP || !loops) return false;
    for (uint32_t k = 0; k < len; k += PAD_STEP) {
        uint32_t ms = prog[k] | prog[k + 1] << 8;
        if (!ms || ms > PAD_MAX_HOLD) return false;
    }
    pad_clear(p);
    p->prog = prog; p->n = len / PAD_STEP; p->i = 0; p->loops = loops; p->t0 = now; p->run = true; p->why = WHY_NONE;
    return true;
}
// 5ミリ秒ごとに呼ぶ。いま出すべき入力を out に作る
static inline void pad_tick(pad_t *p, uint32_t now) {
    if (p->mode != PAD_ALLOW) { memset(&p->out, 0, sizeof p->out); return; }
    if (pad_past(now, p->alive_until)) { pad_halt(p, WHY_HUNG); return; }
    if (p->run) {
        for (int guard = 0; guard < 64; guard++) {
            const uint8_t *s = p->prog + p->i * PAD_STEP;
            uint32_t ms = s[0] | s[1] << 8;
            if ((int32_t)(now - p->t0) < (int32_t)ms) {
                p->out.btn = s[2] | s[3] << 8 | s[4] << 16;
                memcpy(p->out.s, s + 5, 4);
                return;
            }
            p->t0 += ms;
            if (++p->i >= p->n) {
                p->i = 0;
                if (--p->loops == 0) { uint8_t m = p->mode; pad_clear(p); p->mode = m; p->why = WHY_DONE; return; }
            }
        }
        p->t0 = now;        // 大きく遅れたときは、まとめて進めず、いまから数え直す
        return;
    }
    if (p->live_on && pad_past(now, p->live_until)) { pad_halt(p, WHY_LOST); return; }
    p->out = p->live;
    if (p->turbo && p->half && (now / p->half) & 1) p->out.btn &= ~p->turbo;
}

// ---- Switchへ送る形。スティックは12ビットで、真ん中が0x800、端が±0x600
static inline uint16_t pad_axis(int v) { v = v < -100 ? -100 : v > 100 ? 100 : v; return 0x800 + v * 0x600 / 100; }
static inline void pad_12(uint8_t *b, uint16_t x, uint16_t y) { b[0] = x; b[1] = (x >> 8) | (y << 4); b[2] = y >> 4; }
static inline void pad_std(const pad_t *p, uint8_t *r, uint32_t now, bool usb) {     // 時計から13バイト
    r[0] = now / 5; r[1] = usb ? 0x91 : 0x80;
    r[2] = p->out.btn; r[3] = p->out.btn >> 8; r[4] = p->out.btn >> 16;
    pad_12(r + 5, pad_axis(p->out.s[0]), pad_axis(p->out.s[1]));
    pad_12(r + 8, pad_axis(p->out.s[2]), pad_axis(p->out.s[3]));
    r[11] = p->vib_on ? (const uint8_t[]){ 0x0a, 0x0c, 0x0b, 0x09 }[p->vib & 3] : 0;
}
// コントローラーの中の記録（本物の番地に合わせた、必要な所だけ）
static inline uint8_t pad_spi(uint32_t a) {
    static const uint8_t six[24] = { 0xcc,0,0x40,0,0x91,1, 0,0x40,0,0x40,0,0x40, 0xe7,0xff,0x0e,0,0xdc,0xff, 0x3b,0x34,0x3b,0x34,0x3b,0x34 };
    static const uint8_t cal[18] = { 0x00,0x06,0x60, 0x00,0x08,0x80, 0x00,0x06,0x60,  0x00,0x08,0x80, 0x00,0x06,0x60, 0x00,0x06,0x60 };
    static const uint8_t col[12] = { 0x1a,0x24,0x5c, 0xff,0xff,0xff, 0xff,0x5f,0x9e, 0xff,0xd0,0x2f };
    static const uint8_t par[24] = { 0x50,0xfd,0,0,0xc6,0x0f, 0x0f,0x30,0x61,0x96,0x30,0xf3,0xd4,0x14,0x54,0x41,0x15,0x54,0xc7,0x79,0x9c,0x33,0x36,0x63 };
    if (a == 0x6012) return 0x03;
    if (a == 0x6013) return 0xa0;
    if (a == 0x601b) return 0x02;
    if (a >= 0x6020 && a < 0x6038) return six[a - 0x6020];
    if (a >= 0x603d && a < 0x604f) return cal[a - 0x603d];
    if (a >= 0x6050 && a < 0x605c) return col[a - 0x6050];
    if (a >= 0x6080 && a < 0x6098) return par[a - 0x6080];
    if (a >= 0x6098 && a < 0x60aa) return par[a - 0x6098 + 6];
    return 0xff;
}
// Switchからの問い合わせ（番号1の後ろ。[0]=通し番号 [1..8]=振動 [9]=問い合わせの種類）への返事。rは49バイト
static inline bool pad_reply(pad_t *p, const uint8_t *q, uint32_t len, uint8_t *r, uint32_t now) {
    if (len < 10) return false;
    uint8_t c = q[9], a0 = len > 10 ? q[10] : 0;
    memset(r, 0, 49);
    if (p->vib_on) p->vib++;
    r[0] = 0x21; pad_std(p, r + 1, now, false);
    r[13] = 0x80; r[14] = c;
    switch (c) {
        case 0x01: r[13] = 0x81; r[15] = 0x03; break;
        case 0x02: r[13] = 0x82; r[15] = 0x03; r[16] = 0x48; r[17] = 0x03; r[18] = 0x02; memcpy(r + 19, p->addr, 6); r[25] = 0x01; r[26] = 0x02; break;
        case 0x04: r[13] = 0x83; break;
        case 0x10: {
            if (len < 15) return false;
            uint32_t a = q[10] | q[11] << 8 | q[12] << 16 | (uint32_t)q[13] << 24; uint8_t n = q[14] > 29 ? 29 : q[14];
            r[13] = 0x90; memcpy(r + 15, q + 10, 4); r[19] = n;
            for (int i = 0; i < n; i++) r[20 + i] = pad_spi(a + i);
            break;
        }
        case 0x21: { static const uint8_t m[8] = { 1,0,0xff,0,8,0,0x1b,1 }; r[13] = 0xa0; memcpy(r + 15, m, 8); r[48] = 0xc8; break; }
        case 0x30: p->player = a0 & 15 ? a0 & 15 : a0 >> 4; break;
        case 0x31: r[13] = 0xb0; r[15] = p->player; break;
        case 0x40: p->imu = a0 != 0; break;
        case 0x48: p->vib_on = a0 != 0; break;
        case 0x50: r[13] = 0xd0; r[15] = 0x8a; r[16] = 0x06; break;       // 電池の電圧
        default: break;                                                 // そのほかは「わかりました」だけ返す
    }
    return true;
}
static inline void pad_full(pad_t *p, uint8_t *r, uint32_t now) {       // いつもの入力。49バイト
    static const uint8_t still[12] = { 0x75,0xfd,0xfd,0xff,0x09,0x10,0x21,0,0xd5,0xff,0xe0,0xff };      // 机に置いた本体の傾き
    memset(r, 0, 49);
    r[0] = 0x30; pad_std(p, r + 1, now, false);
    if (p->imu) for (int i = 0; i < 3; i++) memcpy(r + 13 + i * 12, still, 12);
}

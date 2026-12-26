// ネット中継の中心部。lwIPに頼らないので、PCでもそのままテストできる。
// 友達のスマホ(AP側) <-> Picoの家Wi-Fiアドレス(STA側) の住所とポートを書き換える。
#ifndef NAPT_CORE_H
#define NAPT_CORE_H
#include <stdint.h>
#include <string.h>

#define NAPT_N 512              // 同時に覚える通信の数
#define NAPT_PORT 20000         // 外側で使うポートの先頭（Pico自身は49152から使う）
#define NAPT_CLIENTS 8

typedef struct {
    uint32_t cip, rip;          // 友達、相手（ネットワーク順）
    uint16_t cport, rport;
    uint32_t t;                 // 最後に使った時刻(ms)
    uint8_t proto;              // 0=空き
    uint8_t flags;              // 1=自販機のDNSを代理 2=終わりかけ 4=相手から返事が来た
} napt_e;

typedef struct {
    uint32_t ap, sta, stamask, dns;     // ネットワーク順
    uint32_t ok[NAPT_CLIENTS];          // 「はじめる」を押した友達
    uint32_t cb[NAPT_CLIENTS], ct[NAPT_CLIENTS];    // その人の通信量と、最後に使った時刻
    napt_e e[NAPT_N];
    uint32_t bytes, drops;
    uint16_t next;
} napt_t;

enum { NAPT_LOCAL, NAPT_DROP, NAPT_FWD };       // Picoあて / 捨てる / 書き換えたので送る

static inline uint16_t n_rd(const uint8_t *p) { return (uint16_t)(p[0] << 8 | p[1]); }
static inline void n_wr(uint8_t *p, uint16_t v) { p[0] = v >> 8; p[1] = (uint8_t)v; }
static inline uint32_t n_ip(const uint8_t *p) { uint32_t v; memcpy(&v, p, 4); return v; }

// チェックサムの差分更新 (RFC 1624)
static inline void n_fix(uint8_t *ck, uint16_t old, uint16_t neu) {
    uint32_t s = (uint16_t)~n_rd(ck) + (uint32_t)(uint16_t)~old + neu;
    s = (s & 0xffff) + (s >> 16);
    s = (s & 0xffff) + (s >> 16);
    n_wr(ck, (uint16_t)~s);
}

static void n_setip(uint8_t *ip, int at, uint32_t neu, uint8_t *l4ck) {
    uint8_t b[4];
    memcpy(b, &neu, 4);
    for (int i = 0; i < 4; i += 2) {
        uint16_t o = n_rd(ip + at + i), n = n_rd(b + i);
        n_fix(ip + 10, o, n);
        if (l4ck) n_fix(l4ck, o, n);
        n_wr(ip + at + i, n);
    }
}

static void n_setport(uint8_t *p, uint16_t neu, uint8_t *ck) {
    if (ck) n_fix(ck, n_rd(p), neu);
    n_wr(p, neu);
}

// 家の中・特別な住所。友達からは届かせない
static int n_private(const napt_t *N, uint32_t dst) {
    uint8_t a[4];
    memcpy(a, &dst, 4);
    return a[0] == 0 || a[0] == 10 || a[0] == 127 || a[0] >= 224 ||
           (a[0] == 100 && (a[1] & 0xc0) == 64) || (a[0] == 169 && a[1] == 254) ||
           (a[0] == 172 && (a[1] & 0xf0) == 16) || (a[0] == 192 && a[1] == 168) ||
           (a[0] == 192 && a[1] == 0 && a[2] == 0) || (a[0] == 198 && (a[1] & 0xfe) == 18) ||
           (N->sta && (dst & N->stamask) == (N->sta & N->stamask));
}

static uint32_t n_life(const napt_e *e) {
    if (e->proto == 6) return e->flags & 2 ? 10000 : e->flags & 4 ? 600000 : 30000;
    return e->proto == 17 ? 60000 : 15000;
}

static int n_allowed(const napt_t *N, uint32_t ip) {
    for (int i = 0; i < NAPT_CLIENTS; i++) if (N->ok[i] == ip && ip) return 1;
    return 0;
}

static void n_count(napt_t *N, uint32_t ip, uint32_t len, uint32_t now) {
    N->bytes += len;
    for (int i = 0; i < NAPT_CLIENTS; i++) if (N->ok[i] == ip) { N->cb[i] += len; N->ct[i] = now; return; }
}

static void napt_allow(napt_t *N, uint32_t ip, int yes) {
    int f = -1, old = 0;
    if (!ip) return;
    for (int i = 0; i < NAPT_CLIENTS; i++) {
        if (N->ok[i] == ip) { if (!yes) N->ok[i] = 0; else return; }
        else if (!N->ok[i]) f = i;
        if ((int32_t)(N->ct[i] - N->ct[old]) < 0) old = i;
    }
    if (yes) {
        if (f < 0) { napt_allow(N, N->ok[old], 0); f = old; }       // 満員なら、いちばん長く使っていない人と入れ替える
        N->ok[f] = ip;
        N->cb[f] = 0;
        uint32_t t = 0;                                             // 入ったばかりの人は、いちばん新しい扱い
        for (int i = 0; i < NAPT_CLIENTS; i++) if (i != f && (int32_t)(N->ct[i] - t) > 0) t = N->ct[i];
        N->ct[f] = t + 1;
    }
    if (!yes) for (int i = 0; i < NAPT_N; i++) if (N->e[i].cip == ip) N->e[i].proto = 0;
}

// 中身の位置とチェックサムを調べる。使えなければ0
static int n_parse(uint8_t *p, int have, uint8_t **l4, uint8_t **ck, uint8_t **sp, uint8_t **dp) {
    if (have < 20 || p[0] >> 4 != 4) return 0;
    int h = (p[0] & 15) * 4;
    if (h < 20 || have < h + 8 || n_rd(p + 2) < h + 8) return 0;
    if (n_rd(p + 6) & 0x3fff) return 0;                 // 分割された通信は扱わない
    uint8_t *q = *l4 = p + h;
    if (p[9] == 6) {
        if (have < h + 20) return 0;
        *ck = q + 16; *sp = q; *dp = q + 2;
    } else if (p[9] == 17) {
        *ck = n_rd(q + 6) ? q + 6 : 0; *sp = q; *dp = q + 2;
    } else if (p[9] == 1 && (q[0] == 8 || q[0] == 0) && q[1] == 0) {
        *ck = q + 2; *sp = *dp = q + 4;                  // pingは番号をポート代わりにする
    } else return 0;
    return p[9];
}

static void n_state(napt_e *e, const uint8_t *l4, uint32_t now) {
    e->t = now;
    if (e->proto == 6 && l4[13] & 5) e->flags |= 2;     // FINかRST
}

// 名前調べが「jihanki.lan」なら1。これだけは、本物のDNSではなく自販機が答える
static int n_ours(const uint8_t *udp, int len) {
    static const char want[] = "\7jihanki\3lan";       // 長さ、名前、長さ、名前、0
    if (len < 20 + (int)sizeof(want) || udp[10] & 0x80 || n_rd(udp + 12) != 1) return 0;
    for (unsigned i = 0; i < sizeof(want); i++) {
        uint8_t c = udp[20 + i];
        if (c >= 'A' && c <= 'Z') c += 32;
        if (c != (uint8_t)want[i]) return 0;
    }
    return 1;
}

// 友達から来た通信
static int napt_out(napt_t *N, uint8_t *p, int have, uint32_t now) {
    if (have < 20) { N->drops++; return NAPT_DROP; }
    uint32_t src = n_ip(p + 12), dst = n_ip(p + 16), to = dst;
    uint8_t *l4, *ck, *sp, *dp, fl = 0;
    int ok = n_allowed(N, src) && N->sta;
    if (dst == N->ap) {
        int pr = ok && N->dns ? n_parse(p, have, &l4, &ck, &sp, &dp) : 0;
        if (pr != 17 || n_rd(dp) != 53 || n_ours(l4, have - (int)(l4 - p))) return NAPT_LOCAL;
        fl = 1; to = N->dns;                            // 許可した友達の名前調べは本物のDNSへ
    } else if (dst == N->sta && dst) {                  // 自販機の「家のWi-Fi側の住所」を開いた。画面だけ通す
        if (n_parse(p, have, &l4, &ck, &sp, &dp) == 6 && n_rd(dp) == 80) return NAPT_LOCAL;
        N->drops++;
        return NAPT_DROP;
    } else {
        if (dst == 0 || dst == 0xffffffffu || (p[16] & 0xf0) == 224 || (dst & 0x00ffffffu) == (N->ap & 0x00ffffffu)) return NAPT_LOCAL;
        if (!ok || n_private(N, dst)) { N->drops++; return NAPT_DROP; }
    }
    int pr = n_parse(p, have, &l4, &ck, &sp, &dp);
    if (!pr || p[8] < 2 || (pr == 1 && l4[0] != 8)) { N->drops++; return NAPT_DROP; }
    uint16_t cport = n_rd(sp), rport = pr == 1 ? 0 : n_rd(dp);
    int hit = -1, spare = -1, old = 0, mine = 0;
    uint32_t oldest = 0;
    for (int i = 0; i < NAPT_N; i++) {
        napt_e *e = &N->e[i];
        if (e->proto && now - e->t > n_life(e)) e->proto = 0;
        if (!e->proto) { if (spare < 0 || (i >= N->next && spare < N->next)) spare = i; continue; }
        if (e->cip == src) {
            mine++;
            if (e->proto == pr && e->cport == cport && e->rip == to && e->rport == rport && (e->flags & 1) == fl) { hit = i; break; }
        }
        if (now - e->t >= oldest) { oldest = now - e->t; old = i; }
    }
    if (hit < 0) {
        if (mine > NAPT_N / 2) { N->drops++; return NAPT_DROP; }    // 1人で使い切らせない
        hit = spare >= 0 ? spare : old;
        N->next = (hit + 1) % NAPT_N;
        N->e[hit] = (napt_e){ src, to, cport, rport, now, (uint8_t)pr, fl };
    } else if (pr == 6 && (l4[13] & 0x12) == 2) N->e[hit].flags &= ~6;   // 同じ番号で始め直した
    n_state(&N->e[hit], l4, now);
    uint8_t *ipck = pr == 1 ? 0 : ck;
    if (to != dst) n_setip(p, 16, to, ipck);
    n_setip(p, 12, N->sta, ipck);
    n_setport(sp, NAPT_PORT + hit, ck);
    uint16_t o = n_rd(p + 8);
    p[8]--;
    n_fix(p + 10, o, n_rd(p + 8));
    n_count(N, src, n_rd(p + 2), now);
    return NAPT_FWD;
}

// 家のWi-Fi側から来た通信
static int napt_in(napt_t *N, uint8_t *p, int have, uint32_t now) {
    uint8_t *l4, *ck, *sp, *dp;
    if (have < 20 || !N->sta || n_ip(p + 16) != N->sta) return NAPT_LOCAL;
    int pr = n_parse(p, have, &l4, &ck, &sp, &dp);
    if (!pr) return NAPT_LOCAL;
    int i = n_rd(dp) - NAPT_PORT;
    if (i < 0 || i >= NAPT_N || (pr == 1 && l4[0] != 0)) return NAPT_LOCAL;
    napt_e *e = &N->e[i];
    if (e->proto != pr || e->rip != n_ip(p + 12) || (pr != 1 && e->rport != n_rd(sp)) || p[8] < 2) { N->drops++; return NAPT_DROP; }
    e->flags |= 4;
    n_state(e, l4, now);
    uint8_t *ipck = pr == 1 ? 0 : ck;
    if (e->flags & 1) n_setip(p, 12, N->ap, ipck);
    n_setip(p, 16, e->cip, ipck);
    n_setport(dp, e->cport, ck);
    uint16_t o = n_rd(p + 8);
    p[8]--;
    n_fix(p + 10, o, n_rd(p + 8));
    n_count(N, e->cip, n_rd(p + 2), now);
    return NAPT_FWD;
}
#endif

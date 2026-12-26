// gcc -Wall -fsanitize=address,undefined test_engine.c && ./a.out
#include <stdio.h>
#include <stdlib.h>
#include <arpa/inet.h>
#include "engine_core.h"
static napt_t N;
static int n;
#define OK(c, m) do { if (!(c)) { printf("NG %s\n", m); exit(1); } n++; printf("OK %s\n", m); } while (0)
static uint32_t A(const char *s) { return inet_addr(s); }
static uint16_t sum(const uint8_t *p, int l, uint32_t s) { for (int i = 0; i < l; i += 2) s += p[i] << 8 | (i + 1 < l ? p[i + 1] : 0); while (s >> 16) s = (s & 0xffff) + (s >> 16); return s; }
static uint32_t ph(const uint8_t *p) { int l = n_rd(p + 2) - 20; return sum(p + 12, 8, p[9] + l); }
static int valid(const uint8_t *p) { int l = n_rd(p + 2) - 20; return sum(p, 20, 0) == 0xffff && sum(p + 20, l, p[9] == 1 ? 0 : ph(p)) == 0xffff; }
static int mk(uint8_t *p, int pr, const char *s, int sp, const char *d, int dp, int fl, int data) {
    int h = pr == 6 ? 20 : 8, l = 20 + h + data; memset(p, 0, l); p[0] = 0x45; n_wr(p + 2, l); p[8] = 64; p[9] = pr;
    uint32_t a = A(s), b = A(d); memcpy(p + 12, &a, 4); memcpy(p + 16, &b, 4); uint8_t *q = p + 20; int c;
    if (pr == 1) { q[0] = fl; n_wr(q + 4, sp); c = 2; } else { n_wr(q, sp); n_wr(q + 2, dp); if (pr == 6) { q[12] = 0x50; q[13] = fl; c = 16; } else { n_wr(q + 4, 8 + data); c = 6; } }
    for (int i = 0; i < data; i++) q[h + i] = rand(); n_wr(q + c, ~sum(q, h + data, pr == 1 ? 0 : ph(p))); n_wr(p + 10, ~sum(p, 20, 0)); return l; }
static uint8_t b[1600];
#define OUT(pr, s, sp, d, dp, fl, len, t) (mk(b, pr, s, sp, d, dp, fl, len), napt_out(&N, b, 28 + (pr == 6 ? 12 : 0) + len, t))
#define IN(pr, s, sp, d, dp, fl, len, t) (mk(b, pr, s, sp, d, dp, fl, len), napt_in(&N, b, 28 + (pr == 6 ? 12 : 0) + len, t))
int main(void) {
    const char *C = "192.168.4.16", *W = "142.250.1.1", *S = "192.168.0.9";
    N.ap = A("192.168.4.1"); N.sta = A(S); N.stamask = A("255.255.255.0"); N.dns = A("192.168.0.1");
    OK(OUT(6, C, 5000, W, 443, 2, 0, 1) == NAPT_DROP, "「はじめる」の前はネットに出られない");
    OK(OUT(17, C, 5000, "192.168.4.1", 53, 0, 30, 1) == NAPT_LOCAL, "前なら名前調べは自販機が答える");
    OK(OUT(6, C, 5000, "192.168.4.1", 80, 2, 0, 1) == NAPT_LOCAL, "前でも自販機は開ける");
    napt_allow(&N, A(C), 1);
    OK(OUT(6, C, 5000, W, 443, 2, 0, 1) == NAPT_FWD && valid(b) && n_ip(b + 12) == A(S) && b[8] == 63, "行き(TCP)");
    int port = n_rd(b + 20);
    OK(IN(6, W, 443, S, port, 0x12, 1300, 2) == NAPT_FWD && valid(b) && n_ip(b + 16) == A(C) && n_rd(b + 22) == 5000, "帰り(TCP)");
    OK(OUT(6, C, 5000, W, 443, 0x10, 777, 3) == NAPT_FWD && n_rd(b + 20) == port && valid(b), "同じ通信は同じ番号");
    OK(IN(6, "8.8.8.8", 443, S, port, 0x12, 0, 2) == NAPT_DROP, "関係ない相手からは入れない");
    OK(IN(6, W, 443, S, 80, 2, 0, 2) == NAPT_LOCAL, "自販機あてはそのまま");
    OK(OUT(17, C, 6000, "192.168.4.1", 53, 0, 31, 4) == NAPT_FWD && valid(b) && n_ip(b + 16) == A("192.168.0.1"), "あとは本物のDNSへ");
    port = n_rd(b + 20); OK(IN(17, "192.168.0.1", 53, S, port, 0, 90, 5) == NAPT_FWD && valid(b) && n_ip(b + 12) == N.ap, "DNSの返事は自販機から来たように見える");
    { const char *Q[] = { "\7jihanki\3lan", "\7JiHanki\3LAN", "\7jihanki\3com", "\3www\7jihanki\3lan" }; int w[] = { NAPT_LOCAL, NAPT_LOCAL, NAPT_FWD, NAPT_FWD };
      for (int i = 0; i < 4; i++) { mk(b, 17, C, 6100 + i, "192.168.4.1", 53, 0, 50); uint8_t *q = b + 28; memset(q, 0, 50); q[2] = 1; n_wr(q + 4, 1); strcpy((char *)q + 12, Q[i]); n_wr(b + 26, 0);
        if (napt_out(&N, b, 78, 5) != w[i]) { printf("NG 名前 %d\n", i); return 1; } }
      OK(1, "jihanki.lan だけ自販機が答え、ほかの名前は本物のDNSへ"); mk(b, 17, C, 6110, "192.168.4.1", 53, 0, 13); for (int l = 28; l < 41; l++) { uint8_t *x = malloc(l); memcpy(x, b, l); napt_out(&N, x, l, 5); free(x); } }
    OK(OUT(1, C, 77, W, 0, 8, 32, 6) == NAPT_FWD && valid(b), "行き(ping)"); port = n_rd(b + 24);
    OK(IN(1, W, port, S, 0, 0, 32, 7) == NAPT_FWD && valid(b) && n_rd(b + 24) == 77, "帰り(ping)");
    const char *H[] = { "192.168.0.1", "192.168.0.20", "10.0.0.1", "172.16.5.5", "169.254.1.1", "127.0.0.1", "192.168.1.1", "100.64.0.1" };
    for (int i = 0; i < 8; i++) if (OUT(6, C, 5000, H[i], 80, 2, 0, 8) != NAPT_DROP) { printf("NG %s\n", H[i]); return 1; }
    OK(1, "家の機器とルーターには届かない(8種類)");
    OK(OUT(6, C, 5000, S, 80, 2, 0, 8) == NAPT_LOCAL && OUT(6, C, 5000, S, 22, 2, 0, 8) == NAPT_DROP, "自販機の家側の住所は、画面だけ開ける");
    N.sta = A("203.0.113.9"); OK(OUT(6, C, 5000, "203.0.113.50", 80, 2, 0, 8) == NAPT_DROP, "家が特別な住所でも届かない"); N.sta = A(S);
    mk(b, 17, C, 1, W, 2, 0, 20); n_wr(b + 6, 0x2000); OK(napt_out(&N, b, 48, 9) == NAPT_DROP, "分割された通信は捨てる");
    for (int l = 0; l < 40; l++) { mk(b, 6, C, 1, W, 2, 2, 0); uint8_t *x = malloc(l + 1); memcpy(x, b, l); napt_out(&N, x, l, 9); napt_in(&N, x, l, 9); free(x); }
    OK(1, "途中で切れた通信でも壊れない");
    int f = 0; for (int i = 0; i < 2000; i++) f += OUT(17, C, 10000 + i, W, 9, 0, 8, 10) == NAPT_FWD; OK(f < 300, "1人で全部は使い切れない");
    napt_allow(&N, A("192.168.4.17"), 1); OK(OUT(17, "192.168.4.17", 1, W, 9, 0, 8, 10) == NAPT_FWD, "ほかの友達は使える");
    OK(OUT(17, C, 3, W, 9, 0, 8, 80000) == NAPT_FWD, "古い通信は片付く");
    srand(1); for (int i = 0; i < 300000; i++) { int l = rand() % 80; for (int j = 0; j < l; j++) b[j] = rand(); if (l > 19) { b[0] = 0x45; if (i & 1) { uint32_t a = A(i & 2 ? C : W); memcpy(b + 12, &a, 4); } if (i & 4) { uint32_t a = A(S); memcpy(b + 16, &a, 4); } if (i & 8) b[9] = 6; } uint8_t *x = malloc(l + 1); memcpy(x, b, l); i & 1 ? napt_out(&N, x, l, i) : napt_in(&N, x, l, i); free(x); }
    OK(1, "でたらめな通信30万個でも壊れない");
    napt_allow(&N, A("192.168.4.17"), 0); OK(OUT(17, "192.168.4.17", 1, W, 9, 0, 8, 90000) == NAPT_DROP && OUT(17, C, 3, W, 9, 0, 8, 90000) == NAPT_FWD, "1人だけ止めても、ほかの人は使える");
    napt_allow(&N, A("192.168.4.17"), 1); uint32_t c0 = 0, c1 = 0; for (int k = 0; k < 2; k++) for (int i = 0; i < NAPT_CLIENTS; i++) { if (N.ok[i] == A(C)) { if (k) c1 = N.cb[i] - c0; else { c0 = N.cb[i]; OUT(17, C, 3, W, 9, 0, 100, 90001); } } }
    OK(c1 == 128, "1人ずつの通信量を数える");
    char q[20]; for (int i = 20; i < 40; i++) { sprintf(q, "192.168.4.%d", i); napt_allow(&N, A(q), 1); OUT(17, q, 3, W, 9, 0, 8, 90002 + i); OUT(17, C, 3, W, 9, 0, 8, 90002 + i); }
    OK(OUT(17, C, 3, W, 9, 0, 8, 90100) == NAPT_FWD && OUT(17, "192.168.4.39", 3, W, 9, 0, 8, 90100) == NAPT_FWD && OUT(17, "192.168.4.20", 3, W, 9, 0, 8, 90100) == NAPT_DROP, "満員なら、使っていない人から入れ替わる");
    napt_allow(&N, A(C), 0); OK(OUT(6, C, 5000, W, 443, 2, 0, 1) == NAPT_DROP, "切断したら出られない");
    printf("全部OK（%d項目）\n", n); return 0; }

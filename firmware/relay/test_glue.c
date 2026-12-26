// 本物のlwIP＋偽の無線。混雑時に「Pythonが動けない時間」とメモリの漏れを調べる
// sh firmware/relay/test_glue.sh  (LWIP=lwIPの場所)
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include "lwip/init.h"
#include "lwip/netif.h"
#include "lwip/dns.h"
#include "lwip/pbuf.h"
#include "lwip/etharp.h"
#include "lwip/sys.h"
#include "lwip/memp.h"
#include "lwip/priv/memp_priv.h"
#include "netif/ethernet.h"
#include "relay_api.h"
#include "engine_core.h"
static struct netif nif[2];
static uint32_t us;                     // 仮想の時計
static int credit, OLD;
static uint32_t sent[2], bad, blocked_max;
uint32_t sys_now(void) { return us / 1000; }
#define RELAY_STA (&nif[0])
#define RELAY_AP (&nif[1])
#define RADIO_READY() (credit > 0)
#include "glue.h"
static napt_t N;
static int pkt(uint8_t *p, int h, int ap, uint32_t ms, const relay_env_t *e) { N.ap = e->ap; N.sta = e->sta; N.stamask = e->mask; N.dns = e->dns; return ap ? napt_out(&N, p, h, ms) : napt_in(&N, p, h, ms); }
static const relay_api_t A = { RELAY_ABI, pkt };
static uint32_t next_credit = 0, CREDIT_US = 2500;    // 無線が1つ送り終えるのにかかる時間
static void air(void) { while ((int32_t)(us - next_credit) >= 0) { if (credit < 8) credit++; next_credit += CREDIT_US; } }
static err_t out(struct netif *n, struct pbuf *p) {
    if (credit <= 0) { uint32_t t = us; while (credit <= 0) { us += 200; air(); } if (us - t > blocked_max) blocked_max = us - t; }   // 前の作り: 空くまで割り込みの中で待つ
    credit--; us += 60; sent[n - nif]++; (void)p; return ERR_OK;
}
static err_t ini(struct netif *n) { n->mtu = 1500; n->hwaddr_len = 6; memset(n->hwaddr, 2 + (n - nif), 6); n->flags = NETIF_FLAG_BROADCAST | NETIF_FLAG_ETHARP | NETIF_FLAG_ETHERNET | NETIF_FLAG_LINK_UP; n->linkoutput = out; n->output = etharp_output; n->name[0] = 'w'; return ERR_OK; }
static void rx(int i, const uint8_t *ip, int l) { struct pbuf *p = pbuf_alloc(PBUF_RAW, l + 14, PBUF_POOL); if (!p) { bad++; return; } uint8_t e[14]; memset(e, 2 + i, 6); memset(e + 6, 9, 6); e[12] = 8; e[13] = 0; pbuf_take(p, e, 14); pbuf_take_at(p, ip, l, 14); if (nif[i].input(p, &nif[i]) != ERR_OK) pbuf_free(p); }
static void arp(int i, uint32_t ip) { uint8_t b[42] = {0}; struct pbuf *p = pbuf_alloc(PBUF_RAW, 42, PBUF_POOL); memset(b, 2 + i, 6); memset(b + 6, 9, 6); b[12] = 8; b[13] = 6; b[15] = 1; b[16] = 8; b[18] = 6; b[19] = 4; b[21] = 2; memset(b + 22, 9, 6); memcpy(b + 28, &ip, 4); memset(b + 32, 2 + i, 6); memcpy(b + 38, &netif_ip4_addr(&nif[i])->addr, 4); pbuf_take(p, b, 42); if (nif[i].input(p, &nif[i]) != ERR_OK) pbuf_free(p); }
static uint16_t sum(const uint8_t *p, int l) { uint32_t s = 0; for (int i = 0; i < l; i += 2) s += p[i] << 8 | p[i + 1]; while (s >> 16) s = (s & 0xffff) + (s >> 16); return s; }
static int udp(uint8_t *b, const char *s, int sp, const char *d, int dp, int n) { int l = 28 + n; memset(b, 0, l); b[0] = 0x45; n_wr(b + 2, l); b[8] = 64; b[9] = 17; ip4_addr_t a; ip4addr_aton(s, &a); memcpy(b + 12, &a, 4); ip4addr_aton(d, &a); memcpy(b + 16, &a, 4); n_wr(b + 20, sp); n_wr(b + 22, dp); n_wr(b + 24, 8 + n); n_wr(b + 10, ~sum(b, 20)); return l; }
int main(int c, char **v) {
    OLD = c > 1; lwip_init(); ip4_addr_t ip, m, g;
    ip4addr_aton("192.168.0.9", &ip); ip4addr_aton("255.255.255.0", &m); ip4addr_aton("192.168.0.1", &g); netif_add(&nif[0], &ip, &m, &g, 0, ini, ethernet_input); netif_set_up(&nif[0]);
    ip4addr_aton("192.168.4.1", &ip); netif_add(&nif[1], &ip, &m, &ip, 0, ini, ethernet_input); netif_set_default(&nif[1]); netif_set_up(&nif[1]);
    ip4addr_aton("8.8.8.8", &ip); int route = ip4_route(&ip) == &nif[0];
    { ip4_addr_t f; ip4addr_aton("192.168.4.20", &f); route = route && ip4_route_src(netif_ip4_addr(&nif[1]), &f) == &nif[1] && ip4_route_src(netif_ip4_addr(&nif[0]), &ip) == &nif[0]; }
    api = &A; ip4addr_aton("192.168.4.16", &ip); napt_allow(&N, ip.addr, 1); arp(1, ip.addr); arp(0, g.addr);
    int free0 = memp_pools[MEMP_PBUF_POOL]->stats->used; uint32_t worst = 0, lost = 0; uint8_t b[1600];
    credit = 8; us = 1000; next_credit = us;
    // 20秒間、友達のスマホが無線の送れる量の2倍を送り続ける。受信がたまっている間、Pythonは動けない
    uint32_t arrive = us, start = us, seg = us; int q = 0;
    while (us - start < 20000000) {
        while ((int32_t)(us - arrive) >= 0) { if (q < 20) q++; else lost++; arrive += CREDIT_US / 2; }
        if (q) { q--; us += 250; air(); int l = udp(b, "192.168.4.16", 5000 + rand() % 40, "142.250.1.1", 443, 1300); if (OLD) { N.ap = netif_ip4_addr(&nif[1])->addr; N.sta = netif_ip4_addr(&nif[0])->addr; N.stamask = 0xffffff; int e; if (napt_out(&N, b, l, sys_now()) == 2) { struct pbuf *p = pbuf_alloc(PBUF_RAW, l + 14, PBUF_POOL); pbuf_remove_header(p, 14); pbuf_take(p, b, l); ip4_addr_t t; memcpy(&t.addr, b + 16, 4); nif[0].output(&nif[0], p, &t); pbuf_free(p); } (void)e; } else rx(1, b, l); jihanki_drain(); if (us - seg > worst) worst = us - seg; }
        else { us += 300; air(); jihanki_drain(); beat_ms = sys_now(); seg = us; }     // Pythonの番
    }
    air(); credit = 8; for (int i = 0; i < 9; i++) { jihanki_drain(); credit = 8; }
    int leak = memp_pools[MEMP_PBUF_POOL]->stats->used - free0;
    printf("%s Pythonが止まった最長 %.3f秒  送信待ちの最長 %.1fms  送れた %u  中継を休んだ %u  漏れ %d  道 %s\n", OLD ? "前" : "新", worst / 1e6, blocked_max / 1e3, sent[0], st_shed, leak, route ? "家" : "友達側(NG)");
    if (!OLD && (worst > 1500000 || blocked_max > 5000 || leak || !route || sent[0] < 1000 || bad)) { printf("NG\n"); return 1; }
    return 0;
}

// lwIPの受信口、送信の順番待ち、混みすぎの見張り。PCの試験 (test_glue.c) でもそのまま使う。
#include <stdbool.h>
static const relay_api_t *volatile api;
static volatile uint32_t beat_ms;               // Python側が最後に動いた時刻
static uint32_t st_fwd, st_drop, st_shed, st_qmax;

#define QN 10               // 受信用の入れ物(32個)を使い切らない数
static struct { struct pbuf *p; struct netif *o; uint32_t to; } Q[QN];
static uint8_t qh, qn;
static bool draining;

void jihanki_drain(void) {
    if (draining) return;
    draining = true;
    while (qn && RADIO_READY()) {               // 待たずに送れるときだけ送る
        struct pbuf *p = Q[qh].p;
        struct netif *o = Q[qh].o;
        ip4_addr_t to;
        to.addr = Q[qh].to;
        qh = (qh + 1) % QN;
        qn--;
        if (netif_is_up(o) && netif_is_link_up(o)) o->output(o, p, &to);
        pbuf_free(p);
    }
    draining = false;
}

static void q_clear(void) {
    while (qn) { pbuf_free(Q[qh].p); qh = (qh + 1) % QN; qn--; }
}

int jihanki_ip4_input(struct pbuf *p, struct netif *in) {
    const relay_api_t *a = api;
    struct netif *sta = RELAY_STA, *ap = RELAY_AP;
    if (!a || (in != sta && in != ap)) return 0;
    relay_env_t e;
    e.ap = ip_2_ip4(&ap->ip_addr)->addr;
    e.sta = netif_is_up(sta) ? ip_2_ip4(&sta->ip_addr)->addr : 0;
    e.mask = ip_2_ip4(&sta->netmask)->addr;
    const ip_addr_t *d = dns_getserver(0);
    e.dns = d && IP_IS_V4(d) ? ip_2_ip4(d)->addr : 0;
    uint32_t now = sys_now();
    int r = a->packet(p->payload, p->len, in == ap, now, &e);
    if (r == 0) return 0;
    if (r == 2) {
        uint8_t *ip = p->payload;
        uint16_t len = ip[2] << 8 | ip[3];
        if (now - beat_ms > 500) st_shed++;     // 自販機の本業が遅れているので、中継を後回しにする
        else if (len <= p->tot_len && qn < QN) {
            pbuf_realloc(p, len);               // イーサネットの詰め物を外す
            int k = (qh + qn++) % QN;
            Q[k].p = p;
            Q[k].o = in == ap ? sta : ap;
            memcpy(&Q[k].to, ip + 16, 4);
            if (qn > st_qmax) st_qmax = qn;
            st_fwd++;
            jihanki_drain();
            return 1;
        } else st_drop++;
    }
    pbuf_free(p);
    return 1;
}

// Pico自身の通信は、友達Wi-Fiを出したあとも家のWi-Fiへ送る
struct netif *jihanki_route(const ip4_addr_t *src, const ip4_addr_t *dest) {
    struct netif *sta = RELAY_STA;
    (void)dest;
    if (src) return NULL;       // 送り元が決まっているもの（友達への返事など）は、普通の決め方に任せる
    return netif_is_up(sta) && netif_is_link_up(sta) && !ip4_addr_isany_val(*netif_ip4_addr(sta)) ? sta : NULL;
}

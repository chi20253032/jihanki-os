#!/bin/sh
set -e
cd "$(dirname "$0")"
: "${LWIP:=/tmp/mpb/m/lib/lwip}"
d=$(mktemp -d); mkdir $d/arch
cat > $d/lwipopts.h <<'O'
#define NO_SYS 1
#define SYS_LIGHTWEIGHT_PROT 0
#define LWIP_SOCKET 0
#define LWIP_NETCONN 0
#define MEM_ALIGNMENT 8
#define TCP_MSS 800
#define PBUF_POOL_SIZE 32
#define LWIP_DNS 1
#define MEMP_STATS 1
#define LWIP_STATS 1
#define LWIP_RAND() rand()
#include <stdlib.h>
struct pbuf; struct netif; struct ip4_addr;
int jihanki_ip4_input(struct pbuf *p, struct netif *in);
struct netif *jihanki_route(const struct ip4_addr *s, const struct ip4_addr *d);
#define LWIP_HOOK_IP4_INPUT(p, in) jihanki_ip4_input(p, in)
#define LWIP_HOOK_IP4_ROUTE_SRC(s, d) jihanki_route(s, d)
O
cat > $d/arch/cc.h <<'O'
#include <stdio.h>
#include <stdlib.h>
#define LWIP_PLATFORM_ASSERT(x) do { puts(x); abort(); } while (0)
#define LWIP_PLATFORM_DIAG(x)
typedef unsigned sys_prot_t;
O
gcc -w -g -O1 -fsanitize=address,undefined -fno-sanitize=alignment -I. -I$d -I$LWIP/src/include test_glue.c $LWIP/src/core/*.c $LWIP/src/core/ipv4/*.c $LWIP/src/netif/ethernet.c -o $d/t
$d/t old || true
$d/t

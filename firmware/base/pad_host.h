// 無線の部品の代わり。link(1)のあと0.3秒で「つながった」ことにする。環境変数や実物には関係しない
#pragma once
#include <time.h>
#include <unistd.h>
#include "pad_core.h"
enum { LINK_OFF, LINK_WAIT, LINK_TRY, LINK_ON };
static pad_t pad;
static struct { bool up, ready, has_key, want; uint8_t link, peer[6], key[16], type; uint16_t cid; uint32_t wait_until; } bt;
static uint32_t pad_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000 + t.tv_nsec / 1000000; }
static uint32_t beats, host_at, host_on;
static bool beating, bt_open;
static void host_tick(void) {
    uint32_t now = pad_ms();
    if (!host_at) host_at = now;
    if (now - host_at > 20000) host_at = now - 20000;
    for (; (int32_t)(now - host_at) >= 5; host_at += 5) {
        beats++; pad.track = bt.link == LINK_ON; pad_tick(&pad, host_at);
        if ((bt.link == LINK_WAIT || bt.link == LINK_TRY) && bt.wait_until && pad_past(host_at, host_on)) { bt.link = LINK_ON; bt.has_key = true; bt.wait_until = 0; }
        if (bt.link == LINK_ON && access("FROZEN", 0)) pad.sent++;
    }
    if (access("RUMBLE", 0) == 0) { static const uint8_t q[8] = { 0, 0x79, 0x40, 0x50, 0, 1, 0x40, 0x40 }; unlink("RUMBLE"); for (int k = 0; k < 10; k++) pad_rumble(&pad, q, now - 150 + k * 15); }
    if (bt.link == LINK_ON && access("SWITCH_OFF", 0) == 0) { bt.link = LINK_WAIT; if (pad.mode == PAD_ALLOW) pad_halt(&pad, WHY_LINK); }
}
#define LOCK host_tick()
#define FREE do {} while (0)
#define HOST_TICK
typedef int soft_timer_entry_t; static soft_timer_entry_t beat;
#define SOFT_TIMER_MODE_PERIODIC 0
#define soft_timer_static_init(a, b, c, d) (void)(a)
#define soft_timer_reinsert(a, b) (void)0
#define btstack_memory_init() (void)0
#define btstack_run_loop_init(a) (void)0
#define hci_init(a, b) (void)0
#define bt_setup() (void)0
#define gap_connectable_control(a) (void)0
#define gap_discoverable_control(a) (void)(host_on = pad_ms() + 300)
#define hci_power_control(a) (bt.ready = true, 0)
#define cyw43_hal_get_mac(a, b) (void)(b)
#define hci_set_bd_addr(a) (void)0
#define hid_device_disconnect(a) (void)0
#define hid_device_connect(a, b) (host_on = pad_ms() + 300, bt.wait_until = 1, *(b) = 1, 0)
static bool bt_call(void) { bt.link = LINK_TRY; if (access("NOANSWER", 0) == 0) { bt.wait_until = 0; return true; } return hid_device_connect(bt.peer, &bt.cid) == 0; }
#define bt_drop() (void)0

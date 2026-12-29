// Switchとの無線。BTstackの上で、Proコントローラーとして振る舞う。pad_coreが作った入力を送るだけで、何も決めない
#pragma once
#include "btstack.h"
#include "classic/hid_device.h"
#include "classic/sdp_server.h"
#include "classic/device_id_server.h"
#include "pad_core.h"

enum { LINK_OFF, LINK_WAIT, LINK_TRY, LINK_ON };
static const uint8_t bt_desc[] = {      // 入力の並びの説明（公開されている本物の形）
    5,1,9,5,0xA1,1,6,1,0xFF, 0x85,0x21,9,0x21,0x75,8,0x95,0x30,0x81,2, 0x85,0x30,9,0x30,0x75,8,0x95,0x30,0x81,2,
    0x85,0x31,9,0x31,0x75,8,0x96,0x69,1,0x81,2, 0x85,0x32,9,0x32,0x75,8,0x96,0x69,1,0x81,2, 0x85,0x33,9,0x33,0x75,8,0x96,0x69,1,0x81,2,
    0x85,0x3F,5,9,0x19,1,0x29,0x10,0x15,0,0x25,1,0x75,1,0x95,0x10,0x81,2,5,1,9,0x39,0x15,0,0x25,7,0x75,4,0x95,1,0x81,0x42,5,9,0x75,4,0x95,1,0x81,1,
    5,1,9,0x30,9,0x31,9,0x33,9,0x34,0x16,0,0,0x27,0xFF,0xFF,0,0,0x75,0x10,0x95,4,0x81,2,6,1,0xFF,
    0x85,1,9,1,0x75,8,0x95,0x30,0x91,2, 0x85,0x10,9,0x10,0x75,8,0x95,9,0x91,2, 0x85,0x11,9,0x11,0x75,8,0x95,0x30,0x91,2, 0x85,0x12,9,0x12,0x75,8,0x95,0x30,0x91,2, 0xC0 };
static pad_t pad;
static struct { bool up, ready, has_key, ask, due, reply, want; uint32_t try_until, ask_at; uint8_t link, peer[6], key[16], type, status; uint16_t cid; uint32_t next, wait_until; uint8_t q[50]; uint8_t qn; } bt;
static uint8_t sdp_hid[700], sdp_pnp[120];
static btstack_packet_callback_registration_t bt_hci_cb;
static uint32_t pad_ms(void);
// 途中で止まったつながりを、電波のところから切る。片方の口だけ残ると、次につなげなくなるため
static hci_connection_t *bt_line(void) { return hci_connection_for_bd_addr_and_type(bt.peer, BD_ADDR_TYPE_ACL); }
static void bt_drop(void) { hci_connection_t *c = bt_line(); if (c && c->con_handle != HCI_CON_HANDLE_INVALID) gap_disconnect(c->con_handle); bt.cid = 0; bt.ask = bt.reply = false; }
static bool bt_call(void) {                         // 前のSwitchを呼ぶ。前の線が残っていたら、切れるのを待ってから
    bt.link = LINK_TRY; bt.try_until = pad_ms() + 12000; bt.want = bt_line() != NULL;
    if (bt.want) { bt_drop(); return true; }
    if (hid_device_connect(bt.peer, &bt.cid) == 0) return true;
    bt.link = LINK_WAIT; bt.cid = 0; return false;
}

// --- 相手の鍵。1台分だけ覚え、Pythonが保存する
static void k_open(void) {}
static void k_addr(bd_addr_t a) { (void)a; }
static int k_get(bd_addr_t a, link_key_t k, link_key_type_t *t) { if (!bt.has_key || memcmp(a, bt.peer, 6)) return 0; memcpy(k, bt.key, 16); *t = (link_key_type_t)bt.type; return 1; }
static void k_put(bd_addr_t a, link_key_t k, link_key_type_t t) { memcpy(bt.peer, a, 6); memcpy(bt.key, k, 16); bt.type = t; bt.has_key = true; }
static void k_del(bd_addr_t a) { if (!memcmp(a, bt.peer, 6)) bt.has_key = false; }
static int k_it(btstack_link_key_iterator_t *it) { it->context = 0; return 1; }
static int k_nx(btstack_link_key_iterator_t *it, bd_addr_t a, link_key_t k, link_key_type_t *t) { if (it->context || !bt.has_key) return 0; it->context = (void *)1; memcpy(a, bt.peer, 6); memcpy(k, bt.key, 16); *t = (link_key_type_t)bt.type; return 1; }
static void k_done(btstack_link_key_iterator_t *it) { (void)it; }
static const btstack_link_key_db_t bt_keys = { k_open, k_addr, k_open, k_get, k_put, k_del, k_it, k_nx, k_done };

static void bt_event(uint8_t type, uint16_t ch, uint8_t *p, uint16_t n) {
    (void)ch; (void)n;
    if (type != HCI_EVENT_PACKET) return;
    uint8_t e = hci_event_packet_get_type(p);
    if (e == BTSTACK_EVENT_STATE) { bt.ready = btstack_event_state_get_state(p) == HCI_STATE_WORKING; return; }
    if (e == HCI_EVENT_USER_CONFIRMATION_REQUEST) { bd_addr_t a; hci_event_user_confirmation_request_get_bd_addr(p, a); gap_ssp_confirmation_response(a); return; }
    if (e != HCI_EVENT_HID_META) return;
    switch (hci_event_hid_meta_get_subevent_code(p)) {
        case HID_SUBEVENT_CONNECTION_OPENED:
            bt.status = hid_subevent_connection_opened_get_status(p);
            if (bt.status) { if (bt.link == LINK_TRY && !bt.want) { bt_drop(); bt.link = LINK_WAIT; } return; }
            bt.cid = hid_subevent_connection_opened_get_hid_cid(p);
            { bd_addr_t a; hid_subevent_connection_opened_get_bd_addr(p, a); if (!bt.has_key) memcpy(bt.peer, a, 6); }
            bt.want = false; bt.link = LINK_ON; bt.due = bt.ask = bt.reply = false; bt.next = pad_ms();
            pad.imu = pad.vib_on = false; pad.player = 0;
            gap_discoverable_control(0);
            break;
        case HID_SUBEVENT_CONNECTION_CLOSED:        // 切れたら、必ず全部はなして待機
            if (bt.want) break;                     // 自分で切った古い線
            bt.cid = 0; if (bt.link != LINK_OFF) bt.link = LINK_WAIT;
            if (pad.mode == PAD_ALLOW) pad_halt(&pad, WHY_LINK);
            break;
        case HID_SUBEVENT_CAN_SEND_NOW: {
            uint8_t m[50]; m[0] = 0xa1; bt.ask = false;
            if (!bt.cid) break;
            if (bt.reply) { bt.reply = false; if (!pad_reply(&pad, bt.q, bt.qn, m + 1, pad_ms())) pad_full(&pad, m + 1, pad_ms()); } else pad_full(&pad, m + 1, pad_ms());
            hid_device_send_interrupt_message(bt.cid, m, 50); pad.sent++;
            break;
        }
    }
}
static void bt_data(uint16_t cid, hid_report_type_t type, uint16_t id, int n, uint8_t *b) {
    (void)cid; (void)type;
    if (id != 1 || n < 10) return;                  // 1だけが問い合わせ。振動は、手前の bt_front で受け取っている
    bt.qn = n > 50 ? 50 : n; memcpy(bt.q, b, bt.qn); bt.reply = true; bt.next = pad_ms();
}
// BTstackは長さが1バイトでもちがう問い合わせを捨てる。Switch 2が別の長さで聞いてきても返せるよう、先に自分で受け取る
#undef l2cap_register_service
#undef l2cap_create_channel
static btstack_packet_handler_t hid_ph;
static void bt_front(uint8_t type, uint16_t ch, uint8_t *p, uint16_t n) {
    if (type == L2CAP_DATA_PACKET && n >= 11 && p[0] == 0xa2 && (p[1] == 1 || p[1] == 0x10) && bt.cid) pad_rumble(&pad, p + 3, pad_ms());
    if (type == L2CAP_DATA_PACKET && n >= 12 && p[0] == 0xa2 && p[1] == 1 && bt.cid) { bt_data(0, HID_REPORT_TYPE_OUTPUT, 1, n - 2, p + 2); return; }
    hid_ph(type, ch, p, n);
}
uint8_t jp_l2cap_service(btstack_packet_handler_t h, uint16_t psm, uint16_t mtu, gap_security_level_t lv);
uint8_t jp_l2cap_channel(btstack_packet_handler_t h, bd_addr_t a, uint16_t psm, uint16_t mtu, uint16_t *cid);
uint8_t jp_l2cap_service(btstack_packet_handler_t h, uint16_t psm, uint16_t mtu, gap_security_level_t lv) { hid_ph = h; return l2cap_register_service(bt_front, psm, mtu, lv); }
uint8_t jp_l2cap_channel(btstack_packet_handler_t h, bd_addr_t a, uint16_t psm, uint16_t mtu, uint16_t *cid) { hid_ph = h; return l2cap_create_channel(bt_front, a, psm, mtu, cid); }
static void bt_setup(void) {                        // 電波を出す前に、名前と種類を決めておく（Switch 2は種類を見て選ぶ）
    l2cap_init(); sdp_init();
    hci_set_link_key_db(&bt_keys);
    gap_set_class_of_device(0x2508); gap_set_local_name("Pro Controller");
    gap_set_default_link_policy_settings(LM_LINK_POLICY_ENABLE_ROLE_SWITCH | LM_LINK_POLICY_ENABLE_SNIFF_MODE);
    gap_set_allow_role_switch(true);
    gap_ssp_set_io_capability(SSP_IO_CAPABILITY_NO_INPUT_NO_OUTPUT);
    gap_set_bondable_mode(1);
    hid_sdp_record_t r = { 0x2508, 33, 1, 1, 1, 0, 0, 0xffff, 0xffff, 3200, bt_desc, sizeof bt_desc, "Wireless Gamepad" };
    hid_create_sdp_record(sdp_hid, 0x10001, &r); sdp_register_service(sdp_hid);
    device_id_create_sdp_record(sdp_pnp, 0x10002, DEVICE_ID_VENDOR_ID_SOURCE_USB, 0x057E, 0x2009, 1); sdp_register_service(sdp_pnp);
    hid_device_init(1, sizeof bt_desc, bt_desc);
    hid_device_register_packet_handler(bt_event); hid_device_register_report_data_callback(bt_data);
    bt_hci_cb.callback = bt_event; hci_add_event_handler(&bt_hci_cb);
}
static void bt_tick(uint32_t now) {                 // 5ミリ秒ごと
    pad.track = bt.link == LINK_ON; pad_tick(&pad, now);
    if (bt.link == LINK_WAIT && bt.ready && bt.wait_until && pad_past(now, bt.wait_until)) { bt.wait_until = 0; gap_discoverable_control(0); }
    if (bt.link == LINK_TRY) {
        if (pad_past(now, bt.try_until)) { bt.want = false; bt_drop(); bt.link = LINK_WAIT; }       // 返事が無いまま固まらない
        else if (bt.want && !bt_line()) { bt.want = false; if (hid_device_connect(bt.peer, &bt.cid)) { bt.cid = 0; bt.link = LINK_WAIT; } }
    }
    if (bt.link == LINK_ON && bt.ask && pad_past(now, bt.ask_at + 4000)) { if (pad.mode == PAD_ALLOW) pad_halt(&pad, WHY_LINK); bt_drop(); bt.link = LINK_WAIT; }       // つながったふりのまま、送れなくなった
    if (bt.link == LINK_ON && bt.cid && !bt.ask && pad_past(now, bt.next)) { bt.ask = true; bt.ask_at = now; bt.next = now + 15; hid_device_request_can_send_now_event(bt.cid); }
}

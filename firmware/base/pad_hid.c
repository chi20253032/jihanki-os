// BTstackのコントローラー役。受け取り口だけ、自分の関数(pad_bt.h)を先に通す
#define l2cap_register_service jp_l2cap_service
#define l2cap_create_channel jp_l2cap_channel
#include "classic/hid_device.c"

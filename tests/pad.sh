#!/bin/sh
# コントローラーの芯と無線の決まりを、にせのSwitchで試す。BT=BTstackの場所
set -e
here=$(cd "$(dirname "$0")/.." && pwd); BT=${BT:-/tmp/jihanki-mp/lib/btstack}; s=$BT/src; o=$(mktemp -d)
for f in hci hci_cmd hci_dump l2cap l2cap_signaling ad_parser btstack_linked_list btstack_memory btstack_memory_pool btstack_run_loop btstack_run_loop_base btstack_util btstack_hid_parser btstack_hid btstack_tlv classic/sdp_server classic/sdp_util classic/device_id_server; do
  gcc -g -w -fsanitize=address,undefined -I "$here/firmware/base/bt" -I "$s" -c "$s/$f.c" -o "$o/$(basename $f).o"; done
gcc -g -w -fsanitize=address,undefined -I "$here/firmware/base/bt" -I "$s" -c "$here/firmware/base/pad_hid.c" -o "$o/hid_device.o"
gcc -g -w -fsanitize=address,undefined -I "$here/firmware/base/bt" -I "$here/firmware/base" -I "$s" "$here/firmware/base/test_pad.c" "$o"/*.o -o "$o/t"
ASAN_OPTIONS=detect_leaks=0 "$o/t"

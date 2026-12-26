#!/usr/bin/env python3
"""最後の1回だけUSBで入れる .uf2 を作る（区画の表＋土台1。0x100000 から後ろ＝今のデータには触らない）
  python3 tools/make_last_usb.py --picotool picotool --bin firmware.bin --uf2 firmware.uf2 --out jihanki-last-usb.uf2
"""
import argparse, pathlib, struct, subprocess, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
M0, M1, M2 = 0x0A324655, 0x9E5D5157, 0x0AB16F30
FLASH, BASE_A, END_A, ABSOLUTE = 0x10000000, 0x2000, 0x100000, 0xE48BFF57

a = argparse.ArgumentParser()
for n in ("picotool", "bin", "uf2", "out"):
    a.add_argument("--" + n, required=True)
a = a.parse_args()
with tempfile.TemporaryDirectory() as t:
    subprocess.run([a.picotool, "partition", "create", str(ROOT / "firmware/base/partitions.json"), t + "/pt.bin"], check=True)
    pt = pathlib.Path(t + "/pt.bin").read_bytes()
fw = pathlib.Path(a.bin).read_bytes()
assert len(pt) <= 4096 and BASE_A + len(fw) <= END_A
# 前の本体の残りも消すため、土台Aの終わりまで全部書く
img = (pt.ljust(BASE_A, b"\xff") + fw).ljust(END_A, b"\xff")
raw = pathlib.Path(a.uf2).read_bytes()
out = b"".join(raw[i:i + 512] for i in range(0, len(raw), 512)          # RP2350の不具合対策用ブロック
               if struct.unpack("<8I", raw[i:i + 32])[7] == ABSOLUTE)
assert len(out) == 512
n = len(img) // 256
for k in range(n):
    out += struct.pack("<8I", M0, M1, 0x2000, FLASH + k * 256, 256, k, n, ABSOLUTE) + img[k * 256:k * 256 + 256].ljust(476, b"\0") + struct.pack("<I", M2)
pathlib.Path(a.out).write_bytes(out)
print(a.out, len(out), "ブロック", n)

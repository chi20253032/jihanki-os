#!/usr/bin/env python3
"""PicoにコピーするだけでOSまで入る .uf2 を1個作る（MicroPython本体＋ファイル置き場）
  pip install littlefs-python
  python3 tools/make_uf2.py --firmware firmware.uf2 --fs-offset 0x180000 --fs-size 0x280000 --out jihanki.uf2
"""
import argparse, pathlib, struct, tempfile
from littlefs import LittleFS
import release

ROOT = pathlib.Path(__file__).resolve().parent.parent
M0, M1, M2 = 0x0A324655, 0x9E5D5157, 0x0AB16F30
FLASH, SECTOR = 0x10000000, 4096


def build_fs(size, build):
    fs = LittleFS(block_size=SECTOR, block_count=size // SECTOR, read_size=32, prog_size=256,
                  cache_size=1024, lookahead_size=32)
    with tempfile.TemporaryDirectory() as t:
        slot = pathlib.Path(t) / "slot_a"
        release.make_slot(slot, build)
        (slot / "ok").write_text(str(build))
        for d in ("data", "slot_a", "slot_a/www"):
            fs.mkdir(d)
        for p in sorted(x for x in slot.rglob("*") if x.is_file()):
            with fs.open("slot_a/" + p.relative_to(slot).as_posix(), "wb") as f:
                f.write(p.read_bytes())
        with fs.open("main.py", "wb") as f:
            f.write((ROOT / "main.py").read_bytes())
    return bytes(fs.context.buffer)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--firmware", required=True)
    a.add_argument("--fs-offset", type=lambda x: int(x, 0), required=True)
    a.add_argument("--fs-size", type=lambda x: int(x, 0), required=True)
    a.add_argument("--build", type=int, default=0)
    a.add_argument("--out", required=True)
    a = a.parse_args()
    raw = pathlib.Path(a.firmware).read_bytes()
    head, blocks = [], []
    for i in range(0, len(raw), 512):
        b = raw[i:i + 512]
        _, _, flags, addr, size, _, _, fam = struct.unpack("<8I", b[:32])
        if fam == 0xE48BFF57:           # RP2350の不具合対策用ブロックはそのまま先頭に残す
            head.append(b)
        else:
            blocks.append((flags, addr, b[32:32 + size], fam, b[508 - 24:508]))
    fam = blocks[0][3]
    top = max(x[1] + len(x[2]) for x in blocks)
    assert top <= FLASH + a.fs_offset, "本体とファイル置き場が重なっています"
    img = build_fs(a.fs_size, a.build)
    for s in range(0, len(img), SECTOR):
        sec = img[s:s + SECTOR]
        if sec.strip(b"\xff"):
            for o in range(0, SECTOR, 256):
                blocks.append((0x2000, FLASH + a.fs_offset + s + o, sec[o:o + 256], fam, bytes(24)))
    out = b"".join(head)
    for n, (flags, addr, data, f, _) in enumerate(blocks):
        out += struct.pack("<8I", M0, M1, 0x2000, addr, len(data), n, len(blocks), f) + data.ljust(476, b"\0") + struct.pack("<I", M2)
    pathlib.Path(a.out).write_bytes(out)
    print("%s: %.0fKB（本体の終わり 0x%x）" % (a.out, len(out) / 1024, top - FLASH))


if __name__ == "__main__":
    main()

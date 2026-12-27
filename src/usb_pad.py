# 無線でつながらないときの予備。USBケーブルでSwitchにつなぎ、有線コントローラー（HORI互換）になる
# 送る中身は無線と同じ、C言語の芯が決めたもの。Switchが取りに来るたびに、いまの入力を1つ返す
import machine
import struct

DESC = bytes((5, 1, 9, 5, 0xA1, 1, 0x15, 0, 0x25, 1, 0x35, 0, 0x45, 1, 0x75, 1, 0x95, 16, 5, 9, 0x19, 1, 0x29, 16, 0x81, 2, 5, 1, 0x25, 7, 0x46, 0x3B, 1, 0x75, 4, 0x95, 1, 0x65, 0x14, 9, 0x39, 0x81, 0x42, 0x65, 0, 0x95, 1, 0x81, 1,
              0x26, 0xFF, 0, 0x46, 0xFF, 0, 9, 0x30, 9, 0x31, 9, 0x32, 9, 0x35, 0x75, 8, 0x95, 4, 0x81, 2, 6, 0, 0xFF, 9, 0x20, 0x95, 1, 0x81, 2, 0x0A, 0x21, 0x26, 0x95, 8, 0x91, 2, 0xC0))
DEV = struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x200, 0, 0, 0, 64, 0x0F0D, 0x0092, 0x100, 1, 2, 0, 1)
CFG = (struct.pack("<BBHBBBBB", 9, 2, 41, 1, 1, 0, 0x80, 250) + bytes((9, 4, 0, 0, 2, 3, 0, 0, 0)) + struct.pack("<BBHBBBH", 9, 0x21, 0x111, 0, 1, 0x22, len(DESC))
       + bytes((7, 5, 0x02, 3, 64, 0, 8)) + bytes((7, 5, 0x81, 3, 64, 0, 8)))
MAP = ((0, 0), (2, 1), (3, 2), (1, 3), (22, 4), (6, 5), (23, 6), (7, 7), (8, 8), (9, 9), (11, 10), (10, 11), (12, 12), (13, 13))
HAT = {(0, 1): 0, (1, 1): 1, (1, 0): 2, (1, -1): 3, (0, -1): 4, (-1, -1): 5, (-1, 0): 6, (-1, 1): 7}


def report(b, s):
    """芯のボタンの並びを、有線の並びへ"""
    v = 0
    for a, c in MAP:
        if b >> a & 1:
            v |= 1 << c
    h = HAT.get(((b >> 18 & 1) - (b >> 19 & 1), (b >> 17 & 1) - (b >> 16 & 1)), 8)
    x = [128 + k * 127 // 100 for k in (s[0], -s[1], s[2], -s[3])]
    return struct.pack("<HB5B", v, h, x[0], x[1], x[2], x[3], 0)


class Wired:
    def __init__(self, core):
        self.core = core
        self.up = False
        self.n = 0
        self.out = bytearray(64)
        self.d = machine.USBDevice()

    def start(self):
        d = self.d
        d.active(False)
        d.builtin_driver = d.BUILTIN_NONE
        d.config(DEV, CFG, [None, b"HORI CO.,LTD.", b"POKKEN CONTROLLER"], self.opened, self.reset, self.control, self.xfer)
        d.active(True)

    def stop(self):
        self.up = False
        self.d.active(False)
        self.d.builtin_driver = self.d.BUILTIN_DEFAULT
        self.d.active(True)

    def opened(self, itf):
        self.up = True
        self.d.submit_xfer(0x02, self.out)
        self.send()

    def reset(self):
        """抜けたとき。必ず待機に戻す"""
        if self.up:
            self.up = False
            self.core.allow(False)

    def control(self, stage, q):
        if stage != 1:
            return True
        t, r, v = q[0], q[1], q[2] | q[3] << 8
        if t == 0x81 and r == 6 and v >> 8 == 0x22:
            return DESC
        return b"" if t & 0x60 == 0x20 and r in (0x0A, 0x0B, 9) else False

    def send(self):
        s = self.core.state()
        try:
            self.d.submit_xfer(0x81, report(s[6], s[7]))
            self.n += 1
        except OSError:
            pass

    def xfer(self, ep, res, n):
        if not self.up:
            return
        if ep == 0x81:
            self.send()
        else:
            self.d.submit_xfer(0x02, self.out)

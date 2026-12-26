# 時計。ミリ秒まで合わせる（年越しのカウントダウンで、みんなの画面を同時に0時にするため）
import asyncio
import socket
import struct
import time

import kernel

OFFSET = 2_208_988_800      # 1900年から1970年まで


def ask(host, port=123):
    """時刻サーバーに聞く。(そのときの ticks, 1970年からのミリ秒)"""
    a = socket.getaddrinfo(host, port)[0][-1]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(1)
        q = bytearray(48)
        q[0] = 0x1B
        t0 = time.ticks_ms()
        s.sendto(q, a)
        r = s.recv(48)
        t1 = time.ticks_ms()
    finally:
        s.close()
    if len(r) < 48 or not 1 <= r[1] <= 15:
        raise OSError(5)
    sec, frac = struct.unpack("!II", r[40:48])
    if sec < 0x80000000:                    # 2036年に一周する
        sec += 1 << 32
    ms = (sec - OFFSET) * 1000 + (frac * 1000 >> 32) + time.ticks_diff(t1, t0) // 2
    if ms < 1_700_000_000_000:
        raise OSError(5)
    return t1, ms


class Clock:
    def __init__(self):
        self.ref = None

    async def sync(self, host, port=123):
        t, ms = ask(host, port)
        self.ref = (t, ms)
        await asyncio.sleep_ms(1000 - self.raw() % 1000)        # 秒の変わり目に、時計に書く
        d = time.gmtime((self.raw() + 20) // 1000)
        import machine
        if hasattr(machine, "RTC"):
            machine.RTC().datetime((d[0], d[1], d[2], d[6], d[3], d[4], d[5], 0))

    def raw(self):
        t, ms = self.ref
        n = ms + time.ticks_diff(time.ticks_ms(), t)
        if n - ms > 3_600_000:                  # ticks が一周する前に、基準を進める
            self.ref = (time.ticks_add(t, 3_600_000), ms + 3_600_000)
        return n

    def ms(self):
        """今の時刻（ミリ秒）。合っていなければ0"""
        if not kernel.now():
            return 0
        return self.raw() + kernel.SHIFT * 1000 if self.ref else kernel.now() * 1000

    def to_new_year(self):
        """次の1月1日0時（日本）まであと何ミリ秒か。過ぎた直後は負の数。遠ければ None"""
        t = self.ms()
        if not t:
            return None
        s = t // 1000 + kernel.JST
        d = time.gmtime(s)
        if d[1] == 12 and d[2] == 31:
            return 86_400_000 - ((d[3] * 60 + d[4]) * 60 + d[5]) * 1000 - t % 1000
        if d[1] == 1 and d[2] == 1:
            return -(((d[3] * 60 + d[4]) * 60 + d[5]) * 1000 + t % 1000)
        return None

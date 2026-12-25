# 友達Wi-Fi：Picoが「JIHANKI」を出し、つないだ人に「ようこそ」画面を見せる
import asyncio
import os
import socket
import network

try:
    import napt             # ネット中継つきの本体（firmware/）にだけ入っている
except ImportError:
    napt = None

SSID = "JIHANKI"
IP = "192.168.4.1"
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"     # 見間違えやすい文字は使わない


def new_pass():
    out = ""
    while len(out) < 12:
        b = os.urandom(1)[0]
        if b < 248:         # かたよりをなくす
            out += LETTERS[b % 31]
    return out


async def dns(ip, port=53, on=None):
    """どの名前を聞かれても自分を教える（画面が自動で開く）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    s.bind(socket.getaddrinfo("0.0.0.0", port)[0][-1])
    me = bytes(int(x) for x in ip.split("."))
    try:
        while on is None or on():
            try:
                q, addr = s.recvfrom(300)
                end = 12
                while q[end]:
                    end += q[end] + 1
                end += 5
                a = q[end - 4:end - 2] == b"\0\1"       # IPv4の質問だけに答える
                r = q[:2] + b"\x85\x80\0\1" + (b"\0\1" if a else b"\0\0") + b"\0\0\0\0" + q[12:end]
                if a:
                    r += b"\xc0\x0c\0\1\0\1\0\0\0\x05\0\x04" + me
                s.sendto(r, addr)
            except (OSError, IndexError):
                await asyncio.sleep_ms(60)
    finally:
        s.close()


class Guest:
    """設定に合わせて友達Wi-Fiを出したり消したりする"""

    def __init__(self, settings, wlan, log, port):
        self.s = settings
        self.wlan = wlan
        self.log = log
        self.port = port
        self.ap = network.WLAN(network.AP_IF)
        self.up = False
        self.key = ""
        self.error = ""
        self.on_up = None

    def clash(self):
        """家のWi-Fiが同じ番号（192.168.4〜7）だと使えない"""
        p = self.wlan.ifconfig()[0].split(".")
        return p[:2] == ["192", "168"] and p[2] in ("4", "5", "6", "7")

    def allow(self, ip, yes):
        if napt and self.up and self.s["guest_net"]:
            napt.allow(ip, yes)

    def reset(self):
        if napt:
            napt.clear()

    async def run(self):
        while True:
            want = self.s["guest_on"] and self.wlan.isconnected()
            self.error = "家のWi-Fiと番号が重なるので出せません" if want and self.clash() else ""
            if self.error:
                want = False
            if self.up and (not want or self.key != self.s["guest_pass"]):
                self.up = False
                self.reset()
                self.ap.active(False)
                self.log("info", "友達Wi-Fiを消しました")
                await asyncio.sleep(1)
            if want and not self.up:
                self.key = self.s["guest_pass"]
                self.ap.config(ssid=SSID, password=self.key)
                self.ap.active(True)
                self.up = True
                if self.on_up:
                    self.on_up()
                if napt:
                    napt.start()
                asyncio.create_task(dns(IP, self.port, lambda: self.up))
                self.log("info", "友達Wi-Fiを出しました")
            await asyncio.sleep(1)

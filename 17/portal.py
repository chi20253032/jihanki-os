# 友達Wi-Fi：Picoが「JIHANKI」を出し、つないだ人に「ようこそ」画面を見せる
import asyncio
import os
import socket
import time
import network

try:
    import netrelay         # 新しい土台（firmware/relay）にだけ入っている受け口
except ImportError:
    netrelay = None
try:
    import relay_engine     # 中継の中身。Wi-Fi更新で届く
except (ImportError, ValueError):
    relay_engine = None
try:
    import napt as _old     # 2.0の最初の中継。混み合うと固まるので使わない
    OLD_RELAY = True
except ImportError:
    OLD_RELAY = False


SSID = "JIHANKI"
IP = "192.168.4.1"
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"     # 見間違えやすい文字は使わない


class Relay:
    """ネット中継。土台とエンジンがそろったときだけ動く"""

    def __init__(self):
        self.ok = bool(netrelay and relay_engine)
        self.buf = None

    def start(self):
        if self.ok:
            netrelay.install(0)
            self.buf = bytearray(relay_engine.size())
            netrelay.install(relay_engine.begin(self.buf))

    def stop(self):
        if self.ok:
            netrelay.install(0)
            self.buf = None

    def allow(self, ip, yes):
        if self.buf and ip:
            relay_engine.allow(bytes(int(x) for x in ip.split(".")), yes)

    def stats(self):
        if not self.buf:
            return None
        return list(relay_engine.stats(time.ticks_ms())) + list(netrelay.stats())

    def clients(self):
        """{住所: (通信量, 最後に使ってからの秒数)}"""
        if not self.buf or not hasattr(relay_engine, "clients"):
            return {}
        return {"%d.%d.%d.%d" % tuple(ip): (n, s) for ip, n, s in relay_engine.clients(time.ticks_ms())}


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
        self.relay = Relay()

    def clash(self):
        """家のWi-Fiが同じ番号（192.168.4〜7）だと使えない"""
        p = self.wlan.ifconfig()[0].split(".")
        return p[:2] == ["192", "168"] and p[2] in ("4", "5", "6", "7")

    def allow(self, ip, yes):
        if self.up:
            self.relay.allow(ip, yes)

    def reset(self):
        if self.up:
            self.relay.start()      # 作業場所を作り直すと、許可も通信も全部消える

    async def run(self):
        while True:
            linked = self.wlan.isconnected()
            want = self.s["guest_on"] and (linked or self.up)      # 家のWi-Fiが一瞬切れただけでは消さない
            self.error = "家のWi-Fiと番号が重なるので出せません" if want and linked and self.clash() else ""
            if self.error:
                want = False
            if self.up and (not want or self.key != self.s["guest_pass"]):
                self.up = False
                self.relay.stop()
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
                self.relay.start()
                asyncio.create_task(dns(IP, self.port, lambda: self.up))
                self.log("info", "友達Wi-Fiを出しました")
                if not netrelay:
                    # 古い土台では、Pico自身の通信まで友達側へ向いてしまう。家のWi-Fiを入れ直すと直る
                    self.wlan.active(False)
                    await asyncio.sleep(1)
                    self.wlan.active(True)
            await asyncio.sleep(1)

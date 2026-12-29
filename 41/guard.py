# 門番：連続アクセスと、ログインのまちがいを数えて止める
import time

RATE = 90           # 10秒間に受け付ける数
RATE_BLOCK = 60     # 超えたら止める秒数
FAILS = 10          # 同じ端末でのまちがい
FAIL_BLOCK = 600


class Guard:
    def __init__(self, log):
        self.log = log
        self.ips = {}       # ip -> [回数, 数え始め, まちがい, 止める期限, 理由]
        self.count = 0      # 止めた合計

    def _get(self, ip):
        r = self.ips.get(ip)
        if r is None:
            if len(self.ips) >= 40:     # 覚えすぎない。止めている相手は残す
                for k in [k for k in self.ips if not self.left(k)][:20]:
                    self.ips.pop(k)
                if len(self.ips) >= 60:
                    self.ips.pop(next(iter(self.ips)))
            r = self.ips[ip] = [0, time.ticks_ms(), 0, None, ""]
        return r

    def left(self, ip):
        r = self.ips.get(ip)
        if not r or r[3] is None:
            return 0
        ms = time.ticks_diff(r[3], time.ticks_ms())
        if ms <= 0:
            r[3] = None
            r[2] = 0
            return 0
        return ms // 1000 + 1

    def block(self, ip, sec, why):
        r = self._get(ip)
        r[3] = time.ticks_add(time.ticks_ms(), sec * 1000)
        r[4] = why
        self.count += 1
        self.log("warn", "%s を%d分止めました（%s）" % (ip, sec // 60, why))

    def hit(self, ip):
        """1回のアクセス。通してよければTrue"""
        if not ip:
            return True
        if self.left(ip):
            return False
        r = self._get(ip)
        t = time.ticks_ms()
        if time.ticks_diff(t, r[1]) > 10_000:
            r[0] = 0
            r[1] = t
        r[0] += 1
        if r[0] > RATE:
            self.block(ip, RATE_BLOCK, "アクセスが多すぎる")
            return False
        return True

    def fail(self, ip):
        if ip:
            r = self._get(ip)
            r[2] += 1
            if r[2] >= FAILS:
                self.block(ip, FAIL_BLOCK, "ログインのまちがいが続いた")

    def good(self, ip):
        if ip in self.ips:
            self.ips[ip][2] = 0

    def list(self):
        return [{"ip": ip, "left": self.left(ip), "why": self.ips[ip][4]} for ip in list(self.ips) if self.left(ip)]

    def free(self, ip):
        self.ips.pop(ip, None)

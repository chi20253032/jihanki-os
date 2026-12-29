# 友達Wi-Fiの記録。混み具合と、つながっている数を5分ごとに残す
import asyncio

from kernel import now


class Main:
    title = "友達Wi-Fiの記録"
    about = "だれがつないでいるか、通信量、混み具合を残します"
    can = ("wifi",)

    def __init__(self, a):
        self.a = a
        self.rows = []
        self.last = {}
        self.who = {}
        self.n = 0

    def routes(self):
        return {}

    def take(self):
        g = self.a.guest
        s = g.relay.stats() or [0] * 8
        try:
            n = len(g.ap.status("stations"))
        except Exception:
            n = None
        last = self.rows[-1] if self.rows else None
        r = {"t": now(), "n": n, "links": s[0], "kb": s[1] // 1024, "late": s[5] if len(s) > 5 else 0, "drop": s[2] + (s[4] if len(s) > 4 else 0)}
        r["speed"] = max(0, r["kb"] - last["kb"]) * 8 // 300 if last else 0      # だいたいのkbps
        self.rows = (self.rows + [r])[-36:]

    def count(self):
        """1人ずつの通信量を足す（保存は、ほかの保存のついで）"""
        a = self.a
        c = a.guest.relay.clients()
        for uid, u in a.d["users"].items():
            ip = u.get("ip")
            if not ip:
                self.who.pop(uid, None)
                continue
            n, s = c.get(ip, (0, None))
            old = self.last.get(ip, 0)
            u["kb"] = u.get("kb", 0) + (n - old if n >= old else n) / 1024
            web = a.seen.get(ip)
            if web is not None:
                w = a.k.uptime - web
                s = w if s is None else min(s, w)
            self.who[uid] = s
        self.last = {ip: v[0] for ip, v in c.items()}

    async def run(self):
        step = self.a.opt("friends_step", 300)
        while True:
            await asyncio.sleep(min(5, step))
            self.n += min(5, step)
            if self.a.guest.up:
                self.count()
                if self.n >= step:
                    self.n = 0
                    self.take()

    def info(self):
        return {"rows": self.rows, "who": self.who}

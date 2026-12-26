# 友達Wi-Fiの記録。混み具合と、つながっている数を5分ごとに残す
import asyncio

from kernel import now


class Main:
    title = "友達Wi-Fiの記録"
    about = "混み具合と、止まった理由を残します"

    def __init__(self, a):
        self.a = a
        self.rows = []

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

    async def run(self):
        while True:
            await asyncio.sleep(self.a.cfg.get("friends_step", 300))
            if self.a.guest.up:
                self.take()

    def info(self):
        return self.rows

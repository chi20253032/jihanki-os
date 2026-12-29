# 詰まり対策。「出てこない」で小さく揺らす、詰まった回数を数える、慣らしテストの記録
import time

from kernel import now
from web import ApiError

WINDOW = 300        # 出してから5分の間だけ、その人が押せる
MAX = 3             # 1本につき3回まで


class Main:
    title = "詰まり対策"
    about = "「出てこない」ボタン、詰まりやすい列のお知らせ、慣らしテスト"
    can = ("servo",)

    def __init__(self, a):
        self.a = a
        self.last = {}          # 人 → [列, 出した時刻, 揺らした回数]

    def routes(self):
        return {"POST /api/stuck": (self.stuck, 1), "POST /api/admin/shake": (self.shake, 2), "POST /api/admin/run_in": (self.run_in, 2)}

    def event_who(self, uid, i):
        if len(self.last) > 20:
            self.last.clear()
        self.last[uid] = [i, time.ticks_ms(), 0]

    def recent(self, uid):
        """その人が、今「出てこない」を押せる列"""
        x = self.last.get(uid)
        if not x or x[2] >= MAX or time.ticks_diff(time.ticks_ms(), x[1]) > WINDOW * 1000:
            return None
        return x

    async def _shake(self, i):
        a = self.a
        a.idle()
        async with a.lock:
            a.busy = "shake"
            try:
                n = i // 2
                a.apps.event("moved", n, i, "shake")
                await a.hw.shake(n, a.d["servos"][n]["home"], a.d["settings"]["shake"])
            finally:
                a.busy = ""

    async def stuck(self, req, uid):
        x = self.recent(uid)
        if not x:
            raise ApiError("さっき出した商品がないか、もう3回揺らしました。家の人に知らせてください", 409)
        if self.a.refill is not None or self.a.going:
            raise ApiError("今は揺らせません。少し待ってください", 409)
        self.a.idle()
        x[2] += 1
        i = x[0]
        if x[2] == 1:           # 同じ1本で何度押しても、詰まりは1回と数える
            j = self.a.d["jams"].setdefault(str(i), {"n": 0, "t": 0})
            j["n"] += 1
            j["t"] = now()
            self.a.apps.event("jam", i)
        if x[2] == MAX:
            self.a.notices.append({"t": now(), "m": "%d列目で、3回揺らしても商品が出てこないと知らせがありました" % (i + 1)})
            self.a.notices = self.a.notices[-10:]
        self.a.st.save()
        await self._shake(i)
        return {"ok": True, "left": MAX - x[2]}

    async def shake(self, req, uid):
        i = req.body["i"]
        if i not in (0, 1, 2, 3, 4, 5):
            raise ApiError("列がおかしいです")
        await self._shake(i)
        return {"msg": "小さく揺らしました"}

    async def run_in(self, req, uid):
        """慣らしテストの結果を残す。詰まりの回数もここで数え直す"""
        i, ok, n = req.body["i"], req.body["ok"], req.body["n"]
        if i not in (0, 1, 2, 3, 4, 5) or not isinstance(ok, int) or not isinstance(n, int) or not 0 <= ok <= n <= 50 or not n:
            raise ApiError("結果の形がおかしいです")
        self.a.d["jams"][str(i)] = {"n": 0, "t": 0, "ok": ok, "of": n, "at": now()}
        self.a.st.save()
        return {"ok": True}

    def sold(self, i):
        self.a.d["jams"].setdefault(str(i), {"n": 0, "t": 0})
        j = self.a.d["jams"][str(i)]
        j["s"] = j.get("s", 0) + 1

    def info(self):
        return self.a.d["jams"]

    def alerts(self):
        out = []
        for k, j in self.a.d["jams"].items():
            if j["n"] >= 3 and j["n"] * 5 >= j.get("s", 0):      # 5本に1本より多い
                out.append("%d列目がよく詰まります（%d本中%d回）。「組み立て」の詰まりにくくするコツを見てください" % (int(k) + 1, max(j.get("s", 0), j["n"]), j["n"]))
        return out

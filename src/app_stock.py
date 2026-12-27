# 補充と在庫。補充モード、満タン、売り切れ予想、賞味期限
import asyncio
import time

from kernel import JST, now, today
from web import ApiError

LIMIT = 1800        # 補充モードを消し忘れても、30分で元に戻る


def serial(d):
    """2026-12-26 を、通しの日数にする"""
    y, m, x = (int(v) for v in d.split("-"))
    return time.mktime((y, m, x, 12, 0, 0, 0, 0)) // 86400


class Main:
    title = "補充と在庫"
    about = "補充モード、満タンボタン、売り切れ予想、賞味期限のお知らせ"

    def __init__(self, a):
        self.a = a

    def routes(self):
        return {"POST /api/admin/refill": (self.refill, 2), "POST /api/admin/full": (self.full, 2)}

    def stop(self):
        self.a.refill = None

    async def refill(self, req, uid):
        self.a.idle()
        self.a.refill = time.ticks_ms() if req.body["on"] else None
        return {"ok": True}

    async def full(self, req, uid):
        """満タンにした列の在庫を、入る本数にそろえる"""
        self.a.idle()
        i = req.body["i"]
        for k in range(6) if i == "all" else (i,):
            if k not in (0, 1, 2, 3, 4, 5):
                raise ApiError("列がおかしいです")
            lane = self.a.d["lanes"][k]
            if lane["p"]:
                lane["stock"] = lane.get("cap", 2)
                lane["on"] = True
                self.a.apps.event("refilled", k)
        self.a.st.save()
        return {"ok": True}

    async def run(self):
        while True:
            await asyncio.sleep(10)
            r = self.a.refill
            if r is not None and time.ticks_diff(time.ticks_ms(), r) > self.a.opt("refill_limit", LIMIT) * 1000:
                self.a.refill = None
                self.a.k.log("info", "補充モードを自動で終わりました")

    def sold(self, i):
        """1本出たら、列ごとに数える（保存はこのあとまとめて行われる）"""
        t = today()
        lane = self.a.d["lanes"][i]
        box = self.a.d["lane_days"].get(str(i))
        if not box or box["p"] != lane["p"]:        # 商品を入れ替えたら数え直す
            box = {"p": lane["p"], "n": {}}
            self.a.d["lane_days"][str(i)] = box
        if t[0] == "2":
            box["n"][t] = box["n"].get(t, 0) + 1
            while len(box["n"]) > 14:
                box["n"].pop(min(box["n"]))

    def left(self, i):
        """あと何日で売り切れそうか。3日分たまるまではNone"""
        lane = self.a.d["lanes"][i]
        box = self.a.d["lane_days"].get(str(i))
        if not now() or not lane["p"] or not box or box["p"] != lane["p"] or not box["n"]:
            return None
        span = serial(today()) - serial(min(box["n"])) + 1
        if span < 3:
            return None
        return int(lane["stock"] * span / sum(box["n"].values()))

    def exp(self, i):
        """賞味期限まであと何日か"""
        lane = self.a.d["lanes"][i]
        if not now() or not lane.get("exp") or not lane["stock"]:
            return None
        return serial(lane["exp"]) - serial(today())

    def info(self):
        r = self.a.refill
        return {"refill": None if r is None else max(0, LIMIT - time.ticks_diff(time.ticks_ms(), r) // 1000),
                "left": [self.left(i) for i in range(6)], "exp": [self.exp(i) for i in range(6)]}

    def alerts(self):
        out = []
        for i in range(6):
            e = self.exp(i)
            if e is not None and e <= 14:
                out.append("%d列目の賞味期限が%s" % (i + 1, "過ぎています。取り出してください" if e < 0 else "今日までです" if e == 0 else "あと%d日です" % e))
            d = self.left(i)
            if d is not None and d <= 2 and self.a.d["lanes"][i]["stock"]:
                out.append("%d列目は、あと%s売り切れそうです" % (i + 1, "%d日で" % d if d else "今日中に"))
        return out
